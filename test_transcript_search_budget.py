import unittest
from unittest import mock

import rules


NOW_MS = 1785315000000


class FakeUser:
    def __init__(self):
        self.searches = []

    def authorized(self):
        return True

    def find_transcript(self, name, position, interview_ms):
        self.searches.append(name)
        return None


def record(rid, name):
    return {
        "record_id": rid,
        "fields": {
            "姓名": name,
            "岗位": "测试工程师",
            "一面时间": NOW_MS - 60 * 60 * 1000,
            "逐字稿链接": "",
        },
    }


class TranscriptSearchBudgetTest(unittest.TestCase):
    def test_each_cycle_searches_only_one_candidate_and_rotates(self):
        user = FakeUser()
        state = {
            "transcript_seeded": True,
            "transcript": {},
        }
        records = [record("r1", "甲"), record("r2", "乙"), record("r3", "丙")]

        with mock.patch.object(rules, "_fu", user), \
             mock.patch.object(rules, "_load_state", return_value=state), \
             mock.patch.object(rules, "_save_state"), \
             mock.patch("time.time", return_value=NOW_MS / 1000):
            rules.rule10_collect_transcript(records)
            rules.rule10_collect_transcript(records)

        self.assertEqual(user.searches, ["甲", "乙"])
        self.assertEqual(state["transcript_search_cursor"], "r2")

    def test_search_uses_clean_name_for_existing_dirty_record(self):
        user = FakeUser()
        state = {
            "transcript_seeded": True,
            "transcript": {},
        }

        with mock.patch.object(rules, "_fu", user), \
             mock.patch.object(rules, "_load_state", return_value=state), \
             mock.patch.object(rules, "_save_state"), \
             mock.patch("time.time", return_value=NOW_MS / 1000):
            rules.rule10_collect_transcript([record("r3085", "王阳 2年")])

        self.assertEqual(user.searches, ["王阳"])


if __name__ == "__main__":
    unittest.main()
