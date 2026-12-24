"""Read the development credential before Host spawns any modules."""
import os

from host.secrets import Secrets


def take_dev_key(root, *, enabled):
    value = os.environ.pop("TICKSTREAM_API_KEY", "").strip()
    if not enabled:
        return None
    if value:
        return value
    from dotenv import dotenv_values
    values = dotenv_values(root / ".env", interpolate=False, encoding="utf-8-sig")
    return (values.get("TICKSTREAM_API_KEY") or "").strip() or None


class DevStore:
    def __init__(self, root, value, store=None):
        platform = Secrets(root, store)
        self.store = platform.store
        self.target = platform.target("market", "source:tickstream:devApiKey")
        self.value = value

    def read(self, target):
        return self.value if target == self.target else self.store.read(target)

    def write(self, target, value):
        if target == self.target:
            raise ValueError("Read-only development credential")
        self.store.write(target, value)
