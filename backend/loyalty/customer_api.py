"""Existing public HTTP contracts delegated to central transactional services.

Legacy URLs and response shapes are retained while /api/v1/ clients migrate.
"""
from django.core import signing
from django.db import transaction
from rest_framework import serializers
from django.shortcuts import get_object_or_404
from rest_framework.exceptions import PermissionDenied
from rest_framework.response import Response
from .throttles import PrincipalScopedThrottle

from .access import business_for, account_for, staff_location
from .plan_policy import entitlement
from .push_services import enqueue_notice
from .api import AuthenticatedView, ensure_customer
from .domain_services import (invalid, strict, segment, eligible_campaign,
    eligible_reward, stamp_card, audit_success, issue_claim, claim_result, confirm_claim,
    preview_claim)
from .models import Business, BusinessMembership, LoyaltyEvent, ClaimRequest, BusinessPlanAssignment
from .cutover import require_domain


def audited(principal, business):
    audit_success(principal.id, business.id)


JOIN_QR_SALT = 'loyloop.membership-location.v1'


class MembershipQrView(AuthenticatedView):
    def post(self, request, business_id):
        business = business_for(request.user, business_id, {'owner', 'manager', 'cashier'})
        strict(request.data, ['locationId'])
        location = staff_location(request.user, business, request.data.get('locationId'))
        if not location or not business.is_published:
            invalid('Selecciona una sede activa de un comercio publicado.')
        token = signing.dumps({'business': str(business.id), 'location': str(location.id)}, salt=JOIN_QR_SALT)
        return Response({'slug': business.slug, 'joinCode': token})


class JoinInput(serializers.Serializer):
    joinCode = serializers.CharField(max_length=512, required=False)


class MembershipView(AuthenticatedView):
    def post(self, request, business_id):
        strict(request.data, ['joinCode'])
        form = JoinInput(data=request.data)
        form.is_valid(raise_exception=True)
        account = account_for(request.user)
        if account and account.account_type != 'customer':
            raise PermissionDenied('Solo clientes pueden unirse a un comercio.')
        inactive_biz_ids = BusinessPlanAssignment.objects.filter(
            status__in=['suspended', 'cancelled', 'inactive']
        ).values_list('business_id', flat=True)
        business = get_object_or_404(Business.objects.filter(is_published=True, platform_suspended=False).exclude(id__in=inactive_biz_ids), pk=business_id)
        with transaction.atomic():
            customer = ensure_customer(request.user)
            business = get_object_or_404(Business.objects.select_for_update(), pk=business.pk,
                is_published=True, platform_suspended=False)
            location = None
            if code := form.validated_data.get('joinCode'):
                try:
                    source = signing.loads(code, salt=JOIN_QR_SALT)
                except signing.BadSignature:
                    invalid('Este QR de comercio no es válido.')
                if source['business'] != str(business.id):
                    invalid('Este QR no pertenece a este comercio.')
                location = get_object_or_404(business.locations.select_for_update(), pk=source['location'], active=True)
            if not BusinessMembership.objects.filter(customer=customer,business=business).exists():
                entitlement(business, 'memberships', count=BusinessMembership.objects.filter(business=business).count())
            membership, created = BusinessMembership.objects.get_or_create(
                customer=customer, business=business, defaults={'tier': 'Miembro'})
            if created:
                event = LoyaltyEvent.objects.create(business=business, customer=customer,
                    event_type='join', metadata={'label': 'Inscripcion al comercio',
                        **({'location': {'id': str(location.id), 'name': location.name, 'address': location.address}} if location else {}),
                    })
                enqueue_notice(event)
                audited(request.user, business)
        return Response({'id': str(membership.id)}, status=201 if created else 200)


class ClaimsView(AuthenticatedView):
    def get_throttles(self):
        if self.request.method == 'POST':
            self.throttle_scope = 'loyloop_claim_issue'
            return [PrincipalScopedThrottle()]
        return super().get_throttles()

    def post(self, request):
        require_domain()
        strict(request.data, ['actionType', 'businessSlug', 'payload'])
        business = get_object_or_404(Business, slug=request.data.get('businessSlug'))
        with transaction.atomic():
            customer = ensure_customer(request.user)
            if not BusinessMembership.objects.filter(business=business, customer=customer).exists():
                raise PermissionDenied('Unete al comercio antes de reclamar.')
            claim, created, manual_code = issue_claim(business=business, customer=customer,
                action=request.data.get('actionType'), payload=request.data.get('payload', {}),
                actor_id=request.user.id, idempotency_key=request.headers.get('Idempotency-Key'))
        return Response(claim_result(claim, manual_code), status=201 if created else 200)

    def get(self, request, code):
        customer = ensure_customer(request.user)
        claim = get_object_or_404(ClaimRequest, code=code, customer=customer)
        from django.utils import timezone
        status = 'expired' if claim.status == 'pending' and claim.expires_at <= timezone.now() else claim.status
        return Response({'status': status, 'expiresAt': claim.expires_at.isoformat()})


class ValidateClaimView(AuthenticatedView):
    throttle_classes = [PrincipalScopedThrottle]
    throttle_scope = 'loyloop_validation'

    def post(self, request, business_id):
        require_domain()
        business = business_for(request.user, business_id, {'owner','manager','cashier'})
        strict(request.data, ['code','locationId'])
        location = staff_location(request.user,business,request.data.get('locationId'))
        result = confirm_claim(business=business, code=request.data.get('code'), actor_id=request.user.id,location=location)
        return Response({'ok':result['ok'], 'message':result['message']}, status=result['httpStatus'])


class PreviewClaimView(AuthenticatedView):
    throttle_classes = [PrincipalScopedThrottle]
    throttle_scope = 'loyloop_validation'

    def post(self, request, business_id):
        require_domain()
        business = business_for(request.user, business_id, {'owner','manager','cashier'})
        strict(request.data, ['code','locationId'])
        location = staff_location(request.user,business,request.data.get('locationId'))
        result = preview_claim(business=business, code=request.data.get('code'),location=location)
        return Response(result, status=200)


class V1ClaimsView(ClaimsView):
    """New clients must supply a stable idempotency key; legacy stays compatible."""
    def post(self, request):
        if not request.headers.get('Idempotency-Key'):
            invalid('Se requiere Idempotency-Key para emitir un canje.')
        return super().post(request)
