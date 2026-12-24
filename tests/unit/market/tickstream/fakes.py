"""Synthetic only. All transports are in memory."""
import asyncio
from collections import Counter, deque

ROOTS = ("MNQ", "MES", "NQ", "ES")


def symbols(month="H7", since="2026-12-14T23:00:00Z"):
    return {"futures": [
        dict(symbol=root, name=f"Synthetic {root}", exchange="CME", contract=root + month,
             contractSince=since, subscribed=True, streaming=True) for root in ROOTS
    ]}


class Clock:
    def __init__(self, now=1797948000_000000000):
        self.now, self.elapsed = now, 0

    def advance(self, seconds):
        self.elapsed += seconds
        self.now += int(seconds * 10**9)

    def time_ns(self):
        return self.now

    def monotonic(self):
        return self.elapsed


class Socket:
    def __init__(self, plan="realtime"):
        self.frames = asyncio.Queue()
        self.frames.put_nowait({"type": "welcome", "plan": plan})
        self.sent, self.counts, self.closed = [], Counter(), False

    async def send_json(self, msg):
        self.sent.append(msg)
        for root in msg.get("symbols", []):
            self.counts[msg["op"], root] += 1

    async def receive_json(self, **kwargs):
        frame = await self.frames.get()
        if isinstance(frame, Exception):
            raise frame
        return frame

    async def close(self):
        self.closed = True
        self.frames.put_nowait(ConnectionError())

    def tick(self, root, ns, **overrides):
        row = dict(type="tick", symbol=root, exch="CME", price=100.25, size=1, side="buy",
                   ts=ns // 10**9, tsu=ns // 1000)
        self.frames.put_nowait({**row, **overrides})


class Wire:
    def __init__(self, *answers):
        self.answers, self.requests, self.sockets = deque(answers), [], []

    async def rest(self, path, params=None):
        self.requests.append((path, params))
        answer = self.answers.popleft()
        if isinstance(answer, Exception):
            raise answer
        return answer

    async def connect(self):
        socket = Socket()
        self.sockets.append(socket)
        return socket
