"""Monthly state transition model. Re-evaluate only dependencies of new records."""

from __future__ import annotations

import re
from copy import copy

from .staff import approval_key


def event_type(r):
    if not r:
        return None
    t = r["type"]
    text = r.get("text", "").lower()
    if t == "agent_log":
        return "failure" if r["errors"] > 0.15 * r["runs"] else None
    if t == "hr":
        return "clearance" if "clearance" in text else "leaver"
    if t == "rule":
        return "regulation"
    if t != "note":
        return t
    if r.get("kind") == "manager" and re.search(r"\brq\d+", text):
        return "surge"
    if r.get("kind") == "memo":
        if "staffing" in text:
            return "approver"
        if re.search(r"folded|merged into|role .*(?:absorb|combin|become)", text):
            return "role"
        if re.search(r"\b(?:system id|switched off|replac\w*|retire\w*)\b", text):
            return "system"
        if re.search(r"joins|merger|new entity|acqui\w+", text):
            return "merger"
    return None


def new_approver(co, text):
    s = text.lower()
    # Some department names, e.g. People, also describe an approver.
    matches = []
    for d, meta in co.depts.items():
        name = meta["name"].lower()
        for m in re.finditer(r"\b" + re.escape(name) + r"\b", s):
            gap = min(abs(m.start() - s.index("staffing") - 8), abs(m.end() - s.index("staffing")))
            matches.append((gap, -len(name), d))
    if not matches:
        return None, None
    dep = min(matches)[-1]
    if re.search(r"develop|growth|people team|learn|human resources|\bhr\b", s):
        return dep, "hr"
    if re.search(r"proof|evidence|technical|skill|certif", s):
        return dep, "tech"
    if re.search(r"capacity|hours|workforce|availab|spare time", s):
        return dep, "wfm"
    return dep, "pm"


def apply_roles(contract, mapping):
    """If the owner becomes the reviewer, route to an independent role."""
    row = contract.copy()
    for k in ("performer", "reviewer"):
        row[k] = mapping.get(row[k], row[k])
    if row["performer"] == row["reviewer"]:
        dep, rank = row["performer"].split("-R")
        next_rank = int(rank) + 1 if int(rank) < 5 else 4
        row["reviewer"] = f"{dep}-R{next_rank}"
        if row["reviewer"] in mapping:
            row["reviewer"] = "G-COMP"
    return row


