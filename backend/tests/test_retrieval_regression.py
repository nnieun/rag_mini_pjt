import unittest

from eval.retrieval_regression import aggregate, check, load_items, score


class RetrievalRegressionTest(unittest.TestCase):
    def test_scores(self):
        self.assertEqual(score(["제2조", "제31조"], ["제31조"]), {"hit": 1.0, "recall": 1.0, "rr": 0.5})
        self.assertEqual(score(["제1조"] * 5 + ["제31조"], ["제31조"])["hit"], 0.0)  # 6위는 제외
        self.assertEqual(score(["제33조"], ["제33조", "제34조"])["recall"], 0.5)

    def test_gate(self):
        rows = [{"hit": 1.0, "recall": 1.0, "rr": 1.0}, {"hit": 1.0, "recall": 0.75, "rr": 0.5}]
        summary = aggregate(rows)
        self.assertEqual(summary["Recall@5"], 0.875)
        self.assertTrue(check(summary, 0.8929, 0.02)[0])  # 0.875 >= 0.8729
        self.assertFalse(check({"Recall@5": 0.87}, 0.8929, 0.02)[0])
        self.assertIn("회귀", check({"Recall@5": 0.87}, 0.8929, 0.02)[1])

    def test_golden_items_are_answerable_with_articles(self):
        items = load_items()
        self.assertGreaterEqual(len(items), 30)
        self.assertTrue(all(item["answer_articles"] for item in items))
