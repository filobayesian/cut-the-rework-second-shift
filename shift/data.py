"""Input boundary. No access to answer files in the predictor."""

from __future__ import annotations

import json
from dataclasses import dataclass
from itertools import islice
from pathlib import Path


def load(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def rows(path, n=None):
    if n == 0:
        return []
    with open(path, encoding="utf-8") as f:
        # One decoder pass per file. Slice *before* parsing so a curve
        # run never consumes a decision beyond its authorised prefix.
        if n is not None:
            return json.loads("[" + ",".join(line for line in islice(f, n) if line.strip()) + "]")
        data = f.read().strip()
        try:
            return json.loads("[" + data.replace("\n", ",") + "]")
        except json.JSONDecodeError:
            # Empty lines are legal in exports from some systems.
            return json.loads("[" + ",".join(s for s in data.split("\n") if s.strip()) + "]")


def dump(path, obj):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="\n") as f:
        if path.suffix == ".jsonl":
            encode = json.JSONEncoder(separators=(",", ":"), allow_nan=False).encode
            f.writelines(encode(row) + "\n" for row in obj)
        else:
            json.dump(obj, f, indent=2, allow_nan=False)
            f.write("\n")


def index(items, key="id"):
    return {r[key]: r for r in items}


CURVE = ("curve/n0", "curve/n1", "curve/n3", "curve/n6", "curve/n12")
ARMS = ("full", "off", "on", "card_off", "untrained", *CURVE)


@dataclass
class Company:
    """One company, one arm. The monthly records are exposed sequentially."""

    path: Path
    arm: str = "full"
    proposals: list | None = None

    def __post_init__(self):
        if self.arm not in ARMS:
            raise ValueError(self.arm)
        self.path = Path(self.path)
        self.meta = load(self.path / "company.json")
        self.depts = index(self.meta["depts"])
        self.roles = index(self.meta["roles"])
        self.systems = index(self.meta["systems"])
        self.procs = index(rows(self.path / "processes.jsonl"), "pid")
        self.checks = rows(self.path / "checklists.jsonl")
        self.notes = rows(self.path / "notes.jsonl")
        self.logs = {s: rows(self.path / "logs" / f"{s}.jsonl") for s in self.systems}
        self.rules = rows(self.path / "rules.jsonl")
        self.people = index(rows(self.path / "people.jsonl"))
        self.requests = index(rows(self.path / "requests.jsonl"), "rid")
        self.agents = index(rows(self.path / "agents.jsonl"), "aid")
        self.agent_logs = rows(self.path / "agent_logs.jsonl")
        self.items = rows(self.path / "context_items.jsonl")
        self.drafts = (
            self.proposals
            if self.proposals is not None
            else rows(self.path / "planted/drafts.jsonl")
        )
        self.given = {
            j: rows(self.path / "given" / f"job{j}.jsonl") for j in self.meta["given"] if j <= 6
        }
        self.given_meta = load(self.path / "given/job2_meta.json") if 2 in self.given else {}
        self.card = (
            ""
            if self.arm == "card_off"
            else (self.path / "company_card.md").read_text(encoding="utf-8")
        )
        self.human, self.style, self.approved = {}, {}, {}
        self.sponsor, self.corrections = [], []
        if self.arm != "off":
            h = self.path / "context/human"
            self.human = index(rows(h / "people_context.jsonl"))
            self.items += rows(h / "presentation_items.jsonl")
            self.style = load(h / "style_fit.json")
        if self.arm not in ("off", "on"):
            a = self.path / "context/approver"
            n = int(self.arm.split("/n")[1]) if self.arm in CURVE else None
            self.corrections = rows(a / "corrections.jsonl", n)
            if n is None:
                self.sponsor = rows(a / "sponsor_history.jsonl")
                self.approved = {j: rows(a / f"approved_job{j}.jsonl") for j in range(1, 7)}

    def events(self, month):
        # Preserve the event numbers used by review drafts, hiding restricted records.
        return [
            None if self.arm == "off" and r["type"] == "person_context" else r
            for r in rows(self.path / "events" / f"m{month}.jsonl")
        ]

    def decisions(self, job):
        """Get observed fields from either approved history or the correction prefix."""
        key = "rid" if job == 6 else "src"
        labels = {r[key]: r.copy() for r in self.approved.get(job, [])}
        for c in self.corrections:
            if c["job"] == job:
                value = c["value"] if c["verdict"] == "approve" else c.get("corrected")
                if value is not None:
                    labels.setdefault(c["key"], {key: c["key"]}).setdefault(c["field"], value)
        return labels
