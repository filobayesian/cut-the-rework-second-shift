"""Sponsor profiles, within-company ranks and effort-weighted automation."""

from __future__ import annotations

import statistics
from collections import defaultdict


def dot(x, y):
    # Pin the order of floating-point additions across Python versions.
    # An ulp at a rounding boundary can change the fifth published decimal.
    total = 0.0
    for a, b in zip(x, y):
        total += a * b
    return total


def rank_grid(values):
    seq = sorted(set(values))
    return {k: i / max(1, len(seq) - 1) for i, k in enumerate(seq)}


def consensus(options):
    """Minimum absolute-deviation budget for an unobserved sponsor.

    Take the upper marginal medians. When these fall short of a full
    budget, the next segment of every nonconstant column has the same
    marginal loss. Choose the point nearest the arithmetic mean there.
    """
    cols = [sorted(v) for v in zip(*options)]
    means = [statistics.mean(v) for v in cols]
    upper = [v[len(v) // 2] for v in cols]
    if sum(upper) >= 1:
        return means
    lo, hi = 0.0, 1.0
    for _ in range(40):
        shift = (lo + hi) / 2
        w = [max(u, m - shift) for u, m in zip(upper, means)]
        if sum(w) > 1:
            lo = shift
        else:
            hi = shift
    total = sum(w)
    return [v / total for v in w]


class Hotspots:
    def __init__(self, scan):
        self.scan, co = scan, scan.co
        self.profiles = scan.params["sponsors"]
        self.observed = defaultdict(dict)
        for r in co.approved.get(2, []):
            x = scan.mapping.get(r["src"])
            if x and x.records:
                self.observed[x.proc_dept][x.key] = r["score"]
        self.given = {
            scan.mapping[r["src"]].key: r["score"]
            for r in co.given.get(2, [])
            if r["src"] in scan.mapping
        }
        v = rank_grid(scan.params["volumes"] or [x.volume for x in scan.steps.values()])
        waits = rank_grid(x.wait for x in scan.steps.values())
        complaints = rank_grid(x.complaints for x in scan.steps.values())
        signal = rank_grid(x.signal for x in scan.steps.values())
        lo, hi = scan.params["errors"]
        self.base = {
            key: (
                v.get(x.volume, 0.5),
                (100 * x.error - lo) / (hi - lo),
                complaints[x.complaints],
                int(x.rekey),
                x.variation,
                waits[x.wait],
                x.amend / 0.4,
                signal[x.signal],
            )
            for key, x in scan.steps.items()
        }
        if not scan.params["volumes"]:
            ranks = [rank_grid(row[i] for row in self.base.values()) for i in range(8)]
            self.base = {k: tuple(r[v] for r, v in zip(ranks, row)) for k, row in self.base.items()}
        self.denominator, self.weights = self.estimate()
        self.scores = self.rank()

    def evaluate(self, key, w, denom):
        f = self.base[key]
        return dot(w, f) - f[4] * w[4] * (1 - 1 / denom)

    def rank(self):
        """Rank under sponsor uncertainty and select a robust top decile."""
        self.distribution, scores, live = {}, {}, []
        given = self.scan.co.given_meta.get("weights", {})
        for k, x in self.scan.steps.items():
            dep = x.proc_dept
            if k in self.given:
                values = [self.given[k]]
            elif dep in given or self.observed[dep]:
                values = [self.evaluate(k, self.weights[dep], self.denominator)]
            else:
                values = [self.evaluate(k, w, self.denominator) for w in self.profiles.values()]
            self.distribution[k] = values
            # The median is robust to a single outlying preference. Keep
            # the mean as a secondary signal in ambiguous comparisons.
            scores[k] = (
                values[0]
                if len(values) == 1
                else 0.75 * statistics.median(values) + 0.25 * statistics.mean(values)
            )
            if x.kind == "live":
                live.append(k)
        if live and not self.given and any(len(self.distribution[k]) > 1 for k in live):
            # Each step gets the same mass, including ones whose sponsor
            # is already known. Membership probability decides the short
            # list. Retain the original score distribution on the new order.
            size = max(1, len(live) // 10)
            count = len(self.profiles)
            samples = sorted(
                z
                for k in live
                for z in self.distribution[k]
                for _ in range(count // len(self.distribution[k]))
            )
            cutoff = samples[-size * count]

            def support(k):
                values = self.distribution[k]
                return sum(z >= cutoff for z in values) / len(values), scores[k]

            selected = set(sorted(live, key=support, reverse=True)[:size])
            order = sorted(live, key=lambda k: (k in selected, scores[k]))
            scores.update(zip(order, sorted(scores[k] for k in live)))
        return {k: round(v, 5) for k, v in scores.items()}

    def hotter(self, pair):
        """Compare two steps, sharing a sponsor draw within a department."""
        from itertools import product

        a, b = pair
        x, y = self.scan.mapping.get(a), self.scan.mapping.get(b)
        if not (x and y):
            return a if x else b
        left, right = self.distribution[x.key], self.distribution[y.key]
        shared = x.proc_dept == y.proc_dept and len(left) == len(right)
        comparisons = zip(left, right) if shared else product(left, right)
        margin = sum((u > v) - (u < v) for u, v in comparisons)
        if margin:
            return a if margin > 0 else b
        return a if self.scores[x.key] >= self.scores[y.key] else b

    def estimate(self):
        co = self.scan.co
        maximum = max((x.variation for x in self.scan.steps.values()), default=1)
        n = len(co.meta["entities"])
        prior = max(1, maximum, n - 1)
        options = self.profiles.values()
        fallback = consensus(options)
        given = co.given_meta.get("weights", {})

        def loss(d, denom, w):
            return sum(
                min(0.025, abs(y - self.evaluate(k, w, denom))) for k, y in self.observed[d].items()
            )

        def fit(denom):
            weights = {}
            distance = 0.0
            for d in co.depts:
                if d in given:
                    weights[d] = given[d]
                elif self.observed[d]:
                    weights[d] = min(options, key=lambda w: loss(d, denom, w))
                else:
                    weights[d] = fallback
                distance += loss(d, denom, weights[d])
            return distance, abs(denom - prior), denom, weights

        _, _, denom, weights = min(fit(i) for i in range(1, n + 1))
        return denom, weights

    def refine(self):
        """Condition on reported historical and upstream sponsor scores.

        Runs and amendments are censored as integer counts. The reported
        five-decimal score disambiguates many of those intervals. Keep all
        compatible volumes for steps that only appear in the notes.
        """
        model = self.scan.params
        if not model["volumes"]:
            return
        lo, hi = model["errors"]
        ranked = rank_grid(model["volumes"])
        scores = {
            self.scan.mapping[r["src"]].key: r["score"]
            for r in self.scan.co.approved.get(2, [])
            if r["src"] in self.scan.mapping
        }
        scores.update(self.given)
        for key, y in scores.items():
            x = self.scan.steps[key]
            if x.lo == x.hi:
                continue
            w = self.weights[x.proc_dept]
            if not w[1] or not w[6]:
                continue
            constant = (
                self.evaluate(key, w, self.denominator)
                - w[0] * self.base[key][0]
                - w[1] * self.base[key][1]
                - w[6] * self.base[key][6]
            )
            feasible = []
            for v in x.volume_choices:
                target = y - constant - w[0] * ranked[v]
                for err in range(x.lo, x.hi + 1):
                    diff = target - w[1] * (err - lo) / (hi - lo)
                    amend = round(40 * diff / w[6])
                    if x.alo <= amend <= x.ahi and abs(w[6] * amend / 40 - diff) <= 5.01e-6:
                        feasible.append((v, err, amend))
            if feasible:
                vol, err, amend = zip(*feasible)
                x.volume_choices = tuple(sorted(set(vol)))
                x.volume = statistics.mean(vol)
                x.lo, x.hi = min(err), max(err)
                x.error = statistics.mean(err) / 100
                x.amend = statistics.mean(amend) / 100
        self.scan.median = self.scan.threshold()

    def reconcile(self, jobs):
        """Use a given process forecast to constrain missing workload.

        Only reconcile when a single paper step has unobserved handling
        time. Averaging the compatible *hours* avoids multiplying two
        dependent posterior means.
        """
        forecast = self.scan.co.given_meta.get("automatable", {})
        if not forecast or not self.scan.params["volumes"]:
            return
        minutes = [x.minutes for x in self.scan.steps.values() if x.records]
        if not minutes:
            return
        lo, hi = min(minutes), max(minutes)
        for pid, proc in self.scan.procs.items():
            unlogged = [x for x in proc if not x.records]
            target = forecast.get(pid)
            if len(unlogged) != 1 or not target:
                continue
            x = unlogged[0]
            total = sum(y.volume * y.minutes for y in proc if y.records)
            auto = sum(
                y.volume * y.minutes
                for y in proc
                if y.records and jobs[3][y.key]["keep"] and jobs[3][y.key]["mode"] == "automate"
            )
            possible = [
                (v, v * m)
                for v in x.volume_choices
                for m in range(lo, hi + 1)
                if round(auto / (total + v * m), 4) == target
            ]
            if possible:
                volumes, hours = zip(*possible)
                x.volume_choices = tuple(sorted(set(volumes)))
                x.volume = statistics.mean(volumes)
                x.minutes = statistics.mean(hours) / x.volume

    def meta(self, jobs):
        share = {}
        for pid, proc in self.scan.procs.items():
            hours = [x.minutes * x.volume for x in proc]
            auto = sum(
                cost
                for x, cost in zip(proc, hours)
                if jobs[3][x.key]["keep"] and jobs[3][x.key]["mode"] == "automate"
            )
            share[pid] = round(auto / max(1, sum(hours)), 4)
        return dict(weights=self.weights, automatable=share)
