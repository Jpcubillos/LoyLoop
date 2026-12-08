"""LL domain operations. Server-authorized callers only; all writes are transactional.

Neither local loyalty points nor global XP are currencies. This module never
subtracts loyalty points in a redemption. Older endpoints delegate here too.
"""
import hashlib
import json
import re
import secrets
from datetime import timedelta
from uuid import UUID, uuid4

from django.utils.crypto import constant_time_compare, salted_hmac

from django.db import connection, transaction
from django.db.models import F, Case, When
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import serializers
from rest_framework.exceptions import APIException, PermissionDenied

from config.audit import record_event
from config.telemetry import tenant
from .push_services import enqueue_notice
from .xp_policy import activity_xp, VERSION as XP_VERSION
from .plan_policy import entitlement
from .offer_policy import conditions_met, condition_reasons, snapshot as offer_terms
from .models import (ActivityReceipt, Business, BusinessLocation, BusinessMembership, Campaign,
                     CampaignRedemption, ClaimRequest, CustomerProfile,
                     IdentityChallenge, LoyaltyEvent, Reward, StampCard,
                     StampCompletion, RewardRedemption, BusinessAwardRule, BusinessPlanAssignment)


class Conflict(APIException):
    status_code = 409
    default_detail = 'La operacion ya existe con datos distintos o no puede repetirse.'
    default_code = 'conflict'


def invalid(message):
    raise serializers.ValidationError({'detail': message})


def strict(data, allowed):
    if not isinstance(data, dict) or set(data) - set(allowed):
        invalid('La solicitud contiene campos no admitidos.')


def audit_success(actor_id, business_id):
    tenant.set(business_id)
    transaction.on_commit(lambda: record_event(event='business_action', outcome='success',
        actor_id=actor_id, tenant_id=business_id))


def segment(business, customer):
    visits = LoyaltyEvent.objects.filter(business=business, customer=customer,
        event_type__in=['purchase','stamp','minipay_payment'])
    last = visits.order_by('-created_at').first()
    days = (timezone.now()-last.created_at).days if last else float('inf')
    if days >= business.inactive_days:
        return 'inactive'
    if days >= business.at_risk_days:
        return 'at_risk'
    return 'vip' if visits.count() >= business.vip_purchase_threshold else 'active'


def eligible_campaign(business, customer, action, campaign_id, *, lock=True, location=None, verify_location=False):
    try:
        campaign_id = UUID(str(campaign_id))
    except (ValueError, TypeError):
        invalid('Selecciona una promocion valida.')
    queryset = Campaign.objects.select_for_update() if lock else Campaign.objects.all()
    campaign = get_object_or_404(queryset,
        pk=campaign_id, business=business)
    now = timezone.now()
    if (not campaign.active or campaign.status not in {'active','scheduled'}
            or campaign.type != action
            or campaign.status == 'scheduled' and campaign.starts_at is None
            or campaign.starts_at and campaign.starts_at > now
            or campaign.ends_at and campaign.ends_at <= now
            or campaign.audience_segment != segment(business, customer)
            or CampaignRedemption.objects.filter(campaign=campaign, customer=customer).exists()
            or campaign.redemption_limit is not None and
                CampaignRedemption.objects.filter(campaign=campaign).count() >= campaign.redemption_limit):
        invalid('Esta promocion no esta disponible para tu cuenta.')
    if not conditions_met(campaign, business, BusinessMembership.objects.filter(business=business,customer=customer).first(), location=location, verify_location=verify_location):
        invalid('No se cumplen las condiciones de nivel, sellos o sede de la promoción.')
    return campaign


def eligible_reward(business, customer, reward_id, points, *, lock=True, location=None, verify_location=False):
    try:
        reward_id = UUID(str(reward_id))
    except (ValueError, TypeError):
        invalid('Selecciona un beneficio valido.')
    queryset = Reward.objects.select_for_update() if lock else Reward.objects.all()
    reward = get_object_or_404(queryset,
        pk=reward_id, business=business)
    now = timezone.now()
    # points_required is only a minimum eligibility threshold, NOT a price.
    if (not reward.active or reward.type not in {'product', 'discount'}
            or reward.name == 'Cafe gratis con 10 sellos'
            or (reward.starts_at and reward.starts_at > now)
            or (reward.ends_at and reward.ends_at <= now)
            or reward.audience_segment and reward.audience_segment != segment(business, customer)
            or points < (reward.points_required or 0)
            or reward.redemption_limit is not None and
                RewardRedemption.objects.filter(reward=reward).count() >= reward.redemption_limit):
        invalid('Este beneficio no esta disponible para tu cuenta.')
    if not conditions_met(reward, business, BusinessMembership.objects.filter(business=business,customer=customer).first(), location=location, verify_location=verify_location):
        invalid('No se cumplen las condiciones de nivel, sellos o sede de la recompensa.')
    return reward


