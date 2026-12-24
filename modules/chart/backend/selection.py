"""Workspace-scoped active chart snapshots. Never send another window's selection."""
import asyncio
from collections import defaultdict
from talyx_sdk.declare import Model


class Selection(Model):
    workspaceId: str
    revision: int
    panelId: str | None = None
    mountId: str | None = None
    chartId: str | None = None
    instrumentId: str | None = None
    symbol: str | None = None
    timeframe: str | None = None


class SelectionInput(Model):
    panelId: str
    mountId: str
    sequence: int
    chartId: str | None = None
    instrumentId: str | None = None
    symbol: str | None = None
    timeframe: str | None = None


class SelectionStore:
    def __init__(self):
        self.panels = defaultdict(dict)
        self.revisions = defaultdict(int)
        self.watchers = defaultdict(set)
        self.retired = defaultdict(set)

    def current(self, ws):
        last = next(reversed(self.panels[ws].values()), {})
        return Selection(workspaceId=ws, revision=self.revisions[ws], **last).model_dump()

    def _notify(self, ws):
        snapshot = self.current(ws)
        for q in self.watchers[ws]:
            if q.full():
                q.get_nowait()
            q.put_nowait(snapshot)
        return snapshot

    def select(self, ws, panelId, mountId, sequence, chartId, instrumentId, symbol, timeframe):
        if sequence <= self.revisions[ws] or mountId in self.retired[ws]:
            return self.current(ws)
        old = self.panels[ws].pop(panelId, None)
        if old and old["mountId"] != mountId:
            self.retired[ws].add(old["mountId"])
        self.panels[ws][panelId] = dict(panelId=panelId, mountId=mountId, chartId=chartId,
                                         instrumentId=instrumentId, symbol=symbol, timeframe=timeframe)
        self.revisions[ws] = sequence
        return self._notify(ws)

    def clear(self, ws, panelId, mountId, sequence):
        if sequence <= self.revisions[ws]:
            return self.current(ws)
        self.retired[ws].add(mountId)
        if self.panels[ws].get(panelId, {}).get("mountId") == mountId:
            del self.panels[ws][panelId]
        self.revisions[ws] = sequence
        return self._notify(ws)

    async def update(self, ws, body):
        if not body.chartId:
            return self.clear(ws, body.panelId, body.mountId, body.sequence)
        return self.select(ws, **body.model_dump())

    async def follow(self, ws):
        q = asyncio.Queue(1)
        listeners = self.watchers[ws]
        listeners.add(q)
        try:
            yield self.current(ws)
            while (item := await q.get()) is not None:
                yield item
        finally:
            listeners.discard(q)

    def close(self, ws):
        for q in self.watchers.pop(ws, ()):
            if q.full():
                q.get_nowait()
            q.put_nowait(None)
        for store in (self.panels, self.retired, self.revisions):
            store.pop(ws, None)
