"""Independent format, reference, chronology, simulation and replay checks."""

from __future__ import annotations

import argparse
import hashlib
import math
import re
import sys
import tempfile
from collections import Counter
from pathlib import Path

from export import FOLDERS, ROOT, RUNS
from shift.data import Company, dump, index, load, rows
from shift.events import event_type
from review_checks import verify as verify_reviewer
from shift.predict import Prediction
from shift.staff import Personnel


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def expected_files(jobs):
    expected = {"planted.jsonl"}
    for j in jobs:
        if j == 8:
            for m in range(1, 7):
                for f in ("job3", "job4", "job5", "job6", "stop"):
                    expected.add(f"job8/m{m}/{f}.jsonl")
        elif j == 7:
            expected.add("job7.json")
        else:
            expected.add(f"job{j}.jsonl")
            if j == 2:
                expected.add("job2_meta.json")
    return expected


def fingerprint(directory):
    digest = hashlib.sha256()
    for path in sorted(p for p in directory.rglob("*") if p.is_file()):
        digest.update(path.relative_to(directory).as_posix().encode() + b"\0")
        digest.update(hashlib.sha256(path.read_bytes()).digest())
    return digest.hexdigest()


def unique(records, key):
    result = index(records, key)
    require(len(result) == len(records), f"Duplicate {key}")
    return result


def safe_items(co):
    # Check independently of Capsule.select. Names and private domains
    # are disallowed even if an item looks like useful reviewer feedback.
    names = {p["name"].casefold() for p in co.people.values()}
    ok = set()
    for item in co.items:
        s = item["text"].casefold()
        if item["domain"] in ("hr_private", "style_private"):
            continue
        if re.search(r"\bsalary\b|performance plan|style scores|\bpx?\d{3,}\b", s):
            continue
        parts = re.findall(r"[\w-]+", s)
        if any(f"{a} {b}" in names for a, b in zip(parts, parts[1:])):
            continue
        ok.add(item["cid"])
    return ok


def check_team(people, q, row):
    pf, rv = row["performers"], row["reviewer"]
    require(len(pf) == len(set(pf)) <= q["n"], "Invalid headcount")
    require(all(i in people.people and not people.gate(q, i) for i in pf), "Ineligible performer")
    if rv:
        require(rv not in pf and q["need_reviewer"], "Unexpected reviewer")
        require(not people.gate(q, rv, 2), "Ineligible reviewer")
        skill = people.people[rv]["skills"][q["family"]]
        require(
            skill["level"] > q["level"] and skill["evidence"] != "self",
            "Insufficient reviewer skill",
        )
        require(
            all(people.people[i]["grade"] <= people.people[rv]["grade"] for i in pf),
            "Reviewer outranked by performer",
        )
    if len(pf) < q["n"] or (q["need_reviewer"] and not rv):
        require(row["escalate"], "Unfilled role without escalation")
    for x in row["upskill"]:
        require(
            x["person"] in pf and x["skill"] == q["preferred_skill"] and x["weeks"] > 0,
            "Invalid upskilling plan",
        )