def evaluate_offer_preview(*, business, kind, offer_id=None, draft=None, membership_id=None, simulated_points=None, simulated_stamps=None):
    """Read-only server eligibility preview aligned with claim confirmation rules; zero mutations."""
    from django.utils.dateparse import parse_datetime
    now = timezone.now()
    draft = draft or {}
    member = None
    if membership_id:
        try:
            membership_uuid = UUID(str(membership_id))
        except (ValueError, TypeError):
            invalid('La membresia seleccionada no es valida.')
        member = get_object_or_404(BusinessMembership.objects.select_related('customer'), pk=membership_uuid, business=business)
        points = member.points_balance
        card = StampCard.objects.filter(business=business, customer=member.customer, reward_name='Cafe gratis con 10 sellos').first()
        stamps = card.current_stamps if card else 0
        user_segment = segment(business, member.customer)
    else:
        points = int(simulated_points) if simulated_points is not None else 0
        stamps = int(simulated_stamps) if simulated_stamps is not None else 0
        if points < 0 or stamps < 0:
            invalid('Los valores de simulacion deben ser mayores o iguales a 0.')
        user_segment = 'active'

    def _parse_dt(val):
        if not val:
            return None
        if hasattr(val, 'tzinfo'):
            return val
        dt = parse_datetime(str(val))
        if dt is None:
            invalid('Formato de fecha no valido.')
        if timezone.is_naive(dt):
            dt = timezone.make_aware(dt, timezone.get_current_timezone())
        return dt

    reasons = []
    if kind == 'reward':
        persisted = get_object_or_404(Reward, pk=UUID(str(offer_id)), business=business) if offer_id else None
        active = bool(draft['active']) if 'active' in draft else (persisted.active if persisted else True)
        offer_type = str(draft.get('type') or (persisted.type if persisted else 'product'))
        name = str(draft.get('name') or (persisted.name if persisted else '')).strip()
        points_required = draft['points_required'] if 'points_required' in draft else (persisted.points_required if persisted else 0)
        points_required = int(points_required or 0)
        redemption_limit = draft['redemption_limit'] if 'redemption_limit' in draft else (persisted.redemption_limit if persisted else None)
        starts_at = _parse_dt(draft.get('starts_at')) if 'starts_at' in draft else (persisted.starts_at if persisted else None)
        ends_at = _parse_dt(draft.get('ends_at')) if 'ends_at' in draft else (persisted.ends_at if persisted else None)
        redemptions_count = RewardRedemption.objects.filter(reward=persisted).count() if persisted else 0
        remaining_quota = max(0, int(redemption_limit) - redemptions_count) if redemption_limit is not None else None

        if starts_at and ends_at and ends_at <= starts_at:
            invalid('La fecha de fin debe ser posterior a la fecha de inicio.')
        if redemption_limit is not None and (int(redemption_limit) < 1 or int(redemption_limit) < redemptions_count):
            invalid('El cupo maximo no puede ser menor a las redenciones ya confirmadas.')

        is_stamp_reward = name == 'Cafe gratis con 10 sellos'
        claim_action = 'stamp_redeem' if is_stamp_reward else ('discount_redeem' if offer_type in {'product', 'discount'} else None)
        if not active:
            reasons.append('El beneficio esta pausado.')
        if not is_stamp_reward and offer_type not in {'product', 'discount'}:
            reasons.append('Tipo de beneficio no habilitado para canje directo en MVP.')
        if starts_at and starts_at > now:
            reasons.append('Aun no inicia su ventana de vigencia.')
        if ends_at and ends_at <= now:
            reasons.append('La ventana de vigencia ya expiro.')
        if points < points_required:
            reasons.append(f'Requiere {points_required} puntos acumulados (actual: {points}).')
        if redemption_limit is not None and redemptions_count >= int(redemption_limit):
            reasons.append('El cupo maximo de redenciones esta agotado.')
        audience = draft.get('audience_segment', persisted.audience_segment if persisted else 'active')
        if member and audience and audience != user_segment:
            reasons.append('Segmento de cliente no elegible.')

        minimum_tier = draft.get('minimum_tier', persisted.minimum_tier if persisted else 'Miembro')
        minimum_stamps = draft.get('minimum_stamps', persisted.minimum_stamps if persisted else 0)
        reasons.extend(condition_reasons(business=business,points=points,stamps=stamps,minimum_tier=minimum_tier,minimum_stamps=minimum_stamps))
        location_scope = draft.get('location_scope', persisted.location_scope if persisted else [])
        if location_scope and not BusinessLocation.objects.filter(business=business,active=True,pk__in=location_scope).exists():
            reasons.append('No hay sedes participantes activas.')

        return {
            'previewOnly': True,
            'kind': 'reward',
            'eligible': len(reasons) == 0,
            'reasons': reasons,
            'remainingQuota': remaining_quota,
            'redemptionsCount': redemptions_count,
            'pointsRequired': points_required,
            'pointsDebited': 0,
            'claimAction': claim_action,
            'validWindow': {
                'startsAt': starts_at.isoformat() if starts_at else None,
                'endsAt': ends_at.isoformat() if ends_at else None,
            },
        }

    if kind == 'campaign':
        persisted = get_object_or_404(Campaign, pk=UUID(str(offer_id)), business=business) if offer_id else None
        active = bool(draft['active']) if 'active' in draft else (persisted.active if persisted else True)
        status = str(draft.get('status') or (persisted.status if persisted else 'active'))
        offer_type = str(draft.get('type') or (persisted.type if persisted else 'discount_redeem'))
        redemption_limit = draft['redemption_limit'] if 'redemption_limit' in draft else (persisted.redemption_limit if persisted else None)
        starts_at = _parse_dt(draft.get('starts_at')) if 'starts_at' in draft else (persisted.starts_at if persisted else None)
        ends_at = _parse_dt(draft.get('ends_at')) if 'ends_at' in draft else (persisted.ends_at if persisted else None)
        redemptions_count = CampaignRedemption.objects.filter(campaign=persisted).count() if persisted else 0
        remaining_quota = max(0, int(redemption_limit) - redemptions_count) if redemption_limit is not None else None

        if starts_at and ends_at and ends_at <= starts_at:
            invalid('La fecha de fin debe ser posterior a la fecha de inicio.')
        if redemption_limit is not None and (int(redemption_limit) < 1 or int(redemption_limit) < redemptions_count):
            invalid('El cupo maximo no puede ser menor a las redenciones ya confirmadas.')

        already_redeemed = bool(persisted and member and CampaignRedemption.objects.filter(campaign=persisted, customer=member.customer).exists())
        if not active or status not in {'active', 'scheduled'}:
            reasons.append('La campana esta pausada o finalizada.')
        if status == 'scheduled' and not starts_at:
            reasons.append('Una campana programada requiere fecha de inicio.')
        if starts_at and starts_at > now:
            reasons.append('La campana aun no ha iniciado.')
        if ends_at and ends_at <= now:
            reasons.append('La campana ya expiro.')
        if redemption_limit is not None and redemptions_count >= int(redemption_limit):
            reasons.append('Cupo maximo de redenciones agotado.')
        if already_redeemed:
            reasons.append('El cliente ya redimio esta promocion.')
        audience = draft.get('audience_segment', persisted.audience_segment if persisted else 'active')
        if member and audience != user_segment:
            reasons.append('Segmento de cliente no elegible.')

        minimum_tier = draft.get('minimum_tier', persisted.minimum_tier if persisted else 'Miembro')
        minimum_stamps = draft.get('minimum_stamps', persisted.minimum_stamps if persisted else 0)
        reasons.extend(condition_reasons(business=business,points=points,stamps=stamps,minimum_tier=minimum_tier,minimum_stamps=minimum_stamps))
        location_scope = draft.get('location_scope', persisted.location_scope if persisted else [])
        if location_scope and not BusinessLocation.objects.filter(business=business,active=True,pk__in=location_scope).exists():
            reasons.append('No hay sedes participantes activas.')

        return {
            'previewOnly': True,
            'kind': 'campaign',
            'eligible': len(reasons) == 0,
            'reasons': reasons,
            'remainingQuota': remaining_quota,
            'redemptionsCount': redemptions_count,
            'pointsRequired': 0,
            'pointsDebited': 0,
            'claimAction': offer_type,
            'validWindow': {
                'startsAt': starts_at.isoformat() if starts_at else None,
                'endsAt': ends_at.isoformat() if ends_at else None,
            },
        }

    invalid('Tipo de beneficio no valido para vista previa.')


