"""DRF throttles backed by atomic PostgreSQL windows in the business API."""

import hashlib
from math import ceil

from django.db import DatabaseError, connection
from django.utils.crypto import salted_hmac
from rest_framework.exceptions import APIException
from rest_framework.throttling import ScopedRateThrottle

from .rate_windows import rate_window, take_slot


class RateLimitUnavailable(APIException):
    status_code = 503
    default_detail = 'La API no está disponible temporalmente.'


class SharedScopedThrottle(ScopedRateThrottle):
    def allow_request(self, request, view):
        if connection.vendor != 'postgresql':
            return super().allow_request(request, view)
        self.scope = getattr(view, self.scope_attr, None)
        if not self.scope:
            return True
        limit, duration = self.parse_rate(self.get_rate())
        if not limit:
            return True
        key = self.get_cache_key(request, view)
        if key is None:
            return True
        start, self.retry_after = rate_window(int(self.timer()), duration)
        bucket = salted_hmac('loyloop.api-rate-window', key, algorithm='sha256').hexdigest()
        try:
            return take_slot(connection, bucket, start, start + duration, limit)
        except DatabaseError:
            raise RateLimitUnavailable() from None

    def wait(self):
        if connection.vendor == 'postgresql':
            return ceil(self.retry_after)
        return super().wait()


class PrincipalScopedThrottle(SharedScopedThrottle):
    def get_cache_key(self, request, view):
        principal = getattr(request, 'user', None)
        if principal is not None and getattr(principal, 'is_authenticated', False):
            identifier = str(principal.id)
        else:
            identifier = self.get_ident(request)
        return self.cache_format % {'scope': self.scope, 'ident': identifier}


class PublicAuthGuardThrottle(SharedScopedThrottle):
    """Rate limit public auth actions by normalized email and network ident."""

    def get_cache_key(self, request, view):
        ident = self.get_ident(request)
        email = ''
        if isinstance(getattr(request, 'data', None), dict):
            raw = request.data.get('email')
            if isinstance(raw, str):
                email = raw.strip().lower()
        digest = hashlib.sha256(f'{ident}:{email}'.encode('utf-8')).hexdigest()
        return self.cache_format % {'scope': self.scope, 'ident': digest}


class PublicAuthNetworkThrottle(PrincipalScopedThrottle):
    def get_cache_key(self, request, view):
        return self.cache_format % {'scope': 'auth-network', 'ident': self.get_ident(request)}

    def get_rate(self):
        return self.THROTTLE_RATES['loyloop_auth_network']
