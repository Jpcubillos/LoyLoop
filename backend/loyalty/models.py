"""Business schema baseline. Adoption of an existing Supabase requires drift review."""
import uuid
from django.db import models
from django.contrib.postgres.functions import RandomUUID, TransactionNow
from django.db.models import F, Q
from django.db.models.functions import Lower, Trim
from django.utils import timezone as dj_timezone

class SupabaseAuthUser(models.Model):
    id = models.UUIDField(primary_key=True)
    class Meta:
        managed = False
        db_table = '"auth"."users"'

class Business(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, db_default=RandomUUID())
    slug = models.TextField(unique=True)
    name = models.TextField()
    category = models.TextField()
    description = models.TextField(null=True, blank=True)
    address = models.TextField(null=True, blank=True)
    city = models.TextField(null=True, blank=True)
    logo_url = models.TextField(null=True, blank=True)
    qr_code_url = models.TextField(null=True, blank=True)
    vip_purchase_threshold = models.IntegerField(default=30, db_default=30)
    at_risk_days = models.IntegerField(default=90, db_default=90)
    inactive_days = models.IntegerField(default=180, db_default=180)
    mfa_required = models.BooleanField(default=False, db_default=False)
    is_published = models.BooleanField(default=True, db_default=True)
    platform_suspended = models.BooleanField(default=False, db_default=False)
    timezone = models.CharField(max_length=64, default='America/Bogota', db_default='America/Bogota')
    opening_hours = models.JSONField(default=dict, db_default={})
    local_tier_rules = models.JSONField(default=list, db_default=[])
    stamp_program_rules = models.JSONField(default=list, db_default=[])
    owner_user = models.ForeignKey('SupabaseAuthUser', on_delete=models.SET_NULL, db_column='owner_user_id', null=True, blank=True)
    created_at = models.DateTimeField(default=dj_timezone.now, db_default=TransactionNow())
    class Meta:
        db_table = 'businesses'
        constraints = [
            models.CheckConstraint(condition=Q(vip_purchase_threshold__gt=0), name='businesses_vip_purchase_threshold_check'),
            models.CheckConstraint(condition=Q(at_risk_days__gt=0), name='businesses_at_risk_days_check'),
            models.CheckConstraint(condition=Q(inactive_days__gt=0), name='businesses_inactive_days_check'),
        ]
        indexes = [
            models.Index(fields=['slug'], name='businesses_slug_idx'),
        ]

class BusinessLocation(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, db_default=RandomUUID())
    business = models.ForeignKey(Business, on_delete=models.CASCADE, related_name='locations')
    name = models.CharField(max_length=160)
    address = models.CharField(max_length=300)
    city = models.CharField(max_length=120, blank=True)
    latitude = models.FloatField(null=True, blank=True)
    longitude = models.FloatField(null=True, blank=True)
    opening_hours = models.JSONField(default=dict, db_default={})
    timezone = models.CharField(max_length=64, default='America/Bogota', db_default='America/Bogota')
    is_primary = models.BooleanField(default=False, db_default=False)
    active = models.BooleanField(default=True, db_default=True)
    updated_at = models.DateTimeField(default=dj_timezone.now, db_default=TransactionNow())

    class Meta:
        db_table = 'business_locations'
        ordering = ['name', 'id']
        constraints = [
            models.UniqueConstraint(fields=['business', 'name', 'address', 'city'],
                                    name='business_location_details_uk'),
            models.CheckConstraint(
                condition=Q(latitude__isnull=True) | (Q(latitude__gte=-90.0) & Q(latitude__lte=90.0)),
                name='business_location_lat_range_ck',
            ),
            models.CheckConstraint(
                condition=Q(longitude__isnull=True) | (Q(longitude__gte=-180.0) & Q(longitude__lte=180.0)),
                name='business_location_lon_range_ck',
            ),
            models.CheckConstraint(
                condition=(Q(latitude__isnull=True) & Q(longitude__isnull=True))
                | (Q(latitude__isnull=False) & Q(longitude__isnull=False)),
                name='business_location_coords_pair_ck',
            ),
        ]


