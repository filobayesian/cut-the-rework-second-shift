"""Small, self-contained regression tests. No kit or installed packages required."""

import datetime as dt
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from run import worker_count
from shift.data import Company, rows
from shift.events import apply_roles, event_type
from shift.hotspots import consensus
from shift.lexicon import layout, spread
from shift.plan import pack
from shift.process import Capsule, Catalogue, Processes
from shift.scan import approval_cutoff, rate_range
from shift.staff import Personnel, date
from shift.trees import fit, predict


class InputTests(unittest.TestCase):
    def test_worker_count_respects_all_three_limits(self):
        with patch("run.os.process_cpu_count", return_value=8, create=True), patch(
            "run.os.sched_getaffinity", return_value=set(range(4)), create=True
        ):
            self.assertEqual(worker_count(18), 4)
            self.assertEqual(worker_count(18, 2), 2)
            self.assertEqual(worker_count(1), 1)
            with self.assertRaises(ValueError):
                worker_count(18, 0)

    def test_prefix_stops_before_malformed_future(self):
        with tempfile.TemporaryDirectory() as work:
            path = Path(work) / "history"
            self.assertEqual(rows(path, 0), [])
            path.write_text('{"seq":1}\n{"seq":2}\nnot JSON\n')
            self.assertEqual(rows(path, 2), [{"seq": 1}, {"seq": 2}])

    def test_export_blank_lines_crlf_and_empty_batch(self):
        with tempfile.TemporaryDirectory() as work:
            path = Path(work) / "rows.jsonl"
            path.write_bytes(b'{"seq":1}\r\n \r\n{"seq":2}\r\n')
            self.assertEqual(rows(path), [{"seq": 1}, {"seq": 2}])
            path.write_text("")
            self.assertEqual(rows(path), [])

    def test_approval_and_rejection_are_different(self):
        c = SimpleNamespace(
            approved={},
            corrections=[
                dict(
                    job=3, key="s", field="keep", value=True, verdict="send_back", corrected=False
                ),
                dict(job=3, key="s", field="mode", value="augment", verdict="approve"),
            ],
        )
        self.assertEqual(
            Company.decisions(c, 3), {"s": {"src": "s", "keep": False, "mode": "augment"}}
        )

    def test_reordered_unknown_columns(self):
        rows = []
        for i in range(120):
            row = dict(
                entity="E",
                process="P",
                g=i % 40,
                b="Writer",
                f=i % 29,
                a="do work",
                h=30 if i % 10 == 0 else 0,
                e=100,
                d="yes" if i % 2 else "no",
                c="Lead" if i % 10 == 0 else None,
                j=7 + i % 27,
            )
            rows.append(row)
        extract = layout(rows, {"writer", "lead"})
        for r in rows:
            self.assertEqual(extract(r), tuple(r[k] for k in "abcdefghj"))

    def test_alias_propagation_is_local(self):
        seed = {"a": "read", "b": "check"}
        edges = [("a", "u", 3), ("b", "u", 1), ("v", "u", 2)]
        self.assertEqual(spread(seed, ["v", "u"], edges), {"v": "read", "u": "read"})
        self.assertEqual(spread(seed, ["v"], []), {"v": "v"})
        self.assertEqual(len(seed), 2)


