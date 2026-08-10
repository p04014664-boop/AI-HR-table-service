"""面评文档按岗位归档到飞书文件夹。

契约:
- 未配置任何映射 → 不传 folder_token，行为与旧版完全一致(建在秒聘应用空间、不归档)。
- 具体【岗位】映射优先于【岗位大类】，都没命中用默认目录。
- 主路径 = 直接带 folder_token 一步建进目标文件夹(2026-08-10 生产实测可行:秒聘被加为该
  文件夹协作者·可编辑即可，官方文档说的「只能指定应用自己创建的文件夹」不成立)。
- 某个文件夹漏给应用权限时 → 退回「建在应用空间 + 尝试 move 归档」。
- 归档失败只告警：文档必须照样建出来并设权限，绝不因归档失败丢掉面评。

运行:python3 -m unittest test_mianping_folder -v
"""
import unittest
from unittest.mock import MagicMock, patch

import config
import feishu
import mianping


class _Cfg:
    def __init__(self, folders=None, default=""):
        self.MIANPING_FOLDERS = folders or {}
        self.MIANPING_FOLDER_DEFAULT = default


class FolderMappingParseTest(unittest.TestCase):
    def test_parses_pairs(self):
        self.assertEqual(config._kv("研发=tokA,产品=tokB"),
                         {"研发": "tokA", "产品": "tokB"})

    def test_trims_whitespace(self):
        self.assertEqual(config._kv(" 研发 = tokA "), {"研发": "tokA"})

    def test_ignores_blank_and_malformed(self):
        self.assertEqual(config._kv(""), {})
        self.assertEqual(config._kv("研发"), {})          # 没有 = 号
        self.assertEqual(config._kv("研发=,=tokB"), {})   # 键或值为空

    def test_token_may_contain_equals(self):
        # 只按第一个 = 切分，token 里带 = 不会被截断
        self.assertEqual(config._kv("研发=tok=A"), {"研发": "tok=A"})


class FolderResolutionTest(unittest.TestCase):
    def test_position_mapping_wins_over_category(self):
        cfg = _Cfg({"研发": "folder-rd", "后端工程师": "folder-backend"})
        self.assertEqual(mianping.folder_for(cfg, "后端工程师", "研发"), "folder-backend")

    def test_falls_back_to_category(self):
        cfg = _Cfg({"研发": "folder-rd"})
        self.assertEqual(mianping.folder_for(cfg, "后端工程师", "研发"), "folder-rd")

    def test_falls_back_to_default(self):
        cfg = _Cfg({"研发": "folder-rd"}, default="folder-inbox")
        self.assertEqual(mianping.folder_for(cfg, "HR", "职能"), "folder-inbox")

    def test_no_config_means_no_archiving(self):
        self.assertEqual(mianping.folder_for(_Cfg(), "后端工程师", "研发"), "")

    def test_blank_position_and_category_are_safe(self):
        cfg = _Cfg({"研发": "folder-rd"})
        self.assertEqual(mianping.folder_for(cfg, "", ""), "")
        self.assertEqual(mianping.folder_for(cfg, None, None), "")

    def test_normalizes_raw_single_select_field_values(self):
        # rules.py 有两处直接把字段原值传进来(没过 _cell)，单选字段是 [{'text': ...}] 形态。
        # 不归一就会静默不归档，所以这里必须命中。
        cfg = _Cfg({"研发团队": "folder-rd"})
        for raw in ([{"text": "研发团队"}], [{"name": "研发团队"}],
                    {"text": "研发团队"}, ["研发团队"], " 研发团队 "):
            self.assertEqual(mianping.folder_for(cfg, "", raw), "folder-rd", raw)

    def test_position_level_mapping_separates_same_category(self):
        # 「HR」和「财务专员」同属大类「职能团队」但要落到两个不同文件夹，
        # 只能靠【岗位】级映射区分——大类映射会把两拨人倒进一个文件夹。
        cfg = _Cfg({"职能团队": "folder-func", "HR": "folder-hr", "财务专员": "folder-fin"})
        self.assertEqual(mianping.folder_for(cfg, "HR", "职能团队"), "folder-hr")
        self.assertEqual(mianping.folder_for(cfg, "财务专员", "职能团队"), "folder-fin")
        # 没单独配的岗位仍回落到大类
        self.assertEqual(mianping.folder_for(cfg, "行政专员", "职能团队"), "folder-func")

    def test_executive_positions_skip_archiving_entirely(self):
        # COO 的大类是「商业化团队」、CTO 是「研发团队」，只配大类会让高管面评落进
        # 团队文件夹(销售/研发)，等于团队成员能看到高管候选人评价。
        # 配了兜底目录后「不映射」不再等于「不归档」，所以要用 '-' 显式跳过：
        # 留在应用空间是可见面最窄的落点(仅管理员+显式面试官)。
        cfg = _Cfg({"商业化团队": "folder-sales", "研发团队": "folder-rd",
                    "COO": "-", "CTO": "None"}, default="folder-inbox")
        self.assertEqual(mianping.folder_for(cfg, "COO", "商业化团队"), "")
        self.assertEqual(mianping.folder_for(cfg, "CTO", "研发团队"), "")   # 大小写不敏感
        # 同大类的普通岗位不受影响
        self.assertEqual(mianping.folder_for(cfg, "销售", "商业化团队"), "folder-sales")

    def test_unmapped_position_uses_default_not_wrong_folder(self):
        # 无落点岗位(行政/市场/CEO 等)应走兜底目录，绝不能误落进某个岗位文件夹
        cfg = _Cfg({"研发团队": "folder-rd"}, default="folder-inbox")
        self.assertEqual(mianping.folder_for(cfg, "市场", "出海团队"), "folder-inbox")


