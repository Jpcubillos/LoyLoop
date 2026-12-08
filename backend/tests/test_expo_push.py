from pathlib import Path
from subprocess import run
import sys
import unittest


class ExpoPushContract(unittest.TestCase):
    def test_ticket_and_receipt_classify_delivery_without_retrying_ambiguous_sends(self):
        root = Path(__file__).resolve().parents[1]
        result = run([sys.executable, '-c', """
from loyalty.expo_push import classify
assert classify({'status': 'ok', 'id': 'receipt-a'}) == ('accepted', 'receipt-a')
assert classify({'status': 'error', 'details': {'error': 'DeviceNotRegistered'}}) == ('unregistered', '')
assert classify({'status': 'error', 'details': {'error': 'MessageRateExceeded'}}) == ('retry', '')
assert classify({}) == ('failed', '')
"""], cwd=root, capture_output=True)
        self.assertEqual(result.returncode, 0, result.stderr.decode())