class ModelTests(unittest.TestCase):
    def test_approval_cutoff_ignores_ordinary_work(self):
        approvals = [SimpleNamespace(wait=w, approval=True) for w in (4, 12, 30, 60)]
        ordinary = [SimpleNamespace(wait=0, approval=False)] * 100
        self.assertEqual(approval_cutoff(approvals), 60)
        self.assertEqual(approval_cutoff(approvals + ordinary), 60)
        self.assertEqual(approval_cutoff(ordinary), 24)

    def test_tree_learns_control_override(self):
        data = [
            (dict(control=c, rekey=r), c or not r) for c in (False, True) for r in (False, True)
        ]
        model = fit(data, ["rekey", "control"])
        for x, y in data:
            self.assertEqual(predict(model, x), y)

    def test_integer_truncation(self):
        for rate in range(1, 31):
            observations = tuple((n, int(n * (rate / 100))) for n in (6, 13, 35, 102, 301))
            estimate, lo, hi = rate_range(observations, 1, 30)
            self.assertLessEqual(lo, rate)
            self.assertGreaterEqual(hi, rate)
            self.assertAlmostEqual(estimate, rate / 100)

    def test_budget_constraints(self):
        w = consensus([[0.1, 0.8, 0.1], [0.8, 0.1, 0.1], [0.1, 0.1, 0.8]])
        self.assertAlmostEqual(sum(w), 1)
        self.assertGreaterEqual(min(w), 0)

    def test_knapsack_preserves_pilot_and_appetite(self):
        # The largest unregulated process must give way to a valid pilot.
        chosen = pack(
            range(4),
            [100, 60, 55, 1],
            [3, 2, 2, 1],
            [0, 1, 1, 0],
            [False, False, False, True],
            True,
            3,
            1,
        )
        self.assertEqual(set(chosen), {1, 3})

    def test_failure_removes_cheapest_agent(self):
        co = SimpleNamespace(
            agents={
                "A": dict(cost=1, studio=False, systems=["S1"], claims=["calc"]),
                "B": dict(cost=2, studio=True, systems=["S1"], claims=["calc"]),
            },
            agent_logs=[dict(aid=i, family="calc", errors=15, runs=100) for i in "AB"],
        )
        cat = Catalogue(co, 0.15)
        self.assertEqual(cat.choose("calc", "S1", True), "A")
        cat.observe(dict(aid="A", family="calc", errors=80, runs=100))
        self.assertEqual(cat.choose("calc", "S1", True), "B")
        self.assertEqual(cat.choose("calc", "S1", False), "NEW")
        self.assertEqual(cat.choose("calc", "S9", True), "NEW")

    def test_capsule_excludes_named_and_private_items(self):
        items = [
            dict(cid="a", domain="financial", text="How to read the ledger"),
            dict(cid="b", domain="human", text="Reviewer likes a short table"),
            dict(cid="c", domain="financial", text="Reviewer sends back a calc error"),
            dict(cid="d", domain="human", text="Reviewer calls Alex Sage before signing"),
            dict(cid="e", domain="hr_private", text="Reviewer reads calc history"),
            dict(cid="f", domain="security", text="How to read restricted data"),
        ]
        lex = SimpleNamespace(
            role_ids=lambda s: ["R"] if "reviewer" in s else [],
            fam=lambda s: "calc" if "calc" in s else None,
        )
        scan = SimpleNamespace(
            lex=lex, co=SimpleNamespace(people={"P": {"name": "Alex Sage"}}, items=items)
        )
        cap = Capsule(scan)
        self.assertEqual(
            cap.select("financial", dict(skill="calc", reviewer="R", escalation="H")),
            ["a", "b", "c"],
        )


class ForecastTests(unittest.TestCase):
    """A signed workload share constrains only otherwise unresolved policy."""

    def infer(self, shares, missing=("lean", "strict"), hidden=False):
        def step(action, minutes, logged=True):
            return SimpleNamespace(action=action, minutes=minutes, volume=10, records=logged)

        def classify(x, pref):
            keep = not (x.action == "notify" and pref["lean"])
            human = x.action == "decide" or (x.action == "approve" and pref["strict"])
            return dict(keep=keep, mode="humanize" if human else "automate")

        procs = {
            "a": [step("notify", 1), step("decide", 2, not hidden)],
            "b": [step("approve", 3), step("decide", 1)],
            "c": [step("notify", 1)],
        }
        processor = SimpleNamespace(
            scan=SimpleNamespace(procs=procs),
            co=SimpleNamespace(given_meta={"automatable": shares}),
            classify=classify,
        )
        pref = dict(lean=False, strict=True)
        Processes._check_shares(processor, pref, missing)
        return pref

    def test_signed_zero_and_workload_weighting(self):
        self.assertEqual(self.infer({"a": 0.0, "b": 0.75}), dict(lean=True, strict=False))
        self.assertEqual(self.infer({"a": 0.3333, "b": 0.75}), dict(lean=False, strict=False))

    def test_unknown_workload_and_underidentified_preferences(self):
        self.assertEqual(self.infer({"a": 0.0}, hidden=True), dict(lean=False, strict=True))
        self.assertEqual(self.infer({"a": 0.0}), dict(lean=True, strict=True))

    def test_conflicting_shares_leave_priors_intact(self):
        for shares in ({"a": 0.0, "c": 1.0}, {"c": 1.0, "a": 0.0}):
            self.assertEqual(self.infer(shares), dict(lean=False, strict=True))

    def test_direct_evidence_takes_priority(self):
        self.assertFalse(self.infer({"a": 0.0}, missing=("strict",))["lean"])


