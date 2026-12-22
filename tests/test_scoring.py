"""Public controls for the corrected Round A release. No competition answer keys."""

import os
from pathlib import Path
import sys
import unittest
import warnings

from reproduce import check, check_ties


@unittest.skipUnless(os.environ.get("ROUND_A_KIT"), "Set ROUND_A_KIT to the extracted kit")
class CorrectedScoring(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        kit = Path(os.environ["ROUND_A_KIT"]).resolve()
        prior = sys.path.copy()
        cls.addClassCleanup(sys.path.__setitem__, slice(None), prior)
        with warnings.catch_warnings():
            warnings.filterwarnings("ignore", category=ResourceWarning, module=r"ctr2\.validate$")
            # The pinned baseline loads its vocabulary with json.load(open(...)).
            warnings.filterwarnings(
                "ignore",
                message=r"unclosed file .*train_vocab\.json",
                category=ResourceWarning,
                module=r"baselines\.plain_code$",
            )
            cls.fixtures = check(kit)
            cls.constant = check_ties(kit)

    def test_equal_source_scores_really_tie(self):
        r = self.constant
        self.assertFalse(r["validation_errors"])
        self.assertGreater(len(r["mean_by_source_count"]), 1)
        self.assertEqual(set(r["mean_by_source_count"].values()), {0.11876})
        self.assertEqual(r["components"]["ranking"], 0)

    def test_reviewer_exemption_is_narrow(self):
        r = self.fixtures["D03_merger"]
        self.assertEqual(len(r["conflicts"]), 2)
        for label in ("reference", "deputy_for_first", "deputy_for_second", "deputy_for_both"):
            with self.subTest(case=label):
                self.assertFalse(r[label]["validation_errors"])
                for method in ("graded", "strict"):
                    self.assertEqual(r[label][method], 100)
                    self.assertLess(r["change_marked_reviewer"][method], 100)

    def test_process_and_month_five_are_checked(self):
        r = self.fixtures["D01_paired_checks"]
        for mutation, job in (
            ("wrong_process", "1"),
            ("private_at_setup", "5"),
            ("private_in_month_five", "8"),
        ):
            with self.subTest(mutation=mutation):
                self.assertFalse(r[mutation]["validation_errors"])
                for method in ("graded", "strict"):
                    self.assertEqual(r["control"][method][job], 100)
                    self.assertLess(r[mutation][method][job], 100)

    def test_three_contract_votes_are_order_independent(self):
        r = self.fixtures["D01_public_scores_job4"]
        for key in ("minority_first", "minority_last"):
            self.assertFalse(r[key]["validation_errors"])
            self.assertEqual((r[key]["graded"], r[key]["strict"]), (100, 100))

    def test_forecast_uses_the_kit_arithmetic(self):
        r = self.fixtures["D03_early_start"]
        self.assertEqual((r["slips"], r["scheduled"]), (2, 1))
        self.assertEqual(r["adoption"], round(1 - r["slips"] / r["scheduled"], 4))