DEFAULT_STAMP_CARD_KEY = 'Cafe gratis con 10 sellos'


def stamp_program(business):
    history = business.stamp_program_rules
    return history[-1] if history else {
        'version': 1, 'requiredStamps': 10, 'rewardName': DEFAULT_STAMP_CARD_KEY, 'effectiveFrom': None,
    }


@transaction.atomic
def set_stamp_program(business, actor_id, expected_version, required_stamps, reward_name):
    locked = Business.objects.select_for_update().get(pk=business.pk)
    current = stamp_program(locked)
    if current['version'] != expected_version:
        raise Conflict('La tarjeta cambió. Vuelve a cargar la regla.')
    if (current['requiredStamps'], current['rewardName']) == (required_stamps, reward_name):
        return current
    updated = {
        'version': current['version'] + 1, 'requiredStamps': required_stamps,
        'rewardName': reward_name, 'effectiveFrom': timezone.now().isoformat(),
    }
    locked.stamp_program_rules = [*(locked.stamp_program_rules or [current]), updated]
    locked.save(update_fields=['stamp_program_rules'])
    audit_success(actor_id, locked.id)
    return updated


def stamp_cycle_terms(card):
    return card.program_snapshot or {'version': 1, 'requiredStamps': card.required_stamps,
                                     'rewardName': card.reward_name, 'effectiveFrom': None}


def stamp_card(business, customer, create=False, *, lock=True, allow_missing=False):
    # Keep the legacy natural key stable while snapshotting the displayed terms.
    fields = dict(business=business, customer=customer, reward_name=DEFAULT_STAMP_CARD_KEY)
    queryset = StampCard.objects.select_for_update() if lock else StampCard.objects.all()
    card = queryset.filter(**fields).first()
    if card is None and (allow_missing or create):
        policy = stamp_program(business)
        initial = {**fields, 'required_stamps': policy['requiredStamps'], 'program_snapshot': policy}
        card = StampCard.objects.create(**initial) if create else StampCard(**initial)
    if not card or not card.active:
        invalid('No tienes una tarjeta de sellos activa.')
    return card


def _digest(value):
    return hashlib.sha256(value.encode('utf-8')).hexdigest()


def _fingerprint(value):
    return _digest(json.dumps(value, sort_keys=True, separators=(',', ':'), ensure_ascii=True))


def _reference(value):
    if not isinstance(value, str) or not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9._:-]{7,119}', value):
        invalid('Se requiere una referencia unica de 8 a 120 caracteres sin datos personales.')
    return value


def compute_member_tier(points, business=None):
    from .tier_policy import member_progress
    return member_progress(points, business)['tier']


