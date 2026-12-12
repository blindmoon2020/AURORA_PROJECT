"""Alpha is arithmetic, so the tests check arithmetic: a hand-computed matrix, exact boundaries,
and every path where the honest answer is "cannot be computed" instead of a number.
"""
import importlib.util
import io
import json
import tempfile
import unittest
from pathlib import Path

from aurora.advice import reliability as rel

ROOT = Path(__file__).resolve().parents[1]


def _script():
    spec = importlib.util.spec_from_file_location("reliability_script",
                                                  ROOT / "scripts/reliability.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class AlphaMathTests(unittest.TestCase):
    def test_identical_items_are_perfectly_consistent(self):
        rows = [[1, 1, 1], [2, 2, 2], [3, 3, 3], [4, 4, 4]]
        self.assertAlmostEqual(rel.cronbach_alpha(rows), 1.0, places=12)

    def test_the_hand_computed_matrix(self):
        # items means 2, 2.75, 3.5; sample variances 2/3, 2.75/3, 5/3 -> sum 3.25
        # totals 6, 9, 12, 6 -> mean 8.25, SS 24.75 -> variance 8.25
        # alpha = (3/2) * (1 - 3.25/8.25) = 10/11
        rows = [[1, 2, 3], [2, 3, 4], [3, 4, 5], [2, 2, 2]]
        self.assertAlmostEqual(rel.cronbach_alpha(rows), 10.0 / 11.0, places=12)

    def test_one_noisy_item_lowers_the_coefficient(self):
        clean = [[1, 1, 1], [2, 2, 2], [3, 3, 3], [4, 4, 4]]
        noisy = [row + [extra] for row, extra in zip(clean, [1, 4, 1, 4])]
        self.assertLess(rel.cronbach_alpha(noisy), rel.cronbach_alpha(clean))

    def test_a_single_item_has_no_consistency_to_measure(self):
        with self.assertRaises(ValueError):
            rel.cronbach_alpha([[1], [2]])

    def test_a_single_respondent_has_no_variance(self):
        with self.assertRaises(ValueError):
            rel.cronbach_alpha([[1, 2]])

    def test_identical_totals_are_undefined_not_perfect(self):
        with self.assertRaises(ValueError):
            rel.cronbach_alpha([[2, 2], [2, 2]])

    def test_ragged_responses_are_refused(self):
        with self.assertRaises(ValueError):
            rel.cronbach_alpha([[1, 2], [1]])

    def test_non_numeric_answers_are_refused(self):
        with self.assertRaises(ValueError):
            rel.cronbach_alpha([[1, "2"], [2, 3]])


class DimensionTests(unittest.TestCase):
    def test_grouping_uses_the_questionnaires_own_mapping(self):
        rows = [[1, 2], [2, 3], [3, 4], [4, 5]]
        result = rel.alpha_by_dimension(rows, ["q1", "q2"])
        self.assertIsNotNone(result["risk_tolerance"])
        self.assertIsNone(result["discipline"])   # its items are not in this response set

    def test_a_column_count_mismatch_is_refused(self):
        with self.assertRaises(ValueError):
            rel.alpha_by_dimension([[1, 2, 3], [2, 3, 4]], ["q1", "q2"])


class InterpretTests(unittest.TestCase):
    def test_band_boundaries_are_inclusive_at_the_top(self):
        self.assertEqual(rel.interpret(0.90), "excellent")
        self.assertEqual(rel.interpret(0.8999), "good")
        self.assertEqual(rel.interpret(0.80), "good")
        self.assertEqual(rel.interpret(0.70), "acceptable")
        self.assertEqual(rel.interpret(0.60), "questionable")
        self.assertEqual(rel.interpret(0.5999), "poor")


class CoverageTests(unittest.TestCase):
    def test_below_the_floor_no_dimension_is_published(self):
        rows = [{"q1": 3, "q2": 4, "q3": 2}] * 5
        report = rel.coverage(rows)
        self.assertFalse(report["sufficient"])
        self.assertEqual(report["n_respondents"], 5)
        self.assertEqual(report["usable_dimensions"], ())

    def test_at_the_floor_a_fully_answered_dimension_becomes_usable(self):
        rows = [{"q1": 1 + i % 5, "q2": 1 + (i + 1) % 5, "q3": 1 + (i + 2) % 5}
                for i in range(rel.MIN_RESPONDENTS)]
        report = rel.coverage(rows)
        self.assertTrue(report["sufficient"])
        self.assertIn("risk_tolerance", report["usable_dimensions"])
        self.assertIn("knowledge", report["missing_dimensions"])


class ScriptTests(unittest.TestCase):
    def test_insufficient_data_is_reported_instead_of_a_number(self):
        script = _script()
        stream = io.StringIO()
        self.assertEqual(script.report([], stream=stream), 0)
        text = stream.getvalue()
        self.assertIn("n=0", text)
        self.assertIn("آلفا گزارش نمی‌شود", text)

    def test_enough_responses_produce_a_table_with_real_numbers(self):
        script = _script()
        records = [{"q1": 1 + i % 5, "q2": 1 + (i + 1) % 5, "q3": 1 + (i + 2) % 5}
                   for i in range(rel.MIN_RESPONDENTS)]
        stream = io.StringIO()
        self.assertEqual(script.report(records, stream=stream), 0)
        text = stream.getvalue()
        self.assertIn("کل پرسشنامه", text)
        self.assertNotIn("آلفا گزارش نمی‌شود", text)

    def test_a_missing_file_is_zero_responses_not_a_crash(self):
        script = _script()
        self.assertEqual(script.load_records(ROOT / "journal/does-not-exist.jsonl"), [])

    def test_the_jsonl_reader_keeps_the_items(self):
        script = _script()
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "psy.jsonl"
            path.write_text(json.dumps({"ts": 1, "items": {"q1": 4, "q2": 2}}) + "\n",
                            encoding="utf-8")
            records = script.load_records(path)
        self.assertEqual(records, [{"q1": 4, "q2": 2}])

    def test_items_are_listed_in_questionnaire_order(self):
        script = _script()
        self.assertEqual(script.item_order([{"q3": 1, "q1": 2}]), ["q1", "q3"])


if __name__ == "__main__":
    unittest.main()
