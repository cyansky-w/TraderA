"""Validate stream continuity and bound work ahead of the session writer."""
from collections import deque


class Ingress:
    def __init__(self, capacity=256, max_age_ns=90_000_000_000):
        self.capacity, self.max_age_ns = capacity, max_age_ns
        self.queue = deque()
        self.status = "waiting"
        self.reconnecting = False
        self.generation = self.sequence = self.dropped = self.peak = self.delay = self.last_processed = 0

    @property
    def depth(self):
        return len(self.queue)

    def connect(self, generation, watermark):
        if generation < self.generation:
            return
        self.generation, self.sequence = generation, watermark
        self.queue.clear()
        self.status = "connected"

    def reject(self, state):
        self.dropped += self.depth + 1
        self.queue.clear()
        self.status = state
        return False

    def offer(self, generation, sequence, received_ns, now_ns, value=None):
        if generation != self.generation or sequence <= self.sequence or self.status not in ("connected", "active"):
            return False
        if sequence != self.sequence + 1:
            return self.reject("gap")
        self.delay = now_ns - received_ns
        if self.delay < 0 or self.delay > self.max_age_ns:
            return self.reject("stale")
        if self.depth >= self.capacity:
            return self.reject("overflow")
        self.queue.append((received_ns, value))
        self.peak = max(self.depth, self.peak)
        self.sequence, self.status = sequence, "active"
        return True

    def take(self, now_ns):
        if not self.queue:
            return None
        received, value = self.queue.popleft()
        if now_ns - received > self.max_age_ns:
            self.reject("stale")
            return None
        self.last_processed = now_ns
        return value

    def metrics(self, now):
        return dict(generation=self.generation,depth=self.depth,peak=self.peak,dropped=self.dropped,
                    delay=str(self.delay),lastProcessed=str(self.last_processed),
                    oldest=str(max(0,now-self.queue[0][0]) if self.queue else 0))
