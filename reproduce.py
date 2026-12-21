"""Read-only reproductions on public training and dev fixtures. Never imported by the model."""

import argparse
import json
import sys
import tempfile
from pathlib import Path


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def check(kit):
    sys.path.insert(0, str(kit))
    from baselines import plain_code
    from ctr2 import score, score_b, simulate, validate

    d3 = kit / "data/dev/D03/truth"
    after = read(d3 / "job8.json")["months"]["1"]["rows"]["4"]
    conflicts = {}
    for key in ("PR38-C07", "PR41-C09"):
        row = after[key]
        independent = {**row, "reviewer": "D3-R4"}
        conflicts[key] = {
            "performer": row["performer"],
            "reviewer": row["reviewer"],
            "accepted_as_is": score.eq8("4", row, row),
            "accepted_with_deputy": score.eq8("4", independent, row),
        }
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
        "D01_identical_votes_job4": majority,
        "D01_public_scores_job4": entrypoints,
        "D01_job4_three_rows": rows,
        "D03_new_reviewers": conflicts,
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
    print(json.dumps(check(ap.parse_args().kit), indent=2))
