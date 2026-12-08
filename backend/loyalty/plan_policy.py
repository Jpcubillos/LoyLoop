"""Manual SaaS policy. Only explicit commercial configuration enables quotas/prices."""
import json
import os
from rest_framework.exceptions import APIException, PermissionDenied

CODES = ('STARTER', 'GROWTH', 'PRO')
CAPABILITIES = ('rewards', 'campaigns', 'missions', 'staff', 'activities', 'claims', 'memberships')
LIMITS = ('rewards', 'campaigns', 'missions', 'staff', 'memberships')

class PlanConfigurationError(APIException):
    status_code = 503
    default_detail = 'La configuración comercial de planes no está disponible.'


def catalog(raw=None):
    raw = os.environ.get('LOYLOOP_PLAN_CATALOG_JSON', '') if raw is None else raw
    try:
        data = json.loads(raw) if raw else {}
        if not isinstance(data, dict) or set(data) - set(CODES):
            raise ValueError()
        result = []
        for code in CODES:
            row = data.get(code, {})
            if not isinstance(row, dict) or set(row) - {'priceCents', 'currency', 'capabilities', 'limits'}:
                raise ValueError()
            price = row.get('priceCents')
            currency = row.get('currency')
            capabilities = row.get('capabilities', {})
            limits = row.get('limits', {})
            if price is not None and (type(price) is not int or price < 0 or price > 10**12 or currency not in {'COP','USD'}):
                raise ValueError()
            if not isinstance(capabilities, dict) or set(capabilities) - set(CAPABILITIES) or any(type(v) is not bool for v in capabilities.values()):
                raise ValueError()
            if not isinstance(limits, dict) or set(limits) - set(LIMITS) or any(type(v) is not int or not 0 <= v <= 10**8 for v in limits.values()):
                raise ValueError()
            result.append({'code': code, 'billing': 'manual', 'interval': 'month', 'price': price,
                           'currency': currency if price is not None else None,
                           'capabilities': capabilities, 'limits': limits,
                           'configured': code in data})
        return result
    except (TypeError, ValueError):
        raise PlanConfigurationError() from None


def entitlement(business, capability, *, count=None):
    if business.platform_suspended:
        raise PermissionDenied('Este comercio está suspendido por la plataforma.')
    from .models import BusinessPlanAssignment
    assignment = BusinessPlanAssignment.objects.filter(business=business).first()
    if not assignment:
        # Preserve existing merchants until product assigns a plan; do not invent limits.
        return
    if assignment.status not in {'trial', 'active'}:
        raise PermissionDenied('El plan del comercio no permite esta operación.')
    row = next((r for r in catalog() if r['code'] == assignment.plan_code), None)
    if row is None or row['capabilities'].get(capability) is False:
        raise PermissionDenied('Esta capacidad no está disponible en el plan.')
    if count is not None and capability in row['limits'] and count >= row['limits'][capability]:
        raise PermissionDenied('Se alcanzó el límite configurado del plan.')
