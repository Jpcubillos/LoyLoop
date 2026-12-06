"""Authenticated business boundary; clients receive no database credentials."""
import hashlib
import json
from django.conf import settings
from django.db import IntegrityError, transaction
from django.db.models.functions import Lower, Trim
from django.shortcuts import get_object_or_404
from rest_framework import serializers
from rest_framework.exceptions import PermissionDenied, MethodNotAllowed
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView
from config.authentication import SupabaseAuthentication
from config.audit import record_event
from .access import account_for, business_for
from .cutover import require_cutover
from .domain_services import Conflict, evaluate_offer_preview
from .plan_policy import entitlement
from .models import (AppUser, CustomerIdentity, CustomerMission, CustomerProfile,
                     Reward, Mission, MissionCompletion, Campaign, Business,
                     PlatformBusinessApprover, RewardRedemption, CampaignRedemption, BusinessLocation)


class AuthenticatedView(APIView):
    authentication_classes = [SupabaseAuthentication]
    permission_classes = [IsAuthenticated]

    def initial(self,request,*args,**kwargs):
        super().initial(request,*args,**kwargs)
        require_cutover()


class SessionView(AuthenticatedView):
    def get(self, request):
        account = account_for(request.user)
        owned = list(Business.objects.filter(owner_user_id=request.user.id).order_by('created_at','id')[:100])
        businesses = [{'id':str(b.id),'slug':b.slug,'name':b.name,'role':'owner','mfa_required':bool(b.mfa_required)} for b in owned]
        if account and account.auth_user_id==request.user.id and account.account_type=='business' and account.business_id:
            if str(account.business_id) not in {b['id'] for b in businesses}:
                b=account.business
                businesses.append({'id':str(b.id),'slug':b.slug,'name':b.name,'role':account.business_role,'mfa_required':bool(b.mfa_required)})
        selected=next((b for b in businesses if account and b['id']==str(account.business_id)),businesses[0] if businesses else None)
        is_platform_admin = PlatformBusinessApprover.objects.filter(user_id=request.user.id).exists()
        aal = getattr(request.user, 'aal', 'aal1')
        mfa_required = bool(is_platform_admin or (selected and selected.get('mfa_required')))
        return Response({'id':str(request.user.id),'email':request.user.email,
            'account_type':'business' if selected else account.account_type if account else None,
            'business_role':selected['role'] if selected else None,
            'business_id':selected['id'] if selected else None,
            'businesses':businesses,
            'aal': aal,
            'is_platform_admin': is_platform_admin,
            'mfa_required': mfa_required,
            'mfa_satisfied': aal == 'aal2',
            'session_id': str(request.user.session_id) if getattr(request.user, 'session_id', None) else None,
            'expires_at': getattr(request.user, 'token_exp', 0) or None,
            'active':bool(is_platform_admin or selected or account and account.active)})


def ensure_customer(principal):
    from django.db import connection
    with transaction.atomic():
        # Serialize both identity and legacy email adoption across devices.
        with connection.cursor() as cursor:
            cursor.execute('SELECT pg_advisory_xact_lock(hashtextextended(%s,39))',[str(principal.id)])
            cursor.execute('SELECT pg_advisory_xact_lock(hashtextextended(%s,40))',[principal.email])
        account = account_for(principal)  # Disabled/ambiguous accounts cannot bootstrap.
        identity = CustomerIdentity.objects.select_related('customer').filter(auth_user_id=principal.id).first()
        if identity:
            if identity.customer.email != principal.email:
                identity.customer.email = principal.email
                identity.customer.save(update_fields=['email'])
            profile = identity.customer
        else:
            profiles = list(CustomerProfile.objects.annotate(normalized_email=Lower(Trim('email'))).filter(normalized_email=principal.email).select_for_update()[:2])
            if len(profiles)>1:
                raise PermissionDenied('Tu perfil requiere revision.')
            profile = profiles[0] if profiles else CustomerProfile.objects.create(email=principal.email,full_name=principal.full_name)
            if CustomerIdentity.objects.filter(customer=profile).exists():
                raise PermissionDenied('Tu perfil requiere revision.')
            CustomerIdentity.objects.create(auth_user_id=principal.id,customer=profile)
        if account is None:
            AppUser.objects.create(email=principal.email,auth_user_id=principal.id,
                full_name=profile.full_name,account_type='customer',customer=profile,
                active=True,business_role=None,customer_segment=None)
        elif account.account_type=='customer':
            if account.customer_id not in (None,profile.id):
                raise PermissionDenied('Tu perfil requiere revision.')
            account.auth_user_id = principal.id
            account.customer = profile
            account.email = principal.email
            account.save(update_fields=['auth_user','customer','email'])
        return profile


