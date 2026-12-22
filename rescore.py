"""Score a single practice run with two untouched copies of the Round A scorers."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import zipfile

from audit import fingerprint
from rebuild import ROOT, unpack
from shift.data import dump, load

ORIGINAL = "c9a576d135c4ea48e82fe712933d6f821674a536"
ORIGINAL_CODE = "29e66bacc55a893cb25965966d87afb635f63c204c37d9a291c525a4ce4142dc"


def run(cwd, *args):
    # A fresh interpreter per call keeps the two identically named packages separate.
    env = {**os.environ, "PYTHONDONTWRITEBYTECODE": "1"}
    env.pop("PYTHONPATH", None)
    env.pop("ROUND_A_KIT", None)
    return subprocess.run(
        [sys.executable, "-B", "-S", *map(str, args)],
        cwd=cwd,
        check=True,
        env=env,
        stdout=subprocess.PIPE,
        text=True,
    ).stdout


def compare_code(archive, corrected, original):
    if hashlib.sha256(archive.read_bytes()).hexdigest() != ORIGINAL_CODE:
        raise ValueError(f"Use the original kit_code.zip at {ORIGINAL}")
    with zipfile.ZipFile(archive) as z:
        z.extractall(original)

    def contents(root):
        return {
            p.relative_to(root).as_posix(): p.read_bytes()
            for p in root.rglob("*")
            if p.is_file() and "data" not in p.relative_to(root).parts
        }

    left, right = contents(original), contents(corrected)
    changed = sorted(k for k in left.keys() | right.keys() if left.get(k) != right.get(k))
    if changed != ["ctr2/score.py", "ctr2/score_b.py"]:
        raise ValueError(f"Unexpected differences in the kit code: {changed}")
    return changed


def measure(code, data, predictions, outputs):
    rows = []
    for name in ("score", "score_b"):
        target = outputs / f"{code.name}-{name}.json"
        run(code, "-m", f"ctr2.{name}", "--set", data, "--subs", predictions, "--json", target)
        rows.append(load(target))
    graded, strict = rows
    return {
        "out_of_90": graded["total_out_of_90"],
        "graded": {j: d["score"] for j, d in graded["jobs"].items()},
        "strict": strict,
        "company_job8": {c["company"]: c["scores"]["8"] for c in graded["companies"]},
        "operations": graded["operations"]["entry"],
    }


def compare(kit, original_code):
    with tempfile.TemporaryDirectory() as work:
        root = Path(work)
        original, corrected = root / "original", root / "corrected"
        unpack(kit, corrected)
        changed = compare_code(original_code, corrected, original)
        data = corrected / "data/dev"
        inputs, predictions = root / "inputs", root / "predictions"
        shutil.copytree(data, inputs, ignore=shutil.ignore_patterns("truth"))
        run(ROOT, "run.py", "--data", inputs, "--out", predictions, "--workers", "1")
        digest = fingerprint(predictions)
        scores = {}
        for code in (original, corrected):
            scores[code.name] = measure(code, data, predictions, root)
            if fingerprint(predictions) != digest:
                raise ValueError("A scorer changed the practice files")
        current = load(ROOT / "reports/dev.json")["full"]
        for field in ("graded", "strict", "operations", "out_of_90"):
            if scores["corrected"][field] != current[field]:
                raise ValueError(f"Corrected {field} differs from the published practice report")
        return {
            "original_commit": ORIGINAL,
            "corrected_commit": load(ROOT / "run.json")["kit_commit"],
            "changed_kit_files": changed,
            "model_sha256": hashlib.sha256((ROOT / "model.json").read_bytes()).hexdigest(),
            "practice_files": sum(p.is_file() for p in predictions.rglob("*")),
            "practice_sha256": digest,
            "submission_sha256": fingerprint(ROOT / "submission"),
            **scores,
        }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--kit", required=True, type=Path, help="Corrected Round A archive directory"
    )
    parser.add_argument("--original-code", required=True, type=Path, help="Original kit_code.zip")
    parser.add_argument("--out", type=Path, help="Optional JSON destination")
    parser.add_argument("--check", action="store_true", help="Compare with the published rescore")
    args = parser.parse_args()
    result = compare(args.kit, args.original_code)
    if args.check and result != load(ROOT / "reports/rescore.json"):
        raise ValueError("Results differ from the published rescore")
    if args.out:
        dump(args.out, result)
    print(json.dumps(result, indent=2))