class CustomerProfile(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, db_default=RandomUUID())
    full_name = models.TextField()
    phone = models.TextField(null=True, blank=True, unique=True)
    email = models.TextField(null=True, blank=True, unique=True)
    wallet_address = models.TextField(null=True, blank=True, unique=True)
    in_app_notices = models.BooleanField(default=True, db_default=True)
    created_at = models.DateTimeField(default=dj_timezone.now, db_default=TransactionNow())
    class Meta:
        db_table = 'customer_profiles'
        constraints = [
            models.UniqueConstraint(Lower(Trim('email')), condition=Q(email__isnull=False), name='customer_profiles_normalized_email_key'),
        ]

class AppUser(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, db_default=RandomUUID())
    auth_user = models.OneToOneField('SupabaseAuthUser', on_delete=models.CASCADE, db_column='auth_user_id', null=True, blank=True)
    email = models.TextField(unique=True)
    full_name = models.TextField()
    account_type = models.TextField()
    business = models.ForeignKey('Business', on_delete=models.CASCADE, db_column='business_id', null=True, blank=True)
    customer = models.ForeignKey('CustomerProfile', on_delete=models.CASCADE, db_column='customer_id', null=True, blank=True)
    business_role = models.TextField(null=True, blank=True)
    location_scope = models.JSONField(default=list, db_default=[])
    customer_segment = models.TextField(null=True, blank=True)
    active = models.BooleanField(default=True, db_default=True)
    created_at = models.DateTimeField(default=dj_timezone.now, db_default=TransactionNow())
    class Meta:
        db_table = 'app_users'
        constraints = [
            models.CheckConstraint(condition=Q(account_type__in=['business', 'customer']), name='app_users_account_type_check'),
            models.CheckConstraint(condition=(Q(business_role__isnull=True) | Q(business_role__in=['owner', 'manager', 'cashier'])), name='app_users_business_role_check'),
            models.CheckConstraint(condition=(Q(customer_segment__isnull=True) | Q(customer_segment__in=['inactive', 'at_risk', 'active', 'vip'])), name='app_users_customer_segment_check'),
        ]
        indexes = [
            models.Index(fields=['email'], name='app_users_email_idx'),
            models.Index(fields=['business'], name='app_users_business_idx'),
        ]

class BusinessLead(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, db_default=RandomUUID())
    owner_name = models.TextField()
    business_name = models.TextField()
    email = models.TextField()
    phone = models.TextField(null=True, blank=True)
    city = models.TextField(null=True, blank=True)
    category = models.TextField(null=True, blank=True)
    message = models.TextField(null=True, blank=True)
    status = models.TextField(default='new', db_default='new')
    created_at = models.DateTimeField(default=dj_timezone.now, db_default=TransactionNow())
    business = models.OneToOneField('Business', on_delete=models.PROTECT, null=True, blank=True, db_column='business_id')
    class Meta:
        db_table = 'business_leads'
        constraints = [
            models.CheckConstraint(condition=Q(status__in=['new', 'contacted', 'approved', 'rejected']), name='business_leads_status_check'),
        ]
        indexes = [
            models.Index(fields=['status'], name='business_leads_status_idx'),
        ]

class BusinessMembership(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, db_default=RandomUUID())
    business = models.ForeignKey('Business', on_delete=models.CASCADE, db_column='business_id')
    customer = models.ForeignKey('CustomerProfile', on_delete=models.CASCADE, db_column='customer_id')
    points_balance = models.IntegerField(default=0, db_default=0)
    credit_balance_cents = models.IntegerField(default=0, db_default=0)
    tier = models.TextField(default='Nuevo', db_default='Nuevo')
    joined_at = models.DateTimeField(default=dj_timezone.now, db_default=TransactionNow())
    class Meta:
        db_table = 'business_memberships'
        constraints = [
            models.CheckConstraint(condition=Q(points_balance__gte=0), name='business_memberships_points_balance_check'),
            models.CheckConstraint(condition=Q(credit_balance_cents__gte=0), name='business_memberships_credit_balance_cents_check'),
            models.UniqueConstraint(fields=['business', 'customer'], name='business_memberships_natural_key'),
        ]
        indexes = [
            models.Index(fields=['business'], name='memberships_business_idx'),
            models.Index(fields=['customer'], name='memberships_customer_idx'),
        ]

