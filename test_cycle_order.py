import unittest
from unittest import mock

import main


class CycleIsolationTest(unittest.TestCase):
    def test_eval_has_its_own_cycle(self):
        calls = []

        def mark(name):
            return lambda _records=None: calls.append(name) or 0

        with mock.patch.object(main.rules, "fetch_progress", return_value=[]), \
             mock.patch.object(main.rules, "rule9_interview_eval", side_effect=mark("eval")):
            main.cycle_eval()

        self.assertEqual(calls, ["eval"])

    def test_slow_cycle_does_not_run_eval(self):
        calls = []

        def mark(name):
            return lambda _records=None: calls.append(name) or 0

        with mock.patch.object(main.rules, "fetch_progress", return_value=[]), \
             mock.patch.object(main.rules, "rule1_sync", return_value=0), \
             mock.patch.object(main.rules, "rule3_manual_resume", side_effect=mark("manual")), \
             mock.patch.object(main.rules, "rule4_position_correction", side_effect=mark("correct")), \
             mock.patch.object(main.rules, "rule8_time_change", side_effect=mark("reschedule")), \
             mock.patch.object(main.rules, "rule10_collect_transcript", side_effect=mark("collect")):
            main.cycle_slow()

        self.assertEqual(calls, ["manual", "correct", "reschedule", "collect"])


if __name__ == "__main__":
    unittest.main()
