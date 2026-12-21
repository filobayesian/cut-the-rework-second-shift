"""A company-local bilingual lexicon for checklist language and logs.

Direct evidence for two nouns being synonyms is their co-occurrence in the
name and the instructions for a single step. For verbs, two views are the
checklist and the activity log for the same object, process and entity.
Seed labels come from the organisers' training lexicon. No dictionary of
test synonyms is needed or persisted between companies.
"""

import re
from collections import Counter, defaultdict

from functools import lru_cache
from operator import itemgetter


def phrase_regex(words):
    return _compile(tuple(sorted(words, key=lambda x: (-len(x), x))))


@lru_cache(maxsize=32)
def _compile(words):
    # All callers normalise to lower case. Split on the first character so
    # matching a long vocabulary does not scan every suffix at each word.
    buckets = defaultdict(list)
    for w in words:
        buckets[w[0]].append(re.escape(w[1:]))
    grouped = [re.escape(k) + "(?:" + "|".join(v) + ")" for k, v in buckets.items()]
    return re.compile(r"(?<![\w-])(?:" + "|".join(grouped) + r")(?![\w-])")


def gerunds(verb):
    first, sep, rest = verb.partition(" ")
    roots = {first, first + first[-1]}
    if first.endswith("e"):
        roots.add(first[:-1])
    if first.endswith("ie"):
        roots.add(first[:-2] + "y")
    return {root + "ing" + sep + rest for root in roots}


def signature(s):
    """Split unambiguous templates to build the company vocabulary."""
    if " each " in s:
        return tuple(s.split(" each ", 1))
    if " (" in s and s.endswith(")"):
        obj, act = s[:-1].split(" (", 1)
        return act, obj
    if ": " in s and not s.startswith("to do: "):
        obj, act = s.split(": ", 1)
        return act, obj
    return None


def split(s, actions, objects):
    s = s.removeprefix("to do: ")
    words = s.split()
    best = None
    for i in range(1, len(words)):
        a, o = " ".join(words[:i]), " ".join(words[i:])
        o = o.removeprefix("the ").removeprefix("each ")
        if a in actions and o in objects:
            return a, o
        if a in actions or o in objects:
            best = a, o
    return best or (words[0], " ".join(words[1:]))


def spread(seed, nodes, pairs):
    """Predict unseen labels from a weighted graph with fixed anchor nodes."""
    edges = defaultdict(Counter)
    for a, b, weight in pairs:
        if a != b:
            edges[a][b] += weight
            edges[b][a] += weight
    model = dict(seed)
    unknown = sorted(set(nodes) - seed.keys())
    for _ in range(4):
        new = {}
        for a in unknown:
            votes = Counter()
            for b, w in edges[a].items():
                if b in model:
                    votes[model[b]] += w * (1 if b in seed else 0.5)
            if votes:
                new[a] = max(votes, key=lambda x: (votes[x], x))
        if all(model.get(k) == v for k, v in new.items()):
            break
        model.update(new)
    return {k: model.get(k, k) for k in nodes}


def layout(rows, titles):
    """Infer the export schema from values, including reordered JSON keys."""
    cols = [k for k in rows[0] if k not in ("entity", "process")]
    if len(cols) != 9:
        raise ValueError(f"Expected nine log columns, received {len(cols)}")
    sample = rows[:128]
    values = {k: [r[k] for r in sample] for k in cols}
    manual = [
        k for k, v in values.items() if set(v) <= {True, False, "yes", "no", "Y", "N", "1", "0"}
    ]
    roles = [k for k, v in values.items() if all(not x or str(x).lower() in titles for x in v)]
    names = [k for k, v in values.items() if k not in manual + roles and isinstance(v[0], str)]
    nums = [k for k, v in values.items() if isinstance(v[0], int) and k not in manual]
    if (len(names), len(roles), len(manual), len(nums)) != (1, 2, 1, 5):
        # Sparse exports may have no approvals or failures. The kit's
        # documented column sequence is the fallback when evidence runs out.
        return itemgetter(*cols)
    owner, reviewer = sorted(roles, key=lambda k: values[k].count(None))
    volume = max(nums, key=lambda k: sum(values[k]))
    nums.remove(volume)
    wait = min(
        nums, key=lambda k: sum(bool(x) != bool(y) for x, y in zip(values[k], values[reviewer]))
    )
    nums.remove(wait)
    mins = min(
        nums, key=lambda k: sum(bool(x) != bool(y) for x, y in zip(values[k], values[volume]))
    )
    nums.remove(mins)

    # Both remaining fields are counts. Use lexical evidence and then the
    # narrower empirical distribution of sent backs as tie-breaker.
    def back_score(k):
        back = bool(re.search("back|rework|return|reject|bounc|fail", k.lower()))
        amend = bool(re.search("alter|edit|amend|chang|modif", k.lower()))
        peak = max((x / n for x, n in zip(values[k], values[volume]) if n), default=0)
        return back - amend, -peak, -sum(values[k])

    back, amend = sorted(nums, key=back_score, reverse=True)
    return itemgetter(names[0], owner, reviewer, manual[0], volume, back, amend, wait, mins)


