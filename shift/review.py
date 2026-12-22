"""Second Look. Judge proposed fields from evidence without reading the submitted answers."""

from __future__ import annotations

from itertools import product
from statistics import median


def calibration_error(hot, reference, mapping):
    """95th percentile of training score residuals with the sponsor specified.

    Use the original logged counts, before any upstream score has refined them.
    Take a separate quantile per company, so size does not dictate precision.
    """
    residuals = []
    for key, step in hot.scan.steps.items():
        cid = mapping["src"].get(step.src)
        if step.kind == "live" and step.records and cid in reference["score"]:
            weights = reference["weights"][step.proc_dept]
            value = hot.evaluate(key, weights, hot.denominator)
            residuals.append(round(abs(value - reference["score"][cid]), 5))
    return sorted(residuals)[round(0.95 * (len(residuals) - 1))] if residuals else 0.0


def sponsor_votes(left, right, shared):
    """Compare every compatible sponsor, tying the draw inside a department.

    A pair consists of a score and the largest shift compatible with the
    truncated log counts. A stable split survives both endpoints of every
    such interval. A split alone is not evidence that the scores are close.
    """
    options = zip(left, right) if shared and len(left) == len(right) else product(left, right)
    margins = []
    stable = True
    for (a, ea), (b, eb) in options:
        margins.append(a - b)
        stable &= abs(a - b) > ea + eb
    vote = sum((m > 0) - (m < 0) for m in margins)
    return vote, median(margins), stable


class SecondLook:
    """A separate verdict path with the same fitted parameters and authorised inputs."""

    def __init__(self, process, staff, hot, planner):
        self.process, self.staff = process, staff
        self.hot, self.planner = hot, planner
        self.scan, self.co = hot.scan, hot.scan.co
        self.band = self.scan.params.get("review_band", 0.0)
        self.trace = {}

    def intervals(self, x):
        """Keep sponsor uncertainty separate from count uncertainty."""
        if x.key in self.hot.given:
            return [(self.hot.given[x.key], 0.0)]
        dep = x.proc_dept
        choices = self.hot.profiles.values()
        if self.hot.observed[dep] or dep in self.co.given_meta.get("weights", {}):
            choices = [self.hot.weights[dep]]
        lo, hi = self.scan.params["errors"]
        estimates = []
        for weights in choices:
            value = self.hot.evaluate(x.key, weights, self.hot.denominator)
            radius = (
                weights[1] * (x.hi - x.lo) / (hi - lo) + weights[6] * (x.ahi - x.alo) / 40
            ) / 2
            estimates.append((value, radius))
        return estimates

    def compare(self, r):
        a, b = r["key"]
        x, y = self.scan.mapping.get(a), self.scan.mapping.get(b)
        if not (x and y):
            return a if x else b if y else min(a, b)
        left, right = self.intervals(x), self.intervals(y)
        vote, margin, stable = sponsor_votes(left, right, x.proc_dept == y.proc_dept)
        # Within the fitted resolution of the scores, prefer a known
        # sponsor over an unobserved one if every admissible count gives
        # the same split. The proposal never breaks its own tie.
        anchored = (
            vote == 0
            and stable
            and self.band > 0
            and abs(margin) <= self.band
            and bool(x.records)
            and bool(y.records)
            and (len(left) == 1) != (len(right) == 1)
        )
        self.trace[r["did"]] = dict(
            net_votes=vote,
            median_margin=round(margin, 7),
            stable=stable,
            band=self.band,
            known_sponsor_decided=anchored,
        )
        if vote:
            return a if vote > 0 else b
        if anchored:
            return a if len(left) == 1 else b
        return min((a, b), key=lambda k: (-self.hot.scores[self.scan.mapping[k].key], k))

    def team(self, rid, proposed):
        q = self.co.requests[rid]
        if len(set(proposed)) != len(proposed) or len(proposed) > q["n"]:
            return "better_fit"
        for person in proposed:
            if person not in self.co.people:
                return "skill"
            gate = self.staff.people.gate(q, person)
            if gate:
                return gate
        known = self.staff.known.get(rid)
        options = (
            [known] if known else self.staff.predict(q, self.staff.profiles[q["dept"]]).values()
        )
        if any(plan["performers"] == sorted(proposed) for plan in options):
            return proposed
        return "better_fit"

    def step_field(self, job, key, field):
        x = self.scan.mapping.get(key)
        if not x:
            return None
        given = self.process.given
        if job == 3 and field == "exception":
            return key in x.exceptions
        if x.key in given[job] and field in given[job][x.key]:
            return given[job][x.key][field]
        pref = self.process.pref
        classification = given[3].get(x.key) or self.process.classify(x, pref)
        if job == 3:
            return classification.get(field)
        if job == 5 and field == "agent":
            return self.process.agent(x, pref)
        contract = given[4].get(x.key) or self.process.contract(x, classification["mode"], pref)
        if job == 4:
            return contract.get(field)
        return self.process.assign(x, contract).get(field)

    def judge(self, r, events=None):
        j, key, field, proposed = r["job"], r["key"], r["field"], r["value"]
        if j == 1:
            value = (
                key in self.scan.rows if field == "real" else self.scan.rows.get(key, {}).get(field)
            )
        elif j == 2:
            value = self.compare(r)
        elif j in (3, 4, 5):
            value = self.step_field(j, key, field)
        elif j == 6:
            value = self.team(key, proposed)
        elif j == 7:
            if field == "can_be_pilot":
                value = self.planner.eligible.get(key, False)
            else:
                value = max(0, min(self.planner.limit, proposed))
        elif j == 8:
            if events is None:
                raise ValueError("Event verdicts require the monthly evidence")
            value = events.get(key, False)
        else:
            raise ValueError(f"Unknown job {j}")
        ok = proposed == value
        if isinstance(proposed, list) and isinstance(value, list):
            ok = sorted(proposed) == sorted(value)
        return dict(
            did=r["did"], verdict="approve" if ok else "send_back", corrected=None if ok else value
        )

    def evidence(self, proposal, result, event_kinds):
        """Show the evidence used for a verdict, without copying private records."""
        j, key, field = (proposal[k] for k in ("job", "key", "field"))
        x = self.scan.mapping.get(key) if j in (1, 3, 4, 5) else None
        if j == 1:
            facts = dict(found=bool(x), logged=bool(x and x.records), supplied=1 in self.co.given)
        elif j == 2:
            facts = self.trace.get(proposal["did"], dict(unresolved_source=True))
        elif j in (3, 4, 5):
            facts = dict(
                supplied=bool(
                    x and x.key in self.process.given[j] and field in self.process.given[j][x.key]
                ),
                found=bool(x),
            )
            if x:
                facts.update(control=x.control, regulated=x.regulated, approval=x.approval)
                if j == 3:
                    facts.update(clear_instruction=x.clear, paper=x.system == "PAPER")
                if j == 4:
                    facts.update(
                        policy_reviewer_available=(x.dept, x.family) in self.scan.policy,
                        secure=x.secure,
                    )
                if j == 5 and field == "agent":
                    proposed = proposal["value"]
                    agent = self.process.cat.agents.get(proposed)
                    if agent:
                        facts.update(
                            claims_skill=x.family in agent["claims"],
                            compatible_system=x.system == "PAPER" or x.system in agent["systems"],
                            reliable=self.process.cat.reliable(proposed, x.family),
                        )
        elif j == 6:
            q = self.co.requests[key]
            facts = dict(
                proposed_count=len(proposal["value"]),
                requested_count=q["n"],
                supplied=key in self.staff.known,
                candidate_policies=len(self.staff.profiles[q["dept"]]),
                rejection_reason=result["corrected"],
            )
        elif j == 7 and field == "can_be_pilot":
            p = self.planner.P.get(key)
            facts = dict(found=bool(p))
            if p:
                facts.update(
                    dependency_count=len(p["deps"]),
                    regulated=p["regulated"],
                    effort=p["effort"],
                    median_effort=self.planner.median,
                )
        elif j == 7:
            facts = dict(monthly_regulated_limit=self.planner.limit)
        else:
            facts = dict(event=event_kinds.get(key), record_present=key in event_kinds)
        return dict(**result, job=j, key=key, field=field, evidence=facts)


