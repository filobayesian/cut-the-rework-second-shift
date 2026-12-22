"""Reproduce the two official scores and the supplementary public-data tests.

This is an offline evaluator. It never writes to the original kit and is
never imported by inference. The simulated single-job splits are *our* test.
"""

from __future__ import annotations

import argparse
import statistics
import sys
import tempfile
from pathlib import Path

from run import predict
from review_checks import aggregate, evaluate
from shift.data import ARMS, Company, dump, load, rows
from shift.staff import Personnel, Staff, approval_key
from shift.scan import Scan
from shift.hotspots import Hotspots
from shift.predict import Prediction
from train import train


def diagnostic_values(value):
    """Stabilise submetrics where scorer summation differs across Python versions."""
    if isinstance(value, dict):
        return {k: diagnostic_values(v) for k, v in value.items()}
    if isinstance(value, list):
        return [diagnostic_values(v) for v in value]
    return round(value, 5) if isinstance(value, float) else value


def summary(data, outputs, details=False):
    from ctr2 import score, score_b

    graded = score.score_set(str(data), str(outputs))
    exact = score_b.strict_set(str(data), str(outputs))
    result = dict(
        out_of_90=graded["total_out_of_90"],
        graded={j: d["score"] for j, d in graded["jobs"].items()},
        strict=exact,
        operations=graded["operations"]["entry"],
    )
    if details:
        # Leave official scores alone. Only normalise extra diagnostic fields.
        result["companies"] = [
            dict(row, detail=diagnostic_values(row["detail"])) for row in graded["companies"]
        ]
        result["operations_comparison"] = graded["operations"]
    return result


def make_standalone(source, target, job):
    """Provide only the approved upstream files on a fresh public proxy company."""
    root = source / "truth"
    meta = load(source / "company.json")
    target.mkdir(parents=True, exist_ok=True)
    for p in source.iterdir():
        if p.name not in ("company.json", "truth", "given") and not (target / p.name).exists():
            (target / p.name).symlink_to(p.resolve(), target_is_directory=p.is_dir())
    meta.update(score_jobs=[job], given=list(range(1, job)))
    dump(target / "company.json", meta)
    given = target / "given"
    mp = load(root / "map.json")
    truth = {j: load(root / f"job{j}.json") for j in range(1, job)}
    real = {s: r for s, r in truth[1].items() if r["real"] and mp["pkind"][r["pid"]] != "history"}
    ids = {s: mp["src"][s] for s in real}
    representative = {}
    for s, c in ids.items():
        representative.setdefault(c, s)
    dump(
        given / "job1.jsonl",
        [
            dict(
                src=s,
                process=r["pid"],
                **{k: r[k] for k in ("group", "owner", "reviewer", "system", "tags")},
            )
            for s, r in real.items()
        ],
    )
    if 2 in truth:
        t = truth[2]
        dump(given / "job2.jsonl", [dict(src=s, score=t["score"][c]) for s, c in ids.items()])
        dump(
            given / "job2_meta.json",
            dict(
                weights=t["weights"],
                automatable={p: v for p, v in t["automatable"].items() if mp["pkind"][p] == "live"},
            ),
        )
    if 3 in truth:
        exc = set(truth[3]["exceptions"])
        dump(
            given / "job3.jsonl",
            [dict(src=s, exception=s in exc, **truth[3]["rows"][c]) for s, c in ids.items()],
        )
    for j in (4, 5):
        if j in truth:
            rows = truth[j] if j == 4 else truth[j]["rows"]
            dump(
                given / f"job{j}.jsonl",
                [dict(src=s, **rows[c]) for c, s in representative.items() if c in rows],
            )
    if 6 in truth:
        dump(
            given / "job6.jsonl",
            [
                dict(rid=k, **r)
                for k, r in truth[6]["rows"].items()
                if mp["req"][k]["kind"] != "history"
            ],
        )
    if 7 in truth:
        from ctr2.simulate import simulate, outcome

        t = truth[7]
        plan = dict(t["ref_plan"])
        plan["forecast"] = outcome(simulate(t["P"], plan, t["capacity"], t["appetite"]), t["K"])
        dump(given / "job7.json", plan)


def standalone_case(p, root, model, job):
    from ctr2 import score, score_b, validate

    co = root / "proxy" / str(job) / p.name
    out = root / "answers" / str(job) / p.name
    make_standalone(p, co, job)
    pred = Prediction(co, model)
    pred.write(out)
    problems = validate.check(str(co), str(out))
    if problems:
        raise ValueError(problems)
    ref = str(p / "truth")
    graded = score.score_company(str(co), str(out), ref)
    signed = score_b.strict_company(str(co), str(out), ref)
    record = dict(
        company=p.name,
        graded=graded["scores"][str(job)],
        strict=signed[str(job)],
        planted=graded["scores"]["planted"],
    )
    if job == 7:
        # The answer directory is outside the predictor's temporary company.
        # Check whether exact constraints discarded the true unobserved values.
        from collections import Counter

        mp = load(p / "truth/map.json")
        totals = Counter()
        for x in pred.scan.steps.values():
            if x.kind != "live" or x.records:
                continue
            t = mp["cid"][mp["src"][x.src]]
            totals["unlogged_steps"] += 1
            totals["true_volume_retained"] += t["volume"] in x.volume_choices
            totals["one_volume_left"] += len(x.volume_choices) == 1
            totals["true_error_retained"] += x.lo <= round(100 * t["err"]) <= x.hi
            totals["one_error_left"] += x.lo == x.hi
        record["paper_steps"] = dict(totals)
    return record