class Reward(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, db_default=RandomUUID())
    business = models.ForeignKey('Business', on_delete=models.CASCADE, db_column='business_id')
    name = models.TextField()
    type = models.TextField()
    description = models.TextField(null=True, blank=True)
    points_required = models.IntegerField(null=True, blank=True)
    redemption_limit = models.PositiveIntegerField(null=True, blank=True)
    credit_amount_cents = models.IntegerField(null=True, blank=True)
    audience_segment = models.TextField(default='active', db_default='active')
    starts_at = models.DateTimeField(null=True, blank=True)
    ends_at = models.DateTimeField(null=True, blank=True)
    idempotency_key = models.CharField(max_length=128, null=True, blank=True)
    idempotency_fingerprint = models.CharField(max_length=64, null=True, blank=True)
    offer_version = models.PositiveIntegerField(default=1, db_default=1)
    minimum_tier = models.CharField(max_length=16, default='Miembro', db_default='Miembro', choices=[(v,v) for v in ('Miembro','Frecuente','Distinguido','VIP')])
    minimum_stamps = models.PositiveIntegerField(default=0, db_default=0)
    location_scope = models.JSONField(default=list, db_default=[])
    active = models.BooleanField(default=True, db_default=True)
    created_at = models.DateTimeField(default=dj_timezone.now, db_default=TransactionNow())
    class Meta:
        db_table = 'rewards'
        constraints = [
            models.CheckConstraint(condition=Q(type__in=['discount', 'points', 'credit', 'product']), name='rewards_type_check'),
            models.CheckConstraint(condition=(Q(points_required__isnull=True) | Q(points_required__gte=0)), name='rewards_points_required_check'),
            models.CheckConstraint(condition=(Q(credit_amount_cents__isnull=True) | Q(credit_amount_cents__gte=0)), name='rewards_credit_amount_cents_check'),
            models.CheckConstraint(condition=Q(audience_segment__in=['inactive', 'at_risk', 'active', 'vip']), name='rewards_audience_segment_check'),
            models.CheckConstraint(condition=(Q(starts_at__isnull=True) | Q(ends_at__isnull=True) | Q(ends_at__gt=F('starts_at'))), name='rewards_valid_window_ck'),
            models.CheckConstraint(condition=(Q(redemption_limit__isnull=True) | Q(redemption_limit__gte=1)), name='rewards_redemption_limit_ck'),
            models.UniqueConstraint(fields=['business', 'idempotency_key'], condition=Q(idempotency_key__isnull=False), name='rewards_biz_idem_uk'),
        ]
        indexes = [
            models.Index(fields=['business'], name='rewards_business_idx'),
        ]

class Mission(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, db_default=RandomUUID())
    business = models.ForeignKey('Business', on_delete=models.CASCADE, db_column='business_id')
    name = models.TextField()
    category = models.TextField()
    mission_scope = models.CharField(
        max_length=16,
        choices=[('basic_mvp', 'basic_mvp'), ('v1_custom', 'v1_custom')],
        default='v1_custom',
        db_default='v1_custom',
    )
    template_code = models.CharField(
        max_length=32,
        null=True,
        blank=True,
        choices=[('confirmed_visits', 'confirmed_visits'), ('confirmed_purchases', 'confirmed_purchases')],
    )
    description = models.TextField(null=True, blank=True)
    goal = models.IntegerField(default=1, db_default=1)
    reward_points = models.IntegerField(default=0, db_default=0)
    rule_version = models.PositiveIntegerField(default=1, db_default=1)
    redemption_limit = models.PositiveIntegerField(null=True, blank=True)
    audience_segment = models.TextField(default='active', db_default='active')
    duration_type = models.TextField(default='indefinite', db_default='indefinite')
    starts_at = models.DateTimeField(null=True, blank=True)
    ends_at = models.DateTimeField(null=True, blank=True)
    active = models.BooleanField(default=True, db_default=True)
    created_at = models.DateTimeField(default=dj_timezone.now, db_default=TransactionNow())
    class Meta:
        db_table = 'missions'
        constraints = [
            models.CheckConstraint(condition=Q(category__in=['frequency', 'referral', 'offpeak', 'minipay', 'review']), name='missions_category_check'),
            models.CheckConstraint(condition=Q(mission_scope__in=['basic_mvp', 'v1_custom']), name='missions_scope_check'),
            models.CheckConstraint(
                condition=Q(mission_scope='v1_custom') | Q(template_code__in=['confirmed_visits', 'confirmed_purchases']),
                name='missions_basic_template_ck',
            ),
            models.CheckConstraint(condition=Q(goal__gt=0), name='missions_goal_check'),
            models.CheckConstraint(condition=Q(reward_points__gte=0), name='missions_reward_points_check'),
            models.CheckConstraint(condition=Q(audience_segment__in=['inactive', 'at_risk', 'active', 'vip']), name='missions_audience_segment_check'),
            models.CheckConstraint(condition=Q(duration_type__in=['indefinite', 'one_hour', 'custom']), name='missions_duration_type_check'),
            models.UniqueConstraint(
                fields=['business', 'template_code'],
                condition=Q(mission_scope='basic_mvp', active=True),
                name='missions_basic_active_tpl_uk',
            ),
        ]
        indexes = [
            models.Index(fields=['business'], name='missions_business_idx'),
        ]

