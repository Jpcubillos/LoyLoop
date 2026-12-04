"""Basic MVP mission tracking integrated atomically with confirmed activities."""
from django.conf import settings
from django.db.models import F, Q
from django.utils import timezone
from django.utils.dateparse import parse_datetime
from .models import (BusinessMembership, CustomerMission, LoyaltyEvent,
                     Mission, MissionCompletion, MissionContribution)


TEMPLATE_BY_ACTIVITY = {
    'visit': 'confirmed_visits',
    'purchase': 'confirmed_purchases',
}


def compute_member_tier_for_missions(points):
    if points >= 500:
        return 'VIP'
    if points >= 250:
        return 'Distinguido'
    if points >= 100:
        return 'Frecuente'
    return 'Miembro'


def _frozen_snapshot(mission):
    return {
        'name': mission.name,
        'template_code': mission.template_code,
        'goal': mission.goal,
        'reward_points': mission.reward_points,
        'rule_version': mission.rule_version,
        'redemption_limit': mission.redemption_limit,
        'starts_at': mission.starts_at.isoformat() if mission.starts_at else None,
        'ends_at': mission.ends_at.isoformat() if mission.ends_at else None,
    }


def mission_window(mission, snapshot):
    starts_at = parse_datetime(snapshot['starts_at']) if snapshot.get('starts_at') else None
    ends_at = parse_datetime(snapshot['ends_at']) if snapshot.get('ends_at') else None
    return (
        starts_at if 'starts_at' in snapshot else mission.starts_at,
        ends_at if 'ends_at' in snapshot else mission.ends_at,
    )


def apply_activity_to_basic_missions(receipt):
    """Apply ONE confirmed ActivityReceipt to matching active basic MVP missions.

    Must execute inside record_confirmed_activity()'s atomic transaction while
    BusinessMembership is locked. Never deducts local loyalty points and never
    cross-counts visits as purchases or vice versa.
    """
    if receipt.status != 'confirmed' or receipt.reversed_at is not None:
        return []
    template_code = TEMPLATE_BY_ACTIVITY.get(receipt.activity_type)
    if not template_code:
        return []

    now = timezone.now()
    scope_filter = Q(mission_scope='basic_mvp', template_code=template_code)
    if getattr(settings, 'LOYLOOP_V1_MISSIONS_ENABLED', False) and receipt.activity_type == 'purchase':
        scope_filter |= Q(mission_scope='v1_custom', category='frequency')
    missions = list(
        Mission.objects.select_for_update()
        .filter(
            scope_filter,
            business_id=receipt.business_id,
            active=True,
        )
        .order_by('id')
    )
    if not missions:
        return []

    started = {
        row.mission_id: row for row in CustomerMission.objects.select_for_update()
        .filter(customer_id=receipt.customer_id, mission__in=missions).order_by('pk')
    }
    updates = []
    for mission in missions:
        previous = started.get(mission.id)
        starts_at, ends_at = mission_window(mission, (previous.frozen_rule_snapshot or {}) if previous else {})
        if (starts_at and now < starts_at) or (ends_at and now >= ends_at):
            continue
        if not previous and mission.mission_scope == 'v1_custom':
            from .domain_services import segment
            if segment(mission.business, receipt.customer) != mission.audience_segment:
                continue
        cm, _ = CustomerMission.objects.get_or_create(
            mission=mission,
            customer_id=receipt.customer_id,
            defaults={
                'progress': 0,
                'frozen_goal': mission.goal,
                'frozen_rule_version': mission.rule_version,
                'frozen_rule_snapshot': _frozen_snapshot(mission),
                'status': 'pending',
                'updated_at': now,
            },
        )
        if cm.frozen_goal is None:
            cm.frozen_goal = mission.goal
            cm.frozen_rule_version = mission.rule_version
            cm.frozen_rule_snapshot = cm.frozen_rule_snapshot or _frozen_snapshot(mission)
        target_goal = cm.frozen_goal
        snap = cm.frozen_rule_snapshot or {}
        frozen_reward_points = snap['reward_points'] if 'reward_points' in snap and snap['reward_points'] is not None else (mission.reward_points or 0)
        frozen_limit = snap.get('redemption_limit', mission.redemption_limit)

        _, contrib_created = MissionContribution.objects.get_or_create(
            customer_mission=cm,
            activity_receipt=receipt,
            defaults={
                'business_id': receipt.business_id,
                'customer_id': receipt.customer_id,
                'mission': mission,
            },
        )
        active_count = MissionContribution.objects.filter(
            customer_mission=cm, reversed_at__isnull=True
        ).count()
        cm.progress = active_count

        existing_completion = MissionCompletion.objects.filter(customer_mission=cm).first()
        completed_now = False
        if active_count >= target_goal:
            if existing_completion:
                cm.status = 'completed'
                cm.completed_at = existing_completion.completed_at
            else:
                within_limit = (
                    frozen_limit is None
                    or MissionCompletion.objects.filter(mission=mission).count() < frozen_limit
                )
                if within_limit:
                    comp = MissionCompletion.objects.create(
                        business_id=receipt.business_id,
                        customer_id=receipt.customer_id,
                        mission=mission,
                        customer_mission=cm,
                        completed_at=now,
                        reward_points_awarded=frozen_reward_points,
                        result_snapshot={
                            'mission_id': str(mission.id),
                            'template_code': mission.template_code,
                            'goal': target_goal,
                            'rule_version': cm.frozen_rule_version,
                            'reward_points': frozen_reward_points,
                            'receipt_id': str(receipt.id),
                        },
                    )
                    cm.status = 'completed'
                    cm.completed_at = comp.completed_at
                    completed_now = True
                    if frozen_reward_points:
                        membership = BusinessMembership.objects.select_for_update().get(
                            business_id=receipt.business_id, customer_id=receipt.customer_id
                        )
                        membership.points_balance = F('points_balance') + frozen_reward_points
                        membership.save(update_fields=['points_balance'])
                        membership.refresh_from_db(fields=['points_balance'])
                        membership.tier = compute_member_tier_for_missions(membership.points_balance)
                        membership.save(update_fields=['tier'])
                        LoyaltyEvent.objects.create(
                            business_id=receipt.business_id,
                            customer_id=receipt.customer_id,
                            event_type='mission_complete',
                            points_delta=frozen_reward_points,
                            metadata={
                                'mission_id': str(mission.id),
                                'completion_id': str(comp.id),
                                'receipt_id': str(receipt.id),
                                'template_code': mission.template_code,
                            },
                        )
        else:
            cm.status = 'pending'

        cm.updated_at = now
        cm.save(update_fields=['progress', 'frozen_goal', 'frozen_rule_version', 'frozen_rule_snapshot', 'status', 'completed_at', 'updated_at'])

        if contrib_created:
            LoyaltyEvent.objects.create(
                business_id=receipt.business_id,
                customer_id=receipt.customer_id,
                event_type='mission_progress',
                points_delta=0,
                metadata={
                    'mission_id': str(mission.id),
                    'template_code': mission.template_code,
                    'receipt_id': str(receipt.id),
                    'progress': active_count,
                    'goal': target_goal,
                },
            )

        updates.append({
            'missionId': str(mission.id),
            'templateCode': mission.template_code,
            'progress': cm.progress,
            'goal': target_goal,
            'status': cm.status,
            'completedNow': completed_now,
        })
    return updates


