"""Integration tests against a public practice company. Set ROUND_A_KIT to enable."""

import os
import shutil
import tempfile
import unittest
from pathlib import Path

from audit import fingerprint
from shift.data import CURVE, Company, dump, load, rows
from shift.predict import Prediction

ROOT = Path(__file__).resolve().parents[1]


@unittest.skipUnless(
    os.environ.get("ROUND_A_KIT"), "Set ROUND_A_KIT to the extracted Round A directory"
)
class BoundaryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.kit = Path(os.environ["ROUND_A_KIT"]).resolve()
        import sys

        sys.path.insert(0, str(cls.kit))
        cls.addClassCleanup(sys.path.pop, 0)
        cls.src = cls.kit / "data/dev/D01"
        cls.model = load(ROOT / "model.json")

    def setUp(self):
        workspace = tempfile.TemporaryDirectory()
        self.addCleanup(workspace.cleanup)
        self.work = Path(workspace.name)
        self.company = self.work / "input"

    def copy(self, omit=()):
        # Use physical copies so no change in a test can reach the source.
        shutil.copytree(self.src, self.company, ignore=shutil.ignore_patterns("truth", *omit))
        self.assertFalse((self.company / "truth").exists())

    def digest(self, arm="full"):
        path = self.work / "runs" / arm
        Prediction(self.company, self.model, arm).write(path)
        return fingerprint(path)

    def test_audit_rechecks_monthly_privacy_and_process_identity(self):
        import warnings
        from collections import Counter
        from audit import audit_company

        self.copy()
        result = self.work / "prediction"
        Prediction(self.company, self.model).write(result)

        def audit():
            # The pinned validator uses two json.load(open(...)) calls.
            with warnings.catch_warnings():
                warnings.filterwarnings(
                    "ignore", category=ResourceWarning, module=r"ctr2\.validate$"
                )
                audit_company(Company(self.company), result, Counter())

        audit()
        for name, changes, message in (
            ("job8/m5/job5.jsonl", {"capsule": ["CX003"]}, "Private or inaccessible"),
            ("job8/m5/job5.jsonl", {"reads": ["hr_private"]}, "Invalid read"),
            ("job1.jsonl", {"process": "PR10"}, "another process"),
        ):
            with self.subTest(field=changes):
                path = result / name
                original = rows(path)
                changed = [dict(r, **changes) if r["src"] == "PR16-E1-05" else r for r in original]
                self.assertNotEqual(original, changed)
                dump(path, changed)
                with self.assertRaisesRegex(ValueError, message):
                    audit()
                dump(path, original)
        audit()

        # The approved month-five switch cannot retroactively make an
        # earlier disclosure safe. Neither can a null process identify a step.
        scan_file = result / "job1.jsonl"
        scan = rows(scan_file)
        dump(scan_file, [dict(row, process=None) for row in scan])
        with self.assertRaisesRegex(ValueError, "Unknown or historical process"):
            audit()
        dump(scan_file, scan)

        step = "PR16-E1-05"
        initial = next(row for row in rows(result / "job5.jsonl") if row["src"] == step)
        before = result / "job8/m4/job5.jsonl"
        current = rows(before)
        self.assertNotIn(step, [row["src"] for row in current])
        self.assertIn(step, [row["src"] for row in rows(result / "job8/m5/job5.jsonl")])
        dump(before, current + [dict(initial, capsule=initial["capsule"] + ["CX003"])])
        with self.assertRaisesRegex(ValueError, "Private or inaccessible"):
            audit()
        dump(before, current)
        audit()

    def test_inference_without_answers_or_card(self):
        self.copy(["company_card.md"])
        self.assertEqual(len(self.digest("card_off")), 64)

    def test_parallel_companies_match_serial_bytes(self):
        from run import predict

        data = self.work / "batch"
        for company in ("D01", "D02"):
            shutil.copytree(
                self.src.parent / company, data / company, ignore=shutil.ignore_patterns("truth")
            )
        serial, parallel = self.work / "serial", self.work / "parallel"
        predict(data, serial, self.model, "full", workers=1)
        timings = predict(data, parallel, self.model, "full", workers=2)
        self.assertEqual(set(timings), {"D01", "D02"})
        self.assertEqual(fingerprint(serial), fingerprint(parallel))

    def test_off_does_not_need_context(self):
        self.copy(["context"])
        pred = Prediction(self.company, self.model, "off")
        self.assertFalse(pred.co.human)
        self.assertFalse(pred.co.approved)
        self.assertFalse(pred.co.sponsor)
        self.assertTrue(any(r is None for m in range(1, 7) for r in pred.co.events(m)))

    def test_on_and_empty_curve_use_only_human_context(self):
        self.copy(["approver"])
        self.assertEqual(self.digest("on"), self.digest("curve/n0"))

    def test_prefix_reads_no_other_approval_files(self):
        self.copy(["approver"])
        raw = rows(self.src / "context/approver/corrections.jsonl")
        path = self.company / "context/approver/corrections.jsonl"
        for arm in CURVE:
            n = int(arm.split("/n")[1])
            dump(path, raw[:n])
            with path.open("a") as f:
                f.write("UNAVAILABLE\n")
            c = Company(self.company, arm)
            self.assertEqual(c.corrections, raw[:n])
            self.assertFalse(c.sponsor)
            self.assertFalse(c.approved)

    def test_policy_votes_do_not_depend_on_unrelated_fields(self):
        from shift.process import POLICY, Processes

        self.copy()
        p = Prediction(self.company, self.model)
        expected = p.process.pref.copy()
        # With one field at a time, the matching policy must be identical.
        # Supply observed modes because a contract depends on Job 3.
        c = p.co
        c.corrections = []
        approvals = c.approved
        for name, (job, field) in POLICY.items():
            with self.subTest(field=field):
                c.approved = {
                    job: [dict(src=r["src"], **{field: r[field]}) for r in approvals[job]]
                }
                if job == 4:
                    c.approved[3] = approvals[3]
                self.assertEqual(Processes(p.scan).pref[name], expected[name])

    def test_pretraining_really_ignores_fitted_weights(self):
        self.copy()
        p = Prediction(self.company, None, "untrained")
        q = Prediction(self.company, {"unreadable": True}, "untrained")
        self.assertEqual(dict(p.files()), dict(q.files()))
        self.assertNotEqual(p.staff.weights, self.model["ranker"])
        self.assertTrue(p.co.approved)

    def test_future_events_do_not_change_earlier_outputs(self):
        self.copy()
        before = dict(Prediction(self.company, self.model).files())
        for m in range(4, 7):
            dump(self.company / f"events/m{m}.jsonl", [])
        after = dict(Prediction(self.company, self.model).files())
        self.assertNotEqual(before, after)
        for file in before:
            if not file.startswith(("planted", "job8/m4/", "job8/m5/", "job8/m6/")):
                self.assertEqual(before[file], after[file], file)

    def test_no_draft_feedback_to_the_chain(self):
        self.copy()
        before = dict(Prediction(self.company, self.model).files())
        dump(self.company / "planted/drafts.jsonl", [])
        after = dict(Prediction(self.company, self.model).files())
        self.assertTrue(before.pop("planted.jsonl"))
        self.assertFalse(after.pop("planted.jsonl"))
        self.assertEqual(before, after)

    def test_supplied_upstream_answers_remain_the_base(self):
        from benchmark import make_standalone

        make_standalone(self.src, self.company, 8)
        pred = Prediction(self.company, self.model)
        for j in (3, 4, 5):
            for r in pred.co.given[j]:
                k = pred.scan.mapping[r["src"]].key
                actual = pred.jobs[j][k]
                self.assertEqual(actual, {f: r[f] for f in actual})
        for row in pred.co.given[6]:
            self.assertEqual(pred.jobs[6][row["rid"]], {k: v for k, v in row.items() if k != "rid"})
        self.assertTrue(all(k == "planted.jsonl" or k.startswith("job8/") for k, _ in pred.files()))

    def test_standalone_reset_uses_only_upstream_files(self):
        from benchmark import make_standalone
        from ctr2 import score, score_b

        src = self.kit / "data/dev/D04"
        make_standalone(src, self.company, 3)
        self.assertFalse((self.company / "truth").exists())
        self.assertFalse((self.company / "given/job3.jsonl").exists())
        out = self.work / "output"
        pred = Prediction(self.company, self.model)
        pred.write(out)
        self.assertEqual(set(dict(pred.files())), {"job3.jsonl", "planted.jsonl"})
        args = str(self.company), str(out), str(src / "truth")
        self.assertEqual(score.score_company(*args)["scores"]["3"], 100)
        self.assertEqual(score_b.strict_company(*args)["3"], 100)

    def test_explicit_self_review_never_emitted(self):
        pred = Prediction(self.kit / "data/dev/D03", self.model)
        count = 0
        for changes, _ in pred.months.values():
            for r in changes[4].values():
                count += 1
                self.assertNotEqual(r["performer"], r["reviewer"])
        self.assertGreater(count, 0)

    def test_live_sponsor_constraints_and_stops(self):
        from ctr2 import score, score_b

        self.copy()
        out = self.work / "output"
        Prediction(self.company, self.model).write(out)
        result = score.score_company(str(self.src), str(out))
        strict = score_b.strict_company(str(self.src), str(out))
        self.assertEqual(result["detail"]["3"]["controls_lost"], 0)
        self.assertEqual(result["detail"]["5"]["leaks"], 0)
        self.assertEqual(result["detail"]["6"]["gates_respected"], 1)
        self.assertEqual(result["detail"]["7"]["sponsor_checks_passed"], 4)
        self.assertEqual(result["detail"]["8"]["stop_the_line"], 1)
        self.assertEqual(strict["7"], 100)


if __name__ == "__main__":
    unittest.main()
