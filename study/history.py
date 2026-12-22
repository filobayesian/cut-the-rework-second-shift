"""Which historical approvals are useful? A separate experiment on staffing.

The selector receives human context, requests and personnel records. An evaluator
withholds all approver files from it and supplies one signed historical row at
a time. The competition entry and the official correction curve are unchanged.
"""

from __future__ import annotations

import argparse
import sys
import tempfile
from collections import Counter, defaultdict
from functools import lru_cache
from itertools import combinations
from pathlib import Path
from statistics import mean

from shift.data import Company, dump, load, rows
from shift.predict import Prediction
from shift.staff import PROFILES, Personnel, Staff, approval_key

ROOT = Path(__file__).resolve().parents[1]


def response(plan):
    """Match the fields observed by Staff.infer, including the ordering of training actions."""
    return (
        *approval_key(plan),
        tuple((v["person"], v["skill"], v["weeks"]) for v in plan["upskill"]),
    )


def decision_tree(rids, signatures):
    """Choose one history row at a time until no useful distinction remains.

    For a subset of policies P, a query costs len(P) across the possible worlds,
    plus the sum of optimal costs in the smaller subsets produced by its answers.
    This minimises the expected number of queries under equal prior weights.
    Ties favour a lower worst case and then the first request ID.
    """

    @lru_cache(None)
    def best(policies):
        options = []
        for rid in rids:
            groups = defaultdict(list)
            for role in policies:
                groups[signatures[rid][role]].append(role)
            if len(groups) < 2:
                continue
            children = [best(tuple(group)) for group in groups.values()]
            options.append(
                (len(policies) + sum(x[0] for x in children), 1 + max(x[1] for x in children), rid)
            )
        return min(options, default=(0, 0, None))

    def select(read):
        policies = tuple(PROFILES)
        selected = []
        while (rid := best(policies)[2]) is not None:
            value = read(rid)
            selected.append(rid)
            policies = tuple(role for role in policies if signatures[rid][role] == value)
            if not policies:
                # Evidence inconsistent with this catalogue. Request the whole history.
                for k in rids:
                    if k not in selected:
                        read(k)
                return tuple(rids), ()
        return tuple(selected), policies

    return select, best(tuple(PROFILES))[:2]


class History:
    def __init__(self, company, model):
        if (
            company.approved
            or company.corrections
            or company.given
            or company.drafts
            or company.sponsor
            or company.given_meta
        ):
            raise ValueError(
                "Select from a company with no approver rows, drafts or upstream answers."
            )
        self.company = company
        self.people = Personnel(company)
        staff = Staff(self.people, model)
        requests = company.requests
        self.live = sorted(k for k, q in requests.items() if q["kind"] == "live")
        self.hist = sorted(k for k, q in requests.items() if q["kind"] == "history")
        if len(self.hist) != 8:
            raise ValueError("This exhaustive comparison expects eight historical requests.")
        self.options = {k: staff.predict(requests[k], PROFILES) for k in self.hist + self.live}
        self.signatures = {
            k: {p: response(y) for p, y in self.options[k].items()} for k in self.hist
        }
        self.by_dept = defaultdict(list)
        for k in self.hist:
            self.by_dept[requests[k]["dept"]].append(k)

    def profiles(self, model, approvals):
        """Check the history alone, with no supplied upstream teams or repeated approvals."""
        self.company.approved = {6: approvals}
        try:
            return Staff(self.people, model).profiles
        finally:
            self.company.approved = {}

    def fixed(self):
        """For each budget choose a subset before reading any approvals."""
        pairs = list(combinations(PROFILES, 2))
        req = self.company.requests
        covers = {
            k: frozenset((req[k]["dept"], a, b) for a, b in pairs if r[a] != r[b])
            for k, r in self.signatures.items()
        }

        def covered(ids):
            return frozenset().union(*(covers[k] for k in ids))

        weight = Counter()
        for k in self.live:
            plans = self.options[k]
            for a, b in pairs:
                if approval_key(plans[a])[:2] != approval_key(plans[b])[:2]:
                    weight[req[k]["dept"], a, b] += 1

        def priority(ids):
            pairs = covered(ids)
            return sum(weight[p] for p in pairs), len(pairs)

        # Round A has eight history requests per company. All 256 subsets fit easily.
        choices = [max(combinations(self.hist, k), key=priority) for k in range(len(self.hist) + 1)]
        # First budget that separates every pair separable by all historical requests.
        cover = next(s for s in choices if covered(s) == covered(self.hist))
        return choices, cover

    def adaptive(self, read):
        chosen = []
        counts = Counter()
        for ids in self.by_dept.values():
            select, (cost, worst) = decision_tree(tuple(ids), self.signatures)
            calls = []
            # Confirm every modelled world ends with precisely the class that
            # all history would leave. These four tests query simulated answers.
            for role in PROFILES:
                steps, left = select(lambda k: self.signatures[k][role])
                wanted = tuple(
                    p
                    for p in PROFILES
                    if all(self.signatures[k][p] == self.signatures[k][role] for k in ids)
                )
                if left != wanted or len(steps) != len(set(steps)):
                    raise ValueError("Policy equivalence failed")
                calls.append(len(steps))
            if (sum(calls), max(calls)) != (cost, worst):
                raise ValueError("Tree cost mismatch")
            selected, remaining = select(read)
            chosen.extend(selected)
            counts.update(departments=1, simulated_worlds=len(calls), fallbacks=int(not remaining))
        return chosen, counts


