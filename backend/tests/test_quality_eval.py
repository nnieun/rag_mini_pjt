import unittest

from eval.agreement import agreement
from eval.evaluate_quality import human_template_rows, markdown_summary, summarize_quality


def row(qid, run, correctness, faithfulness=2, hallucination=False):
    return {
        "question_id": qid, "run": run, "question": f"{qid}?", "answer": "답",
        "gold_articles": "[]", "correctness": correctness, "relevance": 2,
        "faithfulness": faithfulness, "hallucination": hallucination,
        "processing_ms": 100.0, "total_tokens": 50,
    }


class SummarizeQualityTest(unittest.TestCase):
    def setUp(self):
        self.rows = [row("q1", 1, 2), row("q1", 2, 2), row("q2", 1, 2), row("q2", 2, 1, hallucination=True)]
        self.abstention = [{"correct": True}, {"correct": False}]

    def test_rates_have_wilson_intervals(self):
        summary = summarize_quality(self.rows, self.abstention)
        self.assertEqual((summary["answer_question_count"], summary["runs"]), (2, 2))
        self.assertEqual(summary["correct"]["successes"], 3)
        self.assertLess(summary["correct"]["ci95_low"], 0.75)
        self.assertGreater(summary["correct"]["ci95_high"], 0.75)
        self.assertEqual(summary["hallucination"]["successes"], 1)
        self.assertEqual(summary["consistency"]["rate"], 0.5)  # q2만 반복마다 점수가 달랐다
        self.assertEqual(summary["abstention"]["rate"], 0.5)

    def test_compliance_and_markdown(self):
        compliance = {"decision": {"rate": 0.9, "successes": 18, "total": 20, "ci95_low": 0.699, "ci95_high": 0.972}}
        summary = summarize_quality(self.rows, [], compliance)
        text = markdown_summary(summary)
        self.assertIn("2 × 2 = 4", text)
        self.assertIn("컴플라이언스 판정 정확도 | 90.0% (18/20", text)

    def test_human_template_has_empty_human_columns(self):
        template = human_template_rows(self.rows)
        self.assertEqual(len(template), 4)
        self.assertEqual(template[0]["human_correctness"], "")
        self.assertEqual(template[3]["judge_correctness"], 1)


class AgreementTest(unittest.TestCase):
    def test_skips_unscored_rows_and_reports_kappa(self):
        rows = [
            {"judge_correctness": "2", "human_correctness": "2", "judge_faithfulness": "2", "human_faithfulness": "",
             "judge_hallucination": "False", "human_hallucination": "false"},
            {"judge_correctness": "1", "human_correctness": "1", "judge_faithfulness": "1", "human_faithfulness": "",
             "judge_hallucination": "True", "human_hallucination": "true"},
            {"judge_correctness": "2", "human_correctness": "1", "judge_faithfulness": "2", "human_faithfulness": "",
             "judge_hallucination": "False", "human_hallucination": "false"},
        ]
        result = agreement(rows)
        self.assertNotIn("faithfulness", result)
        self.assertEqual(result["correctness"]["items"], 3)
        self.assertEqual(result["hallucination"]["kappa"], 1.0)
        self.assertAlmostEqual(result["correctness"]["exact_agreement"]["rate"], 0.6667, places=4)
