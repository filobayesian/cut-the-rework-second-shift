"""Read-only reproductions on public training and dev fixtures. Never imported by the model."""

import argparse
import hashlib
import json
import platform
import statistics
import sys
import tempfile
from pathlib import Path


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def check_ties(kit):
    """Reproduce the cross-version Job 2 difference on identical input bytes."""
    sys.path.insert(0, str(kit))
    from baselines import plain_code
    from ctr2 import score, score_b, validate

    company = kit / "data/train/T07"
    mp = read(company / "truth/map.json")
    reference = read(company / "truth/job2.json")
    value = 0.11876
    rows = [
        {"src": s, "score": value}
        for s, c in mp["src"].items()
        if c and mp["cid"][c]["kind"] == "live"
    ]
    meta = {
        "weights": reference["weights"],
        "automatable": {
            p: a for p, a in reference["automatable"].items() if mp["pkind"][p] == "live"
        },
    }
    sizes = sorted({len(group) for group in score.by_cid(rows, mp).values()})
    with tempfile.TemporaryDirectory() as work:
        plain_code.run(str(company), work)
        path = Path(work)
        (path / "job8").mkdir(exist_ok=True)
        data = "".join(json.dumps(r) + "\n" for r in rows).encode("utf-8")
        (path / "job2.jsonl").write_bytes(data)
        (path / "job2_meta.json").write_text(json.dumps(meta))
        record = score.score_company(str(company), work)
        return {
            "python": platform.python_version(),
            "company": "T07",
            "rows": len(rows),
            "job2_sha256": hashlib.sha256(data).hexdigest(),
            "validation_errors": validate.check(str(company), work),
            "mean_by_source_count": {n: score.mean([value] * n) for n in sizes},
            "statistics_mean": {n: statistics.mean([value] * n) for n in sizes},
            "graded": record["scores"]["2"],
            "strict": score_b.strict_company(str(company), work)["2"],
            "components": record["detail"]["2"],
        }


def live_sources(mapping):
    """Select one public source for each live step."""
    source = {}
    for src, step in mapping["src"].items():
        if step and mapping["cid"][step]["kind"] == "live":
            source.setdefault(step, src)
    return source


def change_writer(folder):
    def write(name, rows):
        path = folder / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")

    return write


def write_changes(write, months, source, exceptions):
    """Translate approved monthly snapshots into just the changes."""
    previous = {}
    for month, rec in sorted(months.items(), key=lambda item: int(item[0])):
        prefix = f"job8/m{month}/"
        for j, state in rec["rows"].items():
            rows = []
            for key, row in state.items():
                if previous.get((j, key)) == row:
                    continue
                previous[j, key] = row
                ref = {"rid": key} if j == "6" else {"src": source[key]}
                if j == "3":
                    ref["exception"] = ref["src"] in exceptions
                rows.append({**ref, **row})
            write(prefix + f"job{j}.jsonl", rows)
        write(prefix + "stop.jsonl", [dict(src=source[s["cid"]], to=s["to"]) for s in rec["stop"]])


def review_after_merger(company):
    """Test the actual Job 8 entry points. The kit skips conflicts outside eq8."""
    from baselines import plain_code
    from ctr2 import score, score_b, validate

    truth = company / "truth"
    months = read(truth / "job8.json")["months"]
    source = live_sources(read(truth / "map.json"))
    conflicts = ("PR38-C07", "PR41-C09")
    marked = "PR35-C03"
    deputy = "D3-R4"
    approved = months["1"]["rows"]["4"]
    for key in conflicts:
        if (
            approved[key]["performer"] != approved[key]["reviewer"]
            or approved[key]["performer"] == deputy
        ):
            raise ValueError("Expected a self-review in the public reference")
    if (
        approved[marked]["reviewer"] == approved[marked]["performer"]
        or approved[marked]["reviewer"] == deputy
    ):
        raise ValueError("The comparison needs a different, valid reviewer")

    with tempfile.TemporaryDirectory() as work:
        plain_code.run(str(company), work)
        folder = Path(work)

        write = change_writer(folder)

        write_changes(write, months, source, read(truth / "job3.json")["exceptions"])
        path = "job8/m1/job4.jsonl"
        before = score.rd(str(folder / path))

        def compare(keys):
            selected = {source[key] for key in keys}
            changed = [dict(r, reviewer=deputy) if r["src"] in selected else r for r in before]
            if sum(a != b for a, b in zip(before, changed)) != len(keys):
                raise ValueError("Expected independent month-one reviewer changes")
            write(path, changed)
            return {
                "changed_steps": list(keys),
                "validation_errors": validate.check(str(company), work),
                "graded": score.score_company(str(company), work)["scores"]["8"],
                "strict": round(score_b.strict_company(str(company), work)["8"], 5),
            }

        return {
            "conflicts": [
                dict(
                    step=key,
                    source=source[key],
                    performer=approved[key]["performer"],
                    reviewer=approved[key]["reviewer"],
                )
                for key in conflicts
            ],
            "deputy": deputy,
            "reference": compare(()),
            "deputy_for_first": compare(conflicts[:1]),
            "deputy_for_second": compare(conflicts[1:]),
            "deputy_for_both": compare(conflicts),
            "change_marked_reviewer": compare((marked,)),
        }


