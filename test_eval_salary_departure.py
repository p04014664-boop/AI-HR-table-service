import unittest

import mianping


def block_text(block):
    for key in ("text", "heading4", "bullet", "ordered"):
        if key in block:
            return "".join(
                element.get("text_run", {}).get("content", "")
                for element in block[key].get("elements", [])
            )
    return ""


class EvalSalaryDepartureTest(unittest.TestCase):
    def test_render_after_summary(self):
        blocks = mianping.render_round_eval({
            "结论": "推，80分",
            "一句话总结": "符合岗位要求。",
            "薪资状况及离职原因": "期望 10K 以上；上一份工作因业务调整离职。",
        }, "一面")
        texts = [block_text(block) for block in blocks]
        self.assertEqual(texts[:3], [
            "结论：推，80分",
            "一句话总结：符合岗位要求。",
            "薪资状况及离职原因：期望 10K 以上；上一份工作因业务调整离职。",
        ])


if __name__ == "__main__":
    unittest.main()