@transaction.atomic
def set_local_tier_rule(*, business, actor_id, expected_version, thresholds):
    from .tier_policy import validate_thresholds, current_policy
    try:
        thresholds = list(validate_thresholds(thresholds))
    except ValueError as exc:
        invalid(str(exc))
    locked = Business.objects.select_for_update().get(pk=business.pk)
    policy = current_policy(locked)
    if expected_version != policy['version']:
        raise Conflict('La regla de niveles cambió. Vuelve a cargarla.')
    if thresholds == policy['thresholds']:
        return policy
    updated = {'version': policy['version']+1, 'thresholds': thresholds,
               'effectiveFrom': timezone.now().isoformat()}
    locked.local_tier_rules = [*(locked.local_tier_rules or [policy]), updated]
    locked.save(update_fields=['local_tier_rules'])
    # Current levels are derived from the rule on reads. No historical events or claims are rewritten.
    audit_success(actor_id, locked.id)
    return updated


def get_active_award_rule(business):
    rule = BusinessAwardRule.objects.filter(business=business, active=True).order_by('-version').first()
    if not rule:
        rule = BusinessAwardRule(
            business=business, points_per_purchase=10, stamps_per_purchase=1,
            stamps_enabled=True, min_purchase_cents=0, version=1, active=True
        )
    return rule


@transaction.atomic
def set_business_award_rule(*, business, points_per_purchase, stamps_per_purchase, stamps_enabled, min_purchase_cents=0, actor_id=None):
    if not isinstance(points_per_purchase, int) or isinstance(points_per_purchase, bool) or not 0 <= points_per_purchase <= 100000:
        invalid('Puntos por compra fuera de rango.')
    if not isinstance(stamps_per_purchase, int) or isinstance(stamps_per_purchase, bool) or not 0 <= stamps_per_purchase <= 20:
        invalid('Sellos por compra fuera de rango.')
    if not (points_per_purchase or (stamps_enabled and stamps_per_purchase)):
        invalid('La regla debe otorgar puntos o sellos.')
    Business.objects.select_for_update().get(pk=business.pk)
    latest = BusinessAwardRule.objects.filter(business=business).order_by('-version').first()
    new_version = (latest.version + 1) if latest else 2
    BusinessAwardRule.objects.filter(business=business, active=True).update(active=False)
    rule = BusinessAwardRule.objects.create(
        business=business,
        points_per_purchase=points_per_purchase,
        stamps_per_purchase=stamps_per_purchase,
        stamps_enabled=stamps_enabled,
        min_purchase_cents=min_purchase_cents,
        version=new_version,
        active=True,
        effective_from=timezone.now(),
    )
    if actor_id:
        audit_success(actor_id, business.id)
    return rule