def blind_view(path, root):
    """Construct a read-only input view with the approver folder and supplied answers absent."""
    dest = root / "selection" / path.name
    (dest / "context").mkdir(parents=True)
    for src in path.iterdir():
        if src.name not in {"truth", "context", "company.json", "planted", "events", "given"}:
            (dest / src.name).symlink_to(src.resolve(), target_is_directory=src.is_dir())
    (dest / "context/human").symlink_to(
        (path / "context/human").resolve(), target_is_directory=True
    )
    dump(dest / "company.json", dict(load(path / "company.json"), given=[]))
    return Company(dest, "on", proposals=[])


def replay(path, root, params, kept, expected, expected_profiles):
    """Run the unchanged entry with only retained approvals, omitting duplicate corrections."""
    dest = root / "inputs" / path.name
    out = root / "output" / path.name
    for part in (Path(), Path("context"), Path("context/approver")):
        d = dest / part
        d.mkdir(exist_ok=True, parents=True)
        for src in (path / part).iterdir():
            if src.name not in {
                "truth",
                "context",
                "approver",
                "corrections.jsonl",
                "approved_job6.jsonl",
            }:
                (d / src.name).symlink_to(src.resolve(), target_is_directory=src.is_dir())
    corrections = rows(path / "context/approver/corrections.jsonl")
    dump(dest / "context/approver/approved_job6.jsonl", kept)
    dump(dest / "context/approver/corrections.jsonl", [r for r in corrections if r["job"] != 6])
    actual = Staff(Personnel(Company(dest)), params).profiles
    Prediction(dest, params).write(out)

    def outputs(folder):
        return {p.relative_to(folder): p.read_bytes() for p in folder.rglob("*") if p.is_file()}

    before, after = outputs(expected), outputs(out)
    if not before or before.keys() != after.keys():
        raise ValueError(f"{path.name} has different files in the replay")
    return dict(
        companies=1,
        staffing_rows=len(kept),
        duplicates_omitted=sum(r["job"] == 6 for r in corrections),
        files=len(before),
        identical_files=sum(before[k] == after[k] for k in before),
        identical_policy_sets=int(actual == expected_profiles),
    )


def public_scores(history, model, answers, choices, path):
    """Score each subset. Each size's random comparator is the mean over all subsets."""
    from ctr2 import score

    co = history.company

    class Cached(Staff):
        def predict(self, q, profiles):
            return {k: history.options[q["rid"]][k] for k in profiles}

    cached = Cached(history.people, model)

    @lru_cache(None)
    def forecast(rid, profiles):
        cached.profiles[co.requests[rid]["dept"]] = list(profiles)
        return cached.solve(co.requests[rid])

    def solve(ids):
        co.approved = {6: [answers[k] for k in ids]}
        rule = Cached(history.people, model)
        return {k: forecast(k, tuple(rule.profiles[co.requests[k]["dept"]])) for k in history.live}

    masks = [list(combinations(history.hist, k)) for k in range(len(choices))]
    guesses = {ids: solve(ids) for group in masks for ids in group}
    co.approved = {}
    if path.parent.name not in {"train", "dev"}:
        raise ValueError("Public data only")
    targets = load(path / "truth/job6.json")["rows"]

    def assess(y):
        return dict(
            teams=sum(score.team(r) == score.team(targets[k]) for k, r in y.items()),
            plans=sum(r == targets[k] for k, r in y.items()),
        )

    measured = {ids: assess(y) for ids, y in guesses.items()}
    full = guesses[tuple(history.hist)]

    def changes(y):
        return {
            key: sum(row[key] != full[k][key] for k, row in y.items())
            for key in ("performers", "reviewer", "escalate", "consult", "upskill")
        }

    return [
        dict(
            changes=changes(guesses[ids]),
            chosen=measured[ids],
            first=measured[masks[k][0]],
            random={f: mean(measured[m][f] for m in masks[k]) for f in ("teams", "plans")},
        )
        for k, ids in enumerate(choices)
    ]