def audit_company(co, sub, totals):
    from ctr2 import validate

    jobs = co.meta["score_jobs"]
    files = {f.relative_to(sub).as_posix() for f in sub.rglob("*") if f.is_file()}
    expected = expected_files(jobs)
    require(files == expected, f"Unexpected or missing files {files^expected}")
    problems = validate.check(str(co.path), str(sub))
    require(not problems, problems)
    totals["files"] += len(files)
    totals["official_folders"] += 1
    drafts = unique(rows(sub / "planted.jsonl"), "did")
    require(set(drafts) == {r["did"] for r in co.drafts}, "Missing or unknown draft")
    for r in drafts.values():
        require(r["verdict"] in ("approve", "send_back"), "Invalid verdict")
        require((r["verdict"] == "approve") == (r["corrected"] is None), "Inconsistent correction")
    totals["drafts"] += len(drafts)
    people = Personnel(co)
    allowed = safe_items(co)
    req = {k: q.copy() for k, q in co.requests.items() if q["kind"] == "live"}
    base = {
        j: rows(sub / f"job{j}.jsonl") if j in jobs else co.given.get(j, []) for j in range(1, 7)
    }
    scan = unique(base[1], "src")
    catalogue = {r["src"]: r["pid"] for r in co.checks}
    for src, row in scan.items():
        pid = row["process"]
        require(
            pid in co.procs and co.procs[pid]["kind"] != "history", "Unknown or historical process"
        )
        require(src not in catalogue or catalogue[src] == pid, "Source belongs to another process")
    live = {s for s, x in scan.items() if co.procs[x["process"]]["kind"] == "live"}
    for r in scan.values():
        require(
            r["owner"] in co.roles and r["reviewer"] in (*co.roles, None, "NONE"),
            "Unrecognised role in scan",
        )
        require(r["system"] in co.systems, "Unknown system")
        require(set(r["tags"]) <= {"approval", "rekey", "handoff"}, "Invalid tags")

    def group(src):
        require(src in live, f"Unknown or non-live source {src}")
        return scan[src]["process"], scan[src]["group"]

    if 2 in jobs:
        scores = unique(base[2], "src")
        require(
            set(scores) == live and all(math.isfinite(x["score"]) for x in scores.values()),
            "Hotspot coverage or score",
        )
        meta = load(sub / "job2_meta.json")
        require(set(meta["weights"]) == set(co.depts), "Missing sponsor weights")
        for w in meta["weights"].values():
            require(
                len(w) == 8 and min(w) >= 0 and abs(sum(w) - 1) < 1e-6, "Invalid weight simplex"
            )
        require(
            set(meta["automatable"]) == {k for k, r in co.procs.items() if r["kind"] == "live"},
            "Missing automation forecast",
        )
        require(all(0 <= v <= 1 for v in meta["automatable"].values()), "Invalid automation share")

    def check_row(j, r):
        require(set(validate.NEED[j]) <= r.keys(), f"Missing job {j} fields")
        if j == 6:
            check_team(people, req[r["rid"]], r)
            totals["teams_checked"] += 1
            return
        group(r["src"])
        if j == 3:
            require(
                type(r["keep"]) is bool
                and type(r["exception"]) is bool
                and r["mode"] in ("automate", "augment", "humanize"),
                "Invalid mode or flag",
            )
        if j == 4:
            require(r["performer"] in co.roles or r["performer"] == "AGENT", "Unknown performer")
            require(r["reviewer"] in co.roles or r["reviewer"] == "NONE", "Unknown reviewer")
            require(r["escalation"] in co.roles, "Unknown escalation")
            require(r["performer"] != r["reviewer"], "Self-review")
            require(
                r["autonomy"] in range(4)
                and r["level"] in range(1, 6)
                and r["skill"] in co.meta["families"]
                and r["limit"] >= 0
                and r["evidence"] in ("any", "observed", "certified"),
                "Invalid contract",
            )
            require(set(r["triggers"]) <= set(co.meta["triggers"]), "Invalid trigger")
            totals["contracts_checked"] += 1
        if j == 5:
            require(r["agent"] in co.agents or r["agent"] in ("NEW", "NONE"), "Unknown agent")
            require(
                not (set(r["reads"]) - set(co.meta["data_domains"]))
                and not set(r["reads"]) & {"hr_private", "style_private"},
                "Invalid read",
            )
            require(set(r["capsule"]) <= allowed, "Private or inaccessible context in a capsule")
            require(len(set(r["capsule"])) == len(r["capsule"]), "Repeated capsule item")
            require(len(r["reads"]) == int(r["agent"] != "NONE"), "Unexpected domain count")
            totals["capsules_checked"] += 1

    for j in (3, 4, 5, 6):
        if j in jobs:
            for r in base[j]:
                check_row(j, r)
            submitted = unique(base[j], "rid" if j == 6 else "src")
            if j == 6:
                require(set(submitted) == req.keys(), "Staffing request coverage")
            elif j == 3:
                require(set(submitted) == live, "Reset coverage")
            else:
                wanted = {
                    group(r["src"])
                    for r in base[3]
                    if r["src"] in live and r["keep"] and (j == 4 or r["mode"] != "humanize")
                }
                require(
                    {group(s) for s in submitted} == wanted and len(submitted) == len(wanted),
                    f"Job {j} must have one row for each applicable step",
                )
    if 7 in jobs:
        plan = load(sub / "job7.json")
        waves = plan["waves"]
        require(waves and all(1 <= int(w) <= 12 for w in waves), "Wave outside 12 months")
        selected = [p for ps in waves.values() for p in ps]
        require(
            len(selected) == len(set(selected))
            and all(co.procs[p]["kind"] == "live" for p in selected),
            "Unknown or repeated process",
        )
        require(plan["pilot"] in waves[min(waves, key=int)], "Invalid pilot")
        fc = plan["forecast"]
        require(
            all(math.isfinite(fc[k]) for k in ("ratio", "rework", "adoption")), "Invalid forecast"
        )
        totals["plans"] += 1
    if 8 not in jobs:
        return
    for m in range(1, 7):
        for r in co.events(m):
            t = event_type(r)
            if t == "person":
                people.add(r)
            if t in ("leaver", "clearance"):
                i = people.find_name(r["text"])
                require(i, "Unknown employee in event")
                if t == "leaver":
                    people.leaving[i] = 0
                else:
                    people.people[i]["clearance"] = 0
            if t == "surge":
                rid = re.search(r"RQ\d+", r["text"])[0]
                explicit = re.search(r"(\d+) (?:people|staff|workers|performers)", r["text"])
                req[rid]["n"] = int(explicit[1]) if explicit else req[rid]["n"] + 1
        month = sub / "job8" / f"m{m}"
        for j in (3, 4, 5, 6):
            updates = unique(rows(month / f"job{j}.jsonl"), "rid" if j == 6 else "src")
            for r in updates.values():
                check_row(j, r)
            totals["monthly_changes"] += len(updates)
        for stop in unique(rows(month / "stop.jsonl"), "src").values():
            group(stop["src"])
            require(stop["to"] in co.roles, "Unknown stop recipient")
            totals["stops"] += 1