class CustomerIdentityView(AuthenticatedView):
    def post(self, request):
        if request.data:
            raise serializers.ValidationError('Esta accion no admite identidades enviadas por el cliente.')
        profile = ensure_customer(request.user)
        return Response({'customer_id':str(profile.id)})


class StrictSerializer(serializers.ModelSerializer):
    def to_internal_value(self, data):
        if (not isinstance(data,dict) or set(data)-set(self.fields)
                or any(name in data and field.read_only for name,field in self.fields.items())):
            raise serializers.ValidationError({'non_field_errors':['El registro contiene campos no admitidos.']})
        return super().to_internal_value(data)


class OfferConditionSerializer(StrictSerializer):
    minimum_tier = serializers.ChoiceField(choices=('Miembro','Frecuente','Distinguido','VIP'), required=False)
    minimum_stamps = serializers.IntegerField(min_value=0, max_value=1000, required=False)
    location_scope = serializers.ListField(child=serializers.UUIDField(), max_length=100, required=False)

    def validate_location_scope(self, value):
        business = self.context.get('business') or (self.instance.business if self.instance else None)
        ids = set(value)
        if len(ids) != len(value) or (ids and (business is None or BusinessLocation.objects.filter(business=business,active=True,pk__in=ids).count() != len(ids))):
            raise serializers.ValidationError('Selecciona sedes activas del mismo comercio, sin duplicados.')
        return sorted(str(i) for i in ids)


class RewardSerializer(OfferConditionSerializer):
    type = serializers.ChoiceField(choices=['discount', 'points', 'credit', 'product'])
    audience_segment = serializers.ChoiceField(choices=['inactive', 'at_risk', 'active', 'vip'], required=False)
    points_required = serializers.IntegerField(min_value=0, allow_null=True, required=False)
    redemption_limit = serializers.IntegerField(min_value=1, allow_null=True, required=False)
    credit_amount_cents = serializers.IntegerField(min_value=0, allow_null=True, required=False)
    starts_at = serializers.DateTimeField(allow_null=True, required=False)
    ends_at = serializers.DateTimeField(allow_null=True, required=False)
    redemptions_count = serializers.SerializerMethodField()
    remaining_quota = serializers.SerializerMethodField()
    claim_action = serializers.SerializerMethodField()

    class Meta:
        model = Reward
        fields = ['id', 'name', 'type', 'claim_action', 'description', 'points_required',
                  'credit_amount_cents', 'redemption_limit', 'redemptions_count', 'remaining_quota',
                  'audience_segment', 'starts_at', 'ends_at', 'active', 'offer_version', 'minimum_tier', 'minimum_stamps', 'location_scope']
        read_only_fields = ['id', 'redemptions_count', 'remaining_quota', 'claim_action', 'offer_version']

    def get_redemptions_count(self, obj):
        return RewardRedemption.objects.filter(reward=obj).count()

    def get_remaining_quota(self, obj):
        if obj.redemption_limit is None:
            return None
        return max(0, obj.redemption_limit - self.get_redemptions_count(obj))

    def get_claim_action(self, obj):
        if obj.name == 'Cafe gratis con 10 sellos':
            return 'stamp_redeem'
        return 'discount_redeem' if obj.type in {'discount', 'product'} else None

    def validate(self, attrs):
        starts_at = attrs.get('starts_at', self.instance.starts_at if self.instance else None)
        ends_at = attrs.get('ends_at', self.instance.ends_at if self.instance else None)
        if starts_at and ends_at and ends_at <= starts_at:
            raise serializers.ValidationError({'ends_at': 'La fecha de fin debe ser posterior a la fecha de inicio.'})
        if not settings.LOYLOOP_V1_MISSIONS_ENABLED:
            target_type = attrs.get('type', self.instance.type if self.instance else None)
            if ('type' in attrs or self.instance is None) and target_type not in {'product', 'discount'}:
                raise serializers.ValidationError({'type': 'Solo los tipos Producto gratis y Descuento están habilitados en MVP.'})
        return attrs


