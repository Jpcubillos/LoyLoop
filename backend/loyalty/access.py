"""Tenant/role authorization from server-owned records, never from request data."""
from django.db.models.functions import Lower, Trim
from django.shortcuts import get_object_or_404
from rest_framework.exceptions import PermissionDenied
from .models import AppUser, Business, BusinessLocation
from config.audit import record_event
from config.telemetry import tenant


def require_mfa(principal, *, tenant_id=None):
    if getattr(principal, 'aal', 'aal1') != 'aal2':
        record_event(
            event='mfa_denied',
            outcome='denied',
            actor_id=principal.id,
            tenant_id=tenant_id,
        )
        raise PermissionDenied({
            'detail': 'Se requiere verificacion en dos pasos (MFA) para continuar.',
            'code': 'mfa_required',
        })


def account_for(principal):
    bound = AppUser.objects.filter(auth_user_id=principal.id).first()
    if bound:
        if not bound.active:
            raise PermissionDenied('Tu cuenta no tiene acceso activo.')
        return bound
    rows = list(AppUser.objects.annotate(normalized_email=Lower(Trim('email'))).filter(normalized_email=principal.email)[:2])
    if len(rows)>1:
        raise PermissionDenied('Tu cuenta requiere revision de acceso.')
    if rows and not rows[0].active:
        raise PermissionDenied('Tu cuenta no tiene acceso activo.')
    if rows and rows[0].auth_user_id not in (None, principal.id):
        raise PermissionDenied('Tu cuenta requiere revision de acceso.')
    return rows[0] if rows else None


def business_for(principal, business_id, roles):
    business = get_object_or_404(Business, pk=business_id)
    account = account_for(principal)
    role = None
    if business.owner_user_id == principal.id:
        role = 'owner'
    elif account and account.auth_user_id==principal.id and account.account_type=='business' and account.business_id==business.id:
        role = account.business_role
    tenant.set(business.id)
    if role not in roles:
        record_event(event='access_denied', outcome='denied', actor_id=principal.id, tenant_id=business.id)
        raise PermissionDenied('No tienes permiso para esta accion en el comercio.')
    if business.platform_suspended:
        raise PermissionDenied('Este comercio está suspendido por la plataforma.')
    if getattr(business, 'mfa_required', False):
        require_mfa(principal, tenant_id=business.id)
    tenant.set(business.id)
    return business


def scoped_locations(principal, business):
    rows = BusinessLocation.objects.filter(business=business)
    if business.owner_user_id == principal.id:
        return rows
    account = account_for(principal)
    scope = account.location_scope if account and account.business_id == business.id else []
    return rows.filter(pk__in=scope) if scope else rows


def staff_location(principal, business, location_id):
    account = account_for(principal)
    scope = account.location_scope if account and account.business_id == business.id and business.owner_user_id != principal.id else []
    if not location_id:
        if scope:
            record_event(event='access_denied', outcome='denied', actor_id=principal.id, tenant_id=business.id)
            raise PermissionDenied('Selecciona una sede autorizada.')
        return None
    from uuid import UUID
    try:
        identifier = UUID(str(location_id))
    except (TypeError, ValueError):
        raise PermissionDenied('Sede no autorizada.') from None
    location = scoped_locations(principal, business).filter(pk=identifier, active=True).first()
    if not location:
        record_event(event='access_denied', outcome='denied', actor_id=principal.id, tenant_id=business.id)
        raise PermissionDenied('Sede no autorizada.')
    return location
