"""A monthly change must leave review independent and eligibility current."""

import unittest
from types import SimpleNamespace
from unittest.mock import patch

from shift.staff import Staff


def plan(performers, reviewer):
    return dict(
        performers=performers, reviewer=reviewer, escalate=not reviewer, consult=False, upskill=[]
    )


class ContinuityTests(unittest.TestCase):
    def setUp(self):
        self.model = Staff.__new__(Staff)
        self.model.co = SimpleNamespace(human={})
        self.model.profiles = {"unit": ["hr", "wfm", "pm", "tech"]}
        self.q = dict(
            dept="unit", n=3, family="approval", preferred_skill="data_entry", need_reviewer=True
        )
        self.incumbent = plan(["a", "b"], "r")
        self.majority = plan(["a", "b", "r"], None)
        self.expanded = plan(["a", "b", "c"], "r")

    def decide(self, common, exception, current=None, n=3):
        options = {k: common for k in self.model.profiles["unit"]}
        options["tech"] = exception
        with patch.object(self.model, "predict", return_value=options):
            return self.model.solve(dict(self.q, n=n), current)

    def test_surge_keeps_the_only_reviewer_when_possible(self):
        self.assertEqual(self.decide(self.majority, self.expanded, self.incumbent), self.expanded)

    def test_expired_reviewer_is_not_reinstated(self):
        other = plan(["a", "b", "c"], None)
        best = self.decide(other, plan(["a", "b", "d"], None), self.incumbent)
        self.assertIsNone(best["reviewer"])
        self.assertTrue(best["escalate"])

    def test_a_replacement_can_cover_new_work(self):
        alternative = plan(["a", "b", "r"], "d")
        self.assertEqual(self.decide(alternative, self.expanded, self.incumbent), alternative)

    def test_growth_does_not_displace_another_performer_to_keep_reviewer(self):
        rearranged = plan(["a", "c", "d"], "r")
        self.assertEqual(self.decide(self.majority, rearranged, self.incumbent), self.majority)

    def test_review_continuity_is_for_monthly_changes_only(self):
        self.assertEqual(self.decide(self.majority, self.expanded), self.majority)

    def test_unchanged_team_can_keep_a_qualified_reviewer(self):
        alternate = plan(["a", "b"], "other")
        self.assertEqual(
            self.decide(alternate, self.incumbent, self.incumbent, n=2), self.incumbent
        )

    def test_development_goal_settles_a_tie_but_preserves_continuity(self):
        m = self.model
        m.co.human = {"c": {"development_goal": "approval"}}
        left, right = plan(["a", "b"], "r"), plan(["a", "c"], "r")
        with patch.object(m, "predict", return_value={"wfm": left, "hr": right}):
            self.assertEqual(m.solve(dict(self.q, n=2)), right)
            self.assertEqual(m.solve(dict(self.q, n=2), left), left)
