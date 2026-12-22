"""Run Second Look on one company or a directory of companies without a submitted plan."""

import argparse
from pathlib import Path

from shift.data import ARMS, dump, load, rows
from shift.review import independent


def review(data, out, model, arm="full", drafts=None, explain=False):
    single = (data / "company.json").is_file()
    paths = (
        [data] if single else sorted(x for x in data.iterdir() if (x / "company.json").is_file())
    )
    if not paths:
        raise ValueError(f"No companies in {data}")
    if not single and drafts is not None:
        raise ValueError("An alternative draft file needs a single company.")
    count = returned = 0
    for p in paths:
        target = out if single else out / p.name
        evidence = [] if explain else None
        verdicts, trace = independent(p, model, arm, drafts, evidence)
        if len({r["did"] for r in verdicts}) != len(verdicts):
            raise ValueError(f"Duplicate draft identifier in {p.name}")
        dump(target / "planted.jsonl", verdicts)
        if explain:
            dump(target / "comparisons.json", trace)
            dump(target / "evidence.jsonl", evidence)
        count += len(verdicts)
        returned += sum(r["verdict"] == "send_back" for r in verdicts)
    return count, returned


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument(
        "--data", "--company", required=True, type=Path, help="A company or set of companies"
    )
    ap.add_argument(
        "--out", required=True, type=Path, help="Destination directory outside the submission"
    )
    ap.add_argument(
        "--drafts", type=Path, help="Optional replacement proposals for a single company"
    )
    ap.add_argument("--arm", choices=ARMS, default="full")
    ap.add_argument("--model", default=Path(__file__).with_name("model.json"), type=Path)
    ap.add_argument(
        "--explain", action="store_true", help="Save the evidence and priority comparisons"
    )
    args = ap.parse_args()
    count, returned = review(
        args.data,
        args.out,
        None if args.arm == "untrained" else load(args.model),
        args.arm,
        rows(args.drafts) if args.drafts else None,
        args.explain,
    )
    print(f"{count} verdicts, {returned} returned.")
