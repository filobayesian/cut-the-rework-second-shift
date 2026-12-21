"""Run one arm on a single company or directory of companies."""

import argparse
import gc
import os
import time
from pathlib import Path

from shift.data import dump, load, ARMS
from shift.predict import Prediction


def worker_count(size, limit=6):
    """Keep the CLI within the available CPUs and avoid idle workers."""
    if limit < 1:
        raise ValueError("The worker limit must be positive")
    available = getattr(os, "process_cpu_count", os.cpu_count)() or 1
    if hasattr(os, "sched_getaffinity"):
        available = min(available, len(os.sched_getaffinity(0)))
    return max(1, min(available, limit, size))


def _company(task):
    path, target, model, arm = task
    t = time.perf_counter()
    pred = Prediction(path, model, arm)
    pred.write(target)
    del pred
    return path.name, round(time.perf_counter() - t, 6)


def predict(data, out, model, arm, workers=1):
    single = (data / "company.json").exists()
    paths = [data] if single else sorted(x for x in data.iterdir() if x.is_dir())
    if not paths:
        raise ValueError(f"No companies in {data}")
    jobs = [(p, out if single else out / p.name, model, arm) for p in paths]
    n = worker_count(len(paths), workers)
    if n == 1:
        return dict(map(_company, jobs))
    # Only independent companies can run concurrently. All jobs and months
    # of one company stay in one process, with a private copy of the model.
    from concurrent.futures import ProcessPoolExecutor
    from multiprocessing import get_context

    with ProcessPoolExecutor(
        max_workers=n,
        mp_context=get_context("spawn"),
        initializer=gc.set_threshold,
        initargs=(100_000,),
    ) as pool:
        return dict(pool.map(_company, jobs))


if __name__ == "__main__":
    # Whole company records are short-lived and released together. Avoid
    # tracing each partially built company hundreds of times in the CLI.
    gc.set_threshold(100_000)
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--model", type=Path, default=Path(__file__).with_name("model.json"))
    ap.add_argument("--arm", choices=ARMS, default="full")
    ap.add_argument("--timings", type=Path, help="Optional per-company wall-clock measurements")
    ap.add_argument(
        "--workers", type=int, default=6, help="CPU worker limit. Use 1 for serial runs."
    )
    args = ap.parse_args()
    if args.workers < 1:
        ap.error("--workers must be positive")
    start = time.perf_counter()
    times = predict(
        args.data,
        args.out,
        None if args.arm == "untrained" else load(args.model),
        args.arm,
        args.workers,
    )
    if args.timings:
        dump(args.timings, times)
    elapsed = time.perf_counter() - start
    print(
        f"{len(times)} companies. {worker_count(len(times), args.workers)} CPU worker(s). "
        f"{elapsed:.4f} s elapsed. Mean time inside worker {sum(times.values())/len(times):.4f} s."
    )