class CreateDocArchivingTest(unittest.TestCase):
    def _client(self):
        fs = feishu.Feishu()
        fs._tok, fs._exp = "fake-token", 2 ** 31   # 跳过真实取 token
        return fs

    def _ok_create(self):
        r = MagicMock()
        r.json.return_value = {"code": 0, "data": {"document": {"document_id": "doc-1"}}}
        return r

    def _err(self, code=1770040, msg="no folder permission"):
        r = MagicMock()
        r.json.return_value = {"code": code, "msg": msg}
        return r

    def test_creates_directly_in_folder(self):
        # 2026-08-10 生产实测:秒聘被加为文件夹协作者后,可直接指定 folder_token 一步建进去,
        # 文档不会先落在应用空间再搬家(所以主路径不该调 move)。
        fs = self._client()
        with patch.object(feishu.requests, "post", return_value=self._ok_create()) as post, \
             patch.object(fs, "move_file") as move:
            did, url = fs.create_doc("面试评价-后端工程师-张三", [], folder_token="folder-rd")
        self.assertEqual(did, "doc-1")
        self.assertIn("doc-1", url)
        self.assertEqual(post.call_args_list[0].kwargs["json"],
                         {"title": "面试评价-后端工程师-张三", "folder_token": "folder-rd"})
        move.assert_not_called()

    def test_no_folder_means_no_folder_token_and_no_move(self):
        fs = self._client()
        with patch.object(feishu.requests, "post", return_value=self._ok_create()) as post, \
             patch.object(fs, "move_file") as move:
            fs.create_doc("面试评价-HR-李四", [])
        self.assertNotIn("folder_token", post.call_args_list[0].kwargs["json"])
        move.assert_not_called()

    def test_falls_back_to_move_when_direct_create_rejected(self):
        # 某个岗位文件夹漏给应用权限时:退回建在应用空间,再尝试 move 归档
        fs = self._client()
        with patch.object(feishu.requests, "post",
                          side_effect=[self._err(), self._ok_create()]) as post, \
             patch.object(fs, "move_file") as move:
            did, _ = fs.create_doc("面试评价-后端工程师-张三", [], folder_token="folder-rd")
        self.assertEqual(did, "doc-1")
        self.assertNotIn("folder_token", post.call_args_list[1].kwargs["json"])
        move.assert_called_once_with("doc-1", "folder-rd")

    def test_move_failure_still_returns_document(self):
        fs = self._client()
        with patch.object(feishu.requests, "post",
                          side_effect=[self._err(), self._ok_create()]), \
             patch.object(fs, "move_file",
                          side_effect=RuntimeError("1062535 destination parent no permission")):
            did, url = fs.create_doc("面试评价-后端工程师-张三", [], folder_token="folder-rd")
        # 归档失败绝不能让面评生成失败:文档还在,后续补权限再移即可
        self.assertEqual(did, "doc-1")
        self.assertIn("doc-1", url)

    def test_create_failure_still_raises(self):
        fs = self._client()
        with patch.object(feishu.requests, "post",
                          side_effect=[self._err(), self._err(1770001, "boom")]), \
             patch.object(fs, "move_file") as move:
            with self.assertRaises(RuntimeError):
                fs.create_doc("面试评价-HR-李四", [], folder_token="folder-rd")
        move.assert_not_called()

    def test_move_file_posts_expected_payload(self):
        fs = self._client()
        ok = MagicMock()
        ok.json.return_value = {"code": 0, "data": {}}
        with patch.object(feishu.requests, "post", return_value=ok) as post:
            fs.move_file("doc-1", "folder-rd")
        self.assertIn("/drive/v1/files/doc-1/move", post.call_args.args[0])
        self.assertEqual(post.call_args.kwargs["json"],
                         {"type": "docx", "folder_token": "folder-rd"})

    def test_move_file_raises_on_permission_error(self):
        fs = self._client()
        bad = MagicMock()
        bad.json.return_value = {"code": 1062535, "msg": "destination parent no permission"}
        with patch.object(feishu.requests, "post", return_value=bad):
            with self.assertRaises(RuntimeError):
                fs.move_file("doc-1", "folder-rd")


