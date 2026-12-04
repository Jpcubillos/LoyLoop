"""Fixed-scope image writes to the project's Supabase Storage API."""
import base64
from binascii import Error as Base64Error
import json
import os
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import Request, build_opener

from django.utils import timezone
from rest_framework.exceptions import APIException

from config.authentication import NoRedirects
from .domain_services import invalid, strict
from .location_validators import MAX_IMAGE_BYTES, validate_image_upload


class StorageUnavailable(APIException):
    status_code = 503
    default_detail = 'El almacenamiento de imagenes no esta disponible.'


def parse_image(data):
    strict(data, ['filename', 'contentType', 'dataBase64'])
    encoded = data.get('dataBase64')
    if not isinstance(encoded, str) or not encoded or len(encoded) > 4 * ((MAX_IMAGE_BYTES + 2) // 3):
        invalid('Selecciona una imagen de hasta 2 MB.')
    try:
        image = base64.b64decode(encoded, validate=True)
    except (ValueError, Base64Error):
        invalid('El archivo no contiene una imagen valida.')
    metadata = validate_image_upload(filename=data.get('filename', ''),
                                     content_type=data.get('contentType', ''), data_bytes=image)
    return image, metadata


def storage_origin():
    try:
        url = urlsplit(os.environ.get('SUPABASE_AUTH_URL', ''))
        port = url.port
    except ValueError:
        raise StorageUnavailable() from None
    if (url.scheme != 'https' or not url.hostname or url.username or url.password
            or url.path.rstrip('/') != '/auth/v1' or url.query or url.fragment or port not in (443, None)):
        raise StorageUnavailable()
    return f'https://{url.netloc}/storage/v1'


def storage_request(url, method, body, headers):
    try:
        request = Request(url, data=body, headers=headers, method=method)
        with build_opener(NoRedirects()).open(request, timeout=8) as response:
            if response.status not in (200, 201, 204):
                raise StorageUnavailable()
    except HTTPError as error:
        error.close()
        raise StorageUnavailable() from None
    except (URLError, TimeoutError, OSError):
        raise StorageUnavailable() from None


def upload_image(data, bucket, path, *, authorization):
    image, metadata = parse_image(data)
    origin = storage_origin()
    key = os.environ.get('SUPABASE_PUBLISHABLE_KEY', '')
    if not key or not authorization:
        raise StorageUnavailable()
    headers = {'apikey': key, 'Authorization': authorization,
               'Content-Type': metadata['contentType'], 'x-upsert': 'true'}
    storage_request(f'{origin}/object/{bucket}/{path}', 'POST', image, headers)
    version = int(timezone.now().timestamp() * 1000)
    return f'{origin}/object/public/{bucket}/{path}?v={version}'


def remove_avatar(principal, authorization):
    origin = storage_origin()
    key = os.environ.get('SUPABASE_PUBLISHABLE_KEY', '')
    if not key or not authorization:
        raise StorageUnavailable()
    body = json.dumps({'prefixes': [f'{principal}/avatar.jpg']}).encode()
    storage_request(f'{origin}/object/avatars', 'DELETE', body,
                    {'apikey': key, 'Authorization': authorization, 'Content-Type': 'application/json'})
