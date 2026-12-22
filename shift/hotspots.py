"""Sponsor profiles, within-company ranks and effort-weighted automation."""

from __future__ import annotations

import math
import statistics
from collections import Counter, defaultdict

from .workload import workload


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


def inclusion(value, cutoff, step, weights, params):
    """Fraction of feasible score combinations above the short-list boundary.

    The logs truncate two independent counts. For each compatible error
    percentage, count amendment values above the boundary arithmetically.
    For a note without logs, marginalise over the learned volume levels too.
    """
    volumes = params["volumes"]
    if not volumes:
        return float(value >= cutoff)
    lo, hi = params["errors"]
    e = weights[1] / (hi - lo)
    a = weights[6] / 40
    ne, na = step.hi - step.lo + 1, step.ahi - step.alo + 1
    nv = 1 if step.records else len(volumes)
    width = ((ne - 1) * e + (na - 1) * a + (weights[0] if nv > 1 else 0)) / 2
    if value - width > cutoff + 1e-10:
        return 1.0
    if value + width < cutoff - 1e-10:
        return 0.0
    if not width:
        return 0.5 if abs(value - cutoff) < 1e-10 else float(value > cutoff)
    total = 0.0
    for v in range(nv):
        start = value - width + v * weights[0] / max(1, nv - 1)
        for i in range(ne):
            gap = cutoff - start - i * e
            if not a:
                total += na * (0.5 if abs(gap) < 1e-10 else float(gap < 0))
                continue
            boundary = gap / a
            if boundary < -1e-8:
                total += na
            elif boundary <= na - 1 + 1e-8:
                total += na - 1 - math.floor(boundary + 1e-8)
                if abs(boundary - round(boundary)) < 1e-8:
                    total += 0.5
    return total / (nv * ne * na)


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
        self.wait_counts = Counter(waits[x.wait] for x in scan.steps.values() if x.records)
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
            # is already known. The candidate cut lies in this pooled
            # distribution. Preserve the score distribution after sorting.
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
                x = self.scan.steps[k]
                if not self.scan.params["volumes"]:
                    probability = sum(z >= cutoff for z in values) / len(values)
                    return probability, scores[k]
                profiles = (
                    [self.weights[x.proc_dept]] if len(values) == 1 else self.profiles.values()
                )
                probability = sum(
                    inclusion(z, cutoff, x, w, self.scan.params) for z, w in zip(values, profiles)
                ) / len(values)
                # Balance rank quality and short-list membership. A split
                # sponsor vote should not flatten a large score difference.
                return round(scores[k] + 0.5 * probability, 10), scores[k]

            selected = set(sorted(live, key=support, reverse=True)[:size])
            order = sorted(live, key=lambda k: (k in selected, scores[k]))
            scores.update(zip(order, sorted(scores[k] for k in live)))
        return {k: round(v, 5) for k, v in scores.items()}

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
            # No log means the approval-weight contribution to priority
            # is unavailable too. Use observed ranks for this company,
            # without inventing a formal sign-off or a wait deadline.
            waits = {0: 1} if x.records else (self.wait_counts or {0: 1})
            feasible = []
            for v in x.volume_choices:
                target = y - constant - w[0] * ranked[v]
                for err in range(x.lo, x.hi + 1):
                    residual = target - w[1] * (err - lo) / (hi - lo)
                    for wait, freq in waits.items():
                        diff = residual - w[5] * wait
                        amend = round(40 * diff / w[6])
                        if x.alo <= amend <= x.ahi and abs(w[6] * amend / 40 - diff) <= 5.01e-6:
                            feasible.append((v, err, amend, freq))
            if feasible:
                counts = Counter()
                rework = amends = 0
                for vol, err, edit, n in feasible:
                    counts[vol] += n
                    rework += err * n
                    amends += edit * n
                weight = sum(counts.values())
                x.volume_choices = tuple(sorted(counts))
                if not x.records:
                    x.volume_counts = counts
                    x.volume = sum(v * n for v, n in counts.items()) / weight
                x.lo = min(r[1] for r in feasible)
                x.hi = max(r[1] for r in feasible)
                x.error = rework / weight / 100
                x.amend = amends / weight / 100
        self.scan.median = self.scan.threshold()

    def reconcile(self, jobs):
        """Reconcile missing volumes and durations with signed workload shares."""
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
            if not unlogged or not target:
                continue
            total = sum(y.volume * y.minutes for y in proc if y.records)
            auto = sum(
                y.volume * y.minutes
                for y in proc
                if y.records and jobs[3][y.key]["keep"] and jobs[3][y.key]["mode"] == "automate"
            )
            workload(unlogged, target, total, auto, lo, hi)

    def meta(self, jobs):
        share = {}
        for pid, proc in self.scan.procs.items():
            # For absolute error in shares, impute a typical workload.
            # Multiplying two marginal means overstates the median when
            # the volume distribution has a long right tail.
            typical = self.scan.params.get("median_workload")
            hours = [
                (
                    x.minutes * x.volume
                    if x.records or not typical or self.scan.co.given_meta
                    else typical
                )
                for x in proc
            ]
            auto = sum(
                cost
                for x, cost in zip(proc, hours)
                if jobs[3][x.key]["keep"] and jobs[3][x.key]["mode"] == "automate"
            )
            share[pid] = round(auto / max(1, sum(hours)), 4)
        return dict(weights=self.weights, automatable=share)