class Campaign(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, db_default=RandomUUID())
    business = models.ForeignKey('Business', on_delete=models.CASCADE, db_column='business_id')
    name = models.TextField()
    type = models.TextField()
    description = models.TextField(null=True, blank=True)
    discount_percent = models.IntegerField(null=True, blank=True)
    redemption_limit = models.PositiveIntegerField(null=True, blank=True)
    reward_points = models.IntegerField(default=0, db_default=0)
    audience_segment = models.TextField(default='active', db_default='active')
    duration_type = models.TextField(default='indefinite', db_default='indefinite')
    status = models.TextField(default='active', db_default='active')
    starts_at = models.DateTimeField(null=True, blank=True)
    ends_at = models.DateTimeField(null=True, blank=True)
    idempotency_key = models.CharField(max_length=128, null=True, blank=True)
    idempotency_fingerprint = models.CharField(max_length=64, null=True, blank=True)
    offer_version = models.PositiveIntegerField(default=1, db_default=1)
    minimum_tier = models.CharField(max_length=16, default='Miembro', db_default='Miembro', choices=[(v,v) for v in ('Miembro','Frecuente','Distinguido','VIP')])
    minimum_stamps = models.PositiveIntegerField(default=0, db_default=0)
    location_scope = models.JSONField(default=list, db_default=[])
    active = models.BooleanField(default=True, db_default=True)
    created_at = models.DateTimeField(default=dj_timezone.now, db_default=TransactionNow())
    class Meta:
        db_table = 'campaigns'
        constraints = [
            models.CheckConstraint(condition=Q(type__in=['discount_redeem', 'points_boost']), name='campaigns_type_check'),
            models.CheckConstraint(condition=(Q(discount_percent__isnull=True) | Q(discount_percent__gte=1, discount_percent__lte=100)), name='campaigns_discount_percent_check'),
            models.CheckConstraint(condition=Q(reward_points__gte=0), name='campaigns_reward_points_check'),
            models.CheckConstraint(condition=Q(audience_segment__in=['inactive', 'at_risk', 'active', 'vip']), name='campaigns_audience_segment_check'),
            models.CheckConstraint(condition=Q(duration_type__in=['indefinite', 'one_hour', 'custom']), name='campaigns_duration_type_check'),
            models.CheckConstraint(condition=Q(status__in=['active', 'scheduled', 'ended']), name='campaigns_status_check'),
            models.CheckConstraint(condition=(Q(starts_at__isnull=True) | Q(ends_at__isnull=True) | Q(ends_at__gt=F('starts_at'))), name='campaigns_valid_window_ck'),
            models.CheckConstraint(condition=(Q(redemption_limit__isnull=True) | Q(redemption_limit__gte=1)), name='campaigns_redemption_limit_ck'),
            models.UniqueConstraint(fields=['business', 'idempotency_key'], condition=Q(idempotency_key__isnull=False), name='campaigns_biz_idem_uk'),
        ]
        indexes = [
            models.Index(fields=['business'], name='campaigns_business_idx'),
        ]