class MissionSerializer(StrictSerializer):
    category = serializers.ChoiceField(choices=['frequency', 'referral', 'offpeak', 'minipay', 'review'])
    audience_segment = serializers.ChoiceField(choices=['inactive', 'at_risk', 'active', 'vip'], required=False)
    duration_type = serializers.ChoiceField(choices=['indefinite', 'one_hour', 'custom'], required=False)
    goal = serializers.IntegerField(min_value=1, required=False)
    reward_points = serializers.IntegerField(min_value=0, required=False)
    redemption_limit = serializers.IntegerField(min_value=1, allow_null=True, required=False)

    def validate_category(self, value):
        if value != 'frequency' and (not self.instance or self.instance.category != value):
            raise serializers.ValidationError('Solo las misiones de compras confirmadas se pueden configurar actualmente.')
        return value

    class Meta:
        model = Mission
        fields = ['id', 'name', 'category', 'mission_scope', 'template_code', 'description',
                  'goal', 'reward_points', 'rule_version', 'redemption_limit',
                  'audience_segment', 'duration_type', 'starts_at', 'ends_at', 'active']
        read_only_fields = ['id', 'mission_scope', 'template_code', 'rule_version']

    def validate(self, attrs):
        starts_at = attrs.get('starts_at', self.instance.starts_at if self.instance else None)
        ends_at = attrs.get('ends_at', self.instance.ends_at if self.instance else None)
        if starts_at and ends_at and ends_at <= starts_at:
            raise serializers.ValidationError({'ends_at': 'La fecha de fin debe ser posterior a la fecha de inicio.'})
        return attrs


class CampaignSerializer(OfferConditionSerializer):
    type = serializers.ChoiceField(choices=['discount_redeem', 'points_boost'])
    audience_segment = serializers.ChoiceField(choices=['inactive', 'at_risk', 'active', 'vip'], required=False)
    duration_type = serializers.ChoiceField(choices=['indefinite', 'one_hour', 'custom'], required=False)
    discount_percent = serializers.IntegerField(min_value=1, max_value=100, allow_null=True, required=False)
    redemption_limit = serializers.IntegerField(min_value=1, allow_null=True, required=False)
    reward_points = serializers.IntegerField(min_value=0, required=False)
    status = serializers.ChoiceField(choices=['active', 'scheduled', 'ended'], required=False)
    redemptions_count = serializers.SerializerMethodField()
    remaining_quota = serializers.SerializerMethodField()
    claim_action = serializers.SerializerMethodField()

    class Meta:
        model = Campaign
        fields = ['id', 'name', 'type', 'claim_action', 'description', 'discount_percent',
                  'redemption_limit', 'redemptions_count', 'remaining_quota', 'reward_points',
                  'audience_segment', 'duration_type', 'starts_at', 'ends_at', 'status', 'active', 'offer_version', 'minimum_tier', 'minimum_stamps', 'location_scope']
        read_only_fields = ['id', 'redemptions_count', 'remaining_quota', 'claim_action', 'offer_version']

    def get_redemptions_count(self, obj):
        return CampaignRedemption.objects.filter(campaign=obj).count()

    def get_remaining_quota(self, obj):
        if obj.redemption_limit is None:
            return None
        return max(0, obj.redemption_limit - self.get_redemptions_count(obj))

    def get_claim_action(self, obj):
        return obj.type

    def validate(self, attrs):
        starts_at = attrs.get('starts_at', self.instance.starts_at if self.instance else None)
        ends_at = attrs.get('ends_at', self.instance.ends_at if self.instance else None)
        if starts_at and ends_at and ends_at <= starts_at:
            raise serializers.ValidationError({'ends_at': 'La fecha de fin debe ser posterior a la fecha de inicio.'})
        target_type = attrs.get('type', self.instance.type if self.instance else None)
        if target_type == 'discount_redeem':
            disc = attrs.get('discount_percent', self.instance.discount_percent if self.instance else None)
            if disc is None or disc < 1 or disc > 100:
                raise serializers.ValidationError({'discount_percent': 'El descuento debe estar entre 1 y 100%.'})
        elif target_type == 'points_boost':
            pts = attrs.get('reward_points', self.instance.reward_points if self.instance else 0)
            if pts is None or pts < 1:
                raise serializers.ValidationError({'reward_points': 'La promoción de puntos debe entregar al menos 1 punto.'})
        return attrs


OFFERS = {'rewards': (Reward, RewardSerializer), 'missions': (Mission, MissionSerializer), 'campaigns': (Campaign, CampaignSerializer)}


