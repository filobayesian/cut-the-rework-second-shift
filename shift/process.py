"""Joint prediction of reset, contract and agent allocation."""

from __future__ import annotations

import re
from collections import Counter, defaultdict
from itertools import product

from .trees import predict

# Latent preferences are independently identifiable from different approval fields.
POLICY = {
    "lean": (3, "keep"),
    "strict": (3, "mode"),
    "rights": (4, "reviewer"),
    "conservative": (4, "autonomy"),
    "deadline": (4, "triggers"),
    "evidence_strict": (4, "evidence"),
    "data_strict": (5, "agent"),
}

FEATURES = {
    "keep": "control rekey repeated lean send_or_notify report_or_handover",
    "mode": "regulated strict amount approval clear paper",
    "autonomy": "humanize automate conservative amount approval control",
    "evidence": "regulated control judge evidence_strict",
    "policy": "policy_first regulated control",
    "studio": "data_strict secure financial identity",
    "deadline": "deadline long_wait high_volume",
}


def features(x, pref, mode=None):
    return dict(
        pref,
        regulated=x.regulated,
        control=x.control,
        rekey=x.rekey,
        repeated=x.repeated,
        send_or_notify=x.act in ("send", "notify"),
        report_or_handover=x.obj in ("report", "handover"),
        secure=x.secure,
        amount=x.amount,
        approval=x.approval,
        clear=x.clear,
        paper=x.system == "PAPER",
        judge=x.judge,
        policy_first=pref["rights"] == "P",
        humanize=mode == "humanize",
        automate=mode == "automate",
        financial=x.domain == "financial",
        identity=x.domain == "client_identity",
        long_wait=x.long_wait,
        high_volume=x.volume >= 800,
    )


class Catalogue:
    def __init__(self, co, cutoff):
        self.agents = co.agents
        self.cutoff = cutoff
        self.counts = defaultdict(lambda: [0, 0])
        for r in co.agent_logs:
            self.observe(r)
        self.ranked = sorted(self.agents, key=lambda a: (self.agents[a]["cost"], a))

    def observe(self, r):
        c = self.counts[r["aid"], r["family"]]
        c[0] += r["errors"]
        c[1] += r["runs"]

    def reliable(self, aid, family):
        errors, runs = self.counts.get((aid, family), (0, 0))
        return runs > 0 and errors <= self.cutoff * runs

    def choose(self, family, system, allow_studio):
        for aid in self.ranked:
            g = self.agents[aid]
            if (
                (allow_studio or not g["studio"])
                and family in g["claims"]
                and (system == "PAPER" or system in g["systems"])
                and self.reliable(aid, family)
            ):
                return aid
        return "NEW"


class Capsule:
    """Positive selection by role, task and domain. Never include a named profile."""

    def __init__(self, scan):
        self.presentation, self.domain = {}, {}
        self.reject = defaultdict(list)
        names = {p["name"].lower() for p in scan.co.people.values()}
        for i in scan.co.items:
            s = i["text"].lower()
            words = re.findall(r"[\w'-]+", s)
            if any(a + " " + b in names for a, b in zip(words, words[1:])):
                continue
            if i["domain"] in ("hr_private", "style_private") or re.search(
                r"\bsalary|performance plan|style scores|\bw\d+\s*[/,]", s
            ):
                continue
            roles = scan.lex.role_ids(s)
            fam = scan.lex.fam(s)
            if roles and i["domain"] == "human":
                self.presentation[roles[0]] = i["cid"]
            elif roles and fam:
                self.reject[roles[0], fam].append(i["cid"])
            elif s.startswith("how to read"):
                self.domain[i["domain"]] = i["cid"]

    def select(self, domain, contract):
        rev, esc = contract["reviewer"], contract["escalation"]
        ids = {self.presentation.get(rev), self.presentation.get(esc), self.domain.get(domain)}
        ids.update(self.reject.get((rev, contract["skill"]), []))
        return sorted(ids - {None})