def standalone_summary(records):
    result = {
        k: round(statistics.mean(row[k] for row in records), 2)
        for k in ("graded", "strict", "planted")
    }
    if "paper_steps" in records[0]:
        from collections import Counter

        checks = Counter()
        for row in records:
            checks.update(row["paper_steps"])
        result["paper_steps"] = dict(checks)
    return result


def standalone(source, root, model):
    results = {}
    for job in range(2, 9):
        records = [
            standalone_case(p, root, model, job)
            for p in sorted(x for x in source.iterdir() if x.is_dir())
        ]
        results[str(job)] = standalone_summary(records)
        print("Single job", job, results[str(job)], flush=True)
    return results


def cross_validate(kit, root):
    """Refit *all* parameters on the other 13 companies for each prediction."""
    data = kit / "data/train"
    paths = sorted(p for p in data.iterdir() if p.is_dir())
    standalones = {j: [] for j in range(2, 9)}
    reviews = []
    for test in paths:
        params = train(kit, [p for p in paths if p != test])
        pred = Prediction(test, params)
        pred.write(root / test.name)
        reviews.append(evaluate(test, params, pred.drafts))
        for job, checks in standalones.items():
            checks.append(standalone_case(test, root.parent / "holdout-alone", params, job))
        print("Holdout", test.name, flush=True)
    result = summary(data, root, True)
    for job, checks in standalones.items():
        result[f"standalone_job{job}"] = dict(standalone_summary(checks), companies=checks)
    result["review"] = aggregate(reviews)
    return result


def observability(paths, model):
    """Diagnose missing context separately from prediction error, after scoring."""
    from collections import Counter

    totals = Counter()
    for p in paths:
        co = Company(p)
        personnel = Personnel(co)
        staff = Staff(personnel, model)
        hot = Hotspots(Scan(co, model))
        truth = load(p / "truth/job6.json")
        sponsor = load(p / "truth/job2.json")["weights"]
        roles = load(p / "truth/prefs.json")["staffing"]
        for d in co.depts:
            totals["departments"] += 1
            if hot.observed[d]:
                totals["with_historical_sponsor_scores"] += 1
                totals["sponsor_weights_recovered"] += hot.weights[d] == sponsor[d]
            totals["one_staffing_profile_left"] += len(staff.profiles[d]) == 1
        for rid, q in co.requests.items():
            t = truth["rows"][rid]
            options = staff.predict(q, staff.profiles[q["dept"]])
            estimate = staff.solve(q)
            target = approval_key(t)[:2]
            # This counterfactual is only available to the public evaluator.
            label = roles[q["dept"]]
            known = staff.predict(q, [label])[label]
            totals["requests_all_kinds"] += 1
            totals["all_fields_correct_given_true_profile"] += known == t
            if q["kind"] != "live":
                continue
            totals["live_requests"] += 1
            totals["live_exact_team"] += approval_key(estimate)[:2] == target
            totals["live_all_fields"] += estimate == t
            totals["live_with_true_profile"] += known == t
            totals["ineligible_performers"] += sum(
                i in truth["ineligible"][rid] for i in estimate["performers"]
            )
            teams = {approval_key(plan)[:2] for plan in options.values()}
            totals["live_approved_team_among_options"] += target in teams
            bucket = "unique" if len(teams) == 1 else "ambiguous"
            totals[bucket + "_teams"] += 1
            totals[bucket + "_correct"] += approval_key(estimate)[:2] == target
    return dict(totals)


def practice(kit, root, model):
    from baselines import plain_code

    data = kit / "data/dev"
    for p in sorted(x for x in data.iterdir() if x.is_dir()):
        plain_code.run(str(p), str(root / "baseline" / p.name))
    results = {"kit_plain_code": summary(data, root / "baseline")}
    for arm in ARMS:
        predict(data, root / arm, model, arm)
        results[arm] = summary(data, root / arm, arm == "full")
        print(arm, results[arm]["out_of_90"], flush=True)
    base, full = results["kit_plain_code"], results["full"]
    results["ahead_on_both_vs_kit"] = [
        j for j in full["graded"] if all(full[k][j] > base[k][j] for k in ("graded", "strict"))
    ]
    paths = sorted(x for x in data.iterdir() if x.is_dir())
    results["observability"] = observability(paths, model)
    results["review"] = aggregate(
        evaluate(p, model, rows(root / "full" / p.name / "planted.jsonl")) for p in paths
    )
    return results


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--kit", type=Path, required=True)
    ap.add_argument("--model", type=Path, default=Path(__file__).with_name("model.json"))
    ap.add_argument("--out", type=Path, default=Path("reports"))
    ap.add_argument("--only", choices=["dev", "standalone", "holdout", "all"], default="all")
    args = ap.parse_args()
    kit = args.kit.resolve()
    sys.path.insert(0, str(kit))
    model = load(args.model)
    with tempfile.TemporaryDirectory() as work:
        root = Path(work)
        if args.only in ("dev", "all"):
            dump(args.out / "dev.json", practice(kit, root / "dev", model))
        if args.only in ("standalone", "all"):
            dump(args.out / "standalone.json", standalone(kit / "data/dev", root / "alone", model))
        if args.only in ("holdout", "all"):
            result = cross_validate(kit, root / "holdout")
            print("Leave-one-company-out", result["out_of_90"])
            dump(args.out / "holdout.json", result)


if __name__ == "__main__":
    main()