def independent(path, params, arm="full", drafts=None, evidence=None):
    """Review from a company directory without running the entry or loading its files."""
    from .data import Company
    from .events import event_type
    from .hotspots import Hotspots
    from .plan import Planner
    from .process import Processes
    from .scan import Scan
    from .staff import Staff, Personnel

    if arm == "untrained":
        from .initial import parameters

        params = parameters()
    co = Company(path, arm, proposals=drafts)
    scan = Scan(co, params)
    hot = Hotspots(scan)
    hot.refine()
    people = Personnel(co)
    process = Processes(scan, people.leaving)
    staff = Staff(people, params)
    # A pilot needs process sizes, dependencies and restrictions. It does
    # not need a proposed schedule. Recompute just the inputs to that test.
    jobs = {
        3: {
            k: process.given[3].get(k) or process.classify(x, process.pref)
            for k, x in scan.steps.items()
        },
        6: {},
    }
    hot.reconcile(jobs)
    reviewer = SecondLook(process, staff, hot, Planner(scan, jobs))
    kinds = {f"m{m}#{n}": event_type(r) for m in range(1, 7) for n, r in enumerate(co.events(m), 1)}
    events = {k: bool(t) for k, t in kinds.items()}
    verdicts = [reviewer.judge(r, events) for r in co.drafts]
    if evidence is not None:
        evidence.extend(reviewer.evidence(r, v, kinds) for r, v in zip(co.drafts, verdicts))
    return verdicts, reviewer.trace
