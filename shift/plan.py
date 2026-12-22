"""Constrained decoding for the 12-month transformation forecast."""

from __future__ import annotations

import math
import re
import statistics
from collections import Counter, defaultdict

from .workload import forecast_volumes


def can_pilot(task, median):
    return not task["deps"] and not task["regulated"] and task["effort"] <= median


def tasks(scan, jobs, per_unit=4, estimates=None):
    co = scan.co
    estimates = estimates or {}
    delayed = Counter(
        co.requests[k]["dept"]
        for k, r in jobs[6].items()
        if co.requests[k]["kind"] == "live" and r["escalate"]
    )
    result = {}
    for pid, proc in scan.procs.items():
        if co.procs[pid]["kind"] != "live":
            continue
        kept = [x for x in proc if jobs[3][x.key]["keep"]]
        val = sum(
            x.minutes
            # Preserve the joint workload estimate when a signed score
            # has constrained the step. Volume is still used for rework.
            * (x.volume if x.volume_counts else estimates.get(x.key, x.volume))
            / 60
            * {"automate": 1, "augment": 0.3, "humanize": 0}[jobs[3][x.key]["mode"]]
            for x in kept
        )
        dept = co.procs[pid]["dept"]
        result[pid] = dict(
            value=round(val, 1),
            effort=max(1, math.ceil(len(kept) / per_unit)),
            regulated=sum(x.regulated for x in kept) >= 0.2 * max(1, len(kept)),
            earliest=1 + min(2, (delayed[dept] + 1) // 2),
            deps=sorted(scan.deps.get(pid, set())),
            volume=sum(estimates.get(x.key, x.volume) for x in kept),
        )
    return result


def pack(options, weight, costs, regulated, pilot, first, capacity, appetite):
    """0/1 knapsack with monthly constraints and a pilot requirement."""
    dp = {(0, 0, False): (0.0, ())}
    for i in options:
        cost, count = costs[i], regulated[i]
        for (used, regs, ok), (value, bundle) in list(dp.items()):
            if used + cost > capacity or regs + count > appetite:
                continue
            key = used + cost, regs + count, ok or (first and pilot[i])
            score = value + weight[i]
            if key not in dp or score > dp[key][0]:
                dp[key] = score, bundle + (i,)
    return max((int(ok), value, used, bundle) for (used, _, ok), (value, bundle) in dp.items())[3]


class Planner:
    def __init__(self, scan, jobs):
        co = scan.co
        self.limit = max(
            (
                r["regulated_processes_started_in_one_month"]
                for r in co.sponsor
                if r["verdict"] == "approve"
            ),
            default=1,
        )
        self.capacity = co.meta["capacity_per_month"]
        self.front = co.meta["front_line"]
        self.support = co.meta["support_staff"]
        self.rework = co.meta["current_rework_rate"]
        hours = re.search(r"fte is (\d+) hours", co.card, re.I)
        self.hours = int(hours[1]) if hours else 140
        estimates = forecast_volumes(scan) if 7 in co.meta["score_jobs"] else {}
        self.P = tasks(scan, jobs, estimates=estimates)
        self.total_volume = sum(estimates.get(x.key, x.volume) for x in scan.steps.values())
        self.median = statistics.median(x["effort"] for x in self.P.values())
        self.eligible = {p: can_pilot(x, self.median) for p, x in self.P.items()}

    def waves(self):
        names = sorted(self.P)
        ps = [self.P[p] for p in names]
        idx = {p: i for i, p in enumerate(names)}
        ids = range(len(ps))
        costs = [min(self.capacity, x["effort"]) for x in ps]
        delays = [int(x["effort"] > 3) for x in ps]
        value = [x["value"] for x in ps]
        regulated = [int(x["regulated"]) for x in ps]
        earliest = [x["earliest"] for x in ps]
        deps = [[idx[d] for d in x["deps"] if d in idx] for x in ps]
        pilots = [self.eligible[p] for p in names]
        following = defaultdict(list)
        for i, parents in enumerate(deps):
            for d in parents:
                following[d].append(i)

        def run(weight):
            complete = [99] * len(ps)
            waves, pilot, gain = {}, None, 0
            for m in range(1, 13):
                available = [
                    i
                    for i in ids
                    if complete[i] == 99
                    and m >= earliest[i]
                    and all(complete[d] < m for d in deps[i])
                ]
                if not available or (
                    not waves and not any(pilots[i] for i in available) and any(pilots)
                ):
                    continue
                chosen = pack(
                    available,
                    weight,
                    costs,
                    regulated,
                    pilots,
                    not waves,
                    self.capacity,
                    self.limit,
                )
                if not chosen:
                    continue
                if not waves:
                    pilot = next((names[i] for i in chosen if pilots[i]), names[chosen[0]])
                waves[str(m)] = [names[i] for i in chosen]
                for i in chosen:
                    complete[i] = m + delays[i]
                    gain += value[i] * max(0, 12 - complete[i])
            return (gain, len([v for v in complete if v < 99])), waves, pilot, complete

        results = []
        # Vary how much an early start is worth for freeing dependent processes.
        for alpha, beta in ((0, 0), (0.35, 0), (0.8, 0), (0.45, 0.24), (0.2, -0.25), (1.5, 0.15)):
            weight = [
                (value[i] + alpha * sum(value[k] for k in following[i])) / (costs[i] ** beta)
                + 0.001
                for i in ids
            ]
            results.append(run(weight))
        _, waves, pilot, done = max(results, key=lambda r: r[0])
        return waves, pilot, [names[i] for i in ids if done[i] < 12]

    def decode(self):
        waves, pilot, live = self.waves()
        # The decoder admits a start only after all constraints have passed,
        # so the predicted schedule has no slips in its own company model.
        saving = round(sum(self.P[p]["value"] for p in live), 1)
        volume = sum(self.P[p]["volume"] for p in live)
        total = self.total_volume
        forecast = dict(
            ratio=round((self.support - saving / self.hours) / self.front, 4),
            rework=round(self.rework * (1 - 0.6 * volume / max(1, total)), 4),
            adoption=1.0,
        )
        return dict(pilot=pilot, waves=waves, forecast=forecast)
