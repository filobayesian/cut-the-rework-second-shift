"""Small exact checks for censored workload estimates and planning boundaries."""

import os
import unittest
from collections import Counter
from itertools import product
from pathlib import Path
from statistics import mean
from types import SimpleNamespace

from shift.data import load
from shift.hotspots import inclusion
from shift.workload import combine, forecast_volumes, interval, workload

ROOT = Path(__file__).resolve().parents[1]


def paper(counts):
    return SimpleNamespace(
        volume_counts=counts,
        volume_choices=tuple(sorted(counts)),
        volume=mean(counts),
        minutes=24,
        records=[],
    )


class WorkloadTests(unittest.TestCase):
    def test_integer_budget_honours_rounding_boundaries(self):
        for recorded, auto, max_extra in ((2000, 333, 2200), (1000, 1, 100), (450, 325, 1200)):
            buckets = {}
            for h in range(max_extra + 1):
                value = round(auto / (recorded + h), 4)
                buckets.setdefault(value, []).append(h)
            for share, support in buckets.items():
                lo, stop = interval(auto, recorded, share, max_extra)
                self.assertEqual(list(range(lo, stop)), support)

    def test_sliding_sum_matches_direct_convolution(self):
        for floor in (0, 7, 100):
            mass = {floor + i * 3: 1 + i % 6 for i in range(160)}
            weights = {9: 3, 15: 1, 12: 7}
            for limit in [range(1, 2), range(3, 14)]:
                reference = Counter()
                for s, c in mass.items():
                    for v, w in weights.items():
                        for m in limit:
                            if s + v * m < 510:
                                reference[s + v * m] += c * w
                self.assertEqual(combine(mass, weights, limit, 510), reference)

    def test_weighted_multi_step_marginals_match_enumeration(self):
        prior = [{20: 2, 40: 1}, {20: 1, 60: 3}, {40: 7, 80: 1}]
        options = [[(v, m, c) for v, c in group.items() for m in range(3, 7)] for group in prior]
        for extra in (240, 480, 660, 880):
            target = round(3000 / (5000 + extra), 4)
            terms = [paper(d) for d in prior]
            workload(terms, target, 5000, 3000, 3, 6)
            truth = [Counter() for x in terms]
            for selected in product(*options):
                minutes = sum(v * m for v, m, w in selected)
                if round(3000 / (5000 + minutes), 4) == target:
                    weight = selected[0][2] * selected[1][2] * selected[2][2]
                    for i, (v, m, _) in enumerate(selected):
                        truth[i][v, m] += weight
            for x, counts in zip(terms, truth):
                self.assertTrue(counts)
                self.assertEqual(set(x.volume_choices), {v for v, m in counts})
                n = sum(counts.values())
                self.assertAlmostEqual(x.volume, sum(v * w for (v, m), w in counts.items()) / n)
                self.assertAlmostEqual(
                    x.volume * x.minutes, sum(v * m * w for (v, m), w in counts.items()) / n
                )

    def test_infeasible_or_zero_share_preserves_uncertainty(self):
        term = paper({40: 1, 120: 1})
        original = vars(term).copy()
        for target in (0.0, 1.0, 0.99):
            workload([term], target, 5000, 20, 3, 6)
            self.assertEqual(vars(term), original)

    def test_aggregate_changes_only_forecast(self):
        one = paper({10: 1, 100: 1})
        one.key = "a"
        one.lo = one.hi = 20
        known = SimpleNamespace(volume=100, records=[1], lo=10, hi=10, error=0.1)
        co = SimpleNamespace(meta={"current_rework_rate": 0.15})
        scan = SimpleNamespace(
            co=co, params=dict(volumes=[10, 100], note_counts=[1, 1]), steps={"a": one, "b": known}
        )
        self.assertGreater(forecast_volumes(scan)["a"], 90)
        co.meta["current_rework_rate"] = 0.1091
        self.assertLess(forecast_volumes(scan)["a"], 12)
        self.assertEqual(one.volume, 55)
        self.assertEqual(one.volume_choices, (10, 100))

    def test_zero_amendment_weight_still_counts_error_uncertainty(self):
        step = SimpleNamespace(records=[1], lo=10, hi=12, alo=0, ahi=40)
        weights = [0, 1, 0, 0, 0, 0, 0, 0]
        params = dict(volumes=[10], errors=[1, 30])
        self.assertAlmostEqual(inclusion(0.4, 0.42, step, weights, params), 1 / 3)


@unittest.skipUnless(os.environ.get("ROUND_A_KIT"), "Extract the public kit for integration tests")
class ReconciliationTests(unittest.TestCase):
    def test_live_unlogged_volumes_remain_feasible(self):
        from benchmark import make_standalone
        from shift.predict import Prediction
        from tempfile import TemporaryDirectory

        p = Path(os.environ["ROUND_A_KIT"]) / "data/dev/D01"
        with TemporaryDirectory() as work:
            fresh = Path(work) / p.name
            make_standalone(p, fresh, 7)
            pred = Prediction(fresh, load(ROOT / "model.json"))
            reference = load(p / "truth/map.json")
            terms = [x for x in pred.scan.steps.values() if not x.records and x.kind == "live"]
            self.assertTrue(terms)
            for x in terms:
                key = reference["src"][x.src]
                row = reference["cid"][key]
                self.assertIn(row["volume"], x.volume_choices)
                self.assertLessEqual(x.lo, round(row["err"] * 100))
                self.assertGreaterEqual(x.hi, round(row["err"] * 100))