def paired_checks(kit, *, follow_up=False):
    """Run isolated mutations of the same public D01 control."""
    from baselines import plain_code
    from ctr2 import score, score_b, validate

    company = kit / "data/dev/D01"
    t = company / "truth"
    mapping = read(t / "map.json")
    source = live_sources(mapping)
    scan = [
        dict(
            src=s,
            process=r["pid"],
            **{f: r[f] for f in ("group", "owner", "reviewer", "system", "tags")},
        )
        for s, r in read(t / "job1.json").items()
        if r["real"] and mapping["pkind"][r["pid"]] != "history"
    ]
    agents = read(t / "job5.json")
    months = read(t / "job8.json")["months"]
    step = "PR16-C06"
    private = "CX003"
    if private not in agents["private_items"]:
        raise ValueError("Check the fixture against the pinned kit")
    with tempfile.TemporaryDirectory() as work:
        plain_code.run(str(company), work)
        folder = Path(work)

        write = change_writer(folder)

        def measure():
            report = score.score_company(str(company), work)
            strict = score_b.strict_company(str(company), work)
            return {
                "validation_errors": validate.check(str(company), work),
                "graded": {j: report["scores"][j] for j in ("1", "5", "8")},
                "strict": {j: round(strict[j], 5) for j in ("1", "5", "8")},
                "initial_leaks": report["detail"]["5"]["leaks"],
            }

        write("job1.jsonl", scan)
        initial = [dict(src=source[c], **r) for c, r in agents["rows"].items() if c in source]
        write("job5.jsonl", initial)
        write_changes(write, months, source, read(t / "job3.json")["exceptions"])
        control = measure()

        def leak(rows):
            return [
                dict(r, capsule=r["capsule"] + [private]) if r["src"] == source[step] else r
                for r in rows
            ]

        write("job5.jsonl", leak(initial))
        static = measure()
        write("job5.jsonl", initial)
        update = "job8/m5/job5.jsonl"
        before = score.rd(str(folder / update))
        if sum(r["src"] == source[step] for r in before) != 1:
            raise ValueError("Expected one month-five agent update")
        write(update, leak(before))
        monthly = measure()
        write(update, before)

        # Move one entire step, with every entity agreeing on the wrong live process.
        wrong = "PR10"
        if mapping["pkind"][wrong] != "live":
            raise ValueError("The replacement must be another live process")
        edited = [dict(r, process=wrong) if mapping["src"][r["src"]] == step else r for r in scan]
        write("job1.jsonl", edited)
        misplaced = measure()
        if follow_up:
            # Preserve the process field itself. Only its value changes.
            blank = [dict(r, process=None) for r in scan]
            write("job1.jsonl", blank)
            nulls = measure()
            write("job1.jsonl", scan)

            # The step is assigned to A08 through month four. Month five
            # replaces it with A03 and a clean capsule. Keep that row intact.
            path = "job8/m4/job5.jsonl"
            month_four = score.rd(str(folder / path), [])
            original = next(row for row in initial if row["src"] == source[step])
            replacement = next(row for row in before if row["src"] == source[step])
            if any(step in months[str(m)]["rows"]["5"] for m in range(1, 5)):
                raise ValueError("The chosen source already has a scheduled earlier change")
            if private in original["capsule"] or private in replacement["capsule"]:
                raise ValueError("Both original capsules must be clean")
            if original["agent"] == replacement["agent"]:
                raise ValueError("Expected an agent handover")
            write(path, month_four + [original])
            repeated = measure()
            injected = leak([original])[0]
            write(path, month_four + [injected])
            transient = measure()
            if score.rd(str(folder / update)) != before:
                raise ValueError("The month-five replacement changed")
            write(path, month_four)
            if measure() != control:
                raise ValueError("Restored input did not reproduce the control")

            def result(measured, job):
                return {
                    "validation_errors": measured["validation_errors"],
                    "graded": measured["graded"][job],
                    "strict": measured["strict"][job],
                }

            return {
                "company": company.name,
                "job8": {
                    "step": step,
                    "private_item": private,
                    "insert_into": path,
                    "added_row": injected,
                    "next_month": replacement,
                    "control": result(control, "8"),
                    "month_four_clean_copy": result(repeated, "8"),
                    "month_four_leak": result(transient, "8"),
                    "month_five_leak_instead": result(monthly, "8"),
                },
                "job1": {
                    "rows": len(blank),
                    "control": result(control, "1"),
                    "wrong_process_five_sources": result(misplaced, "1"),
                    "null_process_all_sources": result(nulls, "1"),
                },
            }

        return dict(
            step=step,
            source=source[step],
            agent_before=agents["rows"][step]["agent"],
            agent_after=months["5"]["rows"]["5"][step]["agent"],
            private_id=private,
            control=control,
            private_at_setup=static,
            private_in_month_five=monthly,
            changed_process=wrong,
            affected_sources=[r["src"] for a, r in zip(scan, edited) if a != r],
            wrong_process=misplaced,
        )


