import unittest
from copy import deepcopy

from reconcile import reconcile


class ReconcileTests(unittest.TestCase):
    def test_01_mixed(self):
        self.assertEqual(reconcile([(5, 5), (8, 6), (3, 7), (0, 0)]), {
            "rows": 4, "matched": 2, "short": 1, "excess": 1,
            "expected_total": 16, "observed_total": 18,
            "net": 2, "absolute_error": 6,
        })

    def test_02_empty(self):
        self.assertEqual(reconcile([]), {
            "rows": 0, "matched": 0, "short": 0, "excess": 0,
            "expected_total": 0, "observed_total": 0,
            "net": 0, "absolute_error": 0,
        })

    def test_03_offsetting_errors(self):
        self.assertEqual(reconcile([(100, 0), (0, 100)]), {
            "rows": 2, "matched": 0, "short": 1, "excess": 1,
            "expected_total": 100, "observed_total": 100,
            "net": 0, "absolute_error": 200,
        })

    def test_04_invalid_inputs(self):
        class Count(int):
            pass

        for rows in (None, 1, "12", {}, ((1, 2),), [None], [1], ["12"],
                     [{1, 2}], [[]], [(1,)], [[1, 2, 3]], [(1, 2), ()]):
            with self.subTest(rows=rows), self.assertRaises(ValueError):
                reconcile(rows)
        for value in (True, False, 1.0, -1, "1", None, Count(1)):
            for pair in ([value, 1], (1, value)):
                with self.subTest(pair=pair), self.assertRaises(ValueError):
                    reconcile([pair])

    def test_05_input_unchanged(self):
        rows = [[9, 2], (1, 3)]
        original = deepcopy(rows)
        self.assertEqual(reconcile(rows), {
            "rows": 2, "matched": 0, "short": 1, "excess": 1,
            "expected_total": 10, "observed_total": 5,
            "net": -5, "absolute_error": 9,
        })
        self.assertEqual(rows, original)
