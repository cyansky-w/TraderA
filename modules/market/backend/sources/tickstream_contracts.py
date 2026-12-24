"""Front-month observations. Never project a missing contractSince into the past."""
import json
from datetime import date, datetime, timedelta
from decimal import Decimal
from functools import lru_cache
from zoneinfo import ZoneInfo

from vocabulary.instruments import MarketInstrument

from .. import calendars
from ..common import MarketError
from ..public_identity import instant

PRODUCTS = {"MNQ": "2", "MES": "5", "NQ": "20", "ES": "50"}
# Finite reviewed trading dates. June 2026 Friday is Juneteenth.
LAST = {"Z2025":"2025-12-19", "H2026":"2026-03-20", "M2026":"2026-06-18",
        "U2026":"2026-09-18", "Z2026":"2026-12-18", "H2027":"2027-03-19"}
SECOND = 10**9
iso = calendars.calendar_cache.utc_iso_ns


@lru_cache
def expiry_info(suffix):
    day = date.fromisoformat(LAST[suffix])
    page = calendars.sessions("CME", day - timedelta(days=28), day)
    rows = page["sessions"]
    if page["evidence"] != "verified" or rows[-1]["date"] != str(day):
        raise ValueError("unverified expiry")
    expiry = datetime.fromisoformat(str(day) + "T08:30").replace(tzinfo=ZoneInfo("America/Chicago"))
    return int(expiry.timestamp()) * SECOND, int(rows[-11]["open"])


@lru_cache(maxsize=32)
def trading_session(day):
    page = calendars.sessions("CME", day, day)
    if page["evidence"] == "verified" and page["sessions"]:
        row = page["sessions"][0]
        return int(row["open"]), int(row["close"])
    return 0, 0


def is_open(now):
    start, end = trading_session(date.fromisoformat(calendars.trading_day_iso("CME", now)))
    return start <= now < end