class Timeline:
    def __init__(self, process, staff, jobs):
        self.process, self.staff = process, staff
        self.co, self.scan = process.co, process.scan
        self.base = jobs
        self.state = {j: dict(jobs[j]) for j in (3, 4, 5, 6)}
        self.roles, self.systems, self.reserved = {}, {}, set()
        self.requests = {rid: dict(q) for rid, q in self.co.requests.items() if q["kind"] == "live"}
        self.live = [x for x in self.scan.steps.values() if x.kind == "live" and x.key in jobs[4]]
        self.flags = {}

    def month(self, m):
        changed = {3: {}, 4: {}, 5: {}, 6: {}}
        stops, failures = [], set()
        changed_people, changed_units, changed_requests = set(), set(), set()
        contracts, agents = False, False
        people = self.staff.people
        cat = self.process.cat
        for line, r in enumerate(self.co.events(m), 1):
            t = event_type(r)
            self.flags[f"m{m}#{line}"] = bool(t)
            if not t:
                continue
            text = r.get("text", "")
            if t in ("leaver", "clearance"):
                i = people.find_name(text)
                if i:
                    if t == "leaver":
                        people.leaving[i] = 0
                    else:
                        people.people[i] = {**people.people[i], "clearance": 0}
                    changed_people.add(i)
            elif t == "surge":
                rid = re.search(r"RQ\d+", text)[0]
                new = re.search(r"(\d+)\s+(?:people|staff|workers|performers)", text)
                if rid in self.requests:
                    q = self.requests[rid]
                    q["n"] = int(new[1]) if new else q["n"] + 1
                    changed_requests.add(rid)
            elif t == "approver":
                dept, role = new_approver(self.co, text)
                if dept:
                    self.staff.profiles[dept] = [role]
                    changed_units.add(dept)
            elif t == "person":
                people.add(r)
                changed_people.add(r["id"])
            elif t == "person_context":
                self.co.human[r["id"]] = r
                changed_people.add(r["id"])
            elif t == "regulation":
                self.reserved.add(self.scan.lex.mention(text))
                contracts = True
            elif t == "role":
                ids = self.scan.lex.role_ids(text)
                if len(ids) >= 2:
                    self.roles[ids[0]] = ids[1]
                    contracts = True
            elif t == "system":
                replacement = re.search(r"\bS\d+\b", text)
                if replacement:
                    for sid, x in self.co.systems.items():
                        if x["name"].lower() in text.lower():
                            self.systems[sid] = replacement[0]
                    agents = True
            elif t == "agent_update":
                cat.agents[r["aid"]]["systems"].append(r["adds_system"])
                agents = True
            elif t == "failure":
                cat.observe(r)
                failures.add((r["aid"], r["family"]))
                agents = True
        if changed_people or changed_units or changed_requests:
            impacted = {
                (people.people[i]["dept"], f)
                for i in changed_people
                if i in people.people
                for f in people.people[i]["skills"]
            }
            for rid, q in self.requests.items():
                if not (
                    rid in changed_requests
                    or q["dept"] in changed_units
                    or any((d, q["family"]) in impacted for d in q["pool"])
                ):
                    continue
                plan = self.staff.solve(q, self.state[6][rid])
                if approval_key(plan) != approval_key(self.state[6][rid]):
                    changed[6][rid] = plan
        if contracts or agents:
            for x in self.live:
                key = x.key
                contract = self.base[4][key]
                current = self.state[5].get(key)
                # Flag prior exposure too, even if a recent system migration moved
                # the step elsewhere. Old runs may still need investigation.
                previous = self.base[5].get(key)
                if any(z and (z["agent"], x.family) in failures for z in (previous, current)):
                    stops.append(dict(src=x.src, to=contract["escalation"]))
                if key in self.reserved:
                    if self.state[3][key]["mode"] != "humanize":
                        changed[3][key] = dict(keep=True, mode="humanize")
                    new = copy(x)
                    new.regulated = True
                    update = self.process.contract(new, "humanize", self.process.pref)
                    contract = {
                        **contract,
                        "autonomy": 0,
                        "performer": update["performer"],
                        "reviewer": update["reviewer"],
                        "evidence": "certified",
                        "level": min(5, contract["level"] + 1),
                        "triggers": sorted(set(contract["triggers"]) | {"missing_evidence"}),
                    }
                contract = apply_roles(contract, self.roles)
                if contract != self.state[4][key]:
                    changed[4][key] = contract
                if current is None or current["agent"] == "NONE":
                    continue
                if key in self.reserved:
                    changed[5][key] = dict(agent="NONE", reads=[], capsule=[])
                    continue
                revised = current.copy()
                if (current["agent"], x.family) in failures or x.system in self.systems:
                    new = copy(x)
                    new.system = self.systems.get(x.system, x.system)
                    revised["agent"] = self.process.agent(new, self.process.pref)
                if revised != current or contract["reviewer"] != self.state[4][key]["reviewer"]:
                    # Rebuild from the currently authorised view. Supplied
                    # upstream capsules can reference presentation items
                    # outside an ablation's input boundary.
                    revised["capsule"] = self.process.capsule.select(x.domain, contract)
                if revised != current:
                    changed[5][key] = revised
        for j, updates in changed.items():
            self.state[j].update(updates)
        return changed, stops

    def decode(self):
        return {m: self.month(m) for m in range(1, 7)}
