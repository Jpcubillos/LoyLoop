from pathlib import Path
from subprocess import run
import sys
import unittest


class ExpoPushContract(unittest.TestCase):
    def test_ticket_and_receipt_classify_delivery_without_retrying_ambiguous_sends(self):
        root = Path(__file__).resolve().parents[1]
        result = run([sys.executable, '-c', """
from unittest.mock import patch
from loyalty.expo_push import classify, is_configured, post, SEND_URL
assert classify({'status': 'ok', 'id': 'receipt-a'}) == ('accepted', 'receipt-a')
assert classify({'status': 'error', 'details': {'error': 'DeviceNotRegistered'}}) == ('unregistered', '')
assert classify({'status': 'error', 'details': {'error': 'MessageRateExceeded'}}) == ('retry', '')
assert classify({}) == ('failed', '')
with patch.dict('os.environ', {'LOYLOOP_EXPO_PUSH_STANDARD_ENABLED': 'false', 'LOYLOOP_EXPO_PUSH_ACCESS_TOKEN': ''}):
    assert is_configured() is False
    assert post(SEND_URL, {}) is None
with patch.dict('os.environ', {'LOYLOOP_EXPO_PUSH_STANDARD_ENABLED': 'true', 'LOYLOOP_EXPO_PUSH_ACCESS_TOKEN': ''}):
    with patch('loyalty.expo_push.build_opener') as opener:
        open_request = opener.return_value.open
        open_request.return_value.__enter__.return_value.read.return_value = b'{}'
        assert post(SEND_URL, {}) == {}
        assert 'Authorization' not in open_request.call_args.args[0].headers

"""], cwd=root, capture_output=True)
        self.assertEqual(result.returncode, 0, result.stderr.decode())