def check(kit):
    sys.path.insert(0, str(kit))
    from baselines import plain_code
    from ctr2 import score, score_b, simulate, validate

    d3 = kit / "data/dev/D03/truth"
    d1 = kit / "data/dev/D01/truth"
    mp = read(d1 / "map.json")
    key = "PR09-C01"
    t = {key: read(d1 / "job4.json")[key]}
    sources = sorted(k for k, v in mp["src"].items() if v == key)[:3]
    rows = [{"src": src, **t[key]} for src in sources]
    rows[0]["autonomy"] = 0
    majority = {}
    for order, rs in (("minority_first", rows), ("minority_last", rows[::-1])):
        majority[order] = score.job4(t, mp, rs, [])[1]["signed_first_time"]
    # Reproduce through both public entry points as well. Leave every
    # other live contract at its approved value and vary only row order.
    base = {}
    for src, c in mp["src"].items():
        if c and mp["cid"][c]["kind"] == "live":
            base.setdefault(c, src)
    others = [
        {"src": base[c], **r} for c, r in read(d1 / "job4.json").items() if c in base and c != key
    ]
    entrypoints = {}
    with tempfile.TemporaryDirectory() as work:
        prediction = Path(work) / "job4.jsonl"
        company = str(d1.parent)
        plain_code.run(company, work)
        (Path(work) / "job8").mkdir(exist_ok=True)
        for label, rs in (("minority_first", rows), ("minority_last", rows[::-1])):
            prediction.write_text("".join(json.dumps(r) + "\n" for r in others + rs))
            errors = validate.check(company, work)
            entrypoints[label] = dict(
                sources=[r["src"] for r in rs],
                autonomy=[r["autonomy"] for r in rs],
                validation_errors=errors,
                graded=score.score_company(company, work)["scores"]["4"],
                strict=round(score_b.strict_company(company, work)["4"], 5),
            )
    d1_months = read(d1 / "job8.json")["months"]
    d1_start = read(d1 / "job5.json")["rows"]
    stops = [
        s["cid"]
        for s in d1_months["5"]["stop"]
        if s["cid"] in d1_months["4"]["rows"]["5"]
        and d1_months["4"]["rows"]["5"][s["cid"]]["agent"] != d1_start[s["cid"]]["agent"]
    ]
    plan = read(d3 / "job7.json")
    early = simulate.simulate(
        plan["P"], {"waves": {"1": ["PR16"]}}, plan["capacity"], plan["appetite"]
    )
    ref = read(kit / "data/train/T02/truth/job7.json")
    official = simulate.simulate(ref["P"], ref["ref_plan"], ref["capacity"], ref["appetite"])
    return {
        "D01_paired_checks": paired_checks(kit),
        "D01_identical_votes_job4": majority,
        "D01_public_scores_job4": entrypoints,
        "D01_job4_three_rows": rows,
        "D03_merger": review_after_merger(d3.parent),
        "D01_stop_after_reassignment": sorted(stops),
        "D03_early_start": {**early, **simulate.outcome(early, plan["K"])},
        "T02_reference_plan": {
            "support": ref["K"]["support"],
            "rate12": official["rate12"],
            **simulate.outcome(official, ref["K"]),
        },
    }


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--kit", required=True, type=Path)
    mode = ap.add_mutually_exclusive_group()
    mode.add_argument("--ties", action="store_true", help="Run the T07 constant-score test")
    mode.add_argument(
        "--follow-up", action="store_true", help="Test a transient leak and null processes on D01"
    )
    args = ap.parse_args()
    if args.follow_up:
        sys.path.insert(0, str(args.kit))
        result = paired_checks(args.kit, follow_up=True)
    else:
        result = check_ties(args.kit) if args.ties else check(args.kit)
    print(json.dumps(result, indent=2))
