"""钉住面评的「可复制」档位，别再被调回去。

为什么单独一个文件：`security_entity` 这行 8/06 从 only_full_access 调到 anyone_can_edit，
以为修好了「不能复制」，其实只放开到「能编辑的人」——秒聘只给管理员 full_access、
面试官 edit，其余同事靠文件夹继承的「可阅读」，仍然复制不了。因为没有测试盯这行，
错档位在线上待了几周，直到玄玄第二次报「除了管理员还是不能复制」才发现。

所以这里把三件事一起钉死：①档位是 anyone_can_view；②放开复制**没有**顺手放开可见性
（link_share 仍 closed、不对外）；③加人失败不会导致收紧动作把人锁在门外。
"""
import unittest
from unittest import mock

import feishu


def _ok(payload=None):
    r = mock.Mock()
    r.json.return_value = payload if payload is not None else {"code": 0}
    return r


class CopyPermissionTest(unittest.TestCase):
    def setUp(self):
        self.fs = feishu.Feishu()
        self.fs._tok, self.fs._exp = "t", 2 ** 31  # 免得去真的取 token

    def _run(self, managers=("ou_m1",), editors=("ou_e1",)):
        with mock.patch.object(feishu.Feishu, "add_doc_member", return_value=True) as add, \
             mock.patch.object(feishu.requests, "patch", return_value=_ok()) as patch:
            failed = self.fs.set_mianping_permissions("doc-1", managers, editors)
        return add, patch, failed

    def test_copy_tier_is_anyone_can_view(self):
        """能看见的人就能复制。改这个断言前先读 feishu.py 里那段注释。"""
        _, patch, _ = self._run()
        body = patch.call_args.kwargs["json"]
        self.assertEqual(body["security_entity"], "anyone_can_view")
        # 明确排除两个历史错档位，报错信息直接说清后果
        self.assertNotEqual(body["security_entity"], "anyone_can_edit",
                            "只有能编辑的人能复制 → 靠文件夹继承『可阅读』的同事复制不了")
        self.assertNotEqual(body["security_entity"], "only_full_access",
                            "只有管理员能复制 → 就是最早那个 bug")

    def test_loosening_copy_did_not_loosen_visibility(self):
        """放开复制不等于放开可见：链接共享仍关闭、不对外、不许邀请外部。"""
        _, patch, _ = self._run()
        body = patch.call_args.kwargs["json"]
        self.assertEqual(body["link_share_entity"], "closed")
        self.assertIs(body["external_access"], False)
        self.assertIs(body["invite_external"], False)
        self.assertEqual(body["share_entity"], "only_full_access")

    def test_managers_get_full_access_editors_get_edit(self):
        add, _, _ = self._run(managers=("ou_m1", "ou_m2"), editors=("ou_e1",))
        got = {c.args[1]: c.args[2] for c in add.call_args_list}
        self.assertEqual(got, {"ou_m1": "full_access", "ou_m2": "full_access", "ou_e1": "edit"})

    def test_editor_in_manager_list_is_not_downgraded(self):
        """同一个人既是管理员又是面试官时，只按管理员加，别被 edit 覆盖回去。"""
        add, _, _ = self._run(managers=("ou_m1",), editors=("ou_m1", "ou_e1"))
        got = {c.args[1]: c.args[2] for c in add.call_args_list}
        self.assertEqual(got, {"ou_m1": "full_access", "ou_e1": "edit"})

    def test_editor_failure_is_reported_but_does_not_block(self):
        """面试官加不上只记账、照样把权限收紧，不能因为一个人失败就让文档裸着。"""
        with mock.patch.object(feishu.Feishu, "add_doc_member",
                               side_effect=[True, RuntimeError("boom")]), \
             mock.patch.object(feishu.requests, "patch", return_value=_ok()) as patch:
            failed = self.fs.set_mianping_permissions("doc-1", ("ou_m1",), ("ou_e1",))
        self.assertEqual(len(failed), 1)
        self.assertEqual(failed[0][0], "ou_e1")
        patch.assert_called_once()

    def test_manager_failure_aborts_before_tightening(self):
        """管理员都没加上就别收紧——否则 HR 自己进不去文档。"""
        with mock.patch.object(feishu.Feishu, "add_doc_member",
                               side_effect=RuntimeError("boom")), \
             mock.patch.object(feishu.requests, "patch", return_value=_ok()) as patch:
            with self.assertRaises(RuntimeError):
                self.fs.set_mianping_permissions("doc-1", ("ou_m1",), ())
        patch.assert_not_called()

    def test_tightening_failure_raises(self):
        with mock.patch.object(feishu.Feishu, "add_doc_member", return_value=True), \
             mock.patch.object(feishu.requests, "patch",
                               return_value=_ok({"code": 1062502, "msg": "no perm"})):
            with self.assertRaises(RuntimeError):
                self.fs.set_mianping_permissions("doc-1", ("ou_m1",), ())


if __name__ == "__main__":
    unittest.main()
