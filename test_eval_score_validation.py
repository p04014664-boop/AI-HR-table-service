import unittest
from unittest import mock

import rules


def evaluation(total=72, score=72, maximum=100, conclusion="考虑一下，72分"):
    return {
        "结论": conclusion,
        "总分": total,
        "分项打分": [
            {"维度": "综合", "得分": score, "满分": maximum, "简评": "测试"}
        ],
    }


class EvalScoreValidationTest(unittest.TestCase):
    def test_rejects_score_above_dimension_maximum(self):
        data = evaluation()
        data["分项打分"] = [
            {"维度": "业务", "得分": 57, "满分": 90},
            {"维度": "沟通", "得分": 15, "满分": 10},
        ]

        errors = rules._eval_score_errors(data)

        self.assertTrue(any("超出" in error for error in errors))

    def test_rejects_total_that_does_not_equal_dimension_sum(self):
        errors = rules._eval_score_errors(evaluation(total=72, score=67))

        self.assertTrue(any("与总分" in error for error in errors))

    def test_retries_once_and_returns_corrected_evaluation(self):
        invalid = evaluation()
        invalid["分项打分"] = [
            {"维度": "业务", "得分": 57, "满分": 90},
            {"维度": "沟通", "得分": 15, "满分": 10},
        ]
        valid = evaluation()
        with mock.patch.object(rules.doubao, "ask", side_effect=["bad", "good"]) as ask, \
             mock.patch.object(rules.doubao, "parse_json", side_effect=[invalid, valid]):
            result = rules._ask_valid_interview_eval("prompt")

        self.assertEqual(result, valid)
        self.assertEqual(ask.call_count, 2)
        self.assertIn("未通过程序校验", ask.call_args.args[0])

    def test_normalizes_invalid_second_attempt_conservatively(self):
        invalid = evaluation(score=75)
        with mock.patch.object(rules.doubao, "ask", side_effect=["bad", "bad"]), \
             mock.patch.object(rules.doubao, "parse_json", side_effect=[invalid, invalid]):
            result = rules._ask_valid_interview_eval("prompt")

        self.assertEqual(result["总分"], 75)
        self.assertEqual(result["分项打分"][0]["得分"], 75)
        self.assertEqual(result["结论"], "推，75分")

    def test_normalization_clamps_overflow_and_updates_conclusion(self):
        invalid = evaluation(total=72)
        invalid["分项打分"] = [
            {"维度": "业务", "得分": 57, "满分": 90},
            {"维度": "沟通", "得分": 15, "满分": 10},
        ]

        result = rules._normalize_eval_scores(invalid)

        self.assertEqual(result["总分"], 67)
        self.assertEqual(result["分项打分"][1]["得分"], 10)
        self.assertEqual(result["结论"], "不推，67分")

    def test_normalization_rejects_non_100_point_structure(self):
        invalid = evaluation(maximum=90)

        with self.assertRaisesRegex(ValueError, "应为100"):
            rules._normalize_eval_scores(invalid)


if __name__ == "__main__":
    unittest.main()
