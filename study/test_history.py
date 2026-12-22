"""Small counterexamples for the optional study. No Round A files required."""

import unittest
from itertools import combinations
from types import SimpleNamespace

from study.history import History, PROFILES, decision_tree, response


def table(*patterns):
    return {f"Q{i}": dict(zip(PROFILES, pattern)) for i, pattern in enumerate(patterns)}


class SelectionTests(unittest.TestCase):
    def test_no_query_for_equivalent_policies(self):
        for matrix in ({}, table("AAAA", "BBBB")):
            select, cost = decision_tree(tuple(matrix), matrix)
            self.assertEqual(cost, (0, 0))
            self.assertEqual(select(self.fail), ((), tuple(PROFILES)))

    def test_adaptive_read_can_stop_after_one_or_two_rows(self):
        # Q0 separates only the first policy. Q1 immediately identifies the third or fourth.
        matrix = table("ABBB", "AABC")
        select, cost = decision_tree(tuple(matrix), matrix)
        self.assertEqual(cost, (6, 2))
        for i, p in enumerate(PROFILES):
            seen = []

            def oracle(k):
                seen.append(k)
                return matrix[k][p]

            selected, remaining = select(oracle)
            self.assertEqual(selected, ("Q1", "Q0") if i < 2 else ("Q1",))
            self.assertEqual(list(selected), seen)
            self.assertEqual(remaining, (p,))

    def test_conflicting_answer_requests_the_remaining_history_once(self):
        matrix = table("ABBB", "AABC", "DDDD")
        select, _ = decision_tree(tuple(matrix), matrix)
        calls = []
        selected, remaining = select(lambda k: calls.append(k) or "unknown")
        self.assertCountEqual(calls, matrix)
        self.assertCountEqual(selected, matrix)
        self.assertEqual(remaining, ())

    def test_all_binary_test_families_for_four_profiles(self):
        # Up to swapping outcomes there are seven nonconstant binary questions.
        pool = table(*(f"{i:04b}" for i in range(1, 8)))
        for size in range(8):
            for ids in combinations(pool, size):
                select, (expected, worst) = decision_tree(ids, pool)
                lengths = []
                for p in PROFILES:
                    chosen, remaining = select(lambda k: pool[k][p])
                    self.assertEqual(len(set(chosen)), len(chosen))
                    self.assertEqual(
                        remaining,
                        tuple(r for r in PROFILES if all(pool[k][r] == pool[k][p] for k in ids)),
                    )
                    lengths.append(len(chosen))
                self.assertEqual((sum(lengths), max(lengths)), (expected, worst))

    def test_order_of_performers_and_training_have_different_meanings(self):
        row = dict(
            performers=["a", "b"],
            reviewer=None,
            escalate=False,
            consult=False,
            upskill=[dict(person=i, skill="intake", weeks=4) for i in "ab"],
        )
        self.assertEqual(response(row), response(dict(row, performers=["b", "a"])))
        self.assertNotEqual(response(row), response(dict(row, upskill=row["upskill"][::-1])))
        self.assertNotEqual(response(row), response(dict(row, consult=True)))

    def test_initial_selector_rejects_answer_sources(self):
        blank = dict(approved={}, corrections=[], given={}, drafts=[], sponsor=[], given_meta={})
        for name in blank:
            with self.subTest(field=name), self.assertRaisesRegex(ValueError, "Select from"):
                History(SimpleNamespace(**{**blank, name: [True]}), {})


if __name__ == "__main__":
    unittest.main()
