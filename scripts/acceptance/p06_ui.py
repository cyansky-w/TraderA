"""Start only a disposable offline P06 Host. No credential from the developer environment."""
import argparse
import asyncio
import logging
import os
import tempfile
from pathlib import Path

from host.app import HostConfig, Host
from host.server import HostServer, create_app
from host.secrets import MemorySecrets, Secrets
from scripts.acceptance.p06_fixture import install
from scripts.tickstream_dev import DevStore


class TrialServer(HostServer):
    async def on_tick(self, counter):
        if self.signal.is_file():
            return True
        return await super().on_tick(counter)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--offline", action="store_true", required=True)
    parser.add_argument("--dev-example", action="store_true")
    parser.add_argument("--rollover", action="store_true")
    parser.add_argument("--restart-trial", action="store_true",
                        help="Use a disposable Windows credential, then restart when trial/restart exists")
    parser.add_argument("--port", type=int, default=18036)
    parser.add_argument("--ui-port", type=int, default=15179)
    args = parser.parse_args()
    os.environ.pop("TICKSTREAM_API_KEY", None)
    logging.basicConfig(level=logging.WARNING)
    with tempfile.TemporaryDirectory(prefix="p06-offline-") as tmp:
        base = Path(tmp)
        data = base / "trial"
        data.mkdir()
        root = install(base, chart=True, manual=True, rollover=args.rollover)
        secret = "synthetic-only" if args.dev_example else None
        target = ("market", "source:tickstream:apiKey")
        check = Secrets(data) if args.restart_trial else None
        if check and (os.name != "nt" or args.dev_example or check.read(*target) is not None):
            parser.error("Restart requires an unused Windows test directory without development fallback")
        try:
            while True:
                config = HostConfig(data_dir=data, user_dir=data, port=args.port, signal_port=0,
                                    ui_url=f"http://127.0.0.1:{args.ui_port}/", official_root=root,
                                    only={"market","chart","trading"},
                                    secrets_store=DevStore(data,secret,None if check else MemorySecrets()))
                server = TrialServer(create_app(Host(config)),args.port,config.ui_url)
                server.signal = data / "restart"
                print(data,flush=True)
                server.run()
                if not check or not server.signal.exists():
                    break
                server.signal.unlink()
                assert check.read(*target) == "synthetic-test"
                print("Stored trial credential verified. Restarting Host.", flush=True)
        finally:
            if check:
                if check.read(*target) is None:
                    print("Trial credential absent at shutdown.", flush=True)
                else:
                    check.write(*target, None)
                    print("Removed remaining trial credential.", flush=True)


async def backfill_trial(market, base, upstream_cls):
    """Trigger the real provisional write and settlement in the disposable Market process."""
    from vocabulary.instruments import MarketInstrument, ohlcv_series
    from tests.unit.market.tickstream.test_history import trade, M
    from modules.market.backend.sources.base import Target
    from modules.market.backend.public_identity import instant

    start = instant("2026-12-10T15:00:00Z", "CME")
    end = start + 30*M
    src = market.registry.entry("tickstream").source
    async def wait_for(name):
        while not (base / name).is_file():
            await asyncio.sleep(.2)
    await wait_for("prepare")
    rec = await market.public.record("xcme:MNQZ2026")
    plan = market.data.plan(rec, ohlcv_series(MarketInstrument.from_wire(rec),"1m"), start)
    assert plan.source_id == src.id
    up = upstream_cls(market.sessions,plan.key,src.id,rec,plan,"production")
    original = src.rest
    async def trial(path, params=None, key=None):
        if params and params.get("symbol")=="MNQ" and params.get("start")==start//10**9:
            if (base/"repair").exists():
                return dict(ticks=[trade(t,101,2) for t in range(start,end,M)])
            if (base/"settle").exists():
                return dict(ticks=[])
            return dict(ticks=[trade(t) for t in range(start,end,M)])
        return await original(path,params,key)
    def report(step):
        from scripts.acceptance.p06_fixture import write
        cols = market.store.read(plan.key,start,end)
        write(base/(step+".json"), dict(history=src.history_status[rec["symbol"]],
              provisional=len(up.provisional["time"]), rows=len(cols["time"]),
              volume=int(cols["volume"].sum()), missing=market.data.missing(plan,start,end,True)))
    src.rest = trial
    try:
        page = await src.history(src.id,Target(rec,[]),"bars","1m","last",start,end)
        up.unwritten = page.columns
        await up.flush()
        report("prepared")
        await wait_for("settle")
        await up.settle()
        report("failed")
        await wait_for("repair")
        await market.data.fill(plan,start,end,retry_unavailable=True)
        await up.settle()
        report("repaired")
    finally:
        src.rest = original


if __name__=="__main__":
    main()
