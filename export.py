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

from run import worker_count
from shift.data import ARMS, dump, load

ROOT = Path(__file__).resolve().parent
RUNS = tuple(f"runs/{i}" for i in range(1, 6))
FOLDERS = (*ARMS, *RUNS)


def contents(directory):
    return {
        f.relative_to(directory): hashlib.sha256(f.read_bytes()).digest()
        for f in directory.rglob("*")
        if f.is_file()
    }


def generate(data, out, model, workers=6):
    companies = sorted(p.name for p in data.iterdir() if (p / "company.json").is_file())
    if not companies:
        raise ValueError("Expected a directory of company directories")
    workers = worker_count(len(companies), workers)
    sub = out / "submission"
    if (out / "cost.json").exists() or (sub.exists() and any(sub.iterdir())):
        raise FileExistsError("Use a fresh output directory to avoid mixing two releases")
    out.mkdir(parents=True, exist_ok=True)
    records, wall = {}, {}
    with tempfile.TemporaryDirectory(dir=out) as d:
        stage = Path(d)

        def measure(arm, target, limit, seed):
            cmd = [
                sys.executable,
                "-B",
                str(ROOT / "run.py"),
                "--data",
                str(data),
                "--arm",
                arm,
                "--out",
                str(target),
                "--workers",
                str(limit),
                "--timings",
                str(stage / "elapsed.json"),
                "--model",
                str(model),
            ]
            start = time.perf_counter()
            subprocess.run(cmd, check=True, env={**os.environ, "PYTHONHASHSEED": str(seed)})
            seconds = round(time.perf_counter() - start, 6)
            timing = load(stage / "elapsed.json")
            if sorted(timing) != companies:
                raise RuntimeError(f"Incomplete run for {arm}")
            return seconds, timing

        for i, folder in enumerate(FOLDERS, 1):
            arm = "full" if folder in RUNS else folder
            print(f"[{i:2d}/{len(FOLDERS)}] {folder}", flush=True)
            wall[folder], records[folder] = measure(arm, stage / "submission" / folder, workers, i)

        print("Checking full predictions with one CPU worker", flush=True)
        serial, _ = measure("full", stage / "serial", 1, len(FOLDERS) + 1)
        if contents(stage / "serial") != contents(stage / "submission/full"):
            raise RuntimeError("Serial and parallel predictions differ")
        cost = dict(
            model_sha256=hashlib.sha256(model.read_bytes()).hexdigest(),
            tokens_in=0,
            tokens_out=0,
            gpu_used="None (CPU only)",
            training_gpu_hours=0,
            seconds_per_company=round(wall["full"] / len(companies), 6),
            cpu_workers=workers,
            serial_batch_seconds=serial,
            serial_seconds_per_company=round(serial / len(companies), 6),
            serial_matches_full=True,
            companies=len(companies),
            device=platform.machine(),
            os=platform.system(),
            python=platform.python_version(),
            gpu_hours_inference=0,
            note=(
                "Local wall time includes interpreter and worker startup, model load, "
                "company parsing, decisions and output writes. Seconds per company divides "
                "batch time by company count. Individual worker timings exclude startup and "
                "overlap across companies. A separate serial pass checks every full prediction. "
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
    ap.add_argument(
        "--workers", type=int, default=6, help="CPU worker limit for independent companies"
    )
    args = ap.parse_args()
    generate(args.data.resolve(), args.out.resolve(), args.model.resolve(), args.workers)
