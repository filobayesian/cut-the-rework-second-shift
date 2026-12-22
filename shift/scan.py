"""Resolve the evidence for each physical action before making policy decisions."""

from __future__ import annotations

import math
import re
import statistics
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from functools import lru_cache
from itertools import combinations

from .data import index
from .lexicon import Lexicon, spread


def mode(values):
    counts = Counter(values)
    return min(counts, key=lambda x: (-counts[x], x))


def approval_cutoff(steps):
    """Upper quartile of the waits for work requiring a sign-off."""
    waits = sorted(x.wait for x in steps if x.approval)
    return waits[3 * len(waits) // 4] if waits else 24


def template(text, lex, obj):
    text = text.lower()
    return lex.obj_re.sub(lambda m: "<item>" if lex.o[m[0]] == obj else m[0], text)


def instructions(co, lex, params):
    """Propagate the meaning of instructions across equivalent steps."""
    templates, groups, cache = {}, defaultdict(list), {}
    for r in co.checks:
        a, o = lex.names[r["name"].lower()]
        key = (r["instruction"], o)
        if key not in cache:
            cache[key] = template(r["instruction"], lex, o)
        t = cache[key]
        templates[r["src"]] = t
        if any(z[4] for z in lex.logs.get((r["pid"], r["entity"], a, o), ())):
            groups[r["pid"], a, o].append(t)
    pairs = ((a, b, 1) for group in groups.values() for a, b in combinations(group, 2))
    if not params["instructions"]:
        from .initial import instruction

        return {s: instruction(t) for s, t in templates.items()}
    ts = spread(params["instructions"], set(templates.values()), pairs)
    return {s: ts[t] for s, t in templates.items()}


def relation(text, lex):
    # The word between two names is insufficient, e.g. "A before B" and
    # "don't start A before B" have opposite implications.
    masked = lex.proc_re.sub("@", text.lower())
    left, link, right = masked.split("@", 2)
    return " ".join(
        (
            left.split(".")[-1].split()[-3:]
            + ["@", link.strip(), "@"]
            + right.split(".")[0].split()[:3]
        )
    )


def rule_kind(text, lex):
    # Exclude names such as Software Rule or a service named after a person.
    s = re.sub(r"\b\w+\s+rule\s+\d+\.\d+", "", lex.proc_re.sub("", text.lower()))
    s = s.replace("informing people about", " ")
    # Only explicit reservations of decision authority require a person.
    if re.search(
        r"\b(?:human\w*|person|people|individual|software|machine|"
        r"automated|automation|algorithm|computer)\b",
        s,
    ):
        return "regulated"
    return "control"


@lru_cache(maxsize=16384)
def rate_range(observations, low, high):
    """Observed counts are truncated. Invert all their intervals jointly."""
    if not observations:
        return (low + high) / 200, low, high
    lo = max(low, max(math.floor(100 * k / n) for n, k in observations))
    hi = min(high, min(math.ceil(100 * (k + 1) / n) for n, k in observations))
    possible = [
        i for i in range(lo, hi + 1) if all(int(n * (i / 100)) == k for n, k in observations)
    ]
    if not possible:
        rate = sum(k + 0.5 for n, k in observations) / sum(n for n, k in observations)
        return rate, round(100 * rate), round(100 * rate)
    return (possible[0] + possible[-1]) / 200, possible[0], possible[-1]


@dataclass
class Step:
    pid: str
    act: str
    obj: str
    srcs: list = field(default_factory=list)
    owners: list = field(default_factory=list)
    positions: dict = field(default_factory=dict)
    records: list = field(default_factory=list)
    instruction: str = "routine"
    system: str = "PAPER"
    reviewer: str | None = None
    rekey: bool = False
    regulated: bool = False
    control: bool = False
    complaints: int = 0
    signal: int = 0
    exceptions: set = field(default_factory=set)
    variants: set = field(default_factory=set)
    repeated: bool = False
    volume_counts: dict = field(default_factory=dict)

    @property
    def key(self):
        return self.pid, self.act, self.obj

    @property
    def src(self):
        return self.srcs[0]

    def finish(self, co, params):
        self.owner = mode(self.owners)
        self.dept = co.roles[self.owner]["dept"]
        self.secure = co.depts[self.dept]["secure"]
        self.family = params["vocab"]["family"].get(self.act, "intake")
        self.domain = params["vocab"]["domain"].get(self.obj, "operational")
        self.amount = self.obj in params["vocab"]["amount"]
        self.sensitive = self.obj in params["vocab"]["sensitive"]
        self.approval = bool(self.reviewer)
        self.proc_dept = co.procs[self.pid]["dept"]
        self.kind = co.procs[self.pid]["kind"]
        n = len(co.meta["entities"])
        unchanged = Counter(
            owner for owner, src in zip(self.owners, self.srcs) if src not in self.variants
        )
        self.variation = n - max(unchanged.values(), default=0) if self.records else 0
        self.judge = self.instruction == "judge"
        self.clear = self.instruction == "clear"
        self.wait = self.records[0][7] if self.records else 0
        self.minutes = self.records[0][8] if self.records else params["note_minutes"]
        volumes = params["volumes"]
        if self.records:
            observed = statistics.median(r[4] + 0.5 for r in self.records) * n
            self.volume = min(volumes, key=lambda v: abs(observed / v - 1), default=round(observed))
            self.error, self.lo, self.hi = rate_range(
                tuple((r[4], r[5]) for r in self.records), *params["errors"]
            )
            self.amend, self.alo, self.ahi = rate_range(
                tuple((r[4], r[6]) for r in self.records), *params["amendments"]
            )
            self.volume_choices = (self.volume,)
        else:
            self.volume = params["note_volume"]
            self.error, self.lo, self.hi = rate_range((), *params["errors"])
            self.amend = sum(params["amendments"]) / 200
            self.alo, self.ahi = params["amendments"]
            self.volume_choices = tuple(volumes)


class Scan:
    def __init__(self, co, params):
        self.co = co
        self.lex = lex = Lexicon(co, params["vocab"])
        self.params = params
        self.steps, self.mapping, self.rows = {}, {}, {}
        self.procs = defaultdict(list)
        self.deps = defaultdict(set)
        self.position = {p: i for i, p in enumerate(co.procs)}
        self.sla, self.policy = {}, {}
        self.instr = instructions(co, lex, params)
        self._checklists()
        self._notes()
        self._rules()
        for x in self.steps.values():
            x.finish(co, params)
            self.procs[x.pid].append(x)
        if not params["volumes"]:
            known = [x for x in self.steps.values() if x.records]
            for x in self.steps.values():
                if not x.records:
                    x.volume = statistics.median(y.volume for y in known) if known else 1
                    x.minutes = statistics.median(y.minutes for y in known) if known else 1
        self._duplicates()
        self.median = self.threshold()
        # Only steps that pass through sign-off contribute to the wait
        # distribution. The share of ordinary steps varies across firms.
        self.wait_cutoff = approval_cutoff(self.steps.values())
        for x in self.steps.values():
            x.long_wait = x.wait > 0 and x.wait >= self.wait_cutoff

    def _add(self, key, src, row):
        if key not in self.steps:
            self.steps[key] = Step(*key)
        x = self.steps[key]
        x.srcs.append(src)
        x.owners.append(row["owner"])
        x.system = row["system"]
        x.reviewer = row["reviewer"] if row.get("reviewer") not in (None, "NONE") else None
        x.rekey = "rekey" in row["tags"]
        self.mapping[src] = x
        self.rows[src] = row
        return x

    def _checklists(self):
        co, lex = self.co, self.lex
        given = index(co.given.get(1, []), "src")
        selected, groups = {}, {}
        places = defaultdict(list)
        for r in co.checks:
            a, o = lex.names[r["name"].lower()]
            places[r["pid"], a, o].append(r["order"])

        def match(r, k):
            records = (z for z in lex.logs.get(k, ()) if z[4])
            top = max(records, key=lambda z: (not z[3], z[4]), default=None)
            owner = top[1] if top else None
            stated = r["stated_owner"]
            center = statistics.median(places[k[0], k[2], k[3]])
            return (
                self.instr[r["src"]] != "routine",
                stated == owner,
                bool(owner and co.roles[stated]["dept"] == co.roles[owner]["dept"]),
                -abs(r["order"] - center),
            )

        for r in co.checks:
            a, o = lex.names[r["name"].lower()]
            k = r["pid"], r["entity"], a, o
            src = r["src"]
            if src in given:
                groups[co.procs[r["pid"]]["kind"], r["pid"], given[src]["group"]] = (a, o)
            # If a retired step and a live one have the same description, prefer
            # the instruction consistent with the corroborating entities.
            if k not in selected or match(r, k) > match(selected[k], k):
                selected[k] = r
        prev = {}
        for r in sorted(co.checks, key=lambda s: (s["pid"], s["entity"], s["order"])):
            p, e, src = r["pid"], r["entity"], r["src"]
            a, o = lex.names[r["name"].lower()]
            k = p, e, a, o
            given_row = given.get(src)
            if given and not given_row and co.procs[p]["kind"] != "history":
                continue
            records = [r for r in lex.logs.get(k, []) if r[4] > 0]
            top = max(records, key=lambda z: (not z[3], z[4]), default=None)
            if given_row:
                row = given_row
                a, o = groups[co.procs[p]["kind"], p, row["group"]]
            else:
                if not top or selected[k]["src"] != src:
                    continue
                sys, owner, rev = top[:3]
                owner = owner or r["stated_owner"]
                tags = []
                if rev:
                    tags.append("approval")
                if len({r[0] for r in records}) > 1:
                    tags.append("rekey")
                if (p, e) in prev and prev[p, e] != co.roles[owner]["dept"]:
                    tags.append("handoff")
                row = dict(
                    src=src,
                    process=p,
                    group=f"{p}|{a}|{o}",
                    owner=owner,
                    reviewer=rev,
                    system=sys,
                    tags=sorted(tags),
                )
            prev[p, e] = co.roles[row["owner"]]["dept"]
            x = self._add((p, a, o), src, row)
            if top:
                x.records.append(top)
            x.instruction = self.instr[src]
            x.positions[e] = (r["order"], src)

    def _notes(self):
        lex = self.lex
        given = index(self.co.given.get(1, []), "src")
        references = []
        for n in self.co.notes:
            if n["author"] or n["kind"] not in ("checkin", "complaint", "memo"):
                continue
            t = n["text"]
            if n["kind"] == "memo" and not n["entity"]:
                self._dependency(t)
                continue
            key = lex.mention(t)
            p, a, o = key
            if not (p and a and o):
                continue
            src = n["nid"]
            roles = lex.role_ids(t) if n["kind"] == "checkin" else []
            if roles or src in given:
                row = given.get(src) or dict(
                    src=src,
                    process=p,
                    group=f"{p}|{a}|{o}",
                    owner=roles[0],
                    reviewer=None,
                    system="PAPER",
                    tags=[],
                )
                self._add(key, src, row)
            elif not re.search(
                r"rumou?r|might be added|next year|propos\w*|considering", t.lower()
            ):
                references.append((n, key))
        for n, key in references:
            x = self.steps.get(key)
            if not x:
                continue
            if n["kind"] == "complaint":
                x.complaints += 1
            elif n["kind"] == "checkin":
                x.signal += 1
            elif n["entity"] in x.positions:
                src = x.positions[n["entity"]][1]
                x.variants.add(src)
                if re.search(r"\b\d+\.\d+\b", n["text"]):
                    x.exceptions.add(src)

    def _dependency(self, t):
        names = self.lex.proc_ids(t)
        if len(set(names)) != 2:
            return
        first, second = names[:2]
        masked = self.lex.proc_re.sub("@", t.lower())
        phrase = masked.split("@")[1].strip()
        forward = self.params["relations"].get(relation(t, self.lex))
        if forward is None:
            if re.fullmatch(
                r"(?:feeds|precedes|comes before|must be completed before|"
                r"is (?:a )?prerequisite (?:for|of)|is upstream of|provides input to)",
                phrase,
            ):
                forward = True
            elif re.search(
                r"\b(?:depends on|has to wait|waits for|downstream|relies on|consumes)\b", phrase
            ):
                forward = False
            else:
                # The order in the process catalogue is a learned prior for unseen wording.
                forward = (self.position[first] < self.position[second]) == (
                    self.params["earlier_parent"] >= 0.5
                )
        parent, child = (first, second) if forward else (second, first)
        self.deps[child].add(parent)

    def _rules(self):
        lex = self.lex
        for r in self.co.rules:
            t = r["text"].lower()
            if r["source"] == "regulation":
                x = self.steps.get(lex.mention(t))
                if x:
                    setattr(x, rule_kind(t, lex), True)
            elif r["source"] == "sla":
                hours = re.search(r"\d+", t)
                obj = lex.obj_re.search(t)
                if hours and obj:
                    self.sla[lex.o[obj[0]]] = int(hours[0])
            elif r["source"] == "policy":
                roles = lex.role_ids(t)
                if roles:
                    self.policy[self.co.roles[roles[0]]["dept"], lex.fam(t)] = roles[0]

    def _duplicates(self):
        for proc in self.procs.values():
            for a, b in combinations([x for x in proc if x.family == "verification"], 2):
                if a.obj != b.obj:
                    continue
                common = a.positions.keys() & b.positions.keys()
                delta = sum(a.positions[e][0] - b.positions[e][0] for e in common)
                if bool(a.positions) != bool(b.positions):
                    # Training repeats are usually appended. A check at the
                    # end of most observed variants is likelier to be the
                    # duplicate of an unlogged check than its predecessor.
                    shown, hidden = (a, b) if a.positions else (b, a)
                    last = sum(
                        not any(e in y.positions and y.positions[e][0] > i for y in proc)
                        for e, (i, _) in shown.positions.items()
                    )
                    (shown if 2 * last > len(shown.positions) else hidden).repeated = True
                    continue
                if delta == 0:
                    pa = (
                        statistics.mean(z[0] for z in a.positions.values())
                        if a.positions
                        else math.inf
                    )
                    pb = (
                        statistics.mean(z[0] for z in b.positions.values())
                        if b.positions
                        else math.inf
                    )
                    delta = int(pa > pb) - int(pa < pb)
                (a if delta > 0 else b).repeated = True

    def threshold(self):
        """Posterior median over the feasible error rates, including censored counts."""
        counts = Counter()
        for x in self.steps.values():
            for i in range(x.lo, x.hi + 1):
                counts[i] += 1 / (x.hi - x.lo + 1)
        half = len(self.steps) / 2
        for i in sorted(counts):
            half -= counts[i]
            if half <= 0:
                break
        else:
            return 15
        # A labelled skill level gives a one-sided constraint on the median.
        bounds = Counter()
        observed = {**self.co.decisions(4), **index(self.co.given.get(4, []), "src")}
        for s, row in observed.items():
            x = self.mapping.get(s)
            if x and x.records and "level" in row:
                extra = row["level"] - 2 - x.judge - x.regulated
                if extra in (0, 1):
                    bounds[x.lo, x.hi, extra] += 1

        def penalty(k):
            violations = sum(
                n
                for (lo, hi, high), n in bounds.items()
                if (high and k >= hi) or (not high and k < lo)
            )
            return violations, abs(k - i)

        return min(range(i - 2, i + 3), key=penalty)
