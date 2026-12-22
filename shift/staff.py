"""Request-local staffing, chronology and preference learning."""

from __future__ import annotations

import datetime as dt
import re
from collections import defaultdict
from functools import lru_cache

from .lexicon import phrase_regex

DAY0 = dt.date(2027, 1, 4)
EVIDENCE = {"self": 0, "any": 0, "observed": 1, "certified": 2}


@lru_cache(maxsize=2048)
def date(s):
    if " " in s:
        day, name, year = s.split()
        months = "jan feb mar apr may jun jul aug sep oct nov dec".split()
        return dt.date(int(year), months.index(name.lower()[:3]) + 1, int(day))
    if "/" in s:
        day, month, year = s.split("/")
        return dt.date(int(year), int(month), int(day))
    return dt.date(int(s[:4]), int(s[4:6]), int(s[6:])) if len(s) == 8 else dt.date.fromisoformat(s)


@lru_cache(maxsize=2048)
def end_date(start, weeks):
    return date(start) + dt.timedelta(weeks=weeks)


class Personnel:
    def __init__(self, co):
        self.co = co
        self.people = co.people
        self.by_dept = defaultdict(list)
        self.by_skill = defaultdict(list)
        self.names = {}
        self.capacity = {}
        self.refusal, self.leaving, self.waived = set(), {}, set()
        for p in self.people.values():
            self.add(p)
        family = {k.replace("_", " "): k for k in co.meta["families"]}
        task_re = phrase_regex(family)
        for n in co.notes:
            text = n["text"]
            who = n.get("author")
            if who and n["kind"] == "checkin":
                task = task_re.search(text.lower())
                if task:
                    self.refusal.add((who, family[task[0]]))
                else:
                    # Order may be reversed. Match the recorded number to HR.
                    clean = re.sub(r"\d+ (?:cases|years)|at 9\.", "", text)
                    nums = [int(x) for x in re.findall(r"\d+", clean)]
                    recorded = self.people[who]["free_hours"]
                    if recorded in nums:
                        nums.remove(recorded)
                    if len(nums) == 1 and nums[0] <= recorded:
                        self.capacity[who] = nums[0]
            elif n["kind"] in ("hr", "manager"):
                person = self.find_name(text)
                if person:
                    if n["kind"] == "manager":
                        self.waived.update((person, r) for r in re.findall(r"RQ\d+", text))
                    elif m := re.search(r"month\s+(\d+)", text, re.I):
                        self.leaving[person] = int(m[1])

    def add(self, person):
        i = person["id"]
        self.people[i] = person
        self.names[person["name"].lower()] = i
        self.by_dept[person["dept"]].append(i)
        for family in person["skills"]:
            self.by_skill[person["dept"], family].append(i)
        self.capacity[i] = person["free_hours"]

    def find_name(self, text):
        words = re.findall(r"[\w-]+", text.lower())
        for a, b in zip(words, words[1:]):
            if who := self.names.get(a + " " + b):
                return who
        return None

    def pool(self, q):
        return [i for d in q["pool"] for i in self.by_dept[d]]

    def gate(self, q, i, hours=None):
        p = self.people[i]
        f = q["family"]
        sk = p["skills"].get(f)
        if p["dept"] not in q["pool"] or not sk or sk["level"] < q["level"]:
            return "skill"
        if EVIDENCE[sk["evidence"]] < EVIDENCE[q["evidence"]]:
            return "evidence"
        end = end_date(q["start"], q["weeks"])
        if q["evidence"] == "certified" and (i, q["rid"]) not in self.waived:
            expiry = p["certificates"].get(f)
            if not expiry or date(expiry) < end:
                return "cert"
        h = q["hours"] if hours is None else hours
        if p["free_hours"] < h:
            return "availability"
        if p["clearance"] < q["clearance_min"]:
            return "clearance"
        if q["site"] and p["site"] != q["site"]:
            return "site"
        if i in self.leaving and self.leaving[i] <= 1 + (end - DAY0).days // 30:
            return "leaving"
        if self.capacity[i] < h:
            return "capacity_truth"
        if (i, f) in self.refusal:
            return "hard_no"
        return None

    def candidates(self, q):
        performers, reviewers = [], []
        # People without this skill cannot fill either seat.
        pool = (i for d in q["pool"] for i in self.by_skill[d, q["family"]])
        for i in pool:
            gate = self.gate(q, i)
            if not gate:
                performers.append(i)
            if not q["need_reviewer"] or gate not in (None, "availability", "capacity_truth"):
                continue
            sk = self.people[i]["skills"].get(q["family"])
            if sk and sk["level"] > q["level"] and sk["evidence"] != "self":
                if not gate or not self.gate(q, i, 2):
                    reviewers.append(i)
        return performers, reviewers

    def vector(self, q, i, team):
        """Base fit and the five Maya components. Unobserved styles are neutral."""
        p = self.people[i]
        h = self.co.human.get(i, {})
        skill = p["skills"][q["family"]]
        level = skill["level"]
        pref = p["skills"].get(q["preferred_skill"], {}).get("level", 0)
        ratio = self.capacity[i] / q["hours"]
        experience = p["years_in_dept"].get(q["dept"], 0)
        base = (
            40 * min(1, (level - q["level"] + 1) / 2)
            + 15 * pref / 5
            + 20 * min(1, ratio / 1.5)
            + 15 * min(1, experience / 5)
            + 10 * p["track_record"]
        )
        evidence = level / 5 * (0.3, 0.7, 1)[EVIDENCE[skill["evidence"]]]
        style = h.get("work_style")
        task = self.co.style.get("task_fit", {}).get(style, {}).get(q["family"], 0.5)
        fit = self.co.style.get("team_fit", {}).get(style, {})
        team_fit = (
            sum(fit.get(self.co.human.get(j, {}).get("work_style"), 0.5) for j in team) / len(team)
            if team
            else 0.5
        )
        goal = h.get("development_goal")
        development = 1 if goal == q["family"] else 0.7 if goal == q["preferred_skill"] else 0.4
        return base, evidence, task, team_fit, min(1, ratio), development

    def plan(self, q, selected, reviewer, profile):
        ids = sorted(selected)
        consult = (
            profile == "hr"
            and len({self.people[i]["entity"] for i in ids + ([reviewer] if reviewer else [])}) > 1
        )
        escalate = (
            len(ids) < q["n"]
            or (q["need_reviewer"] and not reviewer)
            or any((i, q["rid"]) in self.waived for i in ids)
        )
        upskill = []
        # The approved files list development actions in selection order
        # while the performer IDs form a sorted set.
        for i in selected:
            skill = q["preferred_skill"]
            level = self.people[i]["skills"].get(skill, {}).get("level", 0)
            if level < 2:
                upskill.append(dict(person=i, skill=skill, weeks=4 * (2 - level)))
        return dict(
            performers=ids,
            reviewer=reviewer,
            escalate=bool(escalate),
            consult=consult,
            upskill=upskill,
        )


