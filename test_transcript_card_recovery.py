import copy
import unittest
from unittest import mock

import rules


TRANSCRIPT_TOKEN = "VBxYd7k6bod98WxftYjcPDZ6n5d"
TRANSCRIPT_URL = f"https://juzihudong.feishu.cn/docx/{TRANSCRIPT_TOKEN}"
EVAL_TOKEN = "AyOndj8o7oJXQ9x3LyOcojDInDg"
EVAL_URL = f"https://juzihudong.feishu.cn/docx/{EVAL_TOKEN}"
OLD_URL = "https://juzihudong.feishu.cn/docx/OldTranscriptToken123456789"
CARD_ROLLOUT_MS = 1785307586000


class FakeFs:
    def __init__(self, transcript_url=TRANSCRIPT_URL, plain_text=False):
        self.transcript_url = transcript_url
        self.plain_text = plain_text
        self.get_calls = []

    def get_record(self, app, table, rid, automatic=False, text_field_as_array=False):
        self.get_calls.append((rid, text_field_as_array))
        value = (
            [{"text": self.transcript_url, "type": "text"}]
            if self.plain_text
            else [{
                "link": self.transcript_url,
                "token": self.transcript_url.rsplit("/", 1)[-1],
                "text": "文字记录：线上面试-hr实习生-史晓勤 2026年7月29日",
            }]
        )
        return {
            "record_id": rid,
            "fields": {
                "逐字稿链接": value,
                "面试评价": [{
                    "link": EVAL_URL,
                    "token": EVAL_TOKEN,
                    "text": "面试评价-HR-史晓勤",
                }],
            },
        }


def _record(modified_ms=None):
    record = {
        "record_id": "recvqJaettkm1Y",
        "fields": {
            "姓名": "史晓勤",
            "岗位": "HR",
            "逐字稿链接": "文字记录：线上面试-hr实习生-史晓勤 2026年7月29日",
            "面试评价": "面试评价-HR-史晓勤",
            "一面面试官": [{"id": "ou_1", "name": "张玄玄"}],
        },
    }
    if modified_ms is not None:
        record["last_modified_time"] = str(modified_ms)
    return record


def _dirty_name_record(modified_ms=None):
    record = _record(modified_ms)
    record["record_id"] = "recvqErHwifscN"
    record["fields"]["姓名"] = "王阳 2年"
    record["fields"]["岗位"] = "后端工程师"
    record["fields"]["逐字稿链接"] = (
        "文字记录：线上面试-后端-王阳 2026年7月29日"
    )
    record["fields"]["一面面试官"] = [{"id": "ou_1", "name": "杨斯惠"}]
    return record


