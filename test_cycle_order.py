import unittest
from unittest import mock

import main


class SlowCycleOrderTest(unittest.TestCase):
    def test_manual_transcript_eval_runs_before_automatic_search(self):
        calls = []

        def mark(name):
            return lambda _records=None: calls.append(name) or 0

        with mock.patch.object(main.rules, "fetch_progress", return_value=[]), \
             mock.patch.object(main.rules, "rule1_sync", return_value=0), \
             mock.patch.object(main.rules, "rule3_manual_resume", side_effect=mark("manual")), \
             mock.patch.object(main.rules, "rule4_position_correction", side_effect=mark("correct")), \
             mock.patch.object(main.rules, "rule8_time_change", side_effect=mark("reschedule")), \
             mock.patch.object(main.rules, "rule9_interview_eval", side_effect=mark("eval")), \
             mock.patch.object(main.rules, "rule10_collect_transcript", side_effect=mark("collect")):
            main.cycle_slow()

        self.assertLess(calls.index("eval"), calls.index("collect"))


if __name__ == "__main__":
    unittest.main()
