"""用当前 Quant 引擎复跑 W，输出可独立比较的基线。"""
import hashlib
import json
import subprocess
import sys
from datetime import datetime
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[3]
sys.path[:0] = [str(ROOT), str(ROOT / "sdk")]
from modules.quant.native.strategy_engine.clock import ClockEngine
from modules.quant.native.strategy_engine.market_data import build_market_data
from modules.quant.native.strategy_engine.types import EngineConfig, InstrumentSpec
from modules.quant.quant_api.strategy import Strategy


def run(sample):
    spec = InstrumentSpec(**sample["spec"], instrument_id=sample["spec"]["symbol"])
    hour = 3600_000_000_000
    start = int(datetime.fromisoformat(sample["start"]).timestamp()) * 10**9
    px = np.array(sample["prices"], dtype=float)[:, None]
    times = start + np.arange(len(px), dtype=np.int64) * sample["intervalHours"] * hour
    data = build_market_data(
        specs=[spec], open_times_ns=times, close_times_ns=times + sample["barHours"] * hour,
        raw_open=px, raw_high=px, raw_low=px, raw_close=px,
        raw_volume=np.full_like(px, sample["volume"]),
    )
    params = dict(initial_capital=100_000, currency=spec.currency, fill_mode="nextOpen", shorting="off")

    class RoundTrip(Strategy):
        def on_bars(self, ctx, bars):
            if ctx.bar_index == 0:
                ctx.broker.market(spec.symbol, "buy", sample["qty"])
            elif ctx.bar_index == 2:
                ctx.broker.close(spec.symbol)

    result = ClockEngine(data, RoundTrip(), EngineConfig(**params)).run()
    assert len(result.fills) == 2
    return dict(market=spec.market, symbol=spec.symbol, strategy="RoundTrip",
                params={**params, "qty": sample["qty"], "buyBar": 0, "closeBar": 2},
                dataDigest=hashlib.sha256(json.dumps(sample, sort_keys=True).encode()).hexdigest(),
                orders=len(result.orders), netPnl=round(float(result.final_equity) - params["initial_capital"], 8))


if __name__ == "__main__":
    samples = json.loads(Path(__file__).with_name("manifest.json").read_text(encoding="utf-8"))["samples"]
    cmd = ["-B", "-m", "pytest", "tests/unit/test_quant_b2_strategy_engine.py", "-q", "-o", "addopts="]
    info = subprocess.check_output([sys.executable, *cmd], cwd=ROOT, text=True)
    print(json.dumps(dict(version=1, commit=subprocess.check_output(
        ["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip(),
        command="python " + " ".join(cmd), tests=info.strip().splitlines()[-1],
        strategies=[run(sample) for sample in samples]), indent=2))