@transaction.atomic
def record_confirmed_activity(*, business, membership_id, actor_id, reference,
                              points=None, stamps=None, card_id=None, reason='',
                              purchase_cents=None, location_id=None, activity_type='purchase'):
    """A verified merchant records ONE externally confirmed activity.

    The business+reference constraint and advisory key lock serialize duplicate
    submits, even if they target different memberships or arrive on workers.
    Membership row lock protects counters from concurrent claims.
    Rules are versioned per business; changes never alter historical records.
    """
    reference = _reference(reference)
    if activity_type not in {'purchase', 'visit'}:
        invalid('Tipo de actividad no valido. Usa purchase o visit.')
    # Resolve a replay against the original award, even if rule defaults changed.
    with connection.cursor() as cursor:
        cursor.execute('SELECT pg_advisory_xact_lock(hashtextextended(%s, 73))',
                       [str(business.pk) + ':' + reference])
    existing = ActivityReceipt.objects.filter(business=business, reference=reference).first()
    if not existing:
        # Use the locked business when selecting current award and stamp terms.
        business = Business.objects.select_for_update().get(pk=business.pk)
    active_rule = get_active_award_rule(business)
    rule_version = active_rule.version

    if points is None:
        points = existing.points_awarded if existing else (0 if activity_type == 'visit' else active_rule.points_per_purchase)
    if stamps is None:
        stamps = existing.stamps_awarded if existing else (
            0 if activity_type == 'visit' else (active_rule.stamps_per_purchase if active_rule.stamps_enabled else 0)
        )

    if not isinstance(points, int) or isinstance(points, bool) or not 0 <= points <= 100000:
        invalid('Puntos fuera de rango.')
    if not isinstance(stamps, int) or isinstance(stamps, bool) or not 0 <= stamps <= 20:
        invalid('Sellos fuera de rango.')
    if activity_type == 'purchase' and not (points or stamps):
        invalid('La actividad debe acreditar puntos o sellos.')
    if not isinstance(reason, str) or not 5 <= len(reason.strip()) <= 200:
        invalid('Indica el motivo de la actividad confirmada (5-200 caracteres).')
    if not stamps and card_id is not None:
        invalid('La tarjeta debe indicarse solamente cuando se acrediten sellos.')
    try:
        member_id = UUID(str(membership_id))
        card_uuid = UUID(str(card_id)) if card_id is not None else None
        loc_uuid = UUID(str(location_id)) if location_id is not None else None
    except (ValueError, TypeError):
        invalid('Identificador no valido.')
    payload = {'membership_id': str(member_id), 'points': points, 'stamps': stamps,
               'card_id': str(card_uuid) if card_uuid else None, 'reason': reason.strip(),
               'activity_type': activity_type}
    if purchase_cents is not None:
        payload['purchase_cents'] = purchase_cents
    if loc_uuid is not None:
        payload['location_id'] = str(loc_uuid)
    fingerprint = _fingerprint(payload)
    if existing:
        if existing.fingerprint != fingerprint:
            raise Conflict('La referencia pertenece a una actividad diferente.')
        return existing, False
    entitlement(business, 'activities')
    if activity_type == 'purchase' and active_rule.min_purchase_cents and (purchase_cents or 0) < active_rule.min_purchase_cents:
        invalid('El importe de la compra no alcanza el minimo de la regla vigente.')
    location = None
    location_snapshot = {}
    if loc_uuid is not None:
        location = get_object_or_404(BusinessLocation, pk=loc_uuid, business=business)
        if not location.active:
            invalid('La sede seleccionada se encuentra pausada.')
        location_snapshot = {
            'id': str(location.id),
            'name': location.name,
            'address': location.address,
            'city': location.city,
        }
    member = get_object_or_404(BusinessMembership.objects.select_for_update(),
                               pk=member_id, business=business)
    card = None
    if stamps:
        card = (get_object_or_404(StampCard.objects.select_for_update(), pk=card_uuid,
                                  business=business, customer_id=member.customer_id, active=True)
                if card_uuid else stamp_card(business, member.customer, create=True))
        if card.current_stamps + stamps > card.required_stamps:
            invalid('Los sellos exceden el limite de la tarjeta; confirma primero el canje.')
    if points:
        # Never subtract points: these are historical, permanent per business.
        member.points_balance = F('points_balance') + points
        member.save(update_fields=['points_balance'])
        member.refresh_from_db()
        member.tier = compute_member_tier(member.points_balance, Business.objects.get(pk=business.pk))
        member.save(update_fields=['tier'])
    if card:
        card.current_stamps = F('current_stamps') + stamps
        card.updated_at = timezone.now()
        card.save(update_fields=['current_stamps', 'updated_at'])
    event = LoyaltyEvent.objects.create(business=business, customer_id=member.customer_id,
        event_type='purchase', points_delta=points,
        metadata={'reference': reference, 'stamps_awarded': stamps, 'rule_version': rule_version,
                  'activity_type': activity_type,
                  'stamp_card_id': str(card.id) if card else None, 'reason': reason.strip(),
                  'purchase_cents': purchase_cents,
                  **({'location': location_snapshot} if location_snapshot else {})})
    receipt = ActivityReceipt.objects.create(business=business, customer_id=member.customer_id,
        event=event, reference=reference, fingerprint=fingerprint, actor_id=actor_id,
        activity_type=activity_type, status='confirmed',
        points_awarded=points, stamps_awarded=stamps, card=card, rule_version=rule_version,
        xp_awarded=activity_xp(activity_type), xp_rule_version=XP_VERSION,
        location=location, location_snapshot=location_snapshot)
    from .mission_services import apply_activity_to_basic_missions
    apply_activity_to_basic_missions(receipt)
    enqueue_notice(event)
    audit_success(actor_id, business.id)
    return receipt, True


def activity_result(receipt):
    return {'id': str(receipt.id), 'eventId': str(receipt.event_id),
            'activityType': receipt.activity_type,
            'status': receipt.status,
            'pointsAwarded': receipt.points_awarded, 'stampsAwarded': receipt.stamps_awarded,
            'ruleVersion': receipt.rule_version, 'xpAwarded': receipt.xp_awarded, 'xpRuleVersion': receipt.xp_rule_version,
            'locationSnapshot': receipt.location_snapshot or None,
            'reversed': bool(receipt.reversed_at),
            'appliedAt': receipt.created_at.isoformat()}


@transaction.atomic
def reverse_confirmed_activity(*, business, receipt_id, actor_id, reason=''):
    """An exceptional reversal for an activity receipt.

    Reversals are audited and never presented as a points redemption.
    """
    if not isinstance(reason, str) or not 5 <= len(reason.strip()) <= 200:
        invalid('Indica el motivo del reverso (5-200 caracteres).')
    try:
        rec_uuid = UUID(str(receipt_id))
    except (ValueError, TypeError):
        invalid('Identificador de actividad no valido.')
    receipt = get_object_or_404(ActivityReceipt.objects.select_for_update(), pk=rec_uuid, business=business)
    if receipt.reversed_at is not None:
        raise Conflict('Esta actividad ya fue reversada.')
    member = get_object_or_404(BusinessMembership.objects.select_for_update(), business=business, customer_id=receipt.customer_id)
    if receipt.stamps_awarded and receipt.card_id and StampCompletion.objects.filter(
            card_id=receipt.card_id, created_at__gte=receipt.created_at).exists():
        raise Conflict('Los sellos de esta actividad ya forman parte de una tarjeta canjeada.')
    if receipt.points_awarded:
        if member.points_balance < receipt.points_awarded:
            raise Conflict('El acumulado no permite conciliar el reverso. Revisa el historial.')
        member.points_balance = F('points_balance') - receipt.points_awarded
        member.save(update_fields=['points_balance'])
        member.refresh_from_db()
        member.tier = compute_member_tier(member.points_balance, Business.objects.get(pk=business.pk))
        member.save(update_fields=['tier'])
    if receipt.stamps_awarded and receipt.card_id:
        card = StampCard.objects.select_for_update().filter(pk=receipt.card_id, business=business).first()
        if not card or card.current_stamps < receipt.stamps_awarded:
            raise Conflict('Los sellos no permiten conciliar el reverso. Revisa el historial.')
        if card:
            card.current_stamps = F('current_stamps') - receipt.stamps_awarded
            card.updated_at = timezone.now()
            card.save(update_fields=['current_stamps', 'updated_at'])
    receipt.status = 'reversed'
    receipt.reversed_at = timezone.now()
    receipt.reversed_by = actor_id
    receipt.reversal_reason = reason.strip()
    receipt.save(update_fields=['status', 'reversed_at', 'reversed_by', 'reversal_reason'])
    from .mission_services import reverse_activity_from_missions
    mission_reversals = reverse_activity_from_missions(receipt, actor_id, reason)
    # Reversals are recorded as purchase adjustments with negative points; NEVER as a redemption.
    LoyaltyEvent.objects.create(
        business=business, customer=member.customer, event_type='purchase',
        points_delta=-receipt.points_awarded,
        metadata={'reversal': True, 'reversed_receipt_id': str(receipt.id), 'label': 'Reverso de actividad', 'reason': reason.strip(), 'actor_id': str(actor_id), 'xp_delta': -receipt.xp_awarded, 'location': receipt.location_snapshot}
    )
    audit_success(actor_id, business.id)
    return {'ok': True, 'receiptId': str(receipt.id), 'status': receipt.status,
            'reversedAt': receipt.reversed_at.isoformat(), 'xpReversed': receipt.xp_awarded, 'missionReversals': mission_reversals}


