"""候选人卡片只读接口测试(第二步:侧边栏拉进度表现有字段)。

契约:
- 纯读。绝不写表(不得调 update_record/create_record)。
- 无 API_TOKEN 配置时 fail-closed(PII 接口宁可不可用,不可裸奔)。
- 简历附件不给飞书原始 url(需 Bearer 头,浏览器点不开),给自家代理路径。

运行:python3 -m unittest test_candidate_api -v
"""
import unittest
from unittest.mock import MagicMock, patch

import api


PROG_FIELDS = {
    "姓名": "张三",
    "联系方式": "13800000000",
    "岗位": "后端工程师",
    "岗位大类": "后端",
    "候选人身份": "应届生",
    "渠道": "BOSS直聘",
    "简历筛选": "通过",
    "一面面试官": "李四",
    "触达状态": "已约面",
    "面试评价": {"text": "面评文档", "link": "https://feishu/doc/eval-1"},
    "备忘录": "沟通顺畅",
    "简历": [{"file_token": "tok-resume-1", "name": "张三-简历.pdf",
              "url": "https://open.feishu.cn/open-apis/drive/v1/medias/tok-resume-1/download"}],
}


class CandidateReadApiTest(unittest.TestCase):
    # ── 字段返回 ──
    @patch("api._locate", return_value=("rec-1", PROG_FIELDS))
    def test_returns_progress_fields(self, _loc):
        r = api._candidate("rec-1", "")
        self.assertTrue(r["found"])
        self.assertEqual(r["dataId"], "rec-1")
        self.assertEqual(r["name"], "张三")
        self.assertEqual(r["position"], "后端工程师")
        self.assertEqual(r["positionCategory"], "后端")
        self.assertEqual(r["identity"], "应届生")
        self.assertEqual(r["channel"], "BOSS直聘")
        self.assertEqual(r["screening"], "通过")
        self.assertEqual(r["interviewer"], "李四")
        self.assertEqual(r["reachStatus"], "已约面")
        self.assertEqual(r["memo"], "沟通顺畅")

    @patch("api._locate", return_value=("rec-1", PROG_FIELDS))
    def test_eval_doc_link_extracted(self, _loc):
        # 侧边栏要能点开,所以超链接单元格取 link 而非展示文本
        # (与第一步 mongo 卡片的 evalDoc 语义保持一致:都是 URL)
        r = api._candidate("rec-1", "")
        self.assertEqual(r["evalDoc"], "https://feishu/doc/eval-1")

    # ── 简历附件:给代理路径,不泄露需鉴权的飞书 url ──
    @patch("api._locate", return_value=("rec-1", PROG_FIELDS))
    def test_resume_exposed_as_proxy_path(self, _loc):
        r = api._candidate("rec-1", "")
        self.assertEqual(r["resumeName"], "张三-简历.pdf")
        self.assertTrue(r["hasResume"])
        # 必须是自家代理路径(带 dataId),而不是 open.feishu.cn 的原始链接
        self.assertIn("/candidate/resume", r["resumeUrl"])
        self.assertIn("rec-1", r["resumeUrl"])
        self.assertNotIn("open.feishu.cn", r["resumeUrl"])

    @patch("api._locate", return_value=("rec-2", {"姓名": "李五"}))
    def test_no_resume_attachment_is_safe(self, _loc):
        r = api._candidate("rec-2", "")
        self.assertTrue(r["found"])
        self.assertFalse(r["hasResume"])
        self.assertEqual(r["resumeUrl"], "")
        self.assertEqual(r["resumeName"], "")

    # ── 查不到 ──
    @patch("api._locate", return_value=(None, None))
    def test_not_found(self, _loc):
        r = api._candidate("", "19900000000")
        self.assertFalse(r["found"])

    def test_empty_query_does_not_hit_table(self):
        with patch("api._locate") as loc:
            r = api._candidate("", "")
            self.assertFalse(r["found"])
            loc.assert_not_called()

    # ── 纯读:绝不写表 ──
    @patch("api._locate", return_value=("rec-1", PROG_FIELDS))
    def test_never_writes_table(self, _loc):
        fake = MagicMock()
        with patch("api.fs", fake):
            api._candidate("rec-1", "")
        fake.update_record.assert_not_called()
        fake.create_record.assert_not_called()
        fake.batch_update.assert_not_called()

    # ── 鉴权:未配置 token 时 fail-closed ──
    def test_auth_fails_closed_when_token_unset(self):
        with patch.object(api.cfg, "API_TOKEN", ""):
            self.assertFalse(api._auth_ok({}))
            self.assertFalse(api._auth_ok({"X-AIHR-Token": "anything"}))

    def test_auth_requires_matching_token(self):
        with patch.object(api.cfg, "API_TOKEN", "s3cret"):
            self.assertTrue(api._auth_ok({"X-AIHR-Token": "s3cret"}))
            self.assertFalse(api._auth_ok({"X-AIHR-Token": "wrong"}))
            self.assertFalse(api._auth_ok({}))


if __name__ == "__main__":
    unittest.main()
