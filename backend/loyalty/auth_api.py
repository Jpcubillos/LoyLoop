"""Session revocation, business MFA policy, and non-enumerating auth guard endpoints (LL-96)."""
from datetime import datetime, timedelta, timezone as dt_timezone
from django.db import transaction
from django.utils import timezone
from rest_framework import serializers
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from config.audit import record_event
from .access import business_for, require_mfa
from .api import AuthenticatedView
from .cutover import require_cutover
from .domain_services import invalid, strict
from .models import Business, PushSubscription, RevokedSession, UserSessionCutoff
from .throttles import PrincipalScopedThrottle, PublicAuthGuardThrottle, PublicAuthNetworkThrottle


class SessionRevokeView(AuthenticatedView):
    throttle_classes = [PrincipalScopedThrottle]
    throttle_scope = 'loyloop_session_revoke'

    def post(self, request):
        strict(request.data, ['scope', 'reason'])
        class RevokeInput(serializers.Serializer):
            scope = serializers.ChoiceField(choices=('local', 'global'), default='local', required=False)
            reason = serializers.ChoiceField(
                choices=('logout', 'password_change', 'recovery'),
                default='logout',
                required=False,
            )
        serializer = RevokeInput(data=request.data)
        serializer.is_valid(raise_exception=True)
        scope = serializer.validated_data.get('scope', 'local')
        reason = serializer.validated_data.get('reason', 'logout')
        now = timezone.now()

        with transaction.atomic():
            if scope == 'global':
                PushSubscription.objects.filter(auth_user_id=request.user.id).delete()
                UserSessionCutoff.objects.update_or_create(
                    auth_user_id=request.user.id,
                    defaults={'revoked_before': now, 'reason': reason, 'updated_at': now},
                )
            else:
                session_id = getattr(request.user, 'session_id', None)
                if not session_id:
                    invalid('No se encontro un identificador de sesion valido.')
                PushSubscription.objects.filter(auth_user_id=request.user.id, session_id=session_id).delete()
                token_exp = getattr(request.user, 'token_exp', 0) or 0
                expires_at = (
                    datetime.fromtimestamp(token_exp, tz=dt_timezone.utc)
                    if token_exp > int(now.timestamp())
                    else now + timedelta(hours=2)
                )
                RevokedSession.objects.update_or_create(
                    session_id=session_id,
                    defaults={
                        'auth_user_id': request.user.id,
                        'reason': reason,
                        'revoked_at': now,
                        'expires_at': expires_at,
                    },
                )
            transaction.on_commit(
                lambda: record_event(
                    event='session_revoked',
                    outcome='success',
                    actor_id=request.user.id,
                    tenant_id=None,
                )
            )
        return Response({'ok': True, 'scope': scope}, status=200)


class BusinessSecurityView(AuthenticatedView):
    def get(self, request, business_id):
        require_cutover()
        business = business_for(request.user, business_id, {'owner', 'manager'})
        return Response({'businessId': str(business.id), 'mfaRequired': bool(business.mfa_required)})

    def patch(self, request, business_id):
        require_cutover()
        business = business_for(request.user, business_id, {'owner'})
        strict(request.data, ['mfaRequired'])
        class SecurityInput(serializers.Serializer):
            mfaRequired = serializers.BooleanField()
        serializer = SecurityInput(data=request.data)
        serializer.is_valid(raise_exception=True)
        mfa_required = serializer.validated_data['mfaRequired']
        if business.mfa_required and not mfa_required:
            require_mfa(request.user, tenant_id=business.id)
        with transaction.atomic():
            locked = Business.objects.select_for_update().get(pk=business.pk)
            locked.mfa_required = mfa_required
            locked.save(update_fields=['mfa_required'])
            transaction.on_commit(
                lambda: record_event(
                    event='mfa_policy_changed',
                    outcome='success',
                    actor_id=request.user.id,
                    tenant_id=locked.id,
                )
            )
        return Response({'ok': True, 'businessId': str(locked.id), 'mfaRequired': bool(locked.mfa_required)})


class PublicAuthGuardView(APIView):
    authentication_classes = []
    permission_classes = [AllowAny]
    throttle_classes = [PublicAuthGuardThrottle, PublicAuthNetworkThrottle]
    throttle_scope = 'loyloop_auth_guard'

    def initial(self, request, *args, **kwargs):
        super().initial(request, *args, **kwargs)
        require_cutover()

    def post(self, request):
        strict(request.data, ['action', 'email'])
        class GuardInput(serializers.Serializer):
            action = serializers.ChoiceField(choices=('login', 'signup', 'recovery', 'resend', 'mfa_challenge'))
            email = serializers.EmailField(max_length=254, required=False, allow_blank=True)
        serializer = GuardInput(data=request.data)
        serializer.is_valid(raise_exception=True)
        # Never disclose account existence or state.
        return Response({'ok': True}, status=200)