class CustomerMission(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, db_default=RandomUUID())
    mission = models.ForeignKey('Mission', on_delete=models.CASCADE, db_column='mission_id')
    customer = models.ForeignKey('CustomerProfile', on_delete=models.CASCADE, db_column='customer_id')
    progress = models.IntegerField(default=0, db_default=0)
    frozen_goal = models.IntegerField(null=True, blank=True)
    frozen_rule_version = models.PositiveIntegerField(default=1, db_default=1)
    frozen_rule_snapshot = models.JSONField(default=dict, db_default={})
    status = models.CharField(
        max_length=16,
        choices=[('pending', 'pending'), ('completed', 'completed')],
        default='pending',
        db_default='pending',
    )
    completed_at = models.DateTimeField(null=True, blank=True)
    updated_at = models.DateTimeField(default=dj_timezone.now, db_default=TransactionNow())
    class Meta:
        db_table = 'customer_missions'
        constraints = [
            models.CheckConstraint(condition=Q(progress__gte=0), name='customer_missions_progress_check'),
            models.UniqueConstraint(fields=['mission', 'customer'], name='customer_missions_natural_key'),
        ]

class StampCard(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, db_default=RandomUUID())
    business = models.ForeignKey('Business', on_delete=models.CASCADE, db_column='business_id')
    customer = models.ForeignKey('CustomerProfile', on_delete=models.CASCADE, db_column='customer_id')
    reward_name = models.TextField()
    current_stamps = models.IntegerField(default=0, db_default=0)
    required_stamps = models.IntegerField(default=10, db_default=10)
    program_snapshot = models.JSONField(default=dict, db_default={})
    active = models.BooleanField(default=True, db_default=True)
    updated_at = models.DateTimeField(default=dj_timezone.now, db_default=TransactionNow())
    class Meta:
        db_table = 'stamp_cards'
        constraints = [
            models.CheckConstraint(condition=Q(current_stamps__gte=0), name='stamp_cards_current_stamps_check'),
            models.CheckConstraint(condition=Q(required_stamps__gt=0), name='stamp_cards_required_stamps_check'),
            models.UniqueConstraint(fields=['business', 'customer', 'reward_name'], name='stamp_cards_natural_key'),
        ]

class LoyaltyEvent(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, db_default=RandomUUID())
    business = models.ForeignKey('Business', on_delete=models.CASCADE, db_column='business_id')
    customer = models.ForeignKey('CustomerProfile', on_delete=models.CASCADE, db_column='customer_id')
    event_type = models.TextField()
    points_delta = models.IntegerField(default=0, db_default=0)
    credit_delta_cents = models.IntegerField(default=0, db_default=0)
    metadata = models.JSONField(default=dict, db_default={})
    created_at = models.DateTimeField(default=dj_timezone.now, db_default=TransactionNow())
    class Meta:
        db_table = 'loyalty_events'
        constraints = [
            models.CheckConstraint(condition=Q(event_type__in=['join', 'purchase', 'stamp', 'reward_redeem', 'mission_progress', 'mission_complete', 'credit_grant', 'credit_spend', 'minipay_payment']), name='loyalty_events_event_type_check'),
        ]
        indexes = [
            models.Index(fields=['-created_at'], name='loyalty_events_created_at_idx'),
            models.Index(fields=['business', 'customer'], name='events_business_customer_idx'),
        ]

class ClaimRequest(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, db_default=RandomUUID())
    code = models.TextField(unique=True)
    business = models.ForeignKey('Business', on_delete=models.CASCADE, db_column='business_id')
    customer = models.ForeignKey('CustomerProfile', on_delete=models.CASCADE, db_column='customer_id')
    action_type = models.TextField()
    status = models.TextField(default='pending', db_default='pending')
    payload = models.JSONField(default=dict, db_default={})
    expires_at = models.DateTimeField()
    manual_code_hash = models.CharField(max_length=64, unique=True, null=True, blank=True)
    idempotency_key = models.CharField(max_length=120, null=True, blank=True)
    request_fingerprint = models.CharField(max_length=64, null=True, blank=True)
    offer_snapshot = models.JSONField(default=dict, db_default={})
    location = models.ForeignKey('BusinessLocation', null=True, blank=True, on_delete=models.SET_NULL, related_name='+')
    location_snapshot = models.JSONField(default=dict, db_default={})
    approved_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(default=dj_timezone.now, db_default=TransactionNow())
    class Meta:
        db_table = 'claim_requests'
        constraints = [
            models.CheckConstraint(condition=Q(action_type__in=['stamp_add', 'stamp_redeem', 'discount_redeem', 'points_boost']), name='claim_requests_action_type_check'),
            models.CheckConstraint(condition=Q(status__in=['pending', 'approved', 'rejected', 'expired']), name='claim_requests_status_check'),
            models.UniqueConstraint(fields=['business', 'customer', 'idempotency_key'], condition=Q(idempotency_key__isnull=False), name='claims_customer_idem_uk'),
        ]
        indexes = [
            models.Index(fields=['code'], name='claim_requests_code_idx'),
            models.Index(fields=['business', 'status'], name='claims_business_status_idx'),
        ]