def _offer_fingerprint(collection, data):
    return hashlib.sha256(json.dumps({'collection': collection, 'data': data}, sort_keys=True, separators=(',', ':'), ensure_ascii=True, default=str).encode('utf-8')).hexdigest()


def _enforce_mvp_offer_payload(collection, data):
    if settings.LOYLOOP_V1_MISSIONS_ENABLED or collection not in {'rewards', 'campaigns'}:
        return
    if isinstance(data, dict) and 'audience_segment' in data and data.get('audience_segment') not in (None, 'active'):
        raise serializers.ValidationError({'audience_segment': 'La segmentación de audiencia estará disponible en V1.'})


def _redemptions_count_for(collection, item):
    if collection == 'rewards':
        return RewardRedemption.objects.filter(reward=item).count()
    if collection == 'campaigns':
        return CampaignRedemption.objects.filter(campaign=item).count()
    return 0


class OffersView(AuthenticatedView):
    def context(self, request, business_id, collection):
        if collection not in OFFERS:
            from django.http import Http404
            raise Http404()
        business = business_for(request.user, business_id, {'owner', 'manager'})
        return business, *OFFERS[collection]

    def get(self, request, business_id, collection, item_id=None):
        business, model, serializer = self.context(request, business_id, collection)
        rows = model.objects.filter(business=business).order_by('-created_at', 'id')
        if collection == 'missions':
            rows = rows.filter(mission_scope='v1_custom')
        if item_id:
            return Response(serializer(get_object_or_404(rows, pk=item_id)).data)
        return Response(serializer(rows[:100], many=True).data)

    def post(self, request, business_id, collection, item_id=None):
        if item_id:
            raise MethodNotAllowed('POST')
        business, model, serializer = self.context(request, business_id, collection)
        if collection == 'missions' and not settings.LOYLOOP_V1_MISSIONS_ENABLED:
            raise PermissionDenied('Las misiones configurables solo estan habilitadas en V1.')
        _enforce_mvp_offer_payload(collection, request.data)
        value = serializer(data=request.data, context={'business': business})
        value.is_valid(raise_exception=True)
        idem_key = (request.headers.get('Idempotency-Key') or '').strip() or None
        if idem_key and len(idem_key) > 128:
            raise serializers.ValidationError({'idempotency_key': 'La clave de idempotencia excede 128 caracteres.'})
        fp = _offer_fingerprint(collection, value.validated_data) if idem_key else None
        if idem_key and collection in {'rewards', 'campaigns'}:
            with transaction.atomic():
                Business.objects.select_for_update().get(pk=business.pk)
                existing = model.objects.filter(business=business, idempotency_key=idem_key).first()
                if existing:
                    if existing.idempotency_fingerprint != fp:
                        raise Conflict('La clave de idempotencia ya fue utilizada con otros datos.')
                    return Response(serializer(existing).data, status=200)
                entitlement(business, collection, count=model.objects.filter(business=business).count())
                item = value.save(business=business, idempotency_key=idem_key, idempotency_fingerprint=fp)
                transaction.on_commit(lambda: record_event(event='business_action', outcome='success', actor_id=request.user.id, tenant_id=business.id))
            return Response(serializer(item).data, status=201)
        with transaction.atomic():
            Business.objects.select_for_update().get(pk=business.pk)
            entitlement(business, collection, count=model.objects.filter(business=business).count())
            extra = {'mission_scope': 'v1_custom'} if collection == 'missions' else {}
            item = value.save(business=business, **extra)
            transaction.on_commit(lambda: record_event(event='business_action', outcome='success', actor_id=request.user.id, tenant_id=business.id))
        return Response(serializer(item).data, status=201)

    def patch(self, request, business_id, collection, item_id=None):
        if not item_id:
            raise MethodNotAllowed('PATCH')
        business, model, serializer = self.context(request, business_id, collection)
        if collection == 'missions' and not settings.LOYLOOP_V1_MISSIONS_ENABLED:
            raise PermissionDenied('Las misiones configurables solo estan habilitadas en V1.')
        _enforce_mvp_offer_payload(collection, request.data)
        with transaction.atomic():
            Business.objects.select_for_update().get(pk=business.pk)
            entitlement(business, collection)
            rows = model.objects.select_for_update().filter(business=business)
            if collection == 'missions':
                rows = rows.filter(mission_scope='v1_custom')
            item = get_object_or_404(rows, pk=item_id)
            value = serializer(item, data=request.data, partial=True, context={'business': business})
            value.is_valid(raise_exception=True)
            if 'redemption_limit' in value.validated_data and value.validated_data['redemption_limit'] is not None:
                used = _redemptions_count_for(collection, item)
                if collection == 'missions':
                    used = MissionCompletion.objects.filter(mission=item).count()
                if value.validated_data['redemption_limit'] < used:
                    raise serializers.ValidationError({'redemption_limit': f'El cupo no puede ser menor a las completitudes confirmadas ({used}).'})
            if collection == 'missions':
                rule_fields = ('category', 'audience_segment', 'goal', 'reward_points', 'starts_at', 'ends_at', 'redemption_limit', 'duration_type')
                rule_changed = any(f in value.validated_data and value.validated_data[f] != getattr(item, f) for f in rule_fields)
                item = value.save(rule_version=(item.rule_version + 1) if rule_changed else item.rule_version)
            else:
                changed = any(field not in {'active', 'status'} and getattr(item, field) != val for field, val in value.validated_data.items())
                value.save(offer_version=item.offer_version + int(changed))
            transaction.on_commit(lambda: record_event(event='business_action', outcome='success', actor_id=request.user.id, tenant_id=business.id))
        return Response(serializer(item).data)

    def delete(self, request, business_id, collection, item_id=None):
        if not item_id:
            raise MethodNotAllowed('DELETE')
        business, model, serializer = self.context(request, business_id, collection)
        if collection == 'missions' and not settings.LOYLOOP_V1_MISSIONS_ENABLED:
            raise PermissionDenied('Las misiones configurables solo estan habilitadas en V1.')
        with transaction.atomic():
            Business.objects.select_for_update().get(pk=business.pk)
            entitlement(business, collection)
            rows = model.objects.select_for_update().filter(business=business)
            if collection == 'missions':
                rows = rows.filter(mission_scope='v1_custom')
            item = get_object_or_404(rows, pk=item_id)
            if _redemptions_count_for(collection, item) > 0:
                raise Conflict('Este beneficio ya registra redenciones históricas; páusalo en lugar de eliminarlo.')
            if collection == 'missions' and (CustomerMission.objects.filter(mission=item).exists() or MissionCompletion.objects.filter(mission=item).exists()):
                raise Conflict('Esta misión ya tiene participantes o completitudes; páusala en lugar de eliminarla.')
            item.delete()
            transaction.on_commit(lambda: record_event(event='business_action', outcome='success', actor_id=request.user.id, tenant_id=business.id))
        return Response(status=204)