class GenerateArchivingTest(unittest.TestCase):
    def _fs(self):
        fs = MagicMock()
        fs.create_doc.return_value = ("doc-1", "https://juzihudong.feishu.cn/docx/doc-1")
        fs.set_mianping_permissions.return_value = []
        return fs

    def test_generate_archives_by_category(self):
        fs = self._fs()
        with patch.object(mianping, "ai_section", return_value=[]), \
             patch.object(config.cfg, "MIANPING_FOLDERS", {"研发": "folder-rd"}), \
             patch.object(config.cfg, "MIANPING_FOLDER_DEFAULT", ""):
            mianping.generate(fs, "张三", "后端工程师", {}, category="研发")
        self.assertEqual(fs.create_doc.call_args.kwargs.get("folder_token"), "folder-rd")

    def test_generate_omits_kwarg_when_unmapped(self):
        fs = self._fs()
        with patch.object(mianping, "ai_section", return_value=[]), \
             patch.object(config.cfg, "MIANPING_FOLDERS", {}), \
             patch.object(config.cfg, "MIANPING_FOLDER_DEFAULT", ""):
            mianping.generate(fs, "张三", "后端工程师", {}, category="研发")
        # 不传该参数:老调用方/测试替身的 create_doc(title, blocks) 签名照样能用
        self.assertNotIn("folder_token", fs.create_doc.call_args.kwargs)

    def test_permissions_still_applied_when_archiving(self):
        fs = self._fs()
        with patch.object(mianping, "ai_section", return_value=[]), \
             patch.object(config.cfg, "MIANPING_FOLDERS", {"研发": "folder-rd"}), \
             patch.object(config.cfg, "MIANPING_FOLDER_DEFAULT", ""):
            mianping.generate(fs, "张三", "后端工程师", {}, category="研发",
                              editor_ids=("ou_editor",), editor_names=("周子杰",))
        # 归档不得取代最小权限设置:管理员+面试官授权照旧
        fs.set_mianping_permissions.assert_called_once()
        self.assertEqual(fs.set_mianping_permissions.call_args.args[0], "doc-1")


if __name__ == "__main__":
    unittest.main()
