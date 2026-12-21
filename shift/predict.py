"""Independent company inference, review decisions and submission encoding."""

from __future__ import annotations

from .data import Company, dump
from .events import Timeline
from .hotspots import Hotspots
from .plan import Planner
from .process import Processes
from .scan import Scan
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
        self.jobs = self.process.decode(self.hot)
        self.jobs[6] = self.staff.decode()
        self.planner = Planner(scan, self.jobs)
        self.meta = self.hot.meta(self.jobs)
        self.plan = self.planner.decode() if 7 in co.meta["score_jobs"] else None
        # Review original drafts before processing any later records.
        verdicts = {r["did"]: self.review(r) for r in co.drafts if r["job"] != 8}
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
        self.drafts = [verdicts.get(r["did"]) or self.review(r) for r in co.drafts]

    def review(self, r):
        j, key, field, proposed = r["job"], r["key"], r["field"], r["value"]
        if j == 1:
            value = (
                (key in self.scan.rows)
                if field == "real"
                else self.scan.rows.get(key, {}).get(field)
            )
        elif j == 2:
            value = self.hot.hotter(key)
        elif j in (3, 4, 5):
            step = self.scan.mapping.get(key)
            row = self.jobs[j].get(step.key) if step else None
            # A draft can ask about an agent the selected policy would
            # never deploy. Evaluate that conditional choice locally,
            # without changing the staffing or transformation plan.
            if step and row is None and j == 5:
                row = {"agent": self.process.agent(step, self.process.pref)}
            if step and row is None and j == 4:
                row = self.process.contract(step, self.jobs[3][step.key]["mode"], self.process.pref)
            value = row.get(field) if row else None
        elif j == 6:
            q = self.co.requests[key]
            value = self.jobs[6][key]["performers"]
            if sorted(proposed) != sorted(value):
                gates = [self.staff.people.gate(q, i) for i in proposed if i in self.co.people]
                gate = next((g for g in gates if g), None)
                if gate:
                    value = gate
                else:
                    # An admissible proposal can be optimal for a different
                    # approver still consistent with the company's history.
                    options = self.staff.predict(q, self.staff.profiles[q["dept"]])
                    plausible = any(t["performers"] == sorted(proposed) for t in options.values())
                    value = proposed if plausible else "better_fit"
            else:
                value = proposed
        elif j == 7:
            if field == "can_be_pilot":
                value = self.planner.eligible.get(key, False)
            else:
                value = min(self.planner.limit, proposed)
        elif j == 8:
            value = self.timeline.flags.get(key, False)
        else:
            raise ValueError(f"Unknown job {j}")
        ok = proposed == value
        return dict(
            did=r["did"], verdict="approve" if ok else "send_back", corrected=None if ok else value
        )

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