class OfferEligibilityPreviewView(AuthenticatedView):
    def post(self, request, business_id):
        business = business_for(request.user, business_id, {'owner', 'manager'})
        if not isinstance(request.data, dict):
            raise serializers.ValidationError({'non_field_errors': ['Formato no valido.']})
        allowed = {'kind', 'offerId', 'draft', 'membershipId', 'simulatedPoints', 'simulatedStamps'}
        if set(request.data) - allowed:
            raise serializers.ValidationError({'non_field_errors': ['Campos no admitidos en vista previa.']})
        class PreviewInput(serializers.Serializer):
            kind = serializers.ChoiceField(choices=('reward', 'campaign'))
            offerId = serializers.UUIDField(required=False)
            membershipId = serializers.UUIDField(required=False)
            draft = serializers.DictField(required=False)
            simulatedPoints = serializers.IntegerField(min_value=0, max_value=2147483647, required=False)
            simulatedStamps = serializers.IntegerField(min_value=0, max_value=2147483647, required=False)

        value = PreviewInput(data=request.data)
        value.is_valid(raise_exception=True)
        payload = value.validated_data
        collection = 'rewards' if payload['kind'] == 'reward' else 'campaigns'
        model, serializer = OFFERS[collection]
        draft = payload.get('draft')
        offer_id = payload.get('offerId')
        if draft is not None:
            existing = get_object_or_404(model, business=business, pk=offer_id) if offer_id else None
            _enforce_mvp_offer_payload(collection, draft)
            draft_serializer = serializer(existing, data=draft, partial=existing is not None, context={'business': business})
            draft_serializer.is_valid(raise_exception=True)
            draft = draft_serializer.validated_data

        data = evaluate_offer_preview(
            business=business,
            kind=payload['kind'],
            offer_id=offer_id,
            draft=draft,
            membership_id=payload.get('membershipId'),
            simulated_points=payload.get('simulatedPoints'),
            simulated_stamps=payload.get('simulatedStamps'),
        )
        return Response(data, status=200)