class CampaignRedemption(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, db_default=RandomUUID())
    campaign = models.ForeignKey('Campaign', on_delete=models.CASCADE, db_column='campaign_id')
    business = models.ForeignKey('Business', on_delete=models.CASCADE, db_column='business_id')
    customer = models.ForeignKey('CustomerProfile', on_delete=models.CASCADE, db_column='customer_id')
    claim_request = models.ForeignKey('ClaimRequest', on_delete=models.SET_NULL, db_column='claim_request_id', null=True, blank=True)
    redeemed_at = models.DateTimeField(default=dj_timezone.now, db_default=TransactionNow())
    class Meta:
        db_table = 'campaign_redemptions'
        indexes = [models.Index(fields=['customer'], name='redemptions_customer_idx')]
        constraints = [
            models.UniqueConstraint(fields=['campaign', 'customer'], name='campaign_redemptions_natural_key'),
        ]

class PlatformBusinessApprover(models.Model):
    user = models.OneToOneField('SupabaseAuthUser', on_delete=models.CASCADE, primary_key=True, db_column='user_id')
    class Meta:
        db_table = 'platform_business_approvers'

class CustomerIdentity(models.Model):
    auth_user = models.OneToOneField('SupabaseAuthUser', on_delete=models.CASCADE, primary_key=True, db_column='auth_user_id')
    customer = models.OneToOneField('CustomerProfile', on_delete=models.CASCADE, db_column='customer_id')
    created_at = models.DateTimeField(default=dj_timezone.now, db_default=TransactionNow())
    class Meta:
        db_table = 'customer_identities'


# LL domain API v1 -- additive tables; do not rewrite pre-existing Supabase data.
class ActivityReceipt(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, db_default=RandomUUID())
    business = models.ForeignKey('Business', on_delete=models.CASCADE)
    customer = models.ForeignKey('CustomerProfile', on_delete=models.CASCADE)
    event = models.OneToOneField('LoyaltyEvent', on_delete=models.CASCADE)
    card = models.ForeignKey('StampCard', null=True, blank=True, on_delete=models.SET_NULL)
    location = models.ForeignKey('BusinessLocation', null=True, blank=True, on_delete=models.SET_NULL, related_name='+')
    location_snapshot = models.JSONField(default=dict, db_default={})
    activity_type = models.CharField(
        max_length=16,
        choices=[('purchase', 'purchase'), ('visit', 'visit')],
        default='purchase',
        db_default='purchase',
    )
    status = models.CharField(
        max_length=16,
        choices=[('confirmed', 'confirmed'), ('reversed', 'reversed')],
        default='confirmed',
        db_default='confirmed',
    )
    reference = models.CharField(max_length=120)
    fingerprint = models.CharField(max_length=64)
    actor_id = models.UUIDField()
    points_awarded = models.PositiveIntegerField(default=0)
    xp_awarded = models.PositiveIntegerField(default=0, db_default=0)
    xp_rule_version = models.PositiveIntegerField(default=1, db_default=1)
    stamps_awarded = models.PositiveIntegerField(default=0)
    rule_version = models.PositiveIntegerField(default=1, db_default=1)
    reversed_at = models.DateTimeField(null=True, blank=True)
    reversed_by = models.UUIDField(null=True, blank=True)
    reversal_reason = models.TextField(null=True, blank=True)
    created_at = models.DateTimeField(default=dj_timezone.now, db_default=TransactionNow())

    class Meta:
        db_table = 'activity_receipts'
        constraints = [
            models.UniqueConstraint(fields=['business', 'reference'], name='activity_tenant_reference_uk'),
            models.CheckConstraint(
                condition=Q(points_awarded__gt=0) | Q(stamps_awarded__gt=0) | Q(activity_type='visit'),
                name='activity_nonzero_grant_ck',
            ),
        ]


