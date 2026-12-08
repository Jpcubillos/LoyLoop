"""Read models for discovery; private progress is always scoped to verified identity."""
from django.conf import settings
from django.shortcuts import get_object_or_404
from django.utils import timezone
from django.db.models import Q, Sum
from rest_framework.views import APIView
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from config.authentication import SupabaseAuthentication
from .api import ensure_customer
from .access import account_for
from .cutover import require_domain
from .domain_services import segment
from .offer_policy import conditions_met, describe_conditions
from .tier_policy import member_progress
from .location_validators import build_maps_url
from .mission_services import mission_window
from .models import (Business, BusinessMembership, LoyaltyEvent, Reward,
                     Campaign, Mission, MissionCompletion, StampCard,
                     CustomerMission, RewardRedemption, CampaignRedemption,
                     BusinessPlanAssignment)


def mission_history_for(customer, now, business=None):
    if not customer:
        return []
    memberships = CustomerMission.objects.select_related('mission__business', 'completion').filter(
        customer=customer, mission__mission_scope='v1_custom',
    )
    if business is not None:
        memberships = memberships.filter(mission__business=business)
    history = []
    for participation in memberships.order_by('-updated_at', 'id')[:100]:
        mission = participation.mission
        _, ends_at = mission_window(mission, participation.frozen_rule_snapshot or {})
        expired = bool(ends_at and ends_at <= now)
        history.append({
            'mission_id': str(mission.id),
            'business_id': str(mission.business_id),
            'business_name': mission.business.name,
            'business_slug': mission.business.slug,
            'name': mission.name,
            'goal': participation.frozen_goal or mission.goal,
            'progress': participation.progress,
            'status': 'expired' if expired and participation.status != 'completed' else participation.status,
            'rule_version': participation.frozen_rule_version,
            'completed_at': participation.completed_at.isoformat() if participation.completed_at else None,
            'reward_awarded': hasattr(participation, 'completion'),
            'expired': expired,
        })
    return history