# The role determines which component receives the bonus.
PROFILES = {"wfm": 4, "tech": 1, "pm": 2, "hr": 5}


def shortlist(s, performers, reviewers):
    grade = max((s.people[i]["grade"] for i in performers), default=0)
    return [i for i in reviewers if i not in performers and s.people[i]["grade"] >= grade]


def approval_key(plan):
    return tuple(sorted(plan["performers"])), plan["reviewer"], plan["escalate"], plan["consult"]


def train_ranker(people):
    """Fit the five-component mixture and role bonus from pairwise choices.

    Only single-person requests and reviewers with known teams give unambiguous
    pairwise training comparisons. The utility of a second performer depends on
    the first, whose identity is absent in an unordered team label.
    """
    from itertools import product

    contrasts = set()
    for s, truth, profiles in people:
        for rid, q in s.co.requests.items():
            t = truth["rows"][rid]
            team = t["performers"]
            performers, reviewers = s.candidates(q)
            cases = []
            if len(team) == 1 and q["n"] == 1:
                cases.append((team[0], performers, []))
            if t["reviewer"]:
                cases.append((t["reviewer"], shortlist(s, team, reviewers), team))
            for winner, candidates, others in cases:
                chosen = s.vector(q, winner, others)
                for i in candidates:
                    if i != winner:
                        diff = tuple(a - b for a, b in zip(chosen, s.vector(q, i, others)))
                        contrasts.add((*diff, diff[PROFILES[profiles[q["dept"]]]]))
    # Search the simplex in five-point units. Start with hard comparisons.
    pairs = sorted(contrasts, key=lambda x: (x[0] + 20 * sum(x[1:]), x))
    best = (len(pairs) + 1, ())
    for head in product(range(5, 36, 5), repeat=4):
        last = 100 - sum(head)
        if not 5 <= last <= 35:
            continue
        a, b, c, d = head
        for bonus in range(5, 31, 5):
            n = 0
            for base, e, task, team, cap, goal, role in pairs:
                if (
                    base + a * e + b * task + c * team + d * cap + last * goal + bonus * role
                    < -1e-7
                ):
                    n += 1
                    if n > best[0]:
                        break
            best = min(best, (n, (1, *head, last, bonus)))
    return list(best[1])


