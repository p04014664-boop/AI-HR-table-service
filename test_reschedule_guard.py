import unittest
from unittest import mock

import rules


class RescheduleGuardTest(unittest.TestCase):
    def test_time_change_waits_for_stable_value_and_rolls_back_conflict(self):
        rid = "rec-reschedule"
        state = {
            "reached": [rid],
            "round_invited": {rid: "一面"},
            "known_time": {rid: 100},
        }
        record = {"record_id": rid, "fields": {
            "姓名": "候选人",
            "联系方式": "13800000000",
            "一面时间": 200,
            "转人工": False,
        }}
        updates = []
        reminders = []
        response = mock.Mock(ok=True)
        response.json.return_value = {
            "ok": False,
            "conflict": True,
            "msg": "面试官该时间已有日程",
        }
        fake_fs = mock.Mock()
        fake_fs.update_record.side_effect = lambda *args: updates.append(args[-1])
        with mock.patch.object(rules, "_load_state", return_value=state), \
             mock.patch.object(rules, "_save_state"), \
             mock.patch.object(rules, "_remind", side_effect=reminders.append), \
             mock.patch.object(rules, "fs", fake_fs), \
             mock.patch.object(rules, "requests") as req, \
             mock.patch.object(rules.cfg, "DRY_RUN", False), \
             mock.patch.object(rules, "log"), \
             mock.patch.object(rules._t, "time", side_effect=[1000, 1011]):
            req.post.return_value = response
            self.assertEqual(rules.rule8_time_change([record]), 0)
            self.assertEqual(req.post.call_count, 0)
            self.assertEqual(rules.rule8_time_change([record]), 1)

        self.assertEqual(req.post.call_count, 1)
        self.assertIn({"一面时间": 100}, updates)
        self.assertEqual(len(reminders), 1)
        self.assertEqual(state["known_time"][rid], 100)
        self.assertNotIn(rid, state["pending_time_change"])


if __name__ == "__main__":
    unittest.main()
