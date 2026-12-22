"""Generate the three interactive examples from public practice inputs and measured results.

Only this offline illustration selects named cases. The inference package never
imports it. None of the comparison predictions receives the answer directory.
"""

from __future__ import annotations

import argparse
from itertools import combinations
from pathlib import Path
from tempfile import TemporaryDirectory

from shift.data import Company, dump, load
from shift.predict import Prediction
from shift.staff import PROFILES, Personnel, Staff
from shift.review import independent

HISTORY = ("RQ07", "RQ02", "RQ08")
REQUEST = "RQ28"
DRAFT = "DR041"


def require(condition, message):
    if not condition:
        raise ValueError(f"Walkthrough example changed. {message}")


def link_inputs(source, root):
    root.mkdir(parents=True)
    for p in source.iterdir():
        if p.name not in ("truth", "context"):
            (root / p.name).symlink_to(p.resolve(), target_is_directory=p.is_dir())
    folder = root / "context/approver"
    folder.mkdir(parents=True)
    (root / "context/human").symlink_to(
        (source / "context/human").resolve(), target_is_directory=True
    )
    for j in range(1, 6):
        dump(folder / f"approved_job{j}.jsonl", [])
    for filename in ("corrections", "sponsor_history"):
        dump(folder / f"{filename}.jsonl", [])
    return folder


def staffing(source, model, full):
    co = Company(source)
    people = Personnel(co)
    staff = Staff(people, model)
    q = co.requests[REQUEST]
    dept = q["dept"]
    history = {a["rid"]: a for a in co.approved[6] if co.requests[a["rid"]]["dept"] == dept}
    require(set(history) == set(HISTORY), "History is no longer exhaustive for this department.")
    evidence = {}
    for rid in HISTORY:
        options = staff.predict(co.requests[rid], PROFILES)
        record = history[rid]
        fields = ("performers", "reviewer", "escalate", "consult")
        evidence[rid] = dict(
            task=co.requests[rid]["family"],
            matches=[p for p, t in options.items() if all(t[k] == record[k] for k in fields)],
            consultation=record["consult"],
            escalated=record["escalate"],
            size=len(record["performers"]),
        )
    people_before = people.candidates(q)[0]
    target = next(r for r in co.events(1) if r["type"] == "hr" and "clearance" in r["text"])
    removed = people.find_name(target["text"])
    cases, used = {}, set()
    with TemporaryDirectory() as work:
        masked = Path(work) / source.name
        folder = link_inputs(source, masked)
        for n in range(len(history) + 1):
            for subset in combinations(HISTORY, n):
                dump(folder / "approved_job6.jsonl", [history[r] for r in subset])
                replay = Prediction(masked, model)
                start = replay.jobs[6][REQUEST]
                end = replay.months[1][0][6][REQUEST]
                old, new = set(start["performers"]), set(end["performers"])
                require(
                    removed in old - new, "The clearance change no longer displaces a performer."
                )
                used.update(old | new)
                # Reconstruct the initial policy from the masked input. The six-month
                # prediction may already have processed a later change of approver.
                profiles = Staff(Personnel(Company(masked)), model).profiles[dept]
                require(
                    profiles
                    == [k for k in PROFILES if all(k in evidence[r]["matches"] for r in subset)],
                    "Competing policies changed.",
                )
                retain = sorted(old & new)
                exit_ids = [removed] + sorted((old - new) - {removed})
                # Pair only for displaying changes in the unordered sets.
                cases["+".join(subset) or "none"] = dict(
                    profiles=profiles,
                    retained=retain,
                    off=exit_ids,
                    joining=sorted(new - old),
                    consult=[start["consult"], end["consult"]],
                    training=[len(start["upskill"]), len(end["upskill"])],
                )
                if n in (0, len(history)):
                    reference = full if n else Prediction(masked, model, "on")
                    require(
                        start == reference.jobs[6][REQUEST]
                        and end == reference.months[1][0][6][REQUEST],
                        "Endpoint differs from the submitted model.",
                    )
    people.people[removed] = dict(people.people[removed], clearance=0)
    eligible = people.candidates(q)[0]
    require(set(people_before) - set(eligible) == {removed}, "Different eligibility impact.")
    require(people.gate(q, removed) == "clearance", "A different gate triggered.")
    # Reference comparisons happen only after producing all eight predictions.
    expected = load(source / "truth/job6.json")["rows"][REQUEST]
    first = load(source / "truth/job8.json")["months"]["1"]["rows"]["6"][REQUEST]
    require(
        full.jobs[6][REQUEST] == expected and full.months[1][0][6][REQUEST] == first,
        "Full example disagrees with public key.",
    )
    for case in cases.values():
        case["matches"] = (
            sorted(case["retained"] + case["joining"]) == first["performers"]
            and case["consult"][1] == first["consult"]
        )
    return dict(
        request=REQUEST,
        department=co.depts[dept]["name"],
        work={
            k: q[k] for k in ("family", "level", "hours", "n", "weeks", "clearance_min", "evidence")
        },
        eligible=[len(people_before), len(eligible)],
        withdrawn=removed,
        staff={
            k: dict(
                name=co.people[k]["name"],
                entity=co.people[k]["entity"],
                goal=co.human[k]["development_goal"],
                level=co.people[k]["skills"][q["family"]]["level"],
            )
            for k in sorted(used)
        },
        history=evidence,
        scenarios=cases,
    )


