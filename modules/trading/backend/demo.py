"""An explicitly installed, local script. No historical prices are fetched from Chart."""
from .market_time import nanos

import json
from pathlib import Path
from dataclasses import replace
from .models import State
from .matching import check
from .ledger import Account


class Demo:
    def __init__(self, path: Path):
        root = path / "trading_demo"
        self.cases = {}
        if (root/"manifest.json").is_file() and (root/"scenarios.json").is_file():
            meta = json.loads((root/"manifest.json").read_text(encoding="utf-8-sig"))
            check(meta["version"] == 1 and meta["accountType"] == "demo", "无效演示数据")
            self.cases = json.loads((root/"scenarios.json").read_text(encoding="utf-8-sig"))
            self.seeds = self.cases.pop("named_snapshots")
            self.cases = {k:v for k,v in self.cases.items() if not v.get("testOnly")}

    def seed(self, scenario):
        check(scenario in self.cases, "演示场景不可用")
        return self.seeds[self.cases[scenario]["startSnapshot"]]

    def step(self, a):
        steps = self.cases[a.scenario]["steps"]
        return steps[a.cursor] if a.cursor < len(steps) else {}

    def begin(self, sessions, name, terms, sid):
        seed = self.seed(name)
        start = nanos(seed["startAt"])
        key = terms.contractInstrumentId
        a = Account(sid,"demo",str(start),scenario=name,books={key:State.ready(terms)})
        store = sessions.store
        a = store.save(a)
        for i, order in enumerate(seed["orders"]):
            sessions.command(sid,"seed"+str(i),"submit",dict(order,contractInstrumentId=key))
            if i == 0:
                a = sessions.tick(sid,dict(seed["fill"],contractInstrumentId=key,contractId=terms.contractId,
                                           receivedAt=str(start+1),generation=1,sequence=1))
        a = store.load(sid)
        return store.save(replace(a,books={key:replace(a.books[key],status="waiting")}))
