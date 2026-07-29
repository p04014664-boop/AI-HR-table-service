import copy
import unittest
from unittest import mock

import mianping
import rules


DOC_TOKEN = "AyOndj8o7oJXQ9x3LyOcojDInDg"
DOC_URL = f"https://juzihudong.feishu.cn/docx/{DOC_TOKEN}"


def _text(block_type, key, content):
    return {
        "block_id": key,
        "block_type": block_type,
        {
            4: "heading2",
            5: "heading3",
        }[block_type]: {
            "elements": [{"text_run": {"content": content}}],
        },
    }


class FakeFs:
    def __init__(self):
        self.title = "面试评价-xx岗位-史晓勤"
        self.root = {
            "block_id": DOC_TOKEN,
            "children": ["resume", "evaluation", "round1", "round2"],
        }
        self.blocks = [
            self.root,
            _text(4, "resume", "二、简历"),
            _text(4, "evaluation", "三、面试评价"),
            _text(5, "round1", "一面："),
            _text(5, "round2", "二面："),
        ]
        self.title_updates = []
        self.section_updates = []
        self.record_updates = []

    def get_doc_title(self, _doc_id):
        return self.title

    def update_doc_title(self, _doc_id, title):
        self.title_updates.append(title)
        self.title = title

    def doc_blocks(self, _doc_id):
        return self.blocks

    def replace_section(self, _doc_id, start, end, blocks):
        self.section_updates.append((start, end, blocks))

    def update_record(self, app, table, rid, fields):
        self.record_updates.append((app, table, rid, fields))

    def get_record(self, app, table, rid, text_field_as_array=False):
        return None


class FakeUser:
    def authorized(self):
        return True

    def search_docs(self, _query, count=20):
        return [{"title": "面试评价-xx岗位-史晓勤", "token": DOC_TOKEN}]