class Lexicon:
    def __init__(self, co, vocab):
        self.vocab = vocab
        self.title = {r["title"].lower(): r["id"] for r in co.roles.values() if r["dept"]}
        self.role_re = phrase_regex(self.title)
        self.process = {r["name"].lower(): r["pid"] for r in co.procs.values()}
        self.proc_re = phrase_regex(self.process)
        self.family = {s: f for f, s in vocab["fam_word"].items()}
        self.fam_re = phrase_regex(self.family)
        self.raw = {}
        acts, objs = set(), set()
        for row in co.checks:
            key = row["name"].lower()
            pair = signature(key)
            if pair:
                self.raw[key] = pair
                acts.add(pair[0])
                objs.add(pair[1])
        for r in co.checks:
            key = r["name"].lower()
            if key not in self.raw:
                a, o = split(key, acts, objs)
                self.raw[key] = a, o
                acts.add(a)
                objs.add(o)
        logs = []
        for sys, data in co.logs.items():
            if not data:
                continue
            extract = layout(data, self.title)
            for r in data:
                desc, owner, rev, manual, n, back, amend, wait, mins = extract(r)
                a, o = split(desc.lower(), acts, objs)
                acts.add(a)
                objs.add(o)
                logs.append(
                    (
                        (r["process"], r["entity"]),
                        a,
                        o,
                        (
                            sys,
                            self.title.get(owner.lower()),
                            self.title.get((rev or "").lower()),
                            manual in (True, "yes", "Y", "1"),
                            n,
                            back,
                            amend,
                            wait,
                            mins,
                        ),
                    )
                )

        # Infer the noun vocabulary from alternate renderings in each instruction.
        o_re = phrase_regex(objs)
        edges, mentioned = [], {}
        for r in co.checks:
            a, o = self.raw[r["name"].lower()]
            instruction = r["instruction"]
            if instruction not in mentioned:
                mentioned[instruction] = o_re.findall(instruction.lower())
            for other in mentioned[instruction]:
                edges.append((o, other, 1))
        self.objects = spread(vocab["obj"], objs, edges)
        # Match across sources. Discount high-frequency objects and ambiguous links.
        check = defaultdict(set)
        done = defaultdict(set)
        for r in co.checks:
            a, o = self.raw[r["name"].lower()]
            check[r["pid"], r["entity"], self.objects[o]].add(a)
        for (p, e), a, o, record in logs:
            if record[4]:
                done[p, e, self.objects[o]].add(a)
        edges = []
        for k, us in check.items():
            vs = done[k]
            for a in sorted(us):
                for b in sorted(vs):
                    edges.append((a, b, 1 / (len(us) * len(vs))))
        self.actions = spread(vocab["act"], acts, edges)
        self.names = {k: (self.actions[a], self.objects[o]) for k, (a, o) in self.raw.items()}
        self.logs = defaultdict(list)
        for (p, e), a, o, record in logs:
            self.logs[p, e, self.actions[a], self.objects[o]].append(record)
        self.o = {**vocab["obj"], **self.objects}
        self.a = {g: self.actions[w] for w in sorted(acts) for g in gerunds(w)}
        self.a.update(vocab["act"])
        self.a.update(self.actions)
        self.obj_re = phrase_regex(self.o)
        self.act_re = phrase_regex(self.a)
        self.by_pid = defaultdict(set)
        for r in co.checks:
            self.by_pid[r["pid"]].add(self.names[r["name"].lower()])

    def proc_ids(self, text):
        return [self.process[m.lower()] for m in self.proc_re.findall(text.lower())]

    def role_ids(self, text):
        return [self.title[m.lower()] for m in self.role_re.findall(text.lower())]

    def fam(self, text):
        match = self.fam_re.search(text.lower())
        return self.family[match[0]] if match else None

    def mention(self, text, pid=None):
        """Ground a reference in running text, favouring adjacent phrases."""
        s = text.lower()
        if pid is None:
            m = self.proc_re.search(s)
            pid = self.process[m[0]] if m else None
        s = self.proc_re.sub(" # ", s)
        acts = list(self.act_re.finditer(s))
        pairs = []
        for o in self.obj_re.finditer(s):
            obj = self.o[o[0]]
            for a in acts:
                if a.end() > o.start():
                    continue
                gap = s[a.end() : o.start()].strip()
                action = self.a[a[0]]
                score = 4 if gap in ("", "the", "each", "a") else -len(gap) / 10
                score += 2 * ((action, obj) in self.by_pid.get(pid, ()))
                score += int(a[0].partition(" ")[0].endswith("ing"))
                pairs.append((score, action, obj))
        if pairs:
            _, a, o = max(pairs)
            return pid, a, o
        return pid, None, None
