"""CME index futures. Provider credentials never enter a public source action."""
import asyncio
import json
import sys
from decimal import Decimal
from urllib.parse import urlencode

from ..common import MarketError
from ..network import retry_at_of
from .base import Source, coverage, row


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
        self.epoch = 0
        self.demo = (market.root / "futures_fixture" / "manifest.json").is_file()

    async def describe(self, source_id):
        scope = {"venues": ["xcme"], "marketTypes": ["future"], "assetClasses": ["index"]}
        return coverage([
            row(scope, "bars", [("1m", "1y", 1440)], live="realtime"),
            row(scope, "trades", live="realtime"),
        ], concurrency=2, rpm=60)

    async def load_secrets(self, source_id):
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
        return dict(credentialOrigin=self.origin, symbols=self.verified,
                    volatile=sys.platform != "win32", connections=0, subscriptions=[])

    async def disconnect(self):
        self.epoch += 1
        self.verified = []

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
            roots = sorted({r["symbol"] for r in payload.get("futures", []) if isinstance(r, dict)
                            and r.get("exchange") == "CME" and r.get("symbol") in ("MNQ", "MES", "NQ", "ES")})
            if not roots or epoch != self.epoch:
                raise MarketError("source_unavailable", "没有可用 CME 品种或数据源状态已改变")
            if action == "save":
                if candidate:
                    await self.market.secrets_set("source:tickstream:apiKey", candidate)
                await self.disconnect()
                await self.load_secrets(self.id)
                self.verified = roots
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
