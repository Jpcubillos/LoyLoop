"""Expo transport. Messages are deliberately generic and contain no customer data."""
import json
import os
from urllib.error import HTTPError, URLError
from urllib.request import Request, build_opener, HTTPRedirectHandler

SEND_URL = 'https://exp.host/--/api/v2/push/send'
RECEIPTS_URL = 'https://exp.host/--/api/v2/push/getReceipts'


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, request, fp, code, msg, headers, newurl):
        return None


def classify(ticket):
    if not isinstance(ticket, dict):
        return 'failed', ''
    if ticket.get('status') == 'ok':
        value = ticket.get('id', '')
        if not isinstance(value, str) or len(value) > 100:
            return 'failed', ''
        return 'accepted', value
    details = ticket.get('details')
    error = details.get('error') if isinstance(details, dict) else None
    if error == 'DeviceNotRegistered':
        return 'unregistered', ''
    if error == 'MessageRateExceeded':
        return 'retry', ''
    return 'failed', ''


def is_configured():
    return (bool(os.environ.get('LOYLOOP_EXPO_PUSH_ACCESS_TOKEN', '').strip()) or
            os.environ.get('LOYLOOP_EXPO_PUSH_STANDARD_ENABLED', '').lower() == 'true')


def post(url, payload):
    if not is_configured():
        return None
    token = os.environ.get('LOYLOOP_EXPO_PUSH_ACCESS_TOKEN', '').strip()
    headers = {'Content-Type': 'application/json'}
    if token:
        headers['Authorization'] = 'Bearer ' + token
    request = Request(url, data=json.dumps(payload).encode(), headers=headers)
    try:
        with build_opener(NoRedirect).open(request, timeout=6) as response:
            return json.loads(response.read(65536))
    except HTTPError as exc:
        exc.close()
        return {'data': {'details': {'error': 'MessageRateExceeded'}}} if exc.code == 429 else None
    except (URLError, OSError, ValueError):
        return None