@transaction.atomic
def issue_identification(*, business, customer):
    if business.platform_suspended or not business.is_published or BusinessPlanAssignment.objects.filter(business=business,status__in=['suspended','cancelled','inactive']).exists():
        raise PermissionDenied('Este comercio no está disponible.')
    membership = get_object_or_404(BusinessMembership, business=business, customer=customer)
    token = secrets.token_urlsafe(32)
    manual = ''.join(str(secrets.randbelow(10)) for _ in range(16))
    # Only high-entropy digests are kept in PostgreSQL. Each may be used once.
    IdentityChallenge.objects.create(business=business, customer=customer,
        token_hash=_digest(token), manual_hash=_digest(manual),
        expires_at=timezone.now() + timedelta(seconds=90))
    return {'token': token, 'manualCode': manual,
            'businessId': str(business.id), 'membershipId': str(membership.id),
            'expiresInSeconds': 90}


@transaction.atomic
def consume_identification(*, business, operator_id, submitted_code):
    if not isinstance(submitted_code, str) or not 10 <= len(submitted_code) <= 128:
        invalid('Codigo de identificacion no valido.')
    submitted_code = submitted_code.strip()
    if re.fullmatch(r'[0-9 ]+', submitted_code):
        submitted_code = submitted_code.replace(' ', '')
    digest = _digest(submitted_code)
    challenge = IdentityChallenge.objects.select_for_update().filter(
        business=business, token_hash=digest).first()
    if challenge is None:
        challenge = get_object_or_404(IdentityChallenge.objects.select_for_update(),
                                      business=business, manual_hash=digest)
    if challenge.consumed_at or challenge.expires_at <= timezone.now():
        raise Conflict('El codigo ya fue usado o ha expirado.')
    member = get_object_or_404(BusinessMembership, business=business,
                               customer_id=challenge.customer_id)
    challenge.consumed_at = timezone.now()
    challenge.consumed_by = operator_id
    challenge.save(update_fields=['consumed_at','consumed_by'])
    audit_success(operator_id, business.id)
    customer = member.customer
    return {'membershipId': str(member.id), 'customerName': customer.full_name,
            'tier': compute_member_tier(member.points_balance, business), 'pointsAccumulated': member.points_balance}


def _claim_manual_code(claim_id):
    digest = salted_hmac('loyloop.claim.manual.v1', str(claim_id), algorithm='sha256').hexdigest()
    return f'{int(digest, 16) % 10**16:016d}'


def _claim_by_code(business, code, *, lock):
    if not isinstance(code, str) or not 1 <= len(code.strip()) <= 128:
        invalid('Ingresa un codigo valido.')
    normalized = code.strip().upper()
    queryset = ClaimRequest.objects.select_for_update() if lock else ClaimRequest.objects.all()
    claim = queryset.filter(code=normalized, business=business).first()
    manual = re.sub(r'[ -]', '', normalized)
    if claim is None and re.fullmatch(r'[0-9]{16}', manual):
        claim = queryset.filter(manual_code_hash=_digest(manual), business=business).first()
    if claim is None:
        from django.http import Http404
        raise Http404()
    return claim


def _claim_payload(action, payload, business, customer, membership):
    if not isinstance(payload, dict):
        invalid('La solicitud no es valida.')
    if action == 'discount_redeem' and payload.get('rewardId'):
        if payload.get('campaignId'):
            invalid('Selecciona un unico beneficio.')
        reward = eligible_reward(business, customer, payload['rewardId'], membership.points_balance)
        return {'rewardId': str(reward.id)}
    if action in {'discount_redeem','points_boost'}:
        campaign = eligible_campaign(business, customer, action, payload.get('campaignId'))
        return {'campaignId': str(campaign.id)}
    if action == 'stamp_redeem':
        card = stamp_card(business, customer)
        if card.current_stamps < card.required_stamps:
            invalid('Completa los sellos antes de reclamar.')
    return {}


