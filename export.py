"""Generate all Round A submissions. Every arm starts a fresh local interpreter."""

from __future__ import annotations

import argparse
import hashlib
import os
import platform
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from shift.data import ARMS, dump, load

ROOT = Path(__file__).resolve().parent
RUNS = tuple(f"runs/{i}" for i in range(1, 6))
FOLDERS = (*ARMS, *RUNS)


def generate(data, out, model):
    companies = sorted(p.name for p in data.iterdir() if (p / "company.json").is_file())
    if not companies:
        raise ValueError("Expected a directory of company directories")
    sub = out / "submission"
    if (out / "cost.json").exists() or (sub.exists() and any(sub.iterdir())):
        raise FileExistsError("Use a fresh output directory to avoid mixing two releases")
    out.mkdir(parents=True, exist_ok=True)
    records, wall = {}, {}
    with tempfile.TemporaryDirectory(dir=out) as d:
        stage = Path(d)
        for i, folder in enumerate(FOLDERS, 1):
            arm = "full" if folder in RUNS else folder
            args = [
                sys.executable,
                "-B",
                str(ROOT / "run.py"),
                "--data",
                str(data),
                "--arm",
                arm,
                "--out",
                str(stage / "submission" / folder),
                "--timings",
                str(stage / "elapsed.json"),
                "--model",
                str(model),
            ]
            print(f"[{i:2d}/{len(FOLDERS)}] {folder}", flush=True)
            start = time.perf_counter()
            subprocess.run(args, check=True, env={**os.environ, "PYTHONHASHSEED": str(i)})
            wall[folder] = round(time.perf_counter() - start, 6)
            timing = load(stage / "elapsed.json")
            if sorted(timing) != companies:
                raise RuntimeError(f"Incomplete run for {folder}")
            records[folder] = timing
        cost = dict(
            model_sha256=hashlib.sha256(model.read_bytes()).hexdigest(),
            tokens_in=0,
            tokens_out=0,
            gpu_used="None (CPU only)",
            training_gpu_hours=0,
            seconds_per_company=round(wall["full"] / len(companies), 6),
            companies=len(companies),
            device=platform.machine(),
            os=platform.system(),
            python=platform.python_version(),
            gpu_hours_inference=0,
            note=(
                "Local measurements. The full batch includes interpreter startup, model load, "
                "company parsing, decisions and output writes. The breakdown excludes startup. "
                "No language model or tokenizer is invoked. Operating simulator tokens are separate. "
                "The organiser measures official time and cost."
            ),
            batch_seconds=wall,
            company_seconds=records,
        )
        dump(stage / "cost.json", cost)
        (stage / "submission").replace(sub)
        (stage / "cost.json").replace(out / "cost.json")


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument(
        "--data", type=Path, required=True, help="Extracted kit's data/round_a directory"
    )
    ap.add_argument(
        "--out", type=Path, required=True, help="Destination for submission/ and cost.json"
    )
    ap.add_argument("--model", type=Path, default=ROOT / "model.json")
    args = ap.parse_args()
    generate(args.data.resolve(), args.out.resolve(), args.model.resolve())