def closed_label(now):
    day = datetime.fromtimestamp(now // SECOND, ZoneInfo("UTC")).date()
    for offset in range(8):
        opening, _ = trading_session(day + timedelta(days=offset))
        if opening > now:
            return "CME 休市 · 下次开市 " + iso(opening)[:16].replace("T", " ") + " UTC"
    return "CME 休市 · 下次开市待核实"


def resolve_code(root, raw, now):
    if not isinstance(raw, str) or not raw.startswith(root):
        raise ValueError("missing contract")
    suffix = raw[len(root):]
    matches = [s for s in LAST if len(suffix) in (2, 3, 5) and suffix[0] == s[0]
               and s[1:].endswith(suffix[1:]) and 0 < expiry_info(s)[0] - now <= 180 * calendars.DAY_NS]
    if len(matches) != 1:
        raise ValueError("unknown contract")
    return root + matches[0]


class Contracts:
    def __init__(self, market):
        self.path = market.root / "tickstream" / "contracts.json"
        self.confirmed = {}
        self.records = {}
        self.current = {}
        self.months = {}
        if self.path.is_file():
            state = json.loads(self.path.read_text(encoding="utf-8"))
            self.current, self.months = state["current"], state["months"]
            for code, item in self.months.items():
                self.register(item["root"], code, item["expiry"])

    def register(self, root, code, expiry):
        for name in (root, code):
            self.records[name] = MarketInstrument.from_wire(dict(
                identityVersion=1, venueId="xcme", symbol=name, displaySymbol=name,
                name=f"{name} · CME", marketType="future", assetClass="index",
                base=root, quote="USD", currency="USD", settle="USD",
                contractOrientation="linear", contractSize=PRODUCTS[root],
                underlyingSymbol=root, expiry=None if name == root else str(expiry),
                calendarId="CME", adjustmentEligible=False, active=True)).wire_dict()

    def update(self, payload, now):
        self.confirmed.clear()
        if not isinstance(payload.get("futures"),list):
            raise MarketError("source_unavailable","Tick-Stream 合约目录格式无效")
        for root in PRODUCTS:
            found = [r for r in payload.get("futures", []) if isinstance(r, dict)
                     and r.get("symbol") == root and r.get("exchange") == "CME"]
            if len(found) != 1:
                continue
            row = found[0]
            try:
                code = resolve_code(root, row.get("contract"), now)
                expiry, risk = expiry_info(code[len(root):])
                since = instant(row["contractSince"], "CME") if row.get("contractSince") else None
            except (ValueError, KeyError, TypeError, MarketError, OverflowError):
                continue
            old = self.current.get(root)
            if since is not None and (since > now or since >= expiry):
                continue
            if old and old != code:
                prev = self.months[old]
                if prev["expiry"] >= expiry or (since and since <= prev["start"]):
                    continue
                prev["end"] = min(prev["expiry"], since or prev["seen"])
                prev["reviewFrom"] = str(max(0, min(prev["seen"], since or now) - 5 * SECOND))
                prev["reviewUntil"] = str(now + 2 * SECOND)
            item = self.months.setdefault(code, dict(root=root, start=since or now, expiry=expiry,
                                                    end=expiry, risk=risk, since=since))
            if since and ((item["since"] and since != item["since"]) or
                          (not item["since"] and since > item["start"])):
                continue
            if since and not item["since"]:
                item["since"] = since
            item["seen"] = now
            self.register(root, code, expiry)
            self.current[root] = code
            if row.get("streaming") is True and row.get("subscribed") is True:
                self.confirmed[root] = now
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(dict(current=self.current, months=self.months)), encoding="utf-8")
        tmp.replace(self.path)

    def interval(self, root, now):
        code = self.current.get(root)
        return (10 if code and now >= self.months[code]["risk"] else 60) * SECOND

    def recent(self, now):
        return bool(self.confirmed) and all(0 <= now - at < self.interval(root, now)
                                            for root, at in self.confirmed.items())

    def valid(self, root, now):
        code = self.current.get(root)
        if not code or root not in self.confirmed:
            return False
        item = self.months[code]
        elapsed = now - self.confirmed[root]
        return (0 <= elapsed < 2 * self.interval(root, now) and item["start"] <= now < item["end"])

    def terms(self, record, at, *, now=None):
        root = record["underlyingSymbol"]
        code = self.current.get(root)
        if (not self.valid(root, at if now is None else now) or record["symbol"] not in (root, code)
                or not self.months[code]["start"] <= at < self.months[code]["end"]):
            raise MarketError("source_unavailable", "合约月份待核实或已换月")
        m = self.months[code]
        multiplier = PRODUCTS[root]
        return dict(contractMultiplier=multiplier, priceIncrement="0.25", minQuantity="1",
                    quantityIncrement="1", quantityUnit="contracts", fees=None,
                    unavailable={"fees": "See futures.feePerSide"},
                    futures=dict(continuousSymbol=root, contractId=code,
                                 contractInstrumentId=self.records[code]["instrumentId"],
                                 multiplier=multiplier, tickSize="0.25",
                                 tickValue=str(Decimal(multiplier) * Decimal("0.25")),
                                 feePerSide="0.60" if root.startswith("M") else "2.50",
                                 currency="USD", calendarId="CME", sourceId="tickstream",
                                 expiry=iso(m["expiry"]), validFrom=iso(m["start"]),
                                 validUntil=iso(m["expiry"])))

    def check_periods(self, instrument, opens, closes):
        root = instrument["underlyingSymbol"]
        name = instrument["symbol"]
        if name != root:
            item = self.months.get(name)
            if not item or (opens < item["start"]).any() or (closes > item["end"]).any():
                raise MarketError("unsupported", "该合约区间尚未核实")
        else:
            for item in self.months.values():
                cut = item["since"]
                if item["root"] == root and cut and ((opens < cut) & (cut < closes)).any():
                    raise MarketError("unsupported", "K 线跨越换月，请改选具体合约或更细周期")
