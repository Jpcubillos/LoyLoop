import os
import unittest

from pathlib import Path
from subprocess import run
import sys


class SharedThrottleContract(unittest.TestCase):
    def test_window_is_aligned_and_retry_after_is_bounded(self):
        root = Path(__file__).resolve().parents[1]
        outcome = run([sys.executable, '-c', '''
from loyalty.rate_windows import rate_window
assert rate_window(119, 60) == (60, 1)
assert rate_window(120, 60) == (120, 60)
assert rate_window(0, 3600) == (0, 3600)
'''], cwd=root, env=os.environ.copy(), capture_output=True)
        self.assertEqual(outcome.returncode, 0, outcome.stderr.decode())