class MianpingMetadataSyncTest(unittest.TestCase):
    def test_resync_updates_title_and_first_round_interviewer(self):
        fs = FakeFs()

        changed = mianping.resync(
            fs,
            DOC_TOKEN,
            "史晓勤",
            "HR",
            {},
            interviewer_name="张玄玄",
            current_title=fs.title,
        )

        self.assertEqual(changed, ["title", "interviewer"])
        self.assertEqual(fs.title_updates, ["面试评价-HR-史晓勤"])
        self.assertEqual(len(fs.section_updates), 1)
        start, end, blocks = fs.section_updates[0]
        self.assertEqual((start, end), (2, 3))
        self.assertEqual(mianping._block_text(blocks[0]), "一面：张玄玄")

    def test_resync_clears_removed_interviewer(self):
        fs = FakeFs()
        fs.title = "面试评价-HR-史晓勤"
        fs.blocks[3] = _text(5, "round1", "一面：张玄玄")

        changed = mianping.resync(
            fs,
            DOC_TOKEN,
            "史晓勤",
            "HR",
            {},
            interviewer_name="",
            current_title=fs.title,
        )

        self.assertEqual(changed, ["interviewer"])
        self.assertEqual(
            mianping._block_text(fs.section_updates[0][2][0]),
            "一面：",
        )

    def test_round_without_body_is_not_marked_evaluated(self):
        self.assertFalse(mianping.round_has_eval(FakeFs(), DOC_TOKEN, "一面"))

    def test_old_template_paragraph_round_boundary_is_not_eval_body(self):
        fs = FakeFs()
        fs.blocks[4] = {
            "block_id": "round2",
            "block_type": 2,
            "text": {
                "elements": [{
                    "text_run": {"content": "二面："},
                }],
            },
        }
        self.assertFalse(mianping.round_has_eval(fs, DOC_TOKEN, "一面"))

    def test_legacy_doc_body_after_eval_section_counts_as_existing_eval(self):
        fs = FakeFs()
        fs.root["children"] = ["evaluation", "legacy-conclusion"]
        fs.blocks = [
            fs.root,
            _text(4, "evaluation", "三、面试评价"),
            {
                "block_id": "legacy-conclusion",
                "block_type": 2,
                "text": {
                    "elements": [{
                        "text_run": {"content": "结论：不推"},
                    }],
                },
            },
        ]

        self.assertTrue(mianping.round_has_eval(fs, DOC_TOKEN, "一面"))

    def test_empty_legacy_eval_section_is_not_marked_evaluated(self):
        fs = FakeFs()
        fs.root["children"] = ["evaluation", "blank"]
        fs.blocks = [
            fs.root,
            _text(4, "evaluation", "三、面试评价"),
            {
                "block_id": "blank",
                "block_type": 2,
                "text": {"elements": []},
            },
        ]

        self.assertFalse(mianping.round_has_eval(fs, DOC_TOKEN, "一面"))

    def test_round_with_body_is_marked_evaluated(self):
        fs = FakeFs()
        fs.root["children"].insert(3, "conclusion")
        fs.blocks.append({
            "block_id": "conclusion",
            "block_type": 2,
            "text": {
                "elements": [{
                    "text_run": {"content": "结论：推，81分"},
                }],
            },
        })
        self.assertTrue(mianping.round_has_eval(fs, DOC_TOKEN, "一面"))

    def test_interviewer_notes_without_conclusion_do_not_block_ai_eval(self):
        fs = FakeFs()
        fs.root["children"].insert(3, "candidate-notes")
        fs.blocks.append({
            "block_id": "candidate-notes",
            "block_type": 2,
            "text": {
                "elements": [{
                    "text_run": {
                        "content": "基本信息：2周前离职，目前在北京，8月10日到岗"
                    },
                }],
            },
        })

        self.assertFalse(mianping.round_has_eval(fs, DOC_TOKEN, "一面"))

    def test_ascii_colon_conclusion_is_also_marked_evaluated(self):
        fs = FakeFs()
        fs.root["children"].insert(3, "conclusion")
        fs.blocks.append({
            "block_id": "conclusion",
            "block_type": 2,
            "text": {
                "elements": [{
                    "text_run": {"content": "结论: 推，81分"},
                }],
            },
        })

        self.assertTrue(mianping.round_has_eval(fs, DOC_TOKEN, "一面"))

    def test_insert_eval_preserves_existing_interviewer_notes(self):
        fs = FakeFs()
        fs.root["children"].insert(3, "candidate-notes")
        note = {
            "block_id": "candidate-notes",
            "block_type": 2,
            "text": {
                "elements": [{
                    "text_run": {"content": "基本信息：2周前离职，目前在北京"},
                }],
            },
        }
        fs.blocks.append(note)

        where = mianping.insert_round_eval(
            fs,
            DOC_TOKEN,
            "一面",
            {"结论": "推，81分"},
            interviewer_name="杨斯惠",
        )

        self.assertEqual(where, "「一面」之后")
        start, end, _blocks = fs.section_updates[-1]
        self.assertEqual((start, end), (3, 3))
        self.assertIn(note, fs.blocks)

    def test_insert_eval_creates_native_round_heading_for_legacy_doc(self):
        fs = FakeFs()
        fs.root["children"] = ["evaluation", "legacy-note"]
        fs.blocks = [
            fs.root,
            _text(4, "evaluation", "三、面试评价"),
            {
                "block_id": "legacy-note",
                "block_type": 2,
                "text": {
                    "elements": [{
                        "text_run": {"content": "基本信息：旧人工记录"},
                    }],
                },
            },
        ]

        where = mianping.insert_round_eval(
            fs,
            DOC_TOKEN,
            "一面",
            {"结论": "推，81分"},
            interviewer_name="杨斯惠",
        )

        self.assertEqual(where, "新建「一面」标题后")
        self.assertEqual(len(fs.section_updates), 2)
        heading_start, heading_end, heading_blocks = fs.section_updates[0]
        self.assertEqual((heading_start, heading_end), (1, 1))
        self.assertEqual(
            mianping._block_text(heading_blocks[0]),
            "一面：杨斯惠",
        )
        eval_start, eval_end, eval_blocks = fs.section_updates[1]
        self.assertEqual((eval_start, eval_end), (2, 2))
        self.assertEqual(
            mianping._block_text(eval_blocks[0]),
            "结论：推，81分",
        )

    def test_ensure_round_heading_is_idempotent(self):
        fs = FakeFs()

        index, created = mianping.ensure_round_heading(
            fs, DOC_TOKEN, "一面", "张玄玄"
        )

        self.assertEqual(index, 3)
        self.assertFalse(created)
        self.assertEqual(len(fs.section_updates), 1)
        self.assertEqual(
            mianping._block_text(fs.section_updates[0][2][0]),
            "一面：张玄玄",
        )

    def test_rule4_recovers_unique_doc_card_and_syncs_once(self):
        fs = FakeFs()
        state = {}
        saved = []
        record = {
            "record_id": "recvqJaettkm1Y",
            "fields": {
                "姓名": "史晓勤",
                "岗位": "HR",
                "备忘录": "手动简历·AI解析",
                "面试评价": "面试评价-xx岗位-史晓勤",
                "一面面试官": [{"id": "ou_1", "name": "张玄玄"}],
            },
        }

        with mock.patch.object(rules, "fs", fs), \
             mock.patch.object(rules, "_fu", FakeUser()), \
             mock.patch.object(rules.cfg, "DRY_RUN", False), \
             mock.patch.object(rules, "_load_state", return_value=state), \
             mock.patch.object(
                 rules,
                 "_save_state",
                 side_effect=lambda value: saved.append(copy.deepcopy(value)),
             ):
            self.assertEqual(rules.rule4_position_correction([record]), 1)

        self.assertEqual(fs.title, "面试评价-HR-史晓勤")
        self.assertEqual(
            saved[-1]["mianping_docs"]["recvqJaettkm1Y"],
            DOC_URL,
        )
        self.assertEqual(
            saved[-1]["mianping_meta"]["recvqJaettkm1Y"],
            "HR|张玄玄|cell:url-only-v1",
        )
        self.assertEqual(
            fs.record_updates[-1][3]["面试评价"],
            DOC_URL,
        )

        fs.title_updates.clear()
        fs.section_updates.clear()
        fs.record_updates.clear()
        with mock.patch.object(rules, "fs", fs), \
             mock.patch.object(rules, "_fu", FakeUser()), \
             mock.patch.object(rules.cfg, "DRY_RUN", False), \
             mock.patch.object(rules, "_load_state", return_value=saved[-1]), \
             mock.patch.object(rules, "_save_state") as save_state:
            self.assertEqual(rules.rule4_position_correction([record]), 0)
            save_state.assert_not_called()
        self.assertEqual(fs.title_updates, [])
        self.assertEqual(fs.section_updates, [])
        self.assertEqual(fs.record_updates, [])

    def test_table_cell_keeps_only_raw_url(self):
        self.assertEqual(
            rules._mianping_cell("面试评价-HR-史晓勤", DOC_URL),
            DOC_URL,
        )

    def test_ambiguous_exact_titles_are_not_used(self):
        class AmbiguousUser(FakeUser):
            def search_docs(self, _query, count=20):
                return [
                    {"title": "面试评价-xx岗位-史晓勤", "token": DOC_TOKEN},
                    {"title": "面试评价-xx岗位-史晓勤", "token": "OtherToken12345678901234"},
                ]

        with mock.patch.object(rules, "fs", FakeFs()), \
             mock.patch.object(rules, "_fu", AmbiguousUser()):
            state = {}
            self.assertEqual(
                rules._resolve_mianping_doc_url(
                    "rec-1", "面试评价-xx岗位-史晓勤", state
                ),
                "",
            )
            self.assertEqual(state, {})


if __name__ == "__main__":
    unittest.main()
