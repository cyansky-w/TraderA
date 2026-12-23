"""Run both P02 signals in a fresh disposable Host before opening it in the UI."""
import json
import shutil
import sys
from pathlib import Path

from tests.platform.harness import run, running, until, window_state


async def prepare(root):
    root.mkdir(parents=True, exist_ok=False)
    shutil.copytree(Path(__file__).with_name("futures_fixture"), root / "modules/market/futures_fixture")
    summary = {}
    async with running(root, official_root=Path.cwd() / "modules", only={"market", "quant", "developer"},
                       data_dir=root, user_dir=root, wait=("market", "quant", "developer")) as host:
        name = "P02 · Signal"
        ws = await host.workspace(name)
        for tf in ("1m", "5m"):
            request = {
                "kind": "signal", "name": f"CME · {tf} · Sample", "mode": "formula",
                "formula": "CSRank($close / Ref($close, 5) - 1)",
                "data": {"symbols": ["xcme:MNQ", "xcme:MES", "xcme:NQ", "xcme:ES"],
                         "timeframe": tf, "start": "2025-12-15", "end": "2025-12-23", "adjustment": "raw"},
                "run": {"groups": 2, "holding": 1, "delay": 1,
                        "filters": {"newListingDays": 0, "illiquidPercentile": 0, "halted": True}},
            }
            obj = await host.call("quant.create_object", request, workspace=ws)
            task = await host.call("quant.start_run", {"mode": "single", "objectId": obj["objectId"]}, workspace=ws)
            result = await until(lambda: host.call("platform.tasks.get", {"taskId": task["taskId"]}, workspace=ws),
                                 lambda r: r["state"] in {"completed", "failed", "cancelled"}, seconds=100)
            assert result["state"] == "completed", result
            assert result["result"]["symbols"]["used"] == 4
            print(tf, result["result"]["runId"], result["result"]["freezeId"])
            summary[tf] = dict(request=request, result=result["result"])
        await host.call("platform.workspace.save", {
            "name": name, "workspace": window_state({"id": "q1", "kind": "module:quant", "title": "Quant",
                                                   "state": {"panelType": "quant.workspace", "state": None}})
        }, workspace=ws)
    (root / "signals.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")


if __name__ == "__main__":
    run(prepare(Path(sys.argv[1]).resolve()))
