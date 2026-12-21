"""Run one arm on a single company or directory of companies."""

import argparse
import time
from pathlib import Path

from shift.data import dump, load, ARMS
from shift.predict import Prediction


def predict(data, out, model, arm):
    times = {}
    single = (data / "company.json").exists()
    paths = [data] if single else sorted(x for x in data.iterdir() if x.is_dir())
    if not paths:
        raise ValueError(f"No companies in {data}")
    for path in paths:
        t = time.perf_counter()
        pred = Prediction(path, model, arm)
        pred.write(out if single else out / path.name)
        del pred
        times[path.name] = round(time.perf_counter() - t, 6)
    return times


if __name__ == "__main__":
    import gc

    # Whole company records are short-lived and released together. Avoid
    # tracing each partially built company hundreds of times in the CLI.
    gc.set_threshold(100_000)
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--model", type=Path, default=Path(__file__).with_name("model.json"))
    ap.add_argument("--arm", choices=ARMS, default="full")
    ap.add_argument("--timings", type=Path, help="Optional per-company wall-clock measurements")
    args = ap.parse_args()
    times = predict(
        args.data, args.out, None if args.arm == "untrained" else load(args.model), args.arm
    )
    if args.timings:
        dump(args.timings, times)
    print(f"{len(times)} companies. Mean {sum(times.values())/len(times):.4f} s/company.")
