"""Run deterministic price/quantity cases against a disposable multi-process Host."""
import argparse
import asyncio
import json
import platform
import sys
import tempfile
import time
from pathlib import Path

from scripts.acceptance.p06_fixture import install, write
from tests.platform.harness import run, running

PROFILES = {"sustained":(500,30000),"burst":(2000,10000),"fault":(1000,4000)}


async def case(profile, prior):
    rate,count=PROFILES[profile]
    with tempfile.TemporaryDirectory(prefix="p06-load-") as tmp:
        base=Path(tmp)
        root=install(base,load=True)
        (base/"offset").write_text(str(1797865200_000000000-time.time_ns()))
        async with running(base, official_root=root, only={"market","trading"}) as host:
            ws=await host.workspace("P06 load")
            write(base/"start.json",dict(rate=rate,count=count,workspace=ws,prior=prior,profile=profile))
            async with asyncio.timeout(count/rate+55):
                while not (base/"done.json").exists():
                    await asyncio.sleep(.2)
            return json.loads((base/"done.json").read_text())


async def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--offline",action="store_true",required=True)
    parser.add_argument("--profile",choices=[*PROFILES,"all"],default="all")
    args=parser.parse_args()
    profiles=list(PROFILES) if args.profile=="all" else [args.profile]
    cases=[]
    for prior in (0,1000):
        for profile in profiles:
            try:
                result=await case(profile,prior)
            except Exception as exc:
                result=dict(passed=False,error=type(exc).__name__)
            cases.append(dict(profile=profile,prior=prior,plannedRate=PROFILES[profile][0],**result))
            print(profile,prior,result.get("passed"),result.get("error",""),file=sys.stderr,flush=True)
    passed=len(cases)==len(profiles)*2 and all(r["passed"] for r in cases)
    print(json.dumps(dict(passed=passed,cases=cases,seed=606,system=platform.platform(),
                          python=platform.python_version(),processor=platform.processor()),ensure_ascii=True))
    return 0 if passed else 1


if __name__=="__main__":
    sys.exit(run(main()))