class IdentityChallenge(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, db_default=RandomUUID())
    business = models.ForeignKey('Business', on_delete=models.CASCADE)
    customer = models.ForeignKey('CustomerProfile', on_delete=models.CASCADE)
    token_hash = models.CharField(max_length=64, unique=True)
    manual_hash = models.CharField(max_length=64, unique=True)
    expires_at = models.DateTimeField()
    consumed_at = models.DateTimeField(null=True, blank=True)
    consumed_by = models.UUIDField(null=True, blank=True)
    created_at = models.DateTimeField(default=dj_timezone.now, db_default=TransactionNow())

    class Meta:
        db_table = 'identity_challenges'
        indexes = [models.Index(fields=['business', 'expires_at'], name='identity_biz_exp_idx')]


class StampCompletion(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, db_default=RandomUUID())
    card = models.ForeignKey('StampCard', on_delete=models.CASCADE)
    claim = models.OneToOneField('ClaimRequest', on_delete=models.CASCADE)
    cycle_number = models.PositiveIntegerField()
    program_snapshot = models.JSONField(default=dict, db_default={})
    confirmed_by = models.UUIDField()
    created_at = models.DateTimeField(default=dj_timezone.now, db_default=TransactionNow())

    class Meta:
        db_table = 'stamp_completions'
        constraints = [models.UniqueConstraint(fields=['card', 'cycle_number'], name='stamp_card_cycle_uk')]


class BusinessPlanAssignment(models.Model):
    # Manual subscription state for MVP. Billing/prices require the later V1 HU.
    business = models.OneToOneField('Business', primary_key=True, on_delete=models.CASCADE)
    plan_code = models.CharField(max_length=16, choices=[(p, p) for p in ('STARTER', 'GROWTH', 'PRO')])
    status = models.CharField(max_length=16, choices=[(p,p) for p in ('trial','active','suspended','cancelled')])
    updated_by = models.UUIDField()
    change_history = models.JSONField(default=list, db_default=[])
    updated_at = models.DateTimeField(default=dj_timezone.now, db_default=TransactionNow())

    class Meta:
        db_table = 'business_plan_assignments'


class RewardRedemption(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, db_default=RandomUUID())
    reward = models.ForeignKey('Reward', on_delete=models.CASCADE)
    claim = models.OneToOneField('ClaimRequest', on_delete=models.CASCADE)
    business = models.ForeignKey('Business', on_delete=models.CASCADE)
    customer = models.ForeignKey('CustomerProfile', on_delete=models.CASCADE)
    confirmed_by = models.UUIDField()
    created_at = models.DateTimeField(default=dj_timezone.now, db_default=TransactionNow())

    class Meta:
        db_table = 'reward_redemptions'
        indexes = [models.Index(fields=['reward','created_at'], name='reward_redemptions_idx')]


class BusinessAwardRule(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, db_default=RandomUUID())
    business = models.ForeignKey('Business', on_delete=models.CASCADE, db_column='business_id')
    points_per_purchase = models.PositiveIntegerField(default=10, db_default=10)
    stamps_per_purchase = models.PositiveIntegerField(default=1, db_default=1)
    stamps_enabled = models.BooleanField(default=True, db_default=True)
    min_purchase_cents = models.PositiveIntegerField(default=0, db_default=0)
    version = models.PositiveIntegerField(default=1, db_default=1)
    effective_from = models.DateTimeField(default=dj_timezone.now, db_default=TransactionNow())
    active = models.BooleanField(default=True, db_default=True)
    created_at = models.DateTimeField(default=dj_timezone.now, db_default=TransactionNow())

    class Meta:
        db_table = 'business_award_rules'
        constraints = [
            models.UniqueConstraint(fields=['business', 'version'], name='award_rules_business_version_uk'),
        ]
        indexes = [
            models.Index(fields=['business', '-version'], name='award_rules_biz_ver_idx'),
        ]


class RevokedSession(models.Model):
    session_id = models.UUIDField(primary_key=True)
    auth_user_id = models.UUIDField(db_index=True)
    reason = models.CharField(max_length=32, default='logout', db_default='logout')
    revoked_at = models.DateTimeField(default=dj_timezone.now, db_default=TransactionNow())
    expires_at = models.DateTimeField(db_index=True)

    class Meta:
        db_table = 'revoked_sessions'


class UserSessionCutoff(models.Model):
    auth_user_id = models.UUIDField(primary_key=True)
    revoked_before = models.DateTimeField()
    reason = models.CharField(max_length=32, default='global_logout', db_default='global_logout')
    updated_at = models.DateTimeField(default=dj_timezone.now, db_default=TransactionNow())

    class Meta:
        db_table = 'user_session_cutoffs'


