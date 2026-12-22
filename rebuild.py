"""Rebuild every measured result from the kit archives in a clean local directory."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import zipfile

from audit import fingerprint
from shift.data import dump, load

ROOT = Path(__file__).resolve().parent


def unpack(kit, target):
    files = []
    for line in (ROOT / "kit.sha256").read_text().splitlines():
        expected, name = line.split()
        path = kit / name
        if hashlib.sha256(path.read_bytes()).hexdigest() != expected:
            raise ValueError(f"{name} is different from the pinned kit. Check the revision.")
        files.append(path)
    for path in files:
        with zipfile.ZipFile(path) as archive:
            archive.extractall(target)
    if (target / "baselines/train_vocab.json").read_bytes() != (
        ROOT / "vocabulary.json"
    ).read_bytes():
        raise ValueError("Vocabulary differs from the original public kit")
    print("Verified and unpacked", len(files), "archives.", flush=True)


def render_report(directory, page="scorecard"):
    """Insert a fresh public measurement or replay into an offline page."""
    html = (ROOT / "reports" / f"{page}.html").read_text(encoding="utf-8")
    start = '<script type="application/json" id="data">'
    head, tail = html.split(start, 1)
    _, body = tail.split("</script>", 1)
    results = (
        load(directory / "walkthrough.json")
        if page == "walkthrough"
        else dict(
            dev=load(directory / "dev.json"),
            original=load(ROOT / "reports/rescore.json")["original"],
            holdout=load(directory / "holdout.json")["out_of_90"],
            stress=[r["out_of_90"] for r in load(directory / "stress.json")["results"]],
        )
    )
    payload = json.dumps(results, separators=(",", ":")).replace("<", r"\u003c")
    return head + start + payload + "</script>" + body


def rebuild(kit, out, check=False):
    if out.exists() and any(out.iterdir()):
        raise FileExistsError("Choose an empty output directory for a fresh build")
    out.mkdir(parents=True, exist_ok=True)
    env = {**os.environ, "PYTHONDONTWRITEBYTECODE": "1"}
    env.pop("PYTHONPATH", None)

    def run(*args, capture=False):
        return subprocess.run(
            [sys.executable, *map(str, args)],
            cwd=ROOT,
            env=env,
            check=True,
            stdout=subprocess.PIPE if capture else None,
            text=True,
        ).stdout

    reports = out / "reports"
    model = out / "model.json"
    with tempfile.TemporaryDirectory() as work:
        source = Path(work) / "round-a"
        unpack(kit, source)
        env["ROUND_A_KIT"] = str(source)
        run("train.py", "--kit", source, "--out", model, "--report", reports / "training.json")
        if check and (ROOT / "model.json").read_bytes() != model.read_bytes():
            raise ValueError("Refitted model differs from release")
        run("-m", "unittest", "discover", "-s", "tests")
        run("benchmark.py", "--kit", source, "--model", model, "--out", reports)
        run("stress.py", "--kit", source, "--model", model, "--out", reports / "stress.json")
        dump(
            reports / "reproduction.json",
            json.loads(run("reproduce.py", "--kit", source, capture=True)),
        )
        dump(
            reports / "follow_up.json",
            json.loads(run("reproduce.py", "--kit", source, "--follow-up", capture=True)),
        )
        run("walkthrough.py", "--kit", source, "--model", model, "--reports", reports)
        run("export.py", "--data", source / "data/round_a", "--out", out, "--model", model)
        run(
            "audit.py",
            "--kit",
            source,
            "--root",
            out,
            "--model",
            model,
            "--replay",
            "--report",
            reports / "audit.json",
        )
    for page in ("scorecard", "walkthrough"):
        output = reports / f"{page}.html"
        output.write_text(render_report(reports, page), encoding="utf-8")
        if check and output.read_bytes() != (ROOT / "reports" / output.name).read_bytes():
            raise ValueError(f"{page} does not reflect the reports")
    if check:
        for report in (
            "dev",
            "holdout",
            "standalone",
            "stress",
            "reproduction",
            "follow_up",
            "audit",
            "walkthrough",
        ):
            file = Path("reports") / (report + ".json")
            if load(out / file) != load(ROOT / file):
                raise ValueError(f"Different report {report}")
        if fingerprint(out / "submission") != fingerprint(ROOT / "submission"):
            raise ValueError("Rebuilt submission differs from release")
        print(
            "Matched the model, both offline pages, eight deterministic reports and every submitted file."
        )
    print("Rebuilt", out)


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument(
        "--kit", type=Path, required=True, help="Directory with the eight pinned ZIP files"
    )
    ap.add_argument("--out", type=Path, required=True, help="Fresh local output directory")
    ap.add_argument(
        "--check", action="store_true", help="Compare deterministic outputs against the entry"
    )
    args = ap.parse_args()
    rebuild(args.kit.resolve(), args.out.resolve(), args.check)
