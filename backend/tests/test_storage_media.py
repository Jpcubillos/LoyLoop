import unittest
from test_bootstrap import KEY, run_python


class StorageMediaTests(unittest.TestCase):
    def test_upload_requires_valid_image_and_verified_storage_identity(self):
        result = run_python(['-c', """
import django
from django.conf import settings
settings.INSTALLED_APPS = [*settings.INSTALLED_APPS, 'loyalty']
django.setup()
from unittest.mock import patch
from rest_framework.exceptions import ValidationError
from loyalty.storage_media import StorageUnavailable, upload_image

with patch('loyalty.storage_media.storage_request') as send:
    try:
        upload_image({'contentType': 'image/png', 'dataBase64': 'YWJj'}, 'business-logos', 'test/logo', authorization=None)
    except ValidationError:
        pass
    else:
        raise AssertionError('invalid image accepted')
    send.assert_not_called()
    jpeg = {'filename': 'avatar.jpg', 'contentType': 'image/jpeg', 'dataBase64': '/9j/'}
    try:
        upload_image(jpeg, 'business-logos', 'test/logo', authorization=None)
    except StorageUnavailable:
        pass
    else:
        raise AssertionError('missing verified session accepted')
    send.assert_not_called()
    url = upload_image(jpeg, 'avatars', 'test/avatar.jpg', authorization='Bearer test-jwt')
    assert url.startswith('https://test.supabase.co/storage/v1/object/public/avatars/test/avatar.jpg?v=')
    assert send.call_args.args[0] == 'https://test.supabase.co/storage/v1/object/avatars/test/avatar.jpg'
    assert send.call_args.args[3]['Authorization'] == 'Bearer test-jwt'
"""], variables={
            'DJANGO_SECRET_KEY': KEY,
            'SUPABASE_AUTH_URL': 'https://test.supabase.co/auth/v1',
            'SUPABASE_PUBLISHABLE_KEY': 'mock-publishable',
        })
        self.assertEqual(result.returncode, 0, result.stderr)