class MissionContribution(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, db_default=RandomUUID())
    business = models.ForeignKey('Business', on_delete=models.CASCADE)
    customer = models.ForeignKey('CustomerProfile', on_delete=models.CASCADE)
    mission = models.ForeignKey('Mission', on_delete=models.CASCADE)
    customer_mission = models.ForeignKey('CustomerMission', on_delete=models.CASCADE, related_name='contributions')
    activity_receipt = models.ForeignKey('ActivityReceipt', on_delete=models.CASCADE, related_name='mission_contributions')
    reversed_at = models.DateTimeField(null=True, blank=True)
    reversal_reason = models.TextField(null=True, blank=True)
    reversed_by_user_id = models.UUIDField(null=True, blank=True)
    created_at = models.DateTimeField(default=dj_timezone.now, db_default=TransactionNow())

    class Meta:
        db_table = 'mission_contributions'
        constraints = [
            models.UniqueConstraint(fields=['customer_mission', 'activity_receipt'], name='mission_contrib_cm_receipt_uk'),
        ]
        indexes = [
            models.Index(fields=['business', 'customer'], name='mission_contrib_biz_cust_idx'),
        ]


class MissionCompletion(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, db_default=RandomUUID())
    business = models.ForeignKey('Business', on_delete=models.CASCADE)
    customer = models.ForeignKey('CustomerProfile', on_delete=models.CASCADE)
    mission = models.ForeignKey('Mission', on_delete=models.CASCADE)
    customer_mission = models.OneToOneField('CustomerMission', on_delete=models.CASCADE, related_name='completion')
    completed_at = models.DateTimeField(default=dj_timezone.now, db_default=TransactionNow())
    reward_points_awarded = models.IntegerField(default=0, db_default=0)
    result_snapshot = models.JSONField(default=dict, db_default={})

    class Meta:
        db_table = 'mission_completions'
        indexes = [
            models.Index(fields=['business', 'customer'], name='mission_comp_biz_cust_idx'),
        ]



class SecurityAuditEvent(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, db_default=RandomUUID())
    event = models.CharField(max_length=40)
    outcome = models.CharField(max_length=16)
    actor_id = models.UUIDField(null=True)
    tenant_id = models.UUIDField(null=True)
    origin = models.CharField(max_length=200, blank=True, default='', db_default='')
    trace_id = models.CharField(max_length=32, blank=True, default='', db_default='')
    created_at = models.DateTimeField(default=dj_timezone.now, db_default=TransactionNow())

    class Meta:
        db_table = 'security_audit_events'
        indexes = [models.Index(fields=['tenant_id', 'created_at'], name='security_audit_tenant_ts_idx')]

class PushSubscription(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    customer = models.ForeignKey(CustomerProfile, on_delete=models.CASCADE)
    auth_user_id = models.UUIDField()
    session_id = models.UUIDField(db_index=True)
    token = models.CharField(max_length=128, unique=True)
    created_at = models.DateTimeField(default=dj_timezone.now)

    class Meta:
        db_table = 'push_subscriptions'


class PushDelivery(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    subscription = models.ForeignKey(PushSubscription, on_delete=models.CASCADE)
    event = models.ForeignKey(LoyaltyEvent, on_delete=models.CASCADE)
    status = models.CharField(max_length=16, default='queued')
    available_at = models.DateTimeField(default=dj_timezone.now)
    created_at = models.DateTimeField(default=dj_timezone.now)
    receipt_id = models.CharField(max_length=100, blank=True, default='')

    class Meta:
        db_table = 'push_deliveries'
        constraints = [models.UniqueConstraint(fields=['subscription', 'event'], name='push_delivery_event_device_uk')]
        indexes = [models.Index(fields=['status', 'available_at'], name='push_delivery_pending_idx')]


class ClosedAccountActivity(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    business_id = models.UUIDField()
    month = models.DateField()
    activity = models.CharField(max_length=40)
    count = models.PositiveBigIntegerField()
    points_delta = models.BigIntegerField()
    credit_delta_cents = models.BigIntegerField()

    class Meta:
        db_table = 'closed_account_activity'
        constraints = [models.UniqueConstraint(fields=['business_id', 'month', 'activity'], name='closed_account_activity_group_uk')]
