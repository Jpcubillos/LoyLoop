"""Verify bearer sessions with the configured Supabase Auth server over HTTPS.

No JWT payload or editable metadata is used to authorize business actions.
Asymmetric JWKS validation precedes the remote account check; legacy HS256 is rejected.
"""
from config.jwt_verification import verify_claims
from dataclasses import dataclass
from datetime import datetime, timezone as dt_timezone
import json
import os
from urllib.parse import urlsplit
from urllib.request import Request, build_opener, HTTPRedirectHandler
from urllib.error import HTTPError, URLError
from uuid import UUID

from django.conf import settings
from django.db import DatabaseError, connection
from rest_framework.authentication import BaseAuthentication, get_authorization_header
from rest_framework.exceptions import AuthenticationFailed, APIException


class AuthUnavailable(APIException):
    status_code = 503
    default_detail = 'No pudimos verificar la sesion. Intentalo mas tarde.'
    default_code = 'authentication_unavailable'


class NoRedirects(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


@dataclass(frozen=True)
class Principal:
    id: UUID
    email: str
    full_name: str
    is_authenticated: bool = True
    is_anonymous: bool = False
    aal: str = 'aal1'
    session_id: UUID | None = None
    token_iat: int = 0
    token_exp: int = 0
    password_verified_at: int = 0


def is_session_revoked(user_id, session_id, token_iat):
    if 'loyalty' not in settings.INSTALLED_APPS:
        return False
    try:
        from loyalty.models import RevokedSession, UserSessionCutoff
        if connection.vendor == 'sqlite':
            tables = set(connection.introspection.table_names())
            if 'revoked_sessions' not in tables or 'user_session_cutoffs' not in tables:
                return False
        if session_id and RevokedSession.objects.filter(session_id=session_id).exists():
            return True
        cutoff = UserSessionCutoff.objects.filter(auth_user_id=user_id).values_list('revoked_before', flat=True).first()
        if cutoff is not None:
            cutoff_ts = int(cutoff.timestamp())
            if int(token_iat or 0) <= cutoff_ts:
                return True
        return False
    except DatabaseError:
        if connection.vendor == 'postgresql':
            raise AuthUnavailable() from None
        return False


def latest_password_verification(claims):
    methods = claims.get('amr')
    if not isinstance(methods, list):
        return 0
    return max((method['timestamp'] for method in methods
                if isinstance(method, dict) and method.get('method') == 'password'
                and type(method.get('timestamp')) is int), default=0)


def verified_user(token):
    base = os.environ.get('SUPABASE_AUTH_URL', '').rstrip('/')
    key = os.environ.get('SUPABASE_PUBLISHABLE_KEY', '')
    try:
        url = urlsplit(base)
        port = url.port
    except ValueError:
        raise AuthUnavailable() from None
    if (url.scheme != 'https' or not url.hostname or url.username or url.password
            or url.query or url.fragment or url.path != '/auth/v1' or port not in (None, 443) or not key):
        raise AuthUnavailable()
    claims = verify_claims(token, base)
    session_raw = claims.get('session_id')
    session_uuid = UUID(session_raw) if session_raw else None
    token_iat = int(claims.get('iat') or 0)
    token_exp = int(claims.get('exp') or 0)
    aal = claims.get('aal', 'aal1')
    if aal not in ('aal1', 'aal2'):
        raise AuthenticationFailed('La sesion no es valida o ha vencido.')
    request = Request(base + '/user', headers={'Authorization': 'Bearer ' + token, 'apikey': key})
    try:
        with build_opener(NoRedirects()).open(request, timeout=5) as response:
            data = response.read(131073)
            if response.status != 200 or len(data) > 131072:
                raise AuthUnavailable()
            user = json.loads(data)
    except HTTPError as exc:
        exc.close()
        if exc.code in (401, 403):
            raise AuthenticationFailed('La sesion no es valida o ha vencido.') from None
        raise AuthUnavailable() from None
    except (URLError, TimeoutError, OSError, ValueError):
        raise AuthUnavailable() from None
    try:
        identifier = UUID(user['id'])
        if str(identifier) != claims['sub']:
            raise ValueError()
        email = user['email'].strip().lower()
        if not email or not user.get('email_confirmed_at') or user.get('is_anonymous'):
            raise ValueError()
    except (KeyError, TypeError, ValueError, AttributeError):
        raise AuthenticationFailed('Verifica tu cuenta antes de continuar.') from None
    if is_session_revoked(identifier, session_uuid, token_iat):
        raise AuthenticationFailed('La sesion fue revocada o ha vencido.')
    metadata = user.get('user_metadata') or {}
    name = metadata.get('full_name') if isinstance(metadata, dict) else None
    name = name.strip()[:150] if isinstance(name, str) and name.strip() else 'Cliente LoyLoop'
    return Principal(
        identifier,
        email,
        name,
        aal=aal,
        session_id=session_uuid,
        token_iat=token_iat,
        token_exp=token_exp,
        password_verified_at=latest_password_verification(claims),
    )


class SupabaseAuthentication(BaseAuthentication):
    def authenticate(self, request):
        header = get_authorization_header(request).split()
        if not header:
            return None
        if len(header)!=2 or header[0].lower()!=b'bearer' or len(header[1])>8192:
            raise AuthenticationFailed('Credenciales de sesion no validas.')
        try:
            token = header[1].decode('ascii')
        except UnicodeError:
            raise AuthenticationFailed('Credenciales de sesion no validas.') from None
        return verified_user(token), None

    def authenticate_header(self, request):
        return 'Bearer'