@transaction.atomic
def issue_claim(*, business, customer, action, payload, actor_id, idempotency_key=None):
    if action not in {'stamp_add','stamp_redeem','discount_redeem','points_boost'}:
        invalid('Accion no admitida.')
    if idempotency_key is not None:
        idempotency_key = _reference(idempotency_key)
    business = Business.objects.select_for_update().get(pk=business.pk)
    membership = get_object_or_404(BusinessMembership.objects.select_for_update(),
                                   business=business, customer=customer)
    # A retry must remain safe even AFTER the first claim has been redeemed.
    # Never rerun eligibility rules against a previously accepted request.
    if idempotency_key:
        existing = ClaimRequest.objects.filter(business=business, customer=customer,
                                                idempotency_key=idempotency_key).first()
        if existing:
            if not isinstance(payload, dict):
                invalid('La solicitud no es valida.')
            raw_id = payload.get('rewardId') if action == 'discount_redeem' and payload.get('rewardId') else payload.get('campaignId')
            same_payload = {} if action in {'stamp_add','stamp_redeem'} else (
                {'rewardId': str(raw_id)} if action == 'discount_redeem' and payload.get('rewardId') else
                {'campaignId': str(raw_id)})
            if existing.request_fingerprint != _fingerprint({'action':action,'payload':same_payload}):
                raise Conflict('La referencia de canje ya se utilizo para otra solicitud.')
            manual = _claim_manual_code(existing.id)
            if not constant_time_compare(existing.manual_code_hash or '', _digest(manual)):
                manual = None  # Claims issued before the derivation retain their QR code.
            return existing, False, manual
    safe_payload = _claim_payload(action, payload, business, customer, membership)
    entitlement(business, 'claims')
    offer_snapshot = {}
    if 'rewardId' in safe_payload:
        offer = Reward.objects.get(pk=safe_payload['rewardId'], business=business)
        offer_snapshot = offer_terms(offer)
    elif 'campaignId' in safe_payload:
        offer = Campaign.objects.get(pk=safe_payload['campaignId'], business=business)
        offer_snapshot = offer_terms(offer)
    elif action == 'stamp_redeem':
        card = stamp_card(business, customer)
        offer_snapshot = {'cardId': str(card.id), 'cycle': StampCompletion.objects.filter(card=card).count() + 1,
                          **stamp_cycle_terms(card)}
    fingerprint = _fingerprint({'action': action, 'payload': safe_payload})
    claim_id = uuid4()
    raw_manual = _claim_manual_code(claim_id)
    claim = ClaimRequest.objects.create(id=claim_id, business=business, customer=customer,
        action_type=action, payload=safe_payload, offer_snapshot=offer_snapshot,
        code=secrets.token_hex(12).upper(), manual_code_hash=_digest(raw_manual),
        idempotency_key=idempotency_key, request_fingerprint=fingerprint,
        expires_at=timezone.now()+timedelta(minutes=5))
    audit_success(actor_id, business.id)
    return claim, True, raw_manual


def claim_result(claim, manual_code=None):
    result = {'ok': True, 'code': claim.code, 'expiresAt': claim.expires_at.isoformat(),
              'status': claim.status}
    if manual_code:
        result['manualCode'] = manual_code
    return result


def require_stamp_cycle(claim, card):
    snapshot = claim.offer_snapshot
    if snapshot and (snapshot['cardId'] != str(card.id) or
                     snapshot['cycle'] != StampCompletion.objects.filter(card=card).count() + 1):
        raise Conflict('Este código corresponde a un ciclo anterior de la tarjeta.')


