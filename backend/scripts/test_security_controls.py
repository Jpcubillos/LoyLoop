"""Positive and negative self-tests for security CI controls (LL-99)."""
import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]


def scan_text_for_privileged_key(text: str) -> str | None:
    import base64
    if re.search(r'sb_secret_[A-Za-z0-9_-]{12,}', text):
        return 'sb_secret_detected'
    for token in re.findall(r'eyJ[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+', text):
        try:
            claims = json.loads(base64.urlsafe_b64decode(token.split('.')[1] + '==='))
        except (ValueError, UnicodeError):
            continue
        if claims.get('role') == 'service_role':
            return 'service_role_jwt_detected'
    return None


def main():
    # 1. Positive control: real client sources pass check_client_secrets.py cleanly
    pos = subprocess.run(
        [sys.executable, str(BACKEND / 'scripts' / 'check_client_secrets.py')],
        cwd=BACKEND,
        capture_output=True,
        text=True,
    )
    assert pos.returncode == 0, f'Positive client secret check failed: {pos.stderr}'

    # 2. Negative control in isolated temporary directory outside repo (never committed)
    with tempfile.TemporaryDirectory(prefix='loyloop-sec-ctrl-') as tmpdir:
        tmp = Path(tmpdir)
        bad_secret = 'sb_secret_' + 'SyntheticTestOnly0123456'
        assert scan_text_for_privileged_key(f'const k = "{bad_secret}";') == 'sb_secret_detected'

        # Construct synthetic JWT-like fixture with role=service_role (unsigned mock)
        import base64
        hdr = base64.urlsafe_b64encode(b'{"alg":"HS256","typ":"JWT"}').decode().rstrip('=')
        pl = base64.urlsafe_b64encode(b'{"role":"service_role","iss":"test"}').decode().rstrip('=')
        assert scan_text_for_privileged_key(f'{hdr}.{pl}.sig') == 'service_role_jwt_detected'
        assert scan_text_for_privileged_key('const anon = "sb_publishable_safe_example";') is None

        # Verify Bandit SAST (if installed) passes repo and fails on unsafe temp pattern
        bandit_probe = subprocess.run(
            [sys.executable, '-m', 'bandit', '--version'],
            capture_output=True,
            text=True,
        )
        if bandit_probe.returncode == 0:
            # Match the release gates in django-backend.yml. Operational scripts
            # are scanned separately; their existing medium findings are tracked in LL-99.
            for scope in (
                ['config', 'loyalty', '-ll', '-ii', '-x', 'loyalty/migrations'],
                ['scripts', '-lll', '-ii'],
            ):
                sast_pos = subprocess.run(
                    [sys.executable, '-m', 'bandit', '-r', *scope],
                    cwd=BACKEND,
                    capture_output=True,
                    text=True,
                )
                assert sast_pos.returncode == 0, f'Bandit failed for {scope}:\n{sast_pos.stdout}\n{sast_pos.stderr}'

            unsafe_py = tmp / 'unsafe_sample.py'
            unsafe_py.write_text('eval("1 + 1")\n', encoding='utf-8')
            sast_neg = subprocess.run(
                [sys.executable, '-m', 'bandit', '-ll', str(unsafe_py)],
                capture_output=True,
                text=True,
            )
            assert sast_neg.returncode == 1 and 'B307' in sast_neg.stdout, 'Bandit negative control failed to report B307'

    print('Security controls self-test (positive/negative) PASS.')


if __name__ == '__main__':
    main()
