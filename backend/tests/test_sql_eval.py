import asyncio
import unittest
from decimal import Decimal

from agents.sql_agent import validate_sql
from eval.run_sql_eval import GoldAgent, evaluate, load_cases, markdown_report, results_match, summarize


class SqlSetTest(unittest.TestCase):
    def test_thirty_cases_with_unique_ids_and_valid_gold_sql(self):
        cases = load_cases()
        self.assertEqual(len(cases), 30)
        self.assertEqual(len({case["id"] for case in cases}), 30)
        self.assertEqual(len({case["question"] for case in cases}), 30)
        for case in cases:
            with self.subTest(case["id"]):
                validate_sql(case["gold_sql"])


class ResultsMatchTest(unittest.TestCase):
    def test_ignores_row_and_column_order_and_rounds_numbers(self):
        gold = [["SearchLaw", Decimal("12.50")], ["GetArticle", 4]]
        self.assertTrue(results_match(gold, [[4.0, "GetArticle"], [12.501, "SearchLaw"]]))

    def test_detects_missing_duplicate_or_extra_values(self):
        gold = [["a", 1], ["a", 1]]
        self.assertFalse(results_match(gold, [["a", 1]]))
        self.assertFalse(results_match(gold, [["a", 1, 0], ["a", 1, 0]]))
        self.assertFalse(results_match([[1]], [[2]]))

    def test_empty_results_match(self):
        self.assertTrue(results_match([], []))


class FakeExecutor:
    async def execute(self, sql):
        return ["n"], [[len(sql)]]


class WrongAgent:
    async def ask(self, question, *, channel="eval"):
        from agents.sql_agent import SqlAnswer

        return SqlAnswer(question=question, ok=True, attempts=2, columns=["n"], rows=[[-1]])


class EvaluateTest(unittest.TestCase):
    def test_gold_agent_scores_full_marks(self):
        cases = load_cases()[:4]
        records = asyncio.run(evaluate(cases, GoldAgent(FakeExecutor(), cases), FakeExecutor()))
        summary = summarize(records)
        self.assertEqual((summary["execution_success"], summary["execution_accuracy"]), (1.0, 1.0))

    def test_wrong_answers_are_reported(self):
        cases = load_cases()[:3]
        records = asyncio.run(evaluate(cases, WrongAgent(), FakeExecutor()))
        summary = summarize(records)
        self.assertEqual((summary["execution_success"], summary["execution_accuracy"]), (1.0, 0.0))
        self.assertEqual(summary["regenerated"], 3)
        report = markdown_report(summary, records, mode="llm", model="test")
        self.assertIn("## 틀린 문항", report)
        self.assertIn("결과 불일치", report)
