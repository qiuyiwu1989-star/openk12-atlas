import unittest
from pathlib import Path
from score import read_rows, score

EXAMPLES = Path(__file__).parent / "examples"


class ScoreTests(unittest.TestCase):
    def setUp(self):
        self.gold = read_rows(EXAMPLES / "gold.jsonl")

    def test_sample(self):
        result = score(self.gold, read_rows(EXAMPLES / "predictions.jsonl"))
        self.assertEqual(result["any_reason"], {"hits": 2, "denominator": 4, "rate": 0.5})
        self.assertEqual(result["single_reason"], {"hits": 1, "denominator": 2, "rate": 0.5})
        self.assertEqual(result["unanswered"], 1)

    def test_missing_and_repeated_predictions(self):
        result = score(self.gold, {"demo-1": {"reasons": ["missed-zero", "missed-zero"]}})
        self.assertEqual(result["missing_predictions"], 3)
        self.assertEqual(result["single_reason"]["denominator"], 1)
        self.assertEqual(result["single_reason"]["rate"], 1)
        self.assertIsNone(score(self.gold, {})["single_reason"]["rate"])

    def test_malformed_inputs(self):
        for gold, predictions in [({}, {}), (self.gold, {"other": {}}), (self.gold, {"demo-1": {}}),
                                  ({"demo-1": {"accepted": [{"reason": "x", "basis": " "}]}}, {})]:
            with self.assertRaises(ValueError):
                score(gold, predictions)
