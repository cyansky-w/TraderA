"""CME index futures. Provider credentials never enter a public source action."""
import asyncio
import json
import sys
import time
from decimal import Decimal
from urllib.parse import urlencode

from ..common import MarketError
from ..network import retry_at_of
from .base import Source, coverage, row
from .tickstream_contracts import Contracts, closed_label


class TickStreamSource(Source):
    id = "tickstream"
    secret_settings = ("apiKey",)
    descriptor = dict(name="Tick-Stream", sourceIds=[id], kinds=["bars", "trades"],
                      assetClasses=["index"], credentials="required", paid=True,
                      supports=["search", "catalog", "history", "live", "configure"],
                      settings=[dict(name="apiKey", label="API Key", type="string",
                                     secret=True, required=True)])

    def __init__(self, market):
        super().__init__(market)
        self.origin = "none"
        self.lock = asyncio.Lock()
        self.verified = []
        self.history_status = {}
        self.epoch = 0
        self.contracts = Contracts(market)
        self.refresh_lock = asyncio.Lock()
        self.clock = time.time_ns
        self.pool = None
        self.demo = (market.root / "futures_fixture" / "manifest.json").is_file()

    async def describe(self, source_id):
        scope = {"venues": ["xcme"], "marketTypes": ["future"], "assetClasses": ["index"]}
        return coverage([
            row(scope, "bars", [("1m", "P1Y", 1440)], live="realtime", live_periods=["1m"]),
            row(scope, "trades", live="realtime"),
        ], concurrency=2, rpm=60)

    async def load_secrets(self, source_id):
        if self.contracts.months:
            await asyncio.to_thread(self.trim_expired, tuple(self.contracts.months))
        self.origin = "none"
        for name, origin in (("apiKey", "stored"), ("devApiKey", "env")):
            if await super().secret(source_id, name):
                self.origin = origin
                break
        self.key_configured = self.origin != "none"
        self.configured_secrets = {"apiKey"} if self.origin == "stored" else set()
        self.secret_digest = await self._compute_secret_digest(source_id)

    async def secret(self, source_id, name):
        if name != "apiKey" or source_id != self.id or self.origin == "none":
            return None
        return await super().secret(self.id, "devApiKey" if self.origin == "env" else "apiKey")

    async def configure(self, source_id, values):
        raise MarketError("invalid_input", "Use the Tick-Stream settings panel")

    def summary(self):
        feeds = self.pool.feeds.values() if self.pool else ()
        labels = {"permission_unknown":"实时权限待确认", "permission_revoked":"无实时权限",
                  "delayed":"延迟行情", "market_closed":"CME 休市", "no_trade":"行情已陈旧",
                  "mapping_uncertain":"合约月份待核实", "awaiting_trade":"等待首笔",
                  "network_error":"连接中断","clock_skew":"请核对系统时间","rollover":"换月隔离",
                  "symbol_limit_reached":"已达订阅上限，请减少品种后重连",
                  "unknown_symbol":"该品种不可用，请核对代码"}
        if any(f.reason == "market_closed" for f in feeds):
            labels["market_closed"] = closed_label(self.clock())
        return dict(credentialOrigin=self.origin, symbols=self.verified, history=list(self.history_status.values()),
                    volatile=sys.platform != "win32", connections=int(bool(self.pool and self.pool.ws)),
                    subscriptions=[f"{f.code} · {labels.get(f.reason,f.reason) if f.state != 'connected' or not f.sequence else '实时'}"
                                   f" · {f.sequence} 笔 · {f.lag/1000000:.1f} ms · {len(f.listeners)} 订阅"
                                   for f in feeds])

    def shared(self):
        from .tickstream_stream import Pool
        if self.pool is None:
            self.pool = Pool(self)
        return self.pool

    def live(self, source_id, target, kind, timeframe, price_basis, depth=None):
        from .tickstream_stream import display
        return display(self.shared(), target.instrument, kind)

    async def close(self):
        if self.pool:
            pool, self.pool = self.pool, None
            await pool.close()

    async def reset_network(self, source_id):
        await self.disconnect()

    async def disconnect(self):
        self.epoch += 1
        await self.close()
        self.verified = []
        self.contracts.confirmed.clear()

    async def panel_configure(self, action, settings):
        if self.demo:
            raise MarketError("invalid_input", "请在独立的非演示数据目录启用 Tick-Stream")
        if (action not in ("verify", "save", "clear") or not isinstance(settings, dict)
                or set(settings) - {"apiKey"} or not isinstance(settings.get("apiKey", ""), str)):
            raise MarketError("invalid_input", "Invalid Tick-Stream settings")
        async with self.lock:
            if action == "clear":
                await self.market.admin.write({"operation": {"op": "disable", "source": self.id}})
                await self.market.secrets_set("source:tickstream:apiKey", None)
                await self.load_secrets(self.id)
                return {"changed": True}
            candidate = settings.get("apiKey", "").strip()
            key = candidate or await self.secret(self.id, "apiKey")
            if not key:
                raise MarketError("invalid_input", "请输入 API Key")
            epoch = self.epoch
            payload = await self.rest("symbols", key=key)
            if not isinstance(payload.get("futures"),list):
                raise MarketError("source_unavailable","Tick-Stream 合约目录格式无效")
            roots = sorted({r["symbol"] for r in payload["futures"] if isinstance(r, dict)
                            and r.get("exchange") == "CME" and r.get("symbol") in ("MNQ", "MES", "NQ", "ES")})
            if not roots or epoch != self.epoch:
                raise MarketError("source_unavailable", "没有可用 CME 品种或数据源状态已改变")
            if action == "save":
                if candidate:
                    await self.market.secrets_set("source:tickstream:apiKey", candidate)
                await self.disconnect()
                await self.load_secrets(self.id)
                self.verified = roots
                await self.apply_catalog(payload)
                self.market.registry.set_rejected(self.id, None)
                await self.market.admin.write({"operation": {"op": "enable", "source": self.id}})
            return {"changed": action == "save", "symbols": roots}

    async def active_key(self):
        if self.demo or not self.market.registry.enabled(self.id):
            raise MarketError("source_unavailable", "Tick-Stream is disabled")
        key = await self.secret(self.id, "apiKey")
        if not key:
            raise MarketError("source_unavailable", "Tick-Stream API Key required")
        return key

    def trim_expired(self, codes):
        from .. import bars
        store = self.market.store
        for code in codes:
            month = self.contracts.months[code]
            if self.contracts.current.get(month["root"]) == code:
                continue
            cutoff = month["end"] // 60_000_000_000 * 60_000_000_000
            for key in store.keys(self.contracts.records[code]["instrumentId"]):
                if key.capability != "ohlcv":
                    continue
                with store.lock(key):
                    ptr = store.pointer(key)
                    if not ptr or ptr["source"] != self.id:
                        continue
                    if (ptr["last"] is None or ptr["last"] < cutoff) and all(
                            b <= cutoff for a,b,state in ptr["spans"]):
                        continue
                    rows = store.read(key)
                    kept = bars.take(rows, rows["close_time"] <= cutoff)
                    spans = [[a,min(b,cutoff),state] for a,b,state in ptr["spans"] if a < cutoff]
                    store.replace(key, kept, spans, self.id)

    def write_minutes(self, plan, rows, *, provisional=False, **kwargs):
        # A late response or a queued chart flush may straddle a newly learned roll.
        from .. import bars
        store = self.market.store
        symbol = plan.instrument["symbol"]
        with store.lock(plan.key):
            month = self.contracts.months.get(symbol)
            if month:
                lo, hi = month["start"], month["end"]
                rows = bars.take(rows, (rows["time"] >= lo) & (rows["close_time"] <= hi))
                cutoff = hi // 60_000_000_000 * 60_000_000_000
                kwargs["fetched"] = [(max(a,lo), min(b,cutoff))
                                     for a,b in kwargs["fetched"] if max(a,lo) < min(b,cutoff)]
            if provisional and bars.length(rows):
                # Final REST minutes take precedence over delayed provisional writes.
                ptr = store.pointer(plan.key) or {}
                if ptr.get("source") == self.id:
                    import numpy as np
                    held = [(a,b) for a,b,state in ptr["spans"] if state=="have"]
                    if held:
                        starts, ends = map(np.asarray, zip(*held))
                        indices = np.searchsorted(starts, rows["time"], side="right")-1
                        rows = bars.take(rows, (indices < 0) | (rows["time"] >= ends[indices]))
            store.write(plan.key, rows, source=self.id, **kwargs)
            return rows

    async def apply_catalog(self, payload):
        previous = set(self.contracts.current.values())
        self.contracts.update(payload, self.clock())
        retired = previous - set(self.contracts.current.values())
        if self.pool and (self.pool.ws or retired):
            for feed in tuple(self.pool.feeds.values()):
                self.pool.check(feed, self.clock())
        if retired:
            await asyncio.to_thread(self.trim_expired, retired)

    async def refresh(self, force=False):
        async with self.refresh_lock:
            await self.active_key()
            if not force and self.contracts.recent(self.clock()):
                return
            epoch = self.epoch
            payload = await self.rest("symbols")
            if epoch != self.epoch:
                raise MarketError("source_unavailable", "Tick-Stream session changed")
            previous = dict(self.contracts.current)
            await self.apply_catalog(payload)
            if self.contracts.current != previous:
                from ..routing import in_worker
                rows = [{"type":"contract","instrument":record} for record in self.contracts.records.values()]
                await in_worker(self.market.instruments.ingest, rows, self.id)
            self.verified = sorted(self.contracts.confirmed)

    async def catalog(self, source_id, scope, environment, cursor):
        if cursor or environment != "production" or "xcme" not in (scope.get("venues") or ["xcme"]):
            return [], None
        await self.refresh()
        return [{"type": "contract", "instrument": r} for r in self.contracts.records.values()], None

    async def search(self, source_id, query, scope, limit):
        if scope.get("markets") or not query or not any(root.startswith(query.upper()) or
                query.upper().startswith(root) for root in ("MNQ", "MES", "NQ", "ES")):
            return []
        rows, _ = await self.catalog(source_id, scope, "production", None)
        return [r for r in rows if r["instrument"]["symbol"].startswith(query.upper())][:limit]

    async def terms(self, source_id, target):
        return await self.futures_terms(source_id, target, None)

    async def futures_terms(self, source_id, target, futures_at):
        await self.refresh()
        now = self.clock()
        return self.contracts.terms(target.instrument, futures_at or now, now=now)

    def check_periods(self, instrument, opens, closes):
        self.contracts.check_periods(instrument, opens, closes)

    async def history(self, source_id, target, kind, timeframe, price_basis, start, end, archive=None):
        from .tickstream_history import minutes
        if (kind, timeframe, price_basis) != ("bars", "1m", "last"):
            raise MarketError("unsupported", "Tick-Stream only stores one-minute bars")
        from .tickstream_contracts import iso
        page = await minutes(self, target.instrument, start, end)
        name = target.instrument["symbol"]
        rows = page.columns
        def period(left, right):
            return iso(int(left))[:16]+" – "+iso(int(right))[:16]+" UTC"
        actual = period(rows["time"][0],rows["close_time"][-1]) if len(rows["time"]) else "无完整分钟"
        gaps = {item[3]["message"].removeprefix("Tick-Stream ") for item in page.unavailable}
        self.history_status[name] = dict(symbol=name,requested=period(start,page.next or end),
            actual=actual,minutes=len(rows["time"]),gaps=len(page.unavailable),reasons=sorted(gaps))
        return page

    async def rest(self, path, params=None, *, key=None):
        if self.demo or path not in ("symbols", "ticks", "history/ticks"):
            raise MarketError("invalid_input", "Invalid Tick-Stream request")
        key = key if key is not None and path == "symbols" else await self.active_key()
        if not key or not key.isascii() or not key.isprintable():
            raise MarketError("invalid_input", "Invalid API Key")
        try:
            status, body, headers = await self.egress.request(
                self.id, "https://api.tick-stream.xyz/v1/" + path, params=params,
                headers={"Authorization": "Bearer " + key}, allow_redirects=False,
                accept_status=range(400, 600), timeout=12 if path == "symbols" else 60)
            if status != 200:
                reason = {401: "unauthorized", 403: "permission_revoked", 429: "rate_limit"}.get(status, "request_failed")
                raise MarketError("source_unavailable", "Tick-Stream " + reason, source_id=self.id,
                                  status=status, details={"reason": reason},
                                  retry_at=retry_at_of(headers) if status == 429 else None)
            result = json.loads(body, parse_float=Decimal)
            if isinstance(result, dict) and "error" not in result:
                return result
        except (ValueError, TypeError, UnicodeError):
            pass
        raise MarketError("source_unavailable", "Invalid Tick-Stream response")

    async def connect(self):
        key = await self.active_key()
        url = "wss://stream.tick-stream.xyz/v1/stream?" + urlencode({"key": key})
        try:
            return await asyncio.wait_for(self.egress.websocket(self.id, url), timeout=15)
        except (ValueError, TimeoutError, OSError):
            raise MarketError("source_unavailable", "Tick-Stream connection failed") from None