class TranscriptCardRecoveryTest(unittest.TestCase):
    def test_recovers_original_url_from_rich_text_record(self):
        fs = FakeFs()
        state = {}
        with mock.patch.object(rules, "fs", fs):
            url = rules._resolve_transcript_doc_url(
                "recvqJaettkm1Y",
                "文字记录：线上面试-hr实习生-史晓勤 2026年7月29日",
                state,
            )

        self.assertEqual(url, TRANSCRIPT_URL)
        self.assertEqual(
            state["transcript_docs"]["recvqJaettkm1Y"],
            TRANSCRIPT_URL,
        )
        self.assertEqual(fs.get_calls, [("recvqJaettkm1Y", True)])

    def test_recovers_raw_url_stored_as_rich_text_segment(self):
        fs = FakeFs(plain_text=True)
        state = {}
        with mock.patch.object(rules, "fs", fs):
            url = rules._resolve_transcript_doc_url(
                "recvqJaettkm1Y",
                "文字记录：线上面试-hr实习生-史晓勤 2026年7月29日",
                state,
            )

        self.assertEqual(url, TRANSCRIPT_URL)
        self.assertEqual(
            state["transcript_docs"]["recvqJaettkm1Y"],
            TRANSCRIPT_URL,
        )

    def test_changed_card_overrides_persisted_old_url(self):
        fs = FakeFs()
        state = {
            "transcript_docs": {"recvqJaettkm1Y": OLD_URL},
        }
        with mock.patch.object(rules, "fs", fs):
            url = rules._resolve_transcript_doc_url(
                "recvqJaettkm1Y",
                "新的逐字稿标题",
                state,
            )

        self.assertEqual(url, TRANSCRIPT_URL)
        self.assertEqual(
            state["transcript_docs"]["recvqJaettkm1Y"],
            TRANSCRIPT_URL,
        )

    def test_unchanged_record_uses_cached_url_without_rich_read(self):
        fs = FakeFs()
        state = {
            "transcript_docs": {"recvqJaettkm1Y": TRANSCRIPT_URL},
            "transcript_doc_modified": {"recvqJaettkm1Y": "1785314079000"},
        }
        with mock.patch.object(rules, "fs", fs):
            url = rules._resolve_transcript_doc_url(
                "recvqJaettkm1Y",
                "文字记录：线上面试-测试-李宛妮",
                state,
                "1785314079000",
            )

        self.assertEqual(url, TRANSCRIPT_URL)
        self.assertEqual(fs.get_calls, [])

    def test_modified_record_refreshes_cached_card_url(self):
        fs = FakeFs()
        state = {
            "transcript_docs": {"recvqJaettkm1Y": OLD_URL},
            "transcript_doc_modified": {"recvqJaettkm1Y": "1785310000000"},
        }
        with mock.patch.object(rules, "fs", fs):
            url = rules._resolve_transcript_doc_url(
                "recvqJaettkm1Y",
                "文字记录：线上面试-测试-李宛妮",
                state,
                "1785314079000",
            )

        self.assertEqual(url, TRANSCRIPT_URL)
        self.assertEqual(fs.get_calls, [("recvqJaettkm1Y", True)])

    def test_first_start_seeds_existing_card_without_generating(self):
        fs = FakeFs()
        state = {}
        saved = []
        with mock.patch.object(rules, "fs", fs), \
             mock.patch.object(rules, "_load_state", return_value=state), \
             mock.patch.object(
                 rules,
                 "_save_state",
                 side_effect=lambda value: saved.append(copy.deepcopy(value)),
             ), \
             mock.patch.object(rules, "_read_transcript_meta") as read_meta:
            self.assertEqual(rules.rule9_interview_eval([_record()]), 0)

        read_meta.assert_not_called()
        self.assertTrue(saved[-1]["evaled_seeded"])
        self.assertEqual(
            saved[-1]["evaled"]["recvqJaettkm1Y"],
            "SEED",
        )

    def test_existing_install_recovers_card_and_reaches_eval_flow(self):
        fs = FakeFs()
        state = {"evaled_seeded": True, "evaled_card_migration_v1": True}
        saved = []
        transcript = "史晓勤 00:01\n" + "这是面试逐字稿内容。" * 40
        with mock.patch.object(rules, "fs", fs), \
             mock.patch.object(rules, "_load_state", return_value=state), \
             mock.patch.object(
                 rules,
                 "_save_state",
                 side_effect=lambda value: saved.append(copy.deepcopy(value)),
             ), \
             mock.patch.object(
                 rules,
                 "_read_transcript_meta",
                 return_value=("文字记录：线上面试-HR-史晓勤 2026年7月29日", transcript),
             ), \
             mock.patch.object(rules.mianping, "round_has_eval", return_value=False), \
             mock.patch.object(rules.standards, "prompt_shell", return_value="面评规则"), \
             mock.patch.object(rules.standards, "rubric_for", return_value="HR标准"), \
             mock.patch.object(rules.cfg, "DRY_RUN", True):
            self.assertEqual(rules.rule9_interview_eval([_record()]), 0)

        self.assertEqual(
            saved[-1]["evaled"]["recvqJaettkm1Y"],
            TRANSCRIPT_URL,
        )

    def test_3085_dirty_name_reaches_eval_flow_with_clean_prompt_name(self):
        fs = FakeFs()
        state = {"evaled_seeded": True, "evaled_card_migration_v1": True}
        saved = []
        transcript = "王阳 00:01\n" + "这是面试逐字稿内容。" * 40
        with mock.patch.object(rules, "fs", fs), \
             mock.patch.object(rules, "_load_state", return_value=state), \
             mock.patch.object(
                 rules,
                 "_save_state",
                 side_effect=lambda value: saved.append(copy.deepcopy(value)),
             ), \
             mock.patch.object(
                 rules,
                 "_read_transcript_meta",
                 return_value=(
                     "文字记录：线上面试-后端-王阳 2026年7月29日",
                     transcript,
                 ),
             ), \
             mock.patch.object(rules.mianping, "round_has_eval", return_value=False), \
             mock.patch.object(rules.standards, "prompt_shell", return_value="面评规则"), \
             mock.patch.object(rules.standards, "rubric_for", return_value="后端标准"), \
             mock.patch.object(rules.cfg, "DRY_RUN", True), \
             self.assertLogs("rules", level="INFO") as logs:
            self.assertEqual(
                rules.rule9_interview_eval([_dirty_name_record()]),
                0,
            )

        self.assertTrue(any("规则⑨面后面评: 王阳" in line for line in logs.output))
        self.assertEqual(
            saved[-1]["evaled"]["recvqErHwifscN"],
            TRANSCRIPT_URL,
        )

    def test_existing_eval_card_is_reused_instead_of_creating_duplicate(self):
        fs = FakeFs()
        state = {"evaled_seeded": True, "evaled_card_migration_v1": True}
        transcript = "史晓勤 00:01\n" + "这是面试逐字稿内容。" * 40
        eval_data = {
            "结论": "考虑一下，74分",
            "一句话总结": "符合基础要求。",
            "优点": [],
            "缺点": [],
            "基本信息": "",
            "求职进展": "",
            "求职期望": "",
            "工作情况": "",
            "个人情况": "",
            "总分": 74,
            "分项打分": [
                {"维度": "综合", "得分": 74, "满分": 100, "简评": "符合基础要求。"}
            ],
            "补充判断": "",
        }
        with mock.patch.object(rules, "fs", fs), \
             mock.patch.object(rules, "_load_state", return_value=state), \
             mock.patch.object(rules, "_save_state"), \
             mock.patch.object(
                 rules,
                 "_read_transcript_meta",
                 return_value=("文字记录：线上面试-HR-史晓勤 2026年7月29日", transcript),
             ), \
             mock.patch.object(rules.standards, "prompt_shell", return_value="面评规则"), \
             mock.patch.object(rules.standards, "rubric_for", return_value="HR标准"), \
             mock.patch.object(rules.doubao, "ask", return_value="{}"), \
             mock.patch.object(rules.doubao, "parse_json", return_value=eval_data), \
             mock.patch.object(rules.mianping, "round_has_eval", return_value=False), \
             mock.patch.object(rules.mianping, "insert_round_eval", return_value="一面之后") as insert_eval, \
             mock.patch.object(rules.mianping, "generate") as generate, \
             mock.patch.object(rules.cfg, "DRY_RUN", False):
            self.assertEqual(rules.rule9_interview_eval([_record()]), 1)

        generate.assert_not_called()
        self.assertEqual(insert_eval.call_args.args[1], EVAL_TOKEN)
        self.assertEqual(insert_eval.call_args.kwargs["interviewer_name"], "张玄玄")
        self.assertEqual(state["mianping_docs"]["recvqJaettkm1Y"], EVAL_URL)
        self.assertEqual(state["evaled"]["recvqJaettkm1Y"], TRANSCRIPT_URL)

    def test_existing_round_content_is_seeded_without_duplicate_eval(self):
        fs = FakeFs()
        state = {"evaled_seeded": True, "evaled_card_migration_v1": True}
        transcript = "史晓勤 00:01\n" + "这是面试逐字稿内容。" * 40
        with mock.patch.object(rules, "fs", fs), \
             mock.patch.object(rules, "_load_state", return_value=state), \
             mock.patch.object(rules, "_save_state"), \
             mock.patch.object(
                 rules,
                 "_read_transcript_meta",
                 return_value=("文字记录：线上面试-HR-史晓勤 2026年7月29日", transcript),
             ), \
             mock.patch.object(rules.mianping, "round_has_eval", return_value=True), \
             mock.patch.object(rules.doubao, "ask") as ask, \
             mock.patch.object(rules.mianping, "insert_round_eval") as insert_eval, \
             mock.patch.object(rules.mianping, "generate") as generate, \
             mock.patch.object(rules.cfg, "DRY_RUN", False):
            self.assertEqual(rules.rule9_interview_eval([_record()]), 0)

        ask.assert_not_called()
        insert_eval.assert_not_called()
        generate.assert_not_called()
        self.assertEqual(state["evaled"]["recvqJaettkm1Y"], TRANSCRIPT_URL)
        self.assertEqual(state["mianping_docs"]["recvqJaettkm1Y"], EVAL_URL)

    def test_same_doc_token_with_copylink_query_is_not_reprocessed(self):
        fs = FakeFs(transcript_url=TRANSCRIPT_URL + "?from=from_copylink")
        state = {
            "evaled_seeded": True,
            "evaled_card_migration_v1": True,
            "evaled": {"recvqJaettkm1Y": TRANSCRIPT_URL},
        }
        with mock.patch.object(rules, "fs", fs), \
             mock.patch.object(rules, "_load_state", return_value=state), \
             mock.patch.object(rules, "_save_state"), \
             mock.patch.object(rules, "_read_transcript_meta") as read_meta:
            self.assertEqual(rules.rule9_interview_eval([_record()]), 0)

        read_meta.assert_not_called()

    def test_card_rollout_migration_seeds_old_records_only(self):
        fs = FakeFs()
        state = {"evaled_seeded": True}
        old_record = _record(CARD_ROLLOUT_MS - 1)
        with mock.patch.object(rules, "fs", fs), \
             mock.patch.object(rules, "_load_state", return_value=state), \
             mock.patch.object(rules, "_save_state"), \
             mock.patch.object(rules, "_read_transcript_meta") as read_meta:
            self.assertEqual(rules.rule9_interview_eval([old_record]), 0)

        read_meta.assert_not_called()
        self.assertTrue(state["evaled_card_migration_v1"])
        self.assertEqual(
            state["evaled"]["recvqJaettkm1Y"],
            "SEED",
        )

    def test_card_rollout_migration_keeps_new_records_pending(self):
        fs = FakeFs()
        state = {"evaled_seeded": True}
        new_record = _record(CARD_ROLLOUT_MS + 1)
        transcript = "史晓勤 00:01\n" + "这是面试逐字稿内容。" * 40
        with mock.patch.object(rules, "fs", fs), \
             mock.patch.object(rules, "_load_state", return_value=state), \
             mock.patch.object(rules, "_save_state"), \
             mock.patch.object(
                 rules,
                 "_read_transcript_meta",
                 return_value=("文字记录：线上面试-HR-史晓勤 2026年7月29日", transcript),
             ), \
             mock.patch.object(rules.mianping, "round_has_eval", return_value=False), \
             mock.patch.object(rules.standards, "prompt_shell", return_value="面评规则"), \
             mock.patch.object(rules.standards, "rubric_for", return_value="HR标准"), \
             mock.patch.object(rules.cfg, "DRY_RUN", True):
            self.assertEqual(rules.rule9_interview_eval([new_record]), 0)

        self.assertEqual(
            state["evaled"]["recvqJaettkm1Y"],
            TRANSCRIPT_URL,
        )


if __name__ == "__main__":
    unittest.main()
