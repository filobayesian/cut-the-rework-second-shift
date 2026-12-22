"""Independent company inference, review decisions and submission encoding."""

from __future__ import annotations

from .data import Company, dump
from .events import Timeline
from .hotspots import Hotspots
from .plan import Planner
from .process import Processes
from .scan import Scan
from .review import SecondLook
from .staff import Staff, Personnel


class Prediction:
    def __init__(self, path, params, arm="full"):
        if arm == "untrained":
            from .initial import parameters

            params = parameters()
        self.co = co = Company(path, arm)
        self.scan = scan = Scan(co, params)
        self.hot = Hotspots(scan)
        self.hot.refine()
        people = Personnel(co)
        self.process = Processes(scan, people.leaving)
        self.staff = Staff(people, params)
        required = set(co.meta["score_jobs"])
        self.jobs = self.process.decode(self.hot, required)
        self.jobs[6] = self.staff.decode() if required.intersection({6, 7, 8}) else {}
        self.planner = Planner(scan, self.jobs)
        self.meta = self.hot.meta(self.jobs) if 2 in required else None
        self.plan = self.planner.decode() if 7 in co.meta["score_jobs"] else None
        # Review original drafts before processing any later records.
        self.reviewer = SecondLook(self.process, self.staff, self.hot, self.planner)
        verdicts = {r["did"]: self.reviewer.judge(r) for r in co.drafts if r["job"] != 8}
        self.timeline = Timeline(self.process, self.staff, self.jobs)
        if 8 in co.meta["score_jobs"]:
            self.months = self.timeline.decode()
        else:
            from .events import event_type

            self.timeline.flags = {
                f"m{m}#{i}": bool(event_type(r))
                for m in range(1, 7)
                for i, r in enumerate(co.events(m), 1)
            }
            self.months = {}
        self.drafts = [
            verdicts.get(r["did"]) or self.reviewer.judge(r, self.timeline.flags) for r in co.drafts
        ]

    def step_rows(self, j, rows):
        for key, row in rows.items():
            if j == 6:
                if self.co.requests[key]["kind"] == "live":
                    yield dict(rid=key, **row)
            else:
                x = self.scan.steps[key]
                if x.kind != "live":
                    continue
                if j == 3:
                    for src in x.srcs:
                        yield dict(src=src, **row, exception=src in x.exceptions)
                else:
                    yield dict(src=x.src, **row)

    def files(self):
        for j in self.co.meta["score_jobs"]:
            if j == 1:
                yield "job1.jsonl", [
                    r for s, r in self.scan.rows.items() if self.scan.mapping[s].kind != "history"
                ]
            elif j == 2:
                yield "job2.jsonl", [
                    dict(src=s, score=self.hot.scores[x.key])
                    for s, x in self.scan.mapping.items()
                    if x.kind == "live"
                ]
                yield "job2_meta.json", dict(
                    weights=self.meta["weights"],
                    automatable={
                        p: v
                        for p, v in self.meta["automatable"].items()
                        if self.co.procs[p]["kind"] == "live"
                    },
                )
            elif j in (3, 4, 5, 6):
                yield f"job{j}.jsonl", list(self.step_rows(j, self.jobs[j]))
            elif j == 7:
                yield "job7.json", self.plan
            elif j == 8:
                for m, (delta, stops) in self.months.items():
                    for job, rows in delta.items():
                        yield f"job8/m{m}/job{job}.jsonl", list(self.step_rows(job, rows))
                    yield f"job8/m{m}/stop.jsonl", stops
        yield "planted.jsonl", self.drafts

    def write(self, out):
        for name, rows in self.files():
            dump(out / name, rows)