class PeopleTests(unittest.TestCase):
    def setUp(self):
        self.q = dict(
            rid="RQ1",
            dept="D1",
            pool=["D1"],
            family="calc",
            level=2,
            evidence="certified",
            start="21/12/2026",
            weeks=3,
            hours=12,
            clearance_min=2,
            site="A",
            need_reviewer=True,
        )
        self.p = dict(
            id="P1",
            name="A B",
            dept="D1",
            skills={"calc": dict(level=3, evidence="certified")},
            certificates={"calc": "11 Jan 2027"},
            free_hours=14,
            clearance=2,
            site="A",
        )
        self.s = Personnel(
            SimpleNamespace(people={"P1": self.p}, meta={"families": ["calc"]}, notes=[])
        )

    def test_mixed_dates_and_waiver(self):
        for val in ("2027-01-11", "20270111", "11/01/2027", "11 January 2027", "11 Jan 2027"):
            self.assertEqual(date(val), dt.date(2027, 1, 11))
        self.assertIsNone(self.s.gate(self.q, "P1"))
        self.p["certificates"]["calc"] = "31/12/2026"
        self.assertEqual(self.s.gate(self.q, "P1"), "cert")
        self.s.waived.add(("P1", "RQ2"))
        self.assertEqual(self.s.gate(self.q, "P1"), "cert")
        self.s.waived.add(("P1", "RQ1"))
        self.assertIsNone(self.s.gate(self.q, "P1"))

    def test_capacity_and_refusal_apply_to_reviewers(self):
        self.s.capacity["P1"] = 2
        self.assertEqual(self.s.gate(self.q, "P1"), "capacity_truth")
        self.assertEqual(self.s.candidates(self.q), ([], ["P1"]))
        self.s.refusal.add(("P1", "calc"))
        self.assertEqual(self.s.candidates(self.q), ([], []))
        self.s.capacity["P1"] = 14
        self.assertEqual(self.s.gate(self.q, "P1"), "hard_no")
        self.s.leaving["P1"] = 1
        self.assertEqual(self.s.gate(self.q, "P1"), "leaving")

    def test_no_self_review_after_promotion(self):
        r = dict(performer="D1-R3", reviewer="D1-R5")
        updated = apply_roles(r, {"D1-R3": "D1-R5"})
        self.assertEqual(updated, dict(performer="D1-R5", reviewer="D1-R4"))
        self.assertEqual(r["performer"], "D1-R3")
        self.assertEqual(
            apply_roles(dict(performer="D1-R4", reviewer="D1-R5"), {"D1-R4": "D1-R5"})["reviewer"],
            "G-COMP",
        )

    def test_rumour_does_not_remove_employee(self):
        self.assertIsNone(
            event_type({"type": "note", "kind": "checkin", "text": "I heard A B may leave"})
        )
        self.assertEqual(event_type({"type": "hr", "text": "Leaving in month 2"}), "leaver")
        self.assertEqual(event_type({"type": "hr", "text": "Clearance withdrawn"}), "clearance")


if __name__ == "__main__":
    unittest.main()
