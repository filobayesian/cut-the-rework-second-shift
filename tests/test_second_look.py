"""Tests for independent verdicts, including opposing drafts and sparse evidence."""

import os
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from shift.data import load, rows
from shift.hotspots import inclusion
from shift.review import SecondLook, independent, sponsor_votes

ROOT = Path(__file__).resolve().parents[1]


class ComparisonTests(unittest.TestCase):
    def test_same_sponsor_uses_one_draw(self):
        left = [(0.8, 0), (0.2, 0), (0.6, 0)]
        right = [(0.7, 0), (0.15, 0), (0.18, 0)]
        self.assertEqual(sponsor_votes(left, right, True)[0], 3)
        self.assertEqual(sponsor_votes(left, right, False)[0], 5)

    def test_interval_must_preserve_each_vote(self):
        left = [(0.45, 0.02)]
        self.assertTrue(sponsor_votes(left, [(0.5, 0.02), (0.4, 0.01)], False)[2])
        self.assertFalse(sponsor_votes(left, [(0.5, 0.04), (0.4, 0.01)], False)[2])

    def test_known_sponsor_breaks_only_a_stable_close_tie(self):
        st = SimpleNamespace
        x, y = st(key="x", proc_dept=1, records=[1]), st(key="y", proc_dept=2, records=[1])
        scan = st(params={"review_band": 0.02}, co=None, mapping={"x": x, "y": y})
        judge = SecondLook(None, None, st(scan=scan, scores={"x": 0.4, "y": 0.41}), None)
        pair = dict(did="id", key=["x", "y"], value="y")
        for high, radius, expected in ((0.51, 0, "x"), (0.65, 0, "y"), (0.51, 0.2, "y")):
            with patch.object(
                judge, "intervals", side_effect=[[(0.40, 0)], [(0.30, radius), (high, radius)]]
            ):
                self.assertEqual(judge.compare(pair), expected)

    def test_counting_shortcut_matches_full_grid(self):
        from itertools import product

        params = dict(volumes=[40, 120, 300, 800, 2000], errors=[1, 30])
        weights = [0.1, 0.2, 0.15, 0.1, 0.05, 0.1, 0.15, 0.15]
        for recorded in (False, True):
            x = SimpleNamespace(lo=3, hi=11, alo=2, ahi=4, records=[1] if recorded else [])
            for cut in (0.05, 0.349, 0.4, 0.451, 0.80):
                grid = [
                    0.4
                    + (e - 7) * weights[1] / 29
                    + (a - 3) * weights[6] / 40
                    + (v - 2) * weights[0] / 4
                    for e, a, v in product(
                        range(3, 12), range(2, 5), (2,) if recorded else range(5)
                    )
                ]
                truth = sum(0.5 if abs(y - cut) < 1e-10 else y > cut for y in grid) / len(grid)
                self.assertAlmostEqual(inclusion(0.4, cut, x, weights, params), truth)


@unittest.skipUnless(os.environ.get("ROUND_A_KIT"), "Extract the kit for public integration tests")
class ReplayTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.src = Path(os.environ["ROUND_A_KIT"]) / "data/dev/D01"
        cls.params = load(ROOT / "model.json")

    def test_review_can_run_without_a_plan_or_entry(self):
        from shift.predict import Prediction

        expected = Prediction(self.src, self.params).drafts
        with patch("shift.predict.Prediction.__init__", side_effect=AssertionError), patch(
            "shift.plan.Planner.decode", side_effect=AssertionError
        ), patch("shift.staff.Staff.decode", side_effect=AssertionError):
            verdicts, _ = independent(self.src, self.params)
        self.assertEqual(expected, verdicts)

    def test_reversing_pairs_and_offering_both_choices(self):
        originals = rows(self.src / "planted/drafts.jsonl")
        proposals = []
        for r in originals:
            if r["job"] == 2:
                for order in (r["key"], r["key"][::-1]):
                    for item in order:
                        proposals.append(dict(r, did=str(len(proposals)), key=order, value=item))
        results, _ = independent(self.src, self.params, drafts=proposals)
        self.assertTrue(results)
        choices = [
            r["corrected"] if r["verdict"] == "send_back" else d["value"]
            for d, r in zip(proposals, results)
        ]
        for i in range(0, len(choices), 4):
            self.assertEqual(len(set(choices[i : i + 4])), 1)

    def test_invalid_or_duplicate_team_cannot_be_approved(self):
        original = next(
            r for r in rows(self.src / "planted/drafts.jsonl") if r["job"] == 6 and r["value"]
        )
        items = [
            dict(original, did="absent", value=["UNKNOWN"]),
            dict(original, did="twice", value=[original["value"][0]] * 2),
        ]
        answers, _ = independent(self.src, self.params, drafts=items)
        self.assertEqual([r["verdict"] for r in answers], ["send_back", "send_back"])

    def test_external_draft_and_private_evidence_boundary(self):
        import shutil
        from tempfile import TemporaryDirectory
        from review import review

        proposals = rows(self.src / "planted/drafts.jsonl")
        with TemporaryDirectory() as work:
            input_dir, output_dir = Path(work) / "data", Path(work) / "decisions"
            shutil.copytree(self.src, input_dir, ignore=shutil.ignore_patterns("truth", "planted"))
            self.assertFalse((input_dir / "truth").exists())
            self.assertFalse((input_dir / "planted").exists())
            n, returned = review(input_dir, output_dir, self.params, drafts=proposals, explain=True)
            answers = rows(output_dir / "planted.jsonl")
            facts = rows(output_dir / "evidence.jsonl")
            self.assertEqual(len(facts), n)
            self.assertEqual(returned, sum(r["verdict"] == "send_back" for r in answers))
            self.assertEqual({r["job"] for r in facts}, set(range(1, 9)))
            for r, trace in zip(answers, facts):
                self.assertEqual(r, {k: trace[k] for k in r})
                self.assertTrue(trace["evidence"])
            text = (output_dir / "evidence.jsonl").read_text()
            self.assertNotIn("work_style", text)
            self.assertNotIn("development_goal", text)
            for person in rows(input_dir / "people.jsonl"):
                self.assertNotIn(person["name"], text)

    def test_duplicate_proposal_id_is_a_file_error(self):
        from review import review
        from tempfile import TemporaryDirectory

        original = rows(self.src / "planted/drafts.jsonl")[0]
        with TemporaryDirectory() as work:
            with self.assertRaisesRegex(ValueError, "Duplicate draft"):
                review(self.src, Path(work), self.params, drafts=[original, original])
            self.assertFalse((Path(work) / "planted.jsonl").exists())

    def test_negative_start_count_is_not_approved(self):
        proposal = dict(
            did="test", job=7, key="any month", field="regulated_starts_in_one_month", value=-2
        )
        decisions, _ = independent(self.src, self.params, drafts=[proposal])
        self.assertEqual(decisions, [dict(did="test", verdict="send_back", corrected=0)])
