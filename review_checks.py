"""Public checks for the independent reviewer. Only the evaluator sees the key."""

from __future__ import annotations

import tempfile
from collections import Counter, defaultdict
from pathlib import Path

from shift.data import load, rows
from shift.review import independent


def permutations(drafts):
    """Offer each pair four ways. Neither order nor proposal should settle the choice."""
    extra = []
    for r in drafts:
        if r["job"] == 2:
            for keys in (r["key"], r["key"][::-1]):
                for k in keys:
                    extra.append(dict(r, did=f"reverse{len(extra)}", key=keys, value=k))
    return extra


def verify(path, model, expected, arm="full"):
    """Review from the allowed inputs and check the whole verdict, including corrections."""
    originals = rows(path / "planted/drafts.jsonl")
    extra = permutations(originals)
    with tempfile.TemporaryDirectory() as tmp:
        company = Path(tmp) / path.name
        company.mkdir()
        for source in path.iterdir():
            if source.name != "truth":
                (company / source.name).symlink_to(
                    source.resolve(), target_is_directory=source.is_dir()
                )
        answers, trace = independent(company, model, arm, originals + extra)
    n = len(originals)
    if answers[:n] != expected:
        raise ValueError(f"{path.name}: reviewer disagrees with exported verdicts in {arm}")

    def choice(d, r):
        return d["value"] if r["verdict"] == "approve" else r["corrected"]

    first = [choice(d, r) for d, r in zip(originals, expected) if d["job"] == 2]
    choices = [choice(d, r) for d, r in zip(extra, answers[n:])]
    if choices != [key for key in first for _ in range(4)]:
        raise ValueError(f"{path.name}: order or proposal affects a pair in {arm}")
    anchored = sum(trace.get(d["did"], {}).get("known_sponsor_decided", False) for d in originals)
    return dict(drafts=n, pairs=len(first), alternative_drafts=len(extra), anchored=anchored)


def evaluate(path, model, expected):
    checks = verify(path, model, expected)
    reference = load(path / "truth/planted.json")
    drafts = rows(path / "planted/drafts.jsonl")
    jobs = defaultdict(Counter)
    for proposal, verdict in zip(drafts, expected):
        wanted = reference[proposal["did"]]
        counts = jobs[str(proposal["job"])]
        counts["drafts"] += 1
        counts["required_returns"] += wanted["verdict"] == "send_back"
        counts["correct_verdict"] += verdict["verdict"] == wanted["verdict"]
        counts["false_return"] += verdict["verdict"] != wanted["verdict"] == "approve"
        counts["missed_return"] += verdict["verdict"] != wanted["verdict"] == "send_back"
        right = all(verdict[k] == wanted[k] for k in ("verdict", "corrected"))
        counts["fully_correct"] += right
        counts["correct_returns"] += right and wanted["verdict"] == "send_back"
    return checks, jobs


def aggregate(records):
    checks, jobs = Counter(), defaultdict(Counter)
    for check, scores in records:
        checks.update(check)
        for job, counts in scores.items():
            jobs[job].update(counts)
    total = Counter()
    for counts in jobs.values():
        total.update(counts)
    return dict(total=total, checks=checks, by_job=dict(sorted(jobs.items())))
