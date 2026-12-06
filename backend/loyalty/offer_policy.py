"""Shared offer conditions: thresholds are eligibility, never a debit."""
from .tier_policy import LEVELS, member_progress


def condition_reasons(*, business, points, stamps, minimum_tier='Miembro', minimum_stamps=0):
    reasons = []
    if LEVELS.index(member_progress(points, business)['tier']) < LEVELS.index(minimum_tier):
        reasons.append(f'Requiere nivel local {minimum_tier}.')
    if stamps < minimum_stamps:
        reasons.append(f'Requiere {minimum_stamps} sellos acumulados (no se descuentan).')
    return reasons


def conditions_met(offer, business, member, *, location=None, verify_location=False):
    from .models import StampCard, BusinessLocation
    if not member:
        return False
    stamps = 0
    if offer.minimum_stamps:
        stamps = StampCard.objects.filter(business=business, customer_id=member.customer_id, active=True,
            reward_name='Cafe gratis con 10 sellos').values_list('current_stamps', flat=True).first() or 0
    if condition_reasons(business=business, points=member.points_balance, stamps=stamps,
                         minimum_tier=offer.minimum_tier, minimum_stamps=offer.minimum_stamps):
        return False
    scope = offer.location_scope or []
    if scope:
        if verify_location:
            return bool(location and str(location.id) in scope and location.active)
        return BusinessLocation.objects.filter(business=business, pk__in=scope, active=True).exists()
    return True


def describe_conditions(offer, base):
    parts = [base, f'Nivel mínimo: {offer.minimum_tier}']
    if offer.minimum_stamps:
        parts.append(f'{offer.minimum_stamps} sellos acumulados (no se gastan)')
    if offer.location_scope:
        parts.append('Solo sedes participantes')
    return ' · '.join(parts)


def snapshot(offer):
    fields = ['name', 'type', 'description', 'minimum_tier', 'minimum_stamps', 'location_scope',
              'audience_segment', 'starts_at', 'ends_at', 'redemption_limit', 'points_required',
              'discount_percent', 'reward_points']
    result = {'version': offer.offer_version}
    for field in fields:
        if hasattr(offer, field):
            value = getattr(offer, field)
            result[field] = value.isoformat() if hasattr(value, 'isoformat') else value
    return result