@transaction.atomic
def confirm_claim(*, business, code, actor_id, location=None):
    business = Business.objects.select_for_update().get(pk=business.pk)
    claim = _claim_by_code(business, code, lock=True)
    if claim.status != 'pending':
        raise Conflict('Este QR ya fue procesado.')
    if claim.expires_at <= timezone.now():
        claim.status = 'expired'
        claim.save(update_fields=['status'])
        # The HTTP response must be issued without rolling back this transition.
        return {'ok': False, 'message': 'El QR ha expirado.', 'httpStatus': 409}
    membership = get_object_or_404(BusinessMembership.objects.select_for_update(),
                                   business=business, customer_id=claim.customer_id)
    entitlement(business, 'claims')
    points = 0
    metadata = {}
    if claim.action_type in {'stamp_add','stamp_redeem'}:
        card = stamp_card(business, claim.customer, create=claim.action_type == 'stamp_add')
        if claim.action_type == 'stamp_add':
            if card.current_stamps >= card.required_stamps:
                invalid('La tarjeta ya esta completa.')
            card.current_stamps = F('current_stamps') + 1
            points = 10  # Legacy program rule; preserve until configurable.
            event = 'stamp'
        else:
            require_stamp_cycle(claim, card)
            if card.current_stamps < card.required_stamps:
                invalid('La tarjeta aun no esta completa.')
            card.current_stamps = 0
            event = 'reward_redeem'
            cycle = StampCompletion.objects.filter(card=card).count() + 1
            StampCompletion.objects.create(card=card, claim=claim, cycle_number=cycle,
                                           confirmed_by=actor_id, program_snapshot=stamp_cycle_terms(card))
            # Preserve existing custom thresholds until the merchant publishes an explicit version.
            if business.stamp_program_rules:
                card.program_snapshot = stamp_program(business)
                card.required_stamps = card.program_snapshot['requiredStamps']
        card.updated_at = timezone.now()
        card.save(update_fields=['current_stamps', 'updated_at', 'program_snapshot', 'required_stamps'])
    elif claim.action_type == 'discount_redeem' and claim.payload.get('rewardId'):
        reward = eligible_reward(business, claim.customer, claim.payload['rewardId'],
                                 membership.points_balance, location=location, verify_location=True)
        check_offer_version(claim, reward)
        RewardRedemption.objects.create(reward=reward, claim=claim, business=business,
                                        customer=claim.customer, confirmed_by=actor_id)
        event = 'reward_redeem'
        metadata = {'reward_id': str(reward.id), 'label': reward.name}
    else:
        campaign = eligible_campaign(business, claim.customer, claim.action_type,
                                     claim.payload.get('campaignId'), location=location, verify_location=True)
        check_offer_version(claim, campaign)
        CampaignRedemption.objects.create(campaign=campaign, business=business,
                                          customer=claim.customer, claim_request=claim)
        points = campaign.reward_points if claim.action_type == 'points_boost' else 0
        event = 'mission_progress' if claim.action_type == 'points_boost' else 'reward_redeem'
        metadata = {'campaign_id': str(campaign.id)}
        if claim.action_type == 'discount_redeem':
            metadata['discount_percent'] = campaign.discount_percent
    if points:
        membership.points_balance = F('points_balance') + points
        membership.save(update_fields=['points_balance'])
        membership.refresh_from_db(fields=['points_balance'])
        membership.tier = compute_member_tier(membership.points_balance, Business.objects.get(pk=business.pk))
        membership.save(update_fields=['tier'])
    notice_event = LoyaltyEvent.objects.create(business=business, customer=claim.customer, event_type=event,
                                points_delta=points, metadata={**metadata, 'claim_id': str(claim.id), 'actor_id': str(actor_id), 'offer_snapshot': claim.offer_snapshot, **({'location_id': str(location.id)} if location else {})})
    enqueue_notice(notice_event)
    claim.status = 'approved'
    claim.approved_at = timezone.now()
    if location:
        claim.location = location
        claim.location_snapshot = {'id': str(location.pk), 'name': location.name, 'address': location.address, 'city': location.city}
    claim.save(update_fields=['status','approved_at','location','location_snapshot'])
    audit_success(actor_id, business.id)
    return {'ok':True,'message':'Validacion aplicada correctamente.','httpStatus':200,
            'customerName': claim.customer.full_name, 'actionType': claim.action_type}


def check_offer_version(claim, offer):
    # Pauses, expiration and quotas are checked independently by eligible_* first.
    if claim.offer_snapshot and claim.offer_snapshot.get('version') != offer.offer_version:
        raise Conflict('Las condiciones del beneficio cambiaron. Genera un nuevo código.')


def preview_claim(*, business, code, location=None):
    claim = _claim_by_code(business, code, lock=False)
    if claim.status != 'pending':
        raise Conflict('Este codigo ya fue procesado.')
    if claim.expires_at <= timezone.now():
        raise Conflict('El codigo ha expirado.')

    membership = BusinessMembership.objects.filter(business=business, customer_id=claim.customer_id).first()
    if not membership:
        invalid('El cliente no es miembro de este comercio.')

    benefit_title = 'Beneficio'
    detail = ''
    if claim.action_type in {'stamp_add', 'stamp_redeem'}:
        adding_stamp = claim.action_type == 'stamp_add'
        card = stamp_card(business, claim.customer, lock=False, allow_missing=adding_stamp)
        if adding_stamp and card.current_stamps >= card.required_stamps:
            invalid('La tarjeta esta completa; confirma primero el canje.')
        if not adding_stamp:
            require_stamp_cycle(claim, card)
        if not adding_stamp and card.current_stamps < card.required_stamps:
            invalid('La tarjeta todavia no esta completa.')
        benefit_title = 'Sumar sello' if claim.action_type == 'stamp_add' else 'Redimir tarjeta'
        reward_name = stamp_cycle_terms(card)['rewardName']
        detail = f"{card.current_stamps}/{card.required_stamps} sellos ({reward_name})"
    elif claim.action_type == 'discount_redeem' and claim.payload.get('rewardId'):
        reward = eligible_reward(business, claim.customer, claim.payload['rewardId'], membership.points_balance, lock=False, location=location, verify_location=True)
        check_offer_version(claim, reward)
        benefit_title = reward.name
        detail = reward.description or f"Recompensa ({reward.type})"
    else:
        campaign = eligible_campaign(business, claim.customer, claim.action_type, claim.payload.get('campaignId'), lock=False, location=location, verify_location=True)
        check_offer_version(claim, campaign)
        benefit_title = campaign.name
        detail = f"{campaign.discount_percent}% de descuento" if campaign.discount_percent else f"+{campaign.reward_points} puntos"

    return {
        'ok': True,
        'claimId': str(claim.id),
        'code': claim.code,
        'customerName': claim.customer.full_name,
        'customerId': str(claim.customer.id),
        'actionType': claim.action_type,
        'benefitTitle': benefit_title,
        'detail': detail,
        'expiresAt': claim.expires_at.isoformat(),
        'status': claim.status,
        'canConfirm': True,
    }

