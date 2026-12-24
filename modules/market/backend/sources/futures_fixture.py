"""Opt-in historical futures feed for an isolated local data directory."""
from datetime import datetime
import json
import math

import numpy as np

from vocabulary.instruments import MarketInstrument
from .. import bars, calendars
from ..common import MarketError
from ..routing import in_worker
from .base import History, Source, coverage, row


def _ns(iso):
    stamp = datetime.fromisoformat(iso)
    if stamp.tzinfo is None:
        raise ValueError("Missing timezone")
    return int(stamp.timestamp()) * 10**9 + stamp.microsecond * 1000


class FuturesFixtureSource(Source):
    id = "futures_fixture"
    descriptor = dict(name="Futures Fixture", sourceIds=[id], kinds=["bars", "trades"],
                      assetClasses=["index"], credentials="none", paid=False,
                      supports=["search", "catalog", "history"])

    async def describe(self, source_id):
        scope = {"venues": ["xcme"], "marketTypes": ["future"], "assetClasses": ["index"]}
        return coverage([
            row(scope, "bars", [("1m", "2025-01-01", 10000), ("1d", "2025-01-01", 10000)]),
            row(scope, "trades", [("1m", "2025-01-01", 100000)]),
        ], concurrency=2, rpm=None)

    def __init__(self, market):
        super().__init__(market)
        self.root = market.root / self.id
        self.records = {}
        self.ticks = {}
        self.intervals = {}
        self.error = None
        try:
            self._read_seed()
        except (ValueError, KeyError, TypeError, OSError, OverflowError) as exc:
            self.error = f"Invalid futures fixture: {exc}"
            self.records.clear()

    def _read_seed(self):
        manifest = json.loads((self.root / "manifest.json").read_text(encoding="utf-8-sig"))
        if manifest["version"] != 1:
            raise ValueError("Unsupported fixture version")
        self.reference = _ns(manifest["referenceAt"])
        self.products = manifest["products"]
        contracts = manifest["contracts"]
        self.mappings = manifest["mappings"]
        for symbol, product in self.products.items():
            spans = self.intervals[symbol] = []
            for mapping in self.mappings[symbol]:
                lo, hi = _ns(mapping["validFrom"]), _ns(mapping["validUntil"])
                code = mapping["contractId"]
                if hi <= lo or (spans and spans[-1][1] > lo) or contracts[code]["underlyingSymbol"] != symbol:
                    raise ValueError(f"Invalid roll for {symbol}")
                spans.append((lo, hi, code))
            if not spans:
                raise ValueError(f"No contracts for {symbol}")
            for name in [symbol, *(s[2] for s in spans)]:
                expiry = None if name == symbol else str(_ns(contracts[name]["expiry"]))
                self.records[name] = MarketInstrument.from_wire(dict(
                    identityVersion=1, venueId="xcme", symbol=name, displaySymbol=name,
                    name=f"{name} · Sample", marketType="future", assetClass="index",
                    base=symbol, quote="USD", currency="USD", settle="USD",
                    contractOrientation="linear", contractSize=product["multiplier"],
                    underlyingSymbol=symbol, expiry=expiry, calendarId="CME",
                    adjustmentEligible=False, active=True,
                )).wire_dict()
        rows = {name: [] for name in self.records}
        self.by_id = {}
        seen = set()
        with (self.root / "trades.jsonl").open(encoding="utf-8-sig") as src:
            for line in src:
                trade = json.loads(line)
                key, stamp = trade["id"], int(trade["time"])
                price, size, side = float(trade["price"]), int(trade["size"]), int(trade["side"])
                code, symbol = trade["contractId"], trade["symbol"]
                if not isinstance(key, str) or not key.strip() or key in seen:
                    raise ValueError(f"Missing or duplicate trade ID {key}")
                if (contracts[code]["underlyingSymbol"] != symbol or not math.isfinite(price)
                        or price <= 0 or size <= 0 or side not in (-1, 1)):
                    raise ValueError(f"Invalid trade {key}")
                seen.add(key)
                self.by_id[key] = trade
                tick = (stamp, price, size, side, key)
                rows[code].append(tick)
                if self._contract(symbol, stamp) == code:
                    rows[symbol].append(tick)
        for name, ticks in rows.items():
            ticks.sort(key=lambda tick: tick[0])
            self.ticks[name] = {k: np.array([t[i] for t in ticks], dtype=dtype) for i, (k, dtype) in
                                enumerate((("time", np.int64), ("price", float), ("size", float),
                                           ("side", np.int8), ("id", object)))}

    def _check(self):
        if self.error:
            raise MarketError("source_unavailable", self.error, source_id=self.id)

    def _contract(self, symbol, at):
        return next((code for lo, hi, code in self.intervals[symbol] if lo <= at < hi), None)

    async def catalog(self, source_id, scope, environment, cursor):
        self._check()
        if cursor or environment != "production" or "xcme" not in (scope.get("venues") or ["xcme"]):
            return [], None
        return [{"type": "contract", "instrument": r} for r in self.records.values()], None

    async def search(self, source_id, query, scope, limit):
        rows, _ = await self.catalog(source_id, scope, "production", None)
        if scope.get("markets"):
            return []
        return [r for r in rows if r["instrument"]["symbol"].startswith(query.upper())][:limit]

    async def terms(self, source_id, target):
        return await self.futures_terms(source_id, target, None)

    async def futures_terms(self, source_id, target, futures_at):
        self._check()
        record = target.instrument
        root = record["underlyingSymbol"]
        at = self.reference if futures_at is None else futures_at
        code = self._contract(root, at) if record["symbol"] == root else record["symbol"]
        product = self.products[root]
        result = dict(contractMultiplier=product["multiplier"], priceIncrement=product["tickSize"],
                      minQuantity="1", quantityIncrement="1", quantityUnit="contracts", fees=None,
                      unavailable={"fees": "Fixed per-side commission is in futures.feePerSide"})
        if code is None:
            result["unavailable"]["futures"] = "Outside the continuous contract mapping"
            return result
        contract = self.records[code]
        mapping = next(m for m in self.mappings[root] if m["contractId"] == code)
        result["futures"] = dict(**mapping, **product, continuousSymbol=root,
            contractInstrumentId=contract["instrumentId"], sourceId=self.id, calendarId="CME",
            expiry=calendars.calendar_cache.utc_iso_ns(int(contract["expiry"])))
        return result

    def check_periods(self, instrument, opens, closes):
        for _, roll, _ in self.intervals.get(instrument["symbol"], [])[:-1]:
            if np.any((opens < roll) & (closes > roll)):
                raise MarketError("unsupported", "This bar spans a futures roll. Select a dated contract.")

    async def history(self, source_id, target, kind, timeframe, price_basis, start, end, archive=None):
        self._check()
        if kind not in ("bars", "trades") or price_basis != "last":
            raise MarketError("unsupported", "Only last-price history is available")
        return await in_worker(self._history, target.instrument, kind, timeframe, start, end)

    def _history(self, instrument, kind, timeframe, start, end):
        ticks = self.ticks[instrument["symbol"]]
        times = ticks["time"]
        if not len(times):
            return History(bars.empty_for_kind(kind))
        if kind == "trades":
            left, right = np.searchsorted(times, [start, end])
            return History(bars.take(ticks, slice(left, right)))
        if start > times[-1] or end < times[0] - calendars.DAY_NS:
            return History(bars.empty())
        opens, closes = calendars.bar_grid("CME", timeframe, start, end)
        if not len(opens):
            return History(bars.empty())
        idx = np.searchsorted(opens, times, side="right") - 1
        keep = (idx >= 0) & (times < closes[idx])
        if not keep.any():
            return History(bars.empty())
        pos = idx[keep]
        prices = ticks["price"][keep]
        base = dict(time=times[keep], open=prices, high=prices, low=prices, close=prices, volume=ticks["size"][keep])
        return History(bars.group(base, opens[pos], closes[pos]))