def reverse_activity_from_missions(receipt, actor_id, reason=''):
    """Idempotently reverse active mission contributions tied to a reversed ActivityReceipt.

    Preserves MissionCompletion historical audit rows so a subsequent activity that
    re-reaches target_goal will NOT issue completion points/results a second time.
    """
    now = timezone.now()
    contribs = list(
        MissionContribution.objects.select_for_update()
        .filter(activity_receipt=receipt, reversed_at__isnull=True)
        .order_by('id')
    )
    if not contribs:
        return []

    affected_cm_ids = []
    for c in contribs:
        c.reversed_at = now
        c.reversed_by_user_id = actor_id
        c.reversal_reason = (reason or '').strip()[:200]
        c.save(update_fields=['reversed_at', 'reversed_by_user_id', 'reversal_reason'])
        affected_cm_ids.append(c.customer_mission_id)

    cms = list(
        CustomerMission.objects.select_for_update()
        .select_related('mission')
        .filter(pk__in=affected_cm_ids)
        .order_by('id')
    )
    updates = []
    for cm in cms:
        active_count = MissionContribution.objects.filter(
            customer_mission=cm, reversed_at__isnull=True
        ).count()
        target_goal = cm.frozen_goal or cm.mission.goal
        cm.progress = active_count
        if active_count < target_goal:
            cm.status = 'pending'
        cm.updated_at = now
        cm.save(update_fields=['progress', 'status', 'updated_at'])
        updates.append({
            'missionId': str(cm.mission_id),
            'progress': cm.progress,
            'goal': target_goal,
            'status': cm.status,
        })
    return updates