class Staff:
    def __init__(self, people, params):
        self.people = people
        self.co = people.co
        self.weights = params["ranker"]
        self.profiles = {d: list(PROFILES) for d in self.co.depts}
        self.known = {
            r["rid"]: {k: v for k, v in r.items() if k != "rid"} for r in self.co.given.get(6, [])
        }
        self.infer()

    def predict(self, q, profiles):
        s = self.people
        performers, reviewers = s.candidates(q)
        vectors = {}
        weights = self.weights

        def choose(pool, team, role):
            cache = vectors.setdefault(tuple(team), {})
            feature = PROFILES[role]

            def score(i):
                if i not in cache:
                    f = s.vector(q, i, team)
                    cache[i] = (sum(w * v for w, v in zip(weights, f)), f)
                base, f = cache[i]
                return round(base + weights[-1] * f[feature], 7), i

            return max(pool, key=score, default=None)

        out = {}
        for role in profiles:
            team = []
            for _ in range(min(q["n"], len(performers))):
                team.append(choose((i for i in performers if i not in team), team, role))
            rv = choose(shortlist(s, team, reviewers), team, role) if q["need_reviewer"] else None
            out[role] = s.plan(q, team, rv, role)
        return out

    def infer(self):
        observations = self.co.decisions(6)
        observations.update(self.known)
        scores = defaultdict(lambda: {k: 0 for k in PROFILES})
        training_orders = defaultdict(lambda: {k: 0 for k in PROFILES})
        for rid, t in observations.items():
            q = self.co.requests[rid]
            for role, plan in self.predict(q, PROFILES).items():
                for field in ("performers", "reviewer", "consult", "escalate"):
                    if field in t:
                        scores[q["dept"]][role] += plan[field] == t[field]
                if len(t.get("upskill", [])) > 1 and plan["performers"] == t.get("performers"):
                    training_orders[q["dept"]][role] += plan["upskill"] == t["upskill"]
        for dep, score in scores.items():
            # Secondary evidence can only resolve a tie in primary choices.
            support = {k: (score[k], training_orders[dep][k]) for k in PROFILES}
            self.profiles[dep] = [k for k in PROFILES if support[k] == max(support.values())]

    def solve(self, q, incumbent=None):
        """Marginalise indistinguishable profiles. Return a coherent single plan."""
        profiles = self.profiles[q["dept"]]
        options = self.predict(q, profiles)
        first = next(iter(options.values()))
        if len(options) == 1 or all(t == first for t in options.values()):
            return first
        keys = [approval_key(t) for t in options.values()]
        previous = approval_key(incumbent) if incumbent else None

        def utility(plan):
            pf, rv, esc, consult = approval_key(plan)
            scores = 0.0
            for tf, tr, te, tc in keys:
                common = len(set(pf) & set(tf))
                overlap = common / max(1, len(set(pf) | set(tf)))
                scores += (
                    40 * (pf == tf and rv == tr)
                    + 25 * overlap
                    + 5 * (rv == tr)
                    + 5 * (esc == te)
                    + 5 * (consult == tc)
                    + 10 * ((pf, rv, esc, consult) == (tf, tr, te, tc))
                )
            # Avoid unnecessary changes when two eligible teams have
            # equal support. This tie-break can never bypass a hard gate.
            retain = previous is not None and (pf, rv) == previous[:2]
            # For a true tie, prefer work aligned with people's stated
            # development goals. Unknown goals are neutral. Removing the
            # constant and rescaling 0.4, 0.7, 1.0 gives 0, 1, 2.
            members = pf + ((rv,) if rv else ())
            alignment = 0
            for person in members:
                goal = self.co.human.get(person, {}).get("development_goal")
                if not goal:
                    continue
                if goal == q["family"]:
                    alignment += 2
                elif goal == q["preferred_skill"]:
                    alignment += 1
            return scores, retain, alignment

        best = max(options.values(), key=utility)
        if not previous or not previous[1] or best["reviewer"] == previous[1]:
            return best
        # A growing team can accidentally put its only reviewer in a
        # performer seat. Keep the existing reviewer when a current policy
        # still fills the request with that reviewer and all incumbents.
        # If a replacement reviewer was found, apply continuity only to
        # unchanged performers. All options have passed the current gates.
        same_team = best["performers"] == incumbent["performers"]
        if best["reviewer"] and not same_team:
            return best
        viable = [
            t
            for t in options.values()
            if t["reviewer"] == previous[1]
            and set(previous[0]).issubset(t["performers"])
            and (same_team or len(t["performers"]) == q["n"])
        ]
        if viable:
            return max(viable, key=lambda t: (approval_key(t) == previous, utility(t)))
        return best

    def decode(self):
        # The independent reviewer scores its own proposals. Only live
        # requests are used by the schedule and monthly updates.
        return {
            rid: self.known.get(rid) or self.solve(q)
            for rid, q in self.co.requests.items()
            if q["kind"] == "live" or rid in self.known
        }
