import unittest
from unittest import mock

import rules


class ImmediateThread:
    def __init__(self, target, args=(), daemon=None):
        self.target = target
        self.args = args

    def start(self):
        return None


class AihrChannelTest(unittest.TestCase):
    def setUp(self):
        self.opts = (["标准岗位"], ["标准大类"], ["AI-HR", "BOSS-玄"], ["通过"])
        self.full = {
            "record_id": "src-1",
            "fields": {
                "姓名": "测试候选人",
                "联系方式": "13800000000",
                "AI HR结论": "通过",
            },
            "last_modified_by": {"id": "ou_interviewer"},
        }

    def test_sync_writes_aihr_channel_immediately(self):
        created = {}

        def create_record(_app, _table, fields):
            created.update(fields)
            return "rec-new"

        with mock.patch.object(rules.cfg, "DRY_RUN", False), \
             mock.patch.object(rules.fs, "create_record", side_effect=create_record), \
             mock.patch.object(rules._threading, "Thread", ImmediateThread):
            self.assertTrue(
                rules._do_sync(
                    self.full, self.opts, None, "candidate-1", self.full["fields"]
                )
            )

        self.assertEqual(created["渠道"], "AI-HR")
        self.assertIs(created["AI触达"], False)
        self.assertEqual(created["一面面试官"], [{"id": "ou_interviewer"}])
        self.assertEqual(created["简历筛选"], "通过")

    def test_sync_strips_boss_experience_suffix_from_candidate_name(self):
        created = {}
        self.full["fields"]["姓名"] = "王阳 2年"

        with mock.patch.object(rules.cfg, "DRY_RUN", False), \
             mock.patch.object(
                 rules.fs,
                 "create_record",
                 side_effect=lambda _app, _table, fields: (
                     created.update(fields) or "rec-new"
                 ),
             ), \
             mock.patch.object(rules._threading, "Thread", ImmediateThread):
            self.assertTrue(
                rules._do_sync(
                    self.full, self.opts, None, "candidate-1", self.full["fields"]
                )
            )

        self.assertEqual(created["姓名"], "王阳")

    def test_reach_payload_also_uses_clean_candidate_name(self):
        fields = {
            "姓名": "王阳 2年",
            "联系方式": "13800000000",
            "岗位": "后端工程师",
            "一面面试官": [{"id": "ou_1", "name": "杨斯惠"}],
            "一面时间": 1785315600000,
            "面试评价": "https://example.com/eval",
        }

        with mock.patch.object(rules.requests, "post") as post:
            rules._invite("recvqErHwifscN", fields, "一面")

        self.assertEqual(post.call_args.kwargs["json"]["name"], "王阳")

    def test_enrichment_cannot_overwrite_channel_with_model_result(self):
        patches = []

        with mock.patch.object(rules.cfg, "DRY_RUN", False), \
             mock.patch.object(
                 rules.doubao,
                 "classify_position",
                 return_value={"岗位": "标准岗位", "大类": "标准大类", "渠道": "BOSS-玄"},
             ), \
             mock.patch.object(
                 rules.fs, "update_record",
                 side_effect=lambda _app, _table, _rid, fields: patches.append(fields.copy())
             ), \
             mock.patch.object(
                 rules.fs, "get_record",
                 return_value={"fields": {"岗位": "标准岗位", "一面面试官": []}},
             ), \
             mock.patch.object(rules.mianping, "generate", return_value="https://example/doc"):
            rules._enrich_candidate(
                "rec-new", "测试候选人", self.full["fields"], self.opts, True
            )

        self.assertEqual(patches[0]["渠道"], "AI-HR")
        self.assertNotEqual(patches[0]["渠道"], "BOSS-玄")


if __name__ == "__main__":
    unittest.main()