def comparison(source, model, full):
    draft = next(d for d in full.co.drafts if d["did"] == DRAFT)
    proposals = [dict(draft, value=k) for k in draft["key"]]
    result, trace = independent(source, model, drafts=proposals)
    choices = [r["corrected"] or d["value"] for r, d in zip(result, proposals)]
    answers = load(source / "truth/planted.json")[DRAFT]
    choice = answers["corrected"] or draft["value"]
    require(
        choices == [choice, choice] and trace[DRAFT]["known_sponsor_decided"],
        "Tie-break no longer applies.",
    )
    options = []
    for src in draft["key"]:
        x = full.scan.mapping[src]
        scores = full.reviewer.intervals(x)
        options.append(
            dict(
                source=src,
                department=full.co.depts[x.proc_dept]["name"],
                scores=[round(value, 7) for value, error in scores],
            )
        )
    require([len(s["scores"]) for s in options] == [1, 4], "Profiles changed.")
    return dict(
        draft=DRAFT,
        options=options,
        names=list(model["sponsors"]),
        winner=choice,
        verdicts=[r["verdict"] for r in result],
        **trace[DRAFT],
    )


def study(kit, model, reports):
    p = kit / "data/dev/D01"
    full = Prediction(p, model)
    paired = load(reports / "reproduction.json")["D01_paired_checks"]
    follow_up = load(reports / "follow_up.json")["job8"]
    if (
        follow_up["step"] != paired["step"]
        or follow_up["added_row"]["src"] != paired["source"]
        or follow_up["private_item"] != paired["private_id"]
        or follow_up["added_row"]["agent"] != paired["agent_before"]
        or follow_up["next_month"]["agent"] != paired["agent_after"]
    ):
        raise ValueError("The two privacy tests must use the same assignment")
    leak = {}
    for name, job in (("control", 8), ("private_at_setup", 5), ("private_in_month_five", 8)):
        row = paired[name]
        leak[name] = {k: row[k][str(job)] for k in ("graded", "strict")}
    for key in ("graded", "strict"):
        if (
            follow_up["month_five_leak_instead"][key] != leak["private_in_month_five"][key]
            or follow_up["month_four_clean_copy"][key] != leak["control"][key]
        ):
            raise ValueError("The privacy comparisons do not share the same controls")
    leak["private_in_month_four"] = {
        key: follow_up["month_four_leak"][key] for key in ("graded", "strict")
    }
    metrics = load(reports / "dev.json")
    return dict(
        company=full.co.meta["name"],
        id=p.name,
        staffing=staffing(p, model, full),
        comparison=comparison(p, model, full),
        privacy=dict(
            source=paired["source"],
            before=paired["agent_before"],
            after=paired["agent_after"],
            item=paired["private_id"],
            scores=leak,
        ),
        review=metrics["review"]["total"],
        score=metrics["full"]["out_of_90"],
    )


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--kit", type=Path, required=True)
    ap.add_argument("--model", type=Path, default=Path(__file__).with_name("model.json"))
    ap.add_argument("--reports", type=Path, default=Path(__file__).parent / "reports")
    args = ap.parse_args()
    dump(args.reports / "walkthrough.json", study(args.kit, load(args.model), args.reports))