class Processes:
    def __init__(self, scan, leavers=()):
        self.scan, self.co = scan, scan.co
        self.model = scan.params["trees"]
        self.cat = Catalogue(self.co, scan.params["cutoff"])
        self.capsule = Capsule(scan)
        self.default_limit = 24
        limit = re.search(r"default approval limit:\s*(\d+)", self.co.card, re.I)
        if limit:
            self.default_limit = int(limit[1])
        self.unavailable = set()
        self.heads(leavers)
        self.given = {
            j: {
                scan.mapping[r["src"]].key: r
                for r in self.co.given.get(j, [])
                if r["src"] in scan.mapping
            }
            for j in (3, 4, 5)
        }
        self.pref = self.estimate()

    def heads(self, leavers):
        heads = defaultdict(list)
        for p in self.co.people.values():
            if p["role"].endswith("-R5"):
                heads[p["role"]].append(p["id"])
        self.unavailable = {role for role, ids in heads.items() if all(i in leavers for i in ids)}

    def classify(self, x, pref):
        f = features(x, pref)
        return {"keep": predict(self.model["keep"], f), "mode": predict(self.model["mode"], f)}

    def contract(self, x, mode, pref):
        f = features(x, pref, mode)
        policy = self.scan.policy.get((x.dept, x.family))
        if mode == "automate":
            performer = "AGENT"
            reviewer = x.owner if x.approval or x.control or x.amount else "NONE"
        else:
            performer = x.owner
            use_policy = predict(self.model["policy"], f)
            reviewer = (policy if use_policy else None) or x.reviewer or "NONE"
        head, deputy = x.dept + "-R5", x.dept + "-R4"
        if reviewer == performer:
            reviewer = deputy if performer != deputy else head
        triggers = []
        if x.amount:
            triggers.append("amount_over_limit")
        if x.regulated or x.control:
            triggers.append("missing_evidence")
        if x.secure:
            triggers.append("clearance_required")
        if x.sensitive:
            triggers.append("sensitive_case")
        # A paper step reported only in a check-in has no instruction or
        # run counts. Use the stronger evidence policy and cover possible
        # high volumes until an upstream forecast rules them out.
        if not x.records:
            f["judge"] = True
            if x.volume_choices:
                f["high_volume"] = max(x.volume_choices) >= 800
        if predict(self.model["deadline"], f):
            triggers.append("deadline_risk")
        # Error rates are only known up to the granularity of the log
        # counts. If half of the admissible values exceed the company
        # median, require the higher level rather than under-qualify.
        high_error = x.lo + x.hi >= 2 * self.scan.median + 1
        level = 2 + x.judge + x.regulated + high_error
        if not x.records:
            # Evidence and level must describe the same task. Where a
            # control already requires certification it tells us nothing
            # about judgement. Use the observed error interval alone there.
            # Otherwise a conservative judgement call needs the extra level.
            if x.regulated or x.control:
                level = 2 + x.regulated + (x.hi > self.scan.median)
            else:
                level = 3 + (x.lo + x.hi > 2 * self.scan.median + 1)
        return dict(
            performer=performer,
            reviewer=reviewer,
            escalation=deputy if head in self.unavailable else head,
            autonomy=predict(self.model["autonomy"], f),
            triggers=sorted(triggers),
            limit=self.scan.sla.get(x.obj, self.default_limit) if x.approval else 0,
            skill=x.family,
            level=min(5, level),
            evidence=predict(self.model["evidence"], f),
        )

    def agent(self, x, pref):
        return self.cat.choose(x.family, x.system, predict(self.model["studio"], features(x, pref)))

    def assign(self, x, contract):
        return dict(
            agent=self.agent(x, self.pref),
            reads=[x.domain],
            capsule=self.capsule.select(x.domain, contract),
        )

    def estimate(self):
        """Compare counterfactual decisions only where the two policies disagree."""
        priors = self.scan.params["prior"]
        pref = {
            k: (
                ("P" if k == "rights" else True)
                if priors[k] > 0.5
                else ("H" if k == "rights" else False)
            )
            for k in POLICY
        }
        if self.co.arm == "untrained":
            return pref
        labels = {j: self.co.decisions(j) for j in (3, 4, 5)}
        settled = set()
        for j, items in labels.items():
            items.update((r["src"], r) for r in self.co.given.get(j, []))
        modes = {
            self.scan.mapping[s].key: r["mode"]
            for s, r in labels[3].items()
            if s in self.scan.mapping and "mode" in r
        }
        # Within each job each learned field reads only its own policy flag.
        # Compare the two extremes once per step and vote on each field
        # separately. Job 4 uses the observed mode or the Job 3 estimate.
        for j, items in labels.items():
            if not items:
                continue
            fields = {f: name for name, (job, f) in POLICY.items() if job == j}
            low = dict(pref, **{k: "H" if k == "rights" else False for k in fields.values()})
            high = dict(pref, **{k: "P" if k == "rights" else True for k in fields.values()})
            votes, observed = Counter(), defaultdict(dict)
            for src, row in items.items():
                x = self.scan.mapping.get(src)
                if x:
                    record = observed[x.key]
                    for f in fields:
                        if f in row:
                            record.setdefault(f, row[f])
            for key, row in observed.items():
                x = self.scan.steps[key]
                if j == 3:
                    a, b = self.classify(x, low), self.classify(x, high)
                elif j == 4:
                    mode = modes.get(key) or self.classify(x, pref)["mode"]
                    a, b = self.contract(x, mode, low), self.contract(x, mode, high)
                else:
                    a, b = {"agent": self.agent(x, low)}, {"agent": self.agent(x, high)}
                for f, target in row.items():
                    if f == "triggers":
                        target = "deadline_risk" in target
                        left = "deadline_risk" in a[f]
                        right = "deadline_risk" in b[f]
                    else:
                        left, right = a[f], b[f]
                    if left != right:
                        votes[fields[f]] += (right == target) - (left == target)
            for name, margin in votes.items():
                if margin:
                    pref[name] = high[name] if margin > 0 else low[name]
                    settled.add(name)
        if self.co.given_meta and 3 not in self.co.given:
            missing = [k for k in ("lean", "strict") if k not in settled]
            if missing:
                self._check_shares(pref, missing)
        return pref

    def _check_shares(self, pref, missing):
        """Use a supplied Job 2 forecast to resolve ambiguous Job 3 policy.

        A complete log fixes the workload of a process. Keep only policies
        that reproduce the approved automation fraction to its published
        precision. Leave disputed fields at their priors on conflicting data.
        """
        candidates = [
            {**pref, **dict(zip(missing, values))}
            for values in product((False, True), repeat=len(missing))
        ]
        for pid, share in self.co.given_meta.get("automatable", {}).items():
            steps = self.scan.procs.get(pid, ())
            if not steps or any(not x.records for x in steps):
                continue
            workload = [(x, x.minutes * x.volume) for x in steps]
            total = sum(v for _, v in workload)
            if total <= 0:
                continue

            def compatible(policy):
                auto = 0
                for step, effort in workload:
                    row = self.classify(step, policy)
                    if row["keep"] and row["mode"] == "automate":
                        auto += effort
                return round(auto / total, 4) == share

            candidates = [p for p in candidates if compatible(p)]
            if not candidates:
                return
        for flag in missing:
            choices = {p[flag] for p in candidates}
            if len(choices) == 1:
                pref[flag] = choices.pop()

    def decode(self, hotspots=None, required=None):
        jobs = {3: {}, 4: {}, 5: {}}
        for key, x in self.scan.steps.items():
            r = self.given[3].get(key) or self.classify(x, self.pref)
            jobs[3][key] = {k: r[k] for k in ("keep", "mode")}
        if hotspots:
            hotspots.reconcile(jobs)
        # Classifications support the pilot check in every review. Later
        # jobs need contracts and allocations only for active processes.
        if required is not None and not required.intersection({4, 5, 8}):
            return jobs
        need_agents = required is None or bool(required.intersection({5, 8}))
        for key, x in self.scan.steps.items():
            if required is not None and x.kind != "live" and key not in self.given[4]:
                continue
            r = jobs[3][key]
            if not r["keep"]:
                continue
            contract = self.given[4].get(key) or self.contract(x, r["mode"], self.pref)
            jobs[4][key] = {k: v for k, v in contract.items() if k != "src"}
            if need_agents and r["mode"] != "humanize":
                agent = self.given[5].get(key) or self.assign(x, contract)
                jobs[5][key] = {k: v for k, v in agent.items() if k != "src"}
        return jobs