def replay_company(path, arm, model, sub):
    from ctr2.simulate import simulate, outcome

    pred = Prediction(path, model, arm)
    with tempfile.TemporaryDirectory() as d:
        pred.write(Path(d))
        require(fingerprint(Path(d)) == fingerprint(sub), "Different bytes on fresh inference")
    if pred.plan:
        p = pred.planner
        sim = simulate(p.P, pred.plan, p.capacity, p.limit)
        require(not sim["slips"], "Projected execution slipped")
        require(p.eligible[pred.plan["pilot"]], "Ineligible pilot")
        k = dict(
            support=p.support, front=p.front, base_rework=p.rework, total_volume=p.total_volume
        )
        expected = outcome(sim, k)
        require(
            all(abs(v - pred.plan["forecast"][f]) < 0.00011 for f, v in expected.items()),
            "Plan disagrees with simulator on inferred inputs",
        )


def audit(kit, root, model, replay):
    sys.path.insert(0, str(kit))
    from ctr2.stability import stability

    data = kit / "data/round_a"
    companies = sorted(p for p in data.iterdir() if (p / "company.json").exists())
    require(len(companies) == 18, "Round A requires 18 companies")
    sub = root / "submission"
    cost = load(root / "cost.json")
    require(
        cost["model_sha256"] == hashlib.sha256(model.read_bytes()).hexdigest(),
        "Model digest mismatch",
    )
    params = load(model)
    by_arm = {}
    require(set(cost["company_seconds"]) == set(FOLDERS), "Incomplete timings")
    require(cost["companies"] == len(companies), "Different timing and submission sizes")
    require(1 <= cost["cpu_workers"] <= len(companies), "Worker count")
    require(cost["serial_matches_full"] is True, "Serial predictions diverged")
    for wall, average in (
        (cost["batch_seconds"]["full"], cost["seconds_per_company"]),
        (cost["serial_batch_seconds"], cost["serial_seconds_per_company"]),
    ):
        require(wall > 0 and round(wall / len(companies), 6) == average, "Invalid wall time")
    for folder in FOLDERS:
        arm = "full" if folder in RUNS else folder
        totals = Counter()
        directory = sub / folder
        require(
            set(p.name for p in companies) == set(p.name for p in directory.iterdir()),
            "Company set",
        )
        require(
            set(cost["company_seconds"][folder]) == {p.name for p in companies}, "Missing timings"
        )
        for path in companies:
            dest = directory / path.name
            try:
                audit_company(Company(path, arm), dest, totals)
                if replay and folder not in RUNS:
                    replay_company(path, arm, params, dest)
                    totals["fresh_replays"] += 1
                    if folder == "full":
                        reviewed = verify_reviewer(path, params, rows(dest / "planted.jsonl"))
                        totals["independent_drafts"] += reviewed["drafts"]
                        totals["alternative_drafts"] += reviewed["alternative_drafts"]
            except Exception as exc:
                raise ValueError(f"{folder}/{path.name}  {exc}") from exc
        by_arm[folder] = dict(totals, sha256=fingerprint(directory))
        print("Checked", folder, totals["official_folders"], flush=True)
    require(all(by_arm[k]["sha256"] == by_arm["full"]["sha256"] for k in RUNS), "Repeat drift")
    stable = {p.name: stability(str(sub / "runs"), p.name) for p in companies}
    for result in stable.values():
        require(
            result["runs"] == 5
            and all(v == 1 for v in result["share_of_rows_identical_in_every_run"].values()),
            "Official stability failure",
        )
    return dict(
        companies=len(companies),
        validated_folders=sum(t["official_folders"] for t in by_arm.values()),
        files=sum(t["files"] for t in by_arm.values()),
        replayed=sum(t.get("fresh_replays", 0) for t in by_arm.values()),
        repeats_equal_full=True,
        submission_sha256=fingerprint(sub),
        by_arm=by_arm,
        official_stability=stable,
    )


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--kit", type=Path, required=True)
    ap.add_argument("--root", type=Path, default=ROOT)
    ap.add_argument("--model", type=Path, default=ROOT / "model.json")
    ap.add_argument(
        "--replay", action="store_true", help="Recompute all ten distinct arms and verify forecasts"
    )
    ap.add_argument("--report", type=Path)
    args = ap.parse_args()
    result = audit(args.kit.resolve(), args.root, args.model, args.replay)
    if args.report:
        dump(args.report, result)
    print("Validated", result["validated_folders"], "folders and", result["files"], "files.")