class DiscoveryView(APIView):
    authentication_classes = [SupabaseAuthentication]
    permission_classes = [AllowAny]

    def get(self, request, slug=None):
        require_domain()
        # No customer_id/tenant supplied by clients is ever used to select progress.
        customer = None
        if request.user and request.user.is_authenticated:
            account = account_for(request.user)
            if not account or account.account_type == 'customer':
                customer = ensure_customer(request.user)
        now = timezone.now()

        inactive_biz_ids = BusinessPlanAssignment.objects.filter(
            status__in=['suspended', 'cancelled', 'inactive']
        ).values_list('business_id', flat=True)

        if slug:
            business = get_object_or_404(Business.objects.filter(is_published=True, platform_suspended=False).exclude(id__in=inactive_biz_ids), slug=slug)
            member = BusinessMembership.objects.filter(customer=customer, business=business).first() if customer else None
            user_segment = segment(business, customer) if (customer and member) else None
            member_points = member.points_balance if member else 0

            stamps = StampCard.objects.filter(customer=customer, business=business, active=True, reward_name='Cafe gratis con 10 sellos').first() if member else None
            from .domain_services import stamp_program, stamp_cycle_terms
            stamps_data = None
            if member and not stamps:
                policy = stamp_program(business)
                stamps_data = {
                    'id': None, 'reward_name': policy['rewardName'], 'current_stamps': 0,
                    'required_stamps': policy['requiredStamps'], 'active': False, 'eligible': False,
                }
            if stamps:
                stamps_eligible = stamps.current_stamps >= stamps.required_stamps
                stamps_data = {
                    'id': str(stamps.id),
                    'reward_name': stamp_cycle_terms(stamps)['rewardName'],
                    'current_stamps': stamps.current_stamps,
                    'required_stamps': stamps.required_stamps,
                    'active': stamps.active,
                    'eligible': stamps_eligible,
                    'condition': f"{stamps.current_stamps}/{stamps.required_stamps} sellos acumulados (sellos independientes de puntos)",
                    'updated_at': stamps.updated_at.isoformat() if stamps.updated_at else None,
                }

            membership_data = None
            if member:
                membership_data = {
                    'id': str(member.id),
                    'points_balance': member.points_balance,
                    'credit_balance_cents': member.credit_balance_cents,
                    **member_progress(member.points_balance, business),
                    'joined_at': member.joined_at.isoformat() if member.joined_at else None,
                }

            rewards_list = []
            for r in Reward.objects.filter(business=business, active=True).filter(
                Q(starts_at__isnull=True) | Q(starts_at__lte=now),
                Q(ends_at__isnull=True) | Q(ends_at__gt=now),
            ).order_by('-created_at'):
                redemptions_count = RewardRedemption.objects.filter(reward=r).count()
                remaining_quota = max(0, r.redemption_limit - redemptions_count) if r.redemption_limit is not None else None
                quota_available = (r.redemption_limit is None or redemptions_count < r.redemption_limit)
                points_req = r.points_required or 0
                points_eligible = (member_points >= points_req) if member else False
                segment_eligible = (not r.audience_segment or r.audience_segment == user_segment) if (customer and member) else False
                is_stamp_reward = r.name == 'Cafe gratis con 10 sellos'
                claim_action = 'stamp_redeem' if is_stamp_reward else ('discount_redeem' if r.type in {'discount', 'product'} else None)
                eligible = bool(member and segment_eligible and points_eligible and quota_available and (
                    stamps_data and stamps_data['eligible'] if is_stamp_reward else r.type in {'discount', 'product'}
                ))
                condition = f"Requiere {points_req} puntos acumulados (no se descuentan)" if points_req > 0 else "Disponible para miembros"
                eligible = eligible and conditions_met(r,business,member)
                condition = describe_conditions(r, condition)
                rewards_list.append({
                    'id': str(r.id),
                    'business_id': str(r.business_id),
                    'name': stamps_data['reward_name'] if is_stamp_reward and stamps_data else r.name,
                    'type': r.type,
                    'claim_action': claim_action,
                    'description': r.description,
                    'points_required': r.points_required,
                    'redemption_limit': r.redemption_limit,
                    'redemptions_count': redemptions_count,
                    'remaining_quota': remaining_quota,
                    'credit_amount_cents': r.credit_amount_cents,
                    'audience_segment': r.audience_segment,
                    'starts_at': r.starts_at.isoformat() if r.starts_at else None,
                    'ends_at': r.ends_at.isoformat() if r.ends_at else None,
                    'active': r.active,
                    'eligible': eligible,
                    'condition': condition,
                    'created_at': r.created_at.isoformat() if r.created_at else None,
                })

            campaigns_list = []
            for c in Campaign.objects.filter(business=business, active=True, status__in=['active', 'scheduled']).filter(
                    Q(ends_at__isnull=True) | Q(ends_at__gt=now)
                ).order_by('-created_at'):
                redemptions_count = CampaignRedemption.objects.filter(campaign=c).count()
                remaining_quota = max(0, c.redemption_limit - redemptions_count) if c.redemption_limit is not None else None
                quota_available = (c.redemption_limit is None or redemptions_count < c.redemption_limit)
                already_redeemed = CampaignRedemption.objects.filter(campaign=c, customer=customer).exists() if customer else False
                time_eligible = ((c.status == 'active' or c.starts_at is not None) and (c.starts_at is None or c.starts_at <= now) and (c.ends_at is None or c.ends_at > now))
                segment_eligible = (c.audience_segment == user_segment) if (customer and member) else False
                eligible = bool(member and segment_eligible and time_eligible and quota_available and not already_redeemed)
                condition = f"{c.discount_percent}% de descuento" if c.discount_percent else (f"+{c.reward_points} puntos" if c.reward_points else "Promoción especial")
                eligible = eligible and conditions_met(c,business,member)
                condition = describe_conditions(c, condition)
                campaigns_list.append({
                    'id': str(c.id),
                    'business_id': str(c.business_id),
                    'name': c.name,
                    'type': c.type,
                    'claim_action': c.type,
                    'description': c.description,
                    'discount_percent': c.discount_percent,
                    'reward_points': c.reward_points,
                    'redemption_limit': c.redemption_limit,
                    'redemptions_count': redemptions_count,
                    'remaining_quota': remaining_quota,
                    'already_redeemed': already_redeemed,
                    'status': c.status,
                    'audience_segment': c.audience_segment,
                    'duration_type': c.duration_type,
                    'starts_at': c.starts_at.isoformat() if c.starts_at else None,
                    'ends_at': c.ends_at.isoformat() if c.ends_at else None,
                    'active': c.active,
                    'eligible': eligible,
                    'condition': condition,
                    'created_at': c.created_at.isoformat() if c.created_at else None,
                })

            v1_enabled = bool(getattr(settings, 'LOYLOOP_V1_MISSIONS_ENABLED', False))
            phase_v1 = v1_enabled and (
                request.query_params.get('phase') == 'v1'
                or request.query_params.get('v1') == 'true'
                or request.headers.get('X-LoyLoop-Phase') == 'v1'
            )

            basic_defs = list(
                Mission.objects.filter(business=business, mission_scope='basic_mvp', active=True)
                .filter(Q(starts_at__isnull=True) | Q(starts_at__lte=now), Q(ends_at__isnull=True) | Q(ends_at__gt=now))
                .order_by('template_code', '-created_at')
            )
            cm_by_mission = {}
            completed_cm_ids = set()
            if customer and member and basic_defs:
                cms = list(CustomerMission.objects.filter(customer=customer, mission_id__in=[m.id for m in basic_defs]))
                cm_by_mission = {cm.mission_id: cm for cm in cms}
                if cms:
                    completed_cm_ids = set(
                        MissionCompletion.objects.filter(customer_mission_id__in=[c.id for c in cms])
                        .values_list('customer_mission_id', flat=True)
                    )
            basic_missions_list = []
            for bm in basic_defs:
                cm = cm_by_mission.get(bm.id)
                goal_val = (cm.frozen_goal if cm and cm.frozen_goal else bm.goal)
                prog_val = cm.progress if cm else 0
                basic_missions_list.append({
                    'id': str(bm.id),
                    'business_id': str(bm.business_id),
                    'name': bm.name,
                    'template_code': bm.template_code,
                    'description': bm.description or '',
                    'goal': goal_val,
                    'progress': min(prog_val, goal_val),
                    'raw_progress': prog_val,
                    'status': cm.status if cm else 'pending',
                    'reward_points': bm.reward_points,
                    'completed_at': cm.completed_at.isoformat() if cm and cm.completed_at else None,
                    'has_completion': bool(cm and cm.id in completed_cm_ids),
                    'only_confirmed_activities': True,
                })

            missions_list = []
            mission_history = []
            if phase_v1:
                for m in Mission.objects.filter(business=business, mission_scope='v1_custom', category='frequency', active=True).filter(
                        Q(starts_at__isnull=True) | Q(starts_at__lte=now),
                        Q(ends_at__isnull=True) | Q(ends_at__gt=now),
                    ).order_by('-created_at'):
                    comp_count = MissionCompletion.objects.filter(mission=m).count()
                    if m.redemption_limit is not None and comp_count >= m.redemption_limit:
                        continue
                    segment_eligible = (m.audience_segment == user_segment) if (customer and member) else False
                    eligible = bool(member and segment_eligible)
                    condition = f"Meta: {m.goal} {'compras registradas' if m.category=='frequency' else 'acciones'} (+{m.reward_points} pts)"
                    missions_list.append({
                        'id': str(m.id),
                        'business_id': str(m.business_id),
                        'name': m.name,
                        'category': m.category,
                        'description': m.description,
                        'goal': m.goal,
                        'reward_points': m.reward_points,
                        'rule_version': m.rule_version,
                        'redemption_limit': m.redemption_limit,
                        'audience_segment': m.audience_segment,
                        'duration_type': m.duration_type,
                        'starts_at': m.starts_at.isoformat() if m.starts_at else None,
                        'ends_at': m.ends_at.isoformat() if m.ends_at else None,
                        'active': m.active,
                        'eligible': eligible,
                        'condition': condition,
                        'created_at': m.created_at.isoformat() if m.created_at else None,
                    })
                mission_history = mission_history_for(customer, now, business)

            activity_list = list(LoyaltyEvent.objects.filter(
                customer=customer, business=business,
                event_type__in=['purchase', 'stamp', 'reward_redeem', 'mission_progress', 'minipay_payment']
            ).order_by('-created_at').values('id', 'business_id', 'event_type', 'points_delta', 'credit_delta_cents', 'metadata', 'created_at')[:20]) if customer else []

            active_locations = [
                {
                    'id': str(loc.id),
                    'name': loc.name,
                    'address': loc.address,
                    'city': loc.city or '',
                    'latitude': loc.latitude,
                    'longitude': loc.longitude,
                    'opening_hours': loc.opening_hours or {},
                    'timezone': loc.timezone or business.timezone or 'America/Bogota',
                    'is_primary': bool(loc.is_primary),
                    'maps_url': build_maps_url(
                        address=loc.address,
                        city=loc.city,
                        latitude=loc.latitude,
                        longitude=loc.longitude,
                    ),
                }
                for loc in business.locations.filter(active=True)
            ]
            business_data = {
                'id': str(business.id),
                'slug': business.slug,
                'name': business.name,
                'category': business.category,
                'description': business.description or '',
                'address': business.address or '',
                'city': business.city or '',
                'logo_url': business.logo_url,
                'timezone': business.timezone or 'America/Bogota',
                'opening_hours': business.opening_hours or {},
                'maps_url': build_maps_url(address=business.address, city=business.city),
                'is_published': bool(business.is_published),
                'is_available': True,
                'is_member': bool(member),
                'customer_segment': user_segment,
                'points_balance': member.points_balance if member else 0,
                **(member_progress(member.points_balance,business) if member else {'tier':'Miembro','pointsToNextTier':None,'nextTier':None}),
                'vip_purchase_threshold': business.vip_purchase_threshold,
                'at_risk_days': business.at_risk_days,
                'inactive_days': business.inactive_days,
                'sedes': (
                    [{
                        'id': str(business.id),
                        'name': 'Sede principal',
                        'address': business.address,
                        'city': business.city or '',
                        'latitude': None,
                        'longitude': None,
                        'opening_hours': business.opening_hours or {},
                        'timezone': business.timezone or 'America/Bogota',
                        'is_primary': True,
                        'maps_url': build_maps_url(address=business.address, city=business.city),
                    }] if business.address else []
                ) + active_locations,
            }

            return Response({
                'business': business_data,
                'stamps': stamps_data,
                'membership': membership_data,
                'rewards': rewards_list,
                'campaigns': campaigns_list,
                'basic_missions': basic_missions_list,
                'missions': missions_list,
                'mission_history': mission_history,
                'progress': list(CustomerMission.objects.filter(customer=customer, mission__business=business).values('mission_id', 'progress', 'status', 'frozen_goal', 'completed_at')) if customer else [],
                'activity': activity_list,
            })

        base_qs = Business.objects.filter(is_published=True, platform_suspended=False).exclude(id__in=inactive_biz_ids)
        available_categories = list(
            base_qs.order_by('category').values_list('category', flat=True).distinct()
        )
        qs = base_qs

        q = (request.query_params.get('q') or request.query_params.get('search') or '').strip()
        if q:
            qs = qs.filter(Q(name__icontains=q) | Q(category__icontains=q) | Q(description__icontains=q))

        category = (request.query_params.get('category') or '').strip()
        if category and category.lower() not in ('all', 'todos'):
            qs = qs.filter(category__iexact=category)

        member_map = {
            m.business_id: m for m in BusinessMembership.objects.filter(customer=customer)
        } if customer else {}

        membership_filter = (request.query_params.get('membership') or '').strip().lower()
        if membership_filter == 'member':
            qs = qs.filter(id__in=list(member_map.keys())) if customer else qs.none()
        elif membership_filter == 'non_member':
            qs = qs.exclude(id__in=list(member_map.keys())) if customer else qs

        qs = qs.order_by('name', 'id')

        total = qs.count()
        try:
            page = max(1, int(request.query_params.get('page', 1)))
        except (ValueError, TypeError):
            page = 1
        try:
            page_size = max(1, min(int(request.query_params.get('page_size', 20)), 100))
        except (ValueError, TypeError):
            page_size = 20

        total_pages = (total + page_size - 1) // page_size if total > 0 else 1
        offset = (page - 1) * page_size
        paginated_qs = qs[offset:offset + page_size]

        catalog_data = []
        for b in paginated_qs:
            m = member_map.get(b.id)
            catalog_data.append({
                'id': str(b.id),
                'slug': b.slug,
                'name': b.name,
                'category': b.category,
                'description': b.description or '',
                'address': b.address or '',
                'city': b.city or '',
                'logo_url': b.logo_url,
                'is_available': True,
                'is_member': bool(m),
                'points_balance': m.points_balance if m else 0,
                **(member_progress(m.points_balance,b) if m else {'tier':'Miembro','pointsToNextTier':None,'nextTier':None}),
                'vip_purchase_threshold': b.vip_purchase_threshold,
                'at_risk_days': b.at_risk_days,
                'inactive_days': b.inactive_days,
            })

        # Full summaries remain available for existing consumers. Paged clients
        # can scope the summaries to the cards requested on that page.
        biz_map = {b.id: b for b in (paginated_qs if 'page' in request.query_params else qs)}
        segments = {}

        def customer_segment(business):
            if business.id not in segments:
                segments[business.id] = segment(business, customer)
            return segments[business.id]

        rewards_list = []
        for r in Reward.objects.filter(active=True, business_id__in=list(biz_map.keys())).filter(
                Q(starts_at__isnull=True) | Q(starts_at__lte=now),
                Q(ends_at__isnull=True) | Q(ends_at__gt=now),
            ).order_by('-created_at'):
            b = biz_map[r.business_id]
            m = member_map.get(r.business_id)
            redemptions_count = RewardRedemption.objects.filter(reward=r).count()
            remaining_quota = max(0, r.redemption_limit - redemptions_count) if r.redemption_limit is not None else None
            quota_available = (r.redemption_limit is None or redemptions_count < r.redemption_limit)
            points_req = r.points_required or 0
            points_eligible = (m.points_balance >= points_req) if m else False
            segment_eligible = (not r.audience_segment or r.audience_segment == customer_segment(b)) if (customer and m) else False
            is_stamp_reward = r.name == 'Cafe gratis con 10 sellos'
            claim_action = 'stamp_redeem' if is_stamp_reward else ('discount_redeem' if r.type in {'discount', 'product'} else None)
            eligible = bool(m and segment_eligible and points_eligible and quota_available and
                            r.type in {'discount', 'product'} and not is_stamp_reward)
            condition = f"Requiere {points_req} puntos acumulados (no se descuentan)" if points_req > 0 else "Disponible para miembros"
            eligible = eligible and conditions_met(r,b,m)
            condition = describe_conditions(r, condition)
            rewards_list.append({
                'id': str(r.id),
                'business_id': str(r.business_id),
                'business_name': b.name,
                'business_slug': b.slug,
                'name': r.name,
                'type': r.type,
                'claim_action': claim_action,
                'description': r.description or '',
                'points_required': points_req,
                'redemption_limit': r.redemption_limit,
                'remaining_quota': remaining_quota,
                'starts_at': r.starts_at.isoformat() if r.starts_at else None,
                'ends_at': r.ends_at.isoformat() if r.ends_at else None,
                'active': r.active,
                'eligible': eligible,
                'condition': condition,
                'created_at': r.created_at.isoformat() if r.created_at else None,
            })

        campaigns_list = []
        for c in Campaign.objects.filter(active=True, status__in=['active', 'scheduled'], business_id__in=list(biz_map.keys())).filter(
                Q(ends_at__isnull=True) | Q(ends_at__gt=now)
            ).order_by('-created_at'):
            b = biz_map[c.business_id]
            m = member_map.get(c.business_id)
            redemptions_count = CampaignRedemption.objects.filter(campaign=c).count()
            remaining_quota = max(0, c.redemption_limit - redemptions_count) if c.redemption_limit is not None else None
            quota_available = (c.redemption_limit is None or redemptions_count < c.redemption_limit)
            already_redeemed = CampaignRedemption.objects.filter(campaign=c, customer=customer).exists() if customer else False
            time_eligible = ((c.status == 'active' or c.starts_at is not None) and (c.starts_at is None or c.starts_at <= now) and (c.ends_at is None or c.ends_at > now))
            segment_eligible = (c.audience_segment == customer_segment(b)) if (customer and m) else False
            eligible = bool(m and segment_eligible and time_eligible and quota_available and not already_redeemed)
            condition = f"{c.discount_percent}% de descuento" if c.discount_percent else (f"+{c.reward_points} puntos" if c.reward_points else "Promoción especial")
            eligible = eligible and conditions_met(c,b,m)
            condition = describe_conditions(c, condition)
            campaigns_list.append({
                'id': str(c.id),
                'business_id': str(c.business_id),
                'business_name': b.name,
                'business_slug': b.slug,
                'name': c.name,
                'type': c.type,
                'claim_action': c.type,
                'description': c.description or '',
                'discount_percent': c.discount_percent,
                'reward_points': c.reward_points,
                'redemption_limit': c.redemption_limit,
                'remaining_quota': remaining_quota,
                'already_redeemed': already_redeemed,
                'starts_at': c.starts_at.isoformat() if c.starts_at else None,
                'ends_at': c.ends_at.isoformat() if c.ends_at else None,
                'active': c.active,
                'eligible': eligible,
                'condition': condition,
                'created_at': c.created_at.isoformat() if c.created_at else None,
            })

        v1_enabled = bool(getattr(settings, 'LOYLOOP_V1_MISSIONS_ENABLED', False))
        phase_v1 = v1_enabled and (
            request.query_params.get('phase') == 'v1'
            or request.query_params.get('v1') == 'true'
            or request.headers.get('X-LoyLoop-Phase') == 'v1'
        )
        basic_defs_all = list(
            Mission.objects.filter(mission_scope='basic_mvp', active=True, business_id__in=list(biz_map.keys()))
            .filter(Q(starts_at__isnull=True) | Q(starts_at__lte=now), Q(ends_at__isnull=True) | Q(ends_at__gt=now))
            .order_by('business_id', 'template_code')
        )
        cat_cm_map = {}
        if customer and basic_defs_all:
            cat_cm_map = {
                cm.mission_id: cm
                for cm in CustomerMission.objects.filter(customer=customer, mission_id__in=[m.id for m in basic_defs_all])
            }
        basic_missions_list = []
        for bm in basic_defs_all:
            b = biz_map[bm.business_id]
            cm = cat_cm_map.get(bm.id)
            goal_val = cm.frozen_goal if cm and cm.frozen_goal else bm.goal
            prog_val = cm.progress if cm else 0
            basic_missions_list.append({
                'id': str(bm.id),
                'business_id': str(bm.business_id),
                'business_name': b.name,
                'business_slug': b.slug,
                'name': bm.name,
                'template_code': bm.template_code,
                'description': bm.description or '',
                'goal': goal_val,
                'progress': min(prog_val, goal_val),
                'status': cm.status if cm else 'pending',
                'reward_points': bm.reward_points,
                'only_confirmed_activities': True,
            })

        missions_list = []
        if phase_v1:
            for ms in Mission.objects.filter(mission_scope='v1_custom', category='frequency', active=True, business_id__in=list(biz_map.keys())).filter(
                    Q(starts_at__isnull=True) | Q(starts_at__lte=now),
                    Q(ends_at__isnull=True) | Q(ends_at__gt=now),
                ).order_by('-created_at'):
                b = biz_map[ms.business_id]
                m = member_map.get(ms.business_id)
                comp_count = MissionCompletion.objects.filter(mission=ms).count()
                if ms.redemption_limit is not None and comp_count >= ms.redemption_limit:
                    continue
                segment_eligible = (ms.audience_segment == customer_segment(b)) if (customer and m) else False
                eligible = bool(m and segment_eligible)
                condition = f"Meta: {ms.goal} {'compras registradas' if ms.category=='frequency' else 'acciones'} (+{ms.reward_points} pts)"
                missions_list.append({
                    'id': str(ms.id),
                    'business_id': str(ms.business_id),
                    'business_name': b.name,
                    'business_slug': b.slug,
                    'name': ms.name,
                    'category': ms.category,
                    'description': ms.description or '',
                    'goal': ms.goal,
                    'reward_points': ms.reward_points,
                    'rule_version': ms.rule_version,
                    'redemption_limit': ms.redemption_limit,
                    'starts_at': ms.starts_at.isoformat() if ms.starts_at else None,
                    'ends_at': ms.ends_at.isoformat() if ms.ends_at else None,
                    'active': ms.active,
                    'eligible': eligible,
                    'condition': condition,
                    'created_at': ms.created_at.isoformat() if ms.created_at else None,
                })

        return Response({
            'catalog': catalog_data,
            'available_categories': available_categories,
            'total_stamps': (StampCard.objects.filter(
                customer=customer, active=True, business_id__in=member_map,
            ).aggregate(total=Sum('current_stamps'))['total'] or 0) if customer else 0,
            'pagination': {
                'page': page,
                'pageSize': page_size,
                'total': total,
                'totalPages': total_pages,
                'hasNext': offset + page_size < total,
                'hasPrev': page > 1,
            },
            'memberships': [{'business_id': m.business_id, 'points_balance': m.points_balance, **member_progress(m.points_balance,m.business)} for m in BusinessMembership.objects.filter(customer=customer, business_id__in=biz_map).select_related('business')] if customer else [],
            'activity': list(LoyaltyEvent.objects.filter(
                customer=customer,
                event_type__in=['purchase', 'stamp', 'reward_redeem', 'mission_progress', 'minipay_payment']
            ).order_by('-created_at').values('business_id', 'event_type', 'points_delta', 'metadata', 'created_at')[:50]) if customer else [],
            'rewards': rewards_list,
            'campaigns': campaigns_list,
            'basic_missions': basic_missions_list,
            'missions': missions_list,
            'mission_history': mission_history_for(customer, now) if phase_v1 else [],
        })
