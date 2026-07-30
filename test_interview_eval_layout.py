import datetime
import json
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
        self.inserted_files = []

    def create_doc(self, title, blocks):
        self.created = (title, blocks)
        return "doc-id", "https://example/docx/doc-id"

    def set_mianping_permissions(self, *_args):
        return []

    def insert_file_block(self, doc_id, index, filename, data):
        self.inserted_files.append((doc_id, index, filename, data))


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
                (4, "一、AI 初筛（简历-岗位匹配）"),
                (2, "结论：待定 · 匹配度：待判断"),
                (6, "硬性门槛"),
                (13, "未读取到有效简历摘要，硬性门槛需人工确认。"),
                (6, "匹配亮点"),
                (13, "未读取到有效简历摘要，暂不判断岗位匹配亮点。"),
                (6, "风险与缺口"),
                (13, "未读取到有效简历摘要，风险与缺口需人工核验。"),
                (6, "面试需验证"),
                (13, "结合岗位核心要求，补充验证简历未覆盖的信息。"),
                (4, "二、笔试题"),
                (4, "三、简历"),
                (4, "四、面试评价"),
                (5, "一面：周子杰"),
                (5, "二面："),
                (5, "三面："),
            ],
        )
        self.assertEqual(mianping._block_text(blocks[0]), "一、AI 初筛（简历-岗位匹配）")

    def test_ai_screen_reuses_resume_job_match_logic_with_native_numbering(self):
        screen = {
            "约面建议": "建议约面",
            "匹配度": "高",
            "硬性门槛": ["学历符合", "年限符合"],
            "匹配亮点": ["有 Go 项目经验"],
            "风险与缺口": ["未写高并发规模"],
            "面试需验证": ["核实项目中的个人贡献"],
        }
        with mock.patch.object(
            mianping.standards,
            "rubric_for",
            return_value="后端岗位标准",
        ), mock.patch.object(
            mianping.doubao,
            "ask",
            return_value=json.dumps(screen, ensure_ascii=False),
        ) as ask:
            blocks = mianping.ai_section(
                FakeFs(),
                "后端工程师",
                {"简历摘要": "本科，2年 Go 后端开发经验。"},
            )

        self.assertEqual(mianping._block_text(blocks[0]), "一、AI 初筛（简历-岗位匹配）")
        self.assertEqual(mianping._block_text(blocks[1]), "结论：建议约面 · 匹配度：高")
        self.assertEqual(
            [mianping._block_text(block) for block in blocks if block["block_type"] == 13],
            [
                "学历符合",
                "年限符合",
                "有 Go 项目经验",
                "未写高并发规模",
                "核实项目中的个人贡献",
            ],
        )
        prompt = ask.call_args.args[0]
        self.assertIn("后端岗位标准", prompt)
        self.assertIn("本科，2年 Go 后端开发经验。", prompt)
        self.assertIn("严禁评估沟通表达", prompt)
        self.assertIn("严禁打分", prompt)

    def test_ai_screen_without_resume_is_explicit_and_does_not_call_model(self):
        with mock.patch.object(mianping.doubao, "ask") as ask, \
             mock.patch.object(mianping.standards, "rubric_for") as rubric:
            blocks = mianping.ai_section(FakeFs(), "后端工程师", {})

        ask.assert_not_called()
        rubric.assert_not_called()
        self.assertEqual(mianping._block_text(blocks[1]), "结论：待定 · 匹配度：待判断")
        self.assertEqual(
            [mianping._block_text(block) for block in blocks if block["block_type"] == 6],
            ["硬性门槛", "匹配亮点", "风险与缺口", "面试需验证"],
        )
        self.assertIn("未读取到有效简历摘要", mianping._block_text(blocks[3]))

    def test_ai_screen_keeps_all_sections_when_model_returns_empty_lists(self):
        screen = {
            "约面建议": "待定",
            "匹配度": "中",
            "硬性门槛": [],
            "匹配亮点": [],
            "风险与缺口": [],
            "面试需验证": [],
        }
        with mock.patch.object(
            mianping.standards,
            "rubric_for",
            return_value="后端岗位标准",
        ), mock.patch.object(
            mianping.doubao,
            "ask",
            return_value=json.dumps(screen, ensure_ascii=False),
        ):
            blocks = mianping.ai_section(
                FakeFs(),
                "后端工程师",
                {"简历摘要": "本科，2年 Go 后端开发经验。"},
            )

        self.assertEqual(
            [mianping._block_text(block) for block in blocks if block["block_type"] == 6],
            ["硬性门槛", "匹配亮点", "风险与缺口", "面试需验证"],
        )
        self.assertEqual(
            len([block for block in blocks if block["block_type"] == 13]),
            4,
        )

    def test_ai_screen_model_failure_keeps_fixed_sections(self):
        with mock.patch.object(
            mianping.standards,
            "rubric_for",
            return_value="后端岗位标准",
        ), mock.patch.object(
            mianping.doubao,
            "ask",
            side_effect=RuntimeError("model unavailable"),
        ):
            blocks = mianping.ai_section(
                FakeFs(),
                "后端工程师",
                {"简历摘要": "本科，2年 Go 后端开发经验。"},
            )

        self.assertEqual(mianping._block_text(blocks[1]), "结论：待定 · 匹配度：待判断")
        self.assertEqual(
            [mianping._block_text(block) for block in blocks if block["block_type"] == 6],
            ["硬性门槛", "匹配亮点", "风险与缺口", "面试需验证"],
        )
        self.assertEqual(
            len([block for block in blocks if block["block_type"] == 13]),
            4,
        )

    def test_resume_file_is_inserted_after_dynamic_ai_screen(self):
        fs = FakeFs()
        screen_blocks = [
            mianping._h2("一、AI 初筛（简历-岗位匹配）"),
            mianping._p("结论：建议约面 · 匹配度：高"),
            mianping._h4("匹配亮点"),
            mianping._ol("有 Go 项目经验"),
        ]
        with mock.patch.object(
            mianping,
            "ai_section",
            return_value=screen_blocks,
        ):
            mianping.generate(
                fs,
                "周文达",
                "后端工程师",
                {"简历摘要": "测试"},
                resume_data=b"%PDF-test",
                resume_name="周文达.pdf",
            )

        self.assertEqual(
            fs.inserted_files,
            [("doc-id", 6, "周文达.pdf", b"%PDF-test")],
        )
        _title, blocks = fs.created
        self.assertEqual(mianping._block_text(blocks[5]), "三、简历")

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
