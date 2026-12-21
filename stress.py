"""An out-of-vocabulary test on practice companies, entirely offline."""

from __future__ import annotations

import argparse
import random
import sys
import tempfile
from collections import defaultdict
from pathlib import Path

from shift.data import dump, load, rows
from shift.predict import Prediction


def one_per_group(entries, rng):
    choices = defaultdict(list)
    for word, label in sorted(entries.items()):
        choices[label].append(word)
    return {rng.choice(terms): label for label, terms in choices.items()}


def mask(model, seed):
    """Keep one base form per action and one seed per object and instruction function."""
    rng = random.Random(seed)
    vocab = model["vocab"]
    acts = {k: v for k, v in vocab["act"].items() if not k.partition(" ")[0].endswith("ing")}
    new = dict(vocab, act=one_per_group(acts, rng), obj=one_per_group(vocab["obj"], rng))
    return dict(model, vocab=new, instructions=one_per_group(model["instructions"], rng))


def scramble(p, target, rng):
    """Strip truth. Rename all nine schema-specific fields and shuffle the keys."""
    (target / "logs").mkdir(parents=True, exist_ok=True)
    for f in p.iterdir():
        if f.name not in ("logs", "truth"):
            (target / f.name).symlink_to(f.resolve(), target_is_directory=f.is_dir())
    for f in sorted((p / "logs").glob("*.jsonl")):
        data = rows(f)
        if data:
            order = list(data[0])
            rng.shuffle(order)
            new = {k: k if k in ("entity", "process") else f"x{i}" for i, k in enumerate(order)}
            data = [{new[k]: r[k] for k in order} for r in data]
        dump(target / "logs" / f.name, data)


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--kit", type=Path, required=True)
    ap.add_argument("--model", type=Path, default=Path(__file__).with_name("model.json"))
    ap.add_argument("--out", type=Path, default=Path("reports/stress.json"))
    ap.add_argument("--seeds", type=int, default=5)
    args = ap.parse_args()
    kit = args.kit.resolve()
    sys.path.insert(0, str(kit))
    from benchmark import summary
    from ctr2 import validate

    original = load(args.model)
    data = kit / "data/dev"
    result = []
    with tempfile.TemporaryDirectory() as work:
        for i in range(args.seeds):
            root = Path(work) / str(i)
            rng = random.Random(i)
            model = mask(original, i)
            for co in sorted(p for p in data.iterdir() if p.is_dir()):
                target = root / "input" / co.name
                out = root / "output" / co.name
                scramble(co, target, rng)
                Prediction(target, model).write(out)
                issues = validate.check(str(target), str(out))
                if issues:
                    raise ValueError(issues)
            measured = summary(data, root / "output")
            result.append(dict(seed=i, **measured))
            print(i, measured["out_of_90"], measured["graded"], flush=True)
    dump(
        args.out,
        dict(
            remaining_seeds={"action": 18, "object": 20, "instruction": 3},
            description="One seed per class. Opaque system fields in random order. Public dev only.",
            results=result,
        ),
    )


if __name__ == "__main__":
    main()
