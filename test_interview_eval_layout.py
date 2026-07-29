import datetime
import unittest
from unittest import mock

import mianping
import rules


SAMPLE = {
    "结论": "通过，79分",
    "一句话总结": "技术栈匹配，基础深度仍需验证。",
    "优点": ["有 Go 项目经验", "持续使用 AI 工具"],
    "缺点": ["复杂系统经验有限"],
    "基本信息": "本科，2025年毕业，目前已离职",
    "求职进展": "被动离职，希望寻找 AI 后端机会",
    "求职期望": "关注技术成长和 AI 业务",
    "工作情况": "有后端开发经历",
    "个人情况": "自驱力较强",
    "总分": 79,
    "分项打分": [
        {"维度": "技术栈匹配", "得分": 18, "满分": 20, "简评": "Go 经验匹配"}
    ],
    "补充判断": "推进理由成立，但需要业务面压实基础。",
    "下一轮建议": ["追问复杂系统排障路径"],
}


class FakeFs:
    def __init__(self):
        self.created = None

    def create_doc(self, title, blocks):
        self.created = (title, blocks)
        return "doc-id", "https://example/docx/doc-id"

    def set_mianping_permissions(self, *_args):
        return []


class LayoutTest(unittest.TestCase):
    def test_new_doc_matches_standard_skeleton_and_interviewer(self):
        fs = FakeFs()
        mianping.generate(
            fs, "周文达", "后端开发", {}, editor_ids=["ou_1"],
            editor_names=["周子杰"])
        title, blocks = fs.created
        self.assertEqual(title, "面试评价-后端开发-周文达")
        self.assertEqual(
            [(b["block_type"], mianping._block_text(b)) for b in blocks],
            [
                (4, "一、笔试题"),
                (4, "二、简历"),
                (4, "三、面试评价"),
                (5, "一面：周子杰"),
                (5, "二面："),
                (5, "三面："),
            ],
        )
        self.assertFalse(any("AI 初筛" in mianping._block_text(b) for b in blocks))

    def test_eval_uses_native_headings_and_bullets(self):
        blocks = mianping.render_round_eval(SAMPLE, "一面")
        types = [b["block_type"] for b in blocks]
        self.assertIn(6, types)   # 原生四级标题
        self.assertIn(12, types)  # 原生无序列表
        self.assertNotIn(13, types)  # 不使用有序列表，更不手敲序号
        self.assertEqual(mianping._block_text(blocks[0]), "结论：通过，79分")
        self.assertTrue(
            blocks[0]["text"]["elements"][0]["text_run"]
            ["text_element_style"]["bold"]
        )
        self.assertFalse(any(
            "下一轮建议" in mianping._block_text(block) for block in blocks
        ))

    def test_interviewer_is_read_only_from_table_people_field(self):
        ids, names = rules._people([{"id": "ou_1", "name": "周子杰"}])
        self.assertEqual(ids, ["ou_1"])
        self.assertEqual(names, ["周子杰"])


class TranscriptVerificationTest(unittest.TestCase):
    def test_candidate_name_only_strips_explicit_experience_suffix(self):
        self.assertEqual(rules._candidate_name("王阳 2年"), "王阳")
        self.assertEqual(rules._candidate_name("欧阳娜娜 3年以上经验"), "欧阳娜娜")
        self.assertEqual(rules._candidate_name("王阳 1-3年经验"), "王阳")
        self.assertEqual(rules._candidate_name("王阳2年"), "王阳2年")
        self.assertEqual(rules._candidate_name("产品经理 2年"), "产品经理")
        self.assertEqual(rules._candidate_name("Alice 2年"), "Alice 2年")

    def test_base_link_field_prefers_actual_link_over_display_text(self):
        value = [{
            "link": "https://juzihudong.feishu.cn/docx/BRaBdcrFtouEqnx2nxncJta3nAe?from=from_copylink",
            "text": "文字记录：线上面试-政务售后-陈豪青 2026年7月27日",
            "token": "BRaBdcrFtouEqnx2nxncJta3nAe",
        }]
        self.assertEqual(
            rules._doc_link(value),
            "https://juzihudong.feishu.cn/docx/BRaBdcrFtouEqnx2nxncJta3nAe?from=from_copylink",
        )

    def test_base_link_field_can_fall_back_to_token(self):
        value = [{"text": "文字记录", "token": "BRaBdcrFtouEqnx2nxncJta3nAe"}]
        self.assertEqual(
            rules._doc_link(value),
            "https://juzihudong.feishu.cn/docx/BRaBdcrFtouEqnx2nxncJta3nAe",
        )

    def test_matching_candidate_interviewer_and_date_passes(self):
        day = datetime.datetime(2026, 7, 28).timestamp() * 1000
        ok, _ = rules._verify_transcript_owner(
            "周文达", "周子杰",
            "文字记录:线上面试-后端开发-周文达 2026年7月28日",
            "@周子杰 10:00\n你好\n@周文达 10:01\n你好",
            day,
        )
        self.assertTrue(ok)

    def test_wrong_candidate_is_blocked(self):
        ok, reason = rules._verify_transcript_owner(
            "周文达", "周子杰",
            "文字记录:线上面试-后端开发-张三",
            "@周子杰 10:00\n你好\n@张三 10:01\n你好",
        )
        self.assertFalse(ok)
        self.assertIn("周文达", reason)

    def test_experience_suffix_name_matches_exact_clean_candidate(self):
        ok, _ = rules._verify_transcript_owner(
            "王阳 2年", "杨斯惠",
            "文字记录：线上面试-后端-王阳 2026年7月29日",
            "@杨斯惠 10:00\n你好\n@王阳 10:01\n你好",
        )
        self.assertTrue(ok)

    def test_experience_suffix_name_does_not_match_similar_candidate(self):
        ok, reason = rules._verify_transcript_owner(
            "王阳 2年", "杨斯惠",
            "文字记录：线上面试-后端-王阳阳 2026年7月29日",
            "@杨斯惠 10:00\n你好\n@王阳阳 10:01\n你好",
        )
        self.assertFalse(ok)
        self.assertIn("王阳", reason)

    def test_blank_interviewer_speaker_still_passes(self):
        ok, _ = rules._verify_transcript_owner(
            "周文达", "周子杰",
            "文字记录:线上面试-后端开发-周文达",
            " 10:00\n你好\n@周文达 10:01\n你好",
        )
        self.assertTrue(ok)


if __name__ == "__main__":
    unittest.main()