def experiment(kit, entry):
    from train import train

    def sector(p):
        return load(p / "company.json")["industry"]

    train_set = sorted((kit / "data/train").glob("T*"))
    practice = sorted((kit / "data/dev").glob("D*"))
    competition = sorted((kit / "data/round_a").glob("R*"))
    if (len(train_set), len(practice), len(competition)) != (14, 4, 18):
        raise ValueError("Use the extracted Round A kit with all three data splits.")
    if not set(map(sector, practice)) <= set(map(sector, train_set)):
        raise ValueError("Unrecognised practice sector")
    summary = defaultdict(Counter)
    tests = defaultdict(list)
    with tempfile.TemporaryDirectory() as work:
        root = Path(work)

        def run(path, model, expected=None):
            h = History(blind_view(path, root), model)
            choices, cover = h.fixed()
            answers = {r["rid"]: r for r in rows(path / "context/approver/approved_job6.jsonl")}
            if set(answers) != set(h.hist):
                raise ValueError("Missing or unexpected approval")
            seen = []

            def read(k):
                if k in seen:
                    raise ValueError("Duplicate query")
                seen.append(k)
                return response(answers[k])

            selected, counts = h.adaptive(read)
            if len(seen) != len(selected) or set(seen) != set(selected):
                raise ValueError("Unexpected history access")
            retained = [answers[k] for k in selected]
            # In companies with upstream answers the same team could otherwise mask a
            # lost historical distinction. Check profiles a second time without them.
            counts["history_only_matches"] += int(
                h.profiles(model, retained) == h.profiles(model, list(answers.values()))
            )
            split = path.parent.name
            full = Staff(Personnel(Company(path)), model).profiles
            if expected is None:
                expected = root / "reference" / path.name
                Prediction(path, model).write(expected)
                tests[split].append(public_scores(h, model, answers, choices, path))
            counts.update(available=len(answers), fixed_cover=len(cover), live=len(h.live))
            counts.update(replay(path, root, model, retained, expected, full))
            summary[split].update(counts)

        for name in sorted(set(map(sector, train_set))):
            print("Held out", name, flush=True)
            params = train(kit, [p for p in train_set if sector(p) != name])
            for path in train_set + practice:
                if sector(path) == name:
                    run(path, params)
        params = load(entry / "model.json")
        for path in competition:
            run(path, params, entry / "submission/full" / path.name)
    results = {}
    for split, replays in summary.items():
        if (
            replays["identical_files"] != replays["files"]
            or replays["identical_policy_sets"] != replays["companies"]
            or replays["history_only_matches"] != replays["companies"]
        ):
            raise ValueError(f"Evidence reduction changed a policy set or output in {split}")
        data = dict(replay=dict(replays))
        if split in tests:
            data["budget"] = []
            for size, sample in enumerate(zip(*tests[split])):
                record = dict(rows_per_company=size)
                for method in ("chosen", "first", "random"):
                    record[method] = {
                        metric: round(sum(x[method][metric] for x in sample), 5)
                        for metric in ("teams", "plans")
                    }
                record["chosen_vs_all_fields_changed"] = {
                    k: sum(x["changes"][k] for x in sample) for k in sample[0]["changes"]
                }
                data["budget"].append(record)
        results[split] = data
        print(split, data["replay"], flush=True)
    return results


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--kit", type=Path, required=True, help="Extracted Round A kit")
    p.add_argument("--out", type=Path, help="Optional location to save aggregate results")
    p.add_argument("--check", action="store_true", help="Compare with the published study")
    opt = p.parse_args()
    kit = opt.kit.resolve()
    sys.path.insert(0, str(kit))
    results = experiment(kit, ROOT)
    if opt.check:
        if results != load(Path(__file__).with_name("results.json")):
            raise ValueError("Results differ from the published study")
        print("Matched the approval study on all three data splits.")
    if opt.out:
        dump(opt.out, results)
