"""LL domain API v1. Client input never supplies a trusted role, actor or tenant.

Existing /api/ routes remain supported through loyalty.urls. This module adds
stable, versioned contracts for the domain services delivered in this HU.
"""
from django.db import transaction
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import serializers
from rest_framework.exceptions import PermissionDenied, MethodNotAllowed
from rest_framework.response import Response
from .throttles import PrincipalScopedThrottle

from .access import account_for, business_for, staff_location, scoped_locations
from .admin_api import approver
from .api import AuthenticatedView, ensure_customer
from .cutover import require_domain
from .domain_services import (invalid, strict, record_confirmed_activity,
    activity_result, issue_identification, consume_identification, audit_success,
    get_active_award_rule, set_business_award_rule, reverse_confirmed_activity, set_local_tier_rule)
from .tier_policy import current_policy, member_progress, LEVELS
from .plan_policy import catalog
from .xp_policy import customer_progress
from .location_validators import (
    BUSINESS_CATEGORIES,
    build_maps_url,
    normalize_category,
    validate_coordinates,
    validate_image_upload,
    validate_logo_url,
    validate_opening_hours,
    validate_timezone,
)
from .models import (ActivityReceipt, Business, BusinessLocation, BusinessMembership,
    BusinessPlanAssignment, CustomerMission, CustomerProfile, IdentityChallenge,
    LoyaltyEvent, MissionCompletion, PlatformBusinessApprover, StampCard,
    StampCompletion, BusinessAwardRule, PushSubscription)


class DomainView(AuthenticatedView):
    def initial(self, request, *args, **kwargs):
        super().initial(request, *args, **kwargs)
        require_domain()


def customer_for(principal):
    account = account_for(principal)
    if account and account.account_type != 'customer':
        raise PermissionDenied('La cuenta no tiene acceso al espacio del cliente.')
    return ensure_customer(principal)


class MyXPView(DomainView):
    def get(self, request):
        return Response(customer_progress(customer_for(request.user)))


class MyProfileView(DomainView):
    def get(self, request):
        customer = customer_for(request.user)
        return Response({'id':str(customer.id), 'fullName':customer.full_name,
                         'email':customer.email, 'phone':customer.phone})

    def patch(self, request):
        strict(request.data, ['fullName','phone'])
        class Update(serializers.Serializer):
            fullName = serializers.CharField(min_length=1, max_length=160, trim_whitespace=True, required=False)
            phone = serializers.CharField(max_length=40, allow_blank=True, allow_null=True, required=False)
        serializer = Update(data=request.data)
        serializer.is_valid(raise_exception=True)
        if not serializer.validated_data:
            invalid('Indica un campo para actualizar.')
        with transaction.atomic():
            customer = customer_for(request.user)
            customer = CustomerProfile.objects.select_for_update().get(pk=customer.pk)
            fields = []
            if 'fullName' in serializer.validated_data:
                customer.full_name = serializer.validated_data['fullName']
                fields.append('full_name')
            if 'phone' in serializer.validated_data:
                customer.phone = serializer.validated_data['phone'] or None
                fields.append('phone')
            customer.save(update_fields=fields)
        return self.get(request)


def _serialize_location(loc):
    return {
        'id': str(loc.id),
        'name': loc.name,
        'address': loc.address,
        'city': loc.city,
        'latitude': loc.latitude,
        'longitude': loc.longitude,
        'opening_hours': loc.opening_hours or {},
        'timezone': loc.timezone or 'America/Bogota',
        'is_primary': bool(loc.is_primary),
        'active': bool(loc.active),
        'maps_url': build_maps_url(
            address=loc.address,
            city=loc.city,
            latitude=loc.latitude,
            longitude=loc.longitude,
        ),
        'updated_at': loc.updated_at.isoformat() if loc.updated_at else None,
    }


class BusinessCatalogView(DomainView):
    def get(self, request, business_id=None):
        public_fields = ('id', 'slug', 'name', 'category', 'description', 'address', 'city', 'logo_url',
                         'is_published', 'timezone', 'opening_hours')
        if not business_id:
            rows = Business.objects.filter(is_published=True, platform_suspended=False).order_by('name', 'id').values(*public_fields)[:100]
            return Response([{**item, 'id': str(item['id'])} for item in rows])

        try:
            business = business_for(request.user, business_id, {'owner', 'manager'})
        except PermissionDenied:
            business = get_object_or_404(Business, pk=business_id, is_published=True, platform_suspended=False)
            private = False
        else:
            private = True

        data = {field: getattr(business, field) for field in public_fields}
        data['id'] = str(business.id)
        data['maps_url'] = build_maps_url(address=business.address, city=business.city)
        locations = business.locations.all() if private else business.locations.filter(active=True)
        data['locations'] = [_serialize_location(location) for location in locations]
        if private:
            plan = BusinessPlanAssignment.objects.filter(business_id=business.id).first()
            data.update(
                status=plan.status if plan else ('active' if business.owner_user_id else 'trial'),
                vip_purchase_threshold=business.vip_purchase_threshold,
                at_risk_days=business.at_risk_days,
                inactive_days=business.inactive_days,
                available_categories=list(BUSINESS_CATEGORIES),
            )
        return Response(data)

    def patch(self, request, business_id):
        business = business_for(request.user, business_id, {'owner'})
        allowed = {'name', 'category', 'description', 'address', 'city', 'logo_url',
                   'is_published', 'timezone', 'opening_hours', 'locations'}
        strict(request.data, allowed)

        class LocationSerializer(serializers.Serializer):
            id = serializers.UUIDField(required=False)
            name = serializers.CharField(max_length=160)
            address = serializers.CharField(max_length=300)
            city = serializers.CharField(max_length=120, allow_blank=True, default='')
            latitude = serializers.FloatField(required=False, allow_null=True)
            longitude = serializers.FloatField(required=False, allow_null=True)
            opening_hours = serializers.DictField(required=False)
            timezone = serializers.CharField(max_length=64, required=False)
            is_primary = serializers.BooleanField(required=False, default=False)
            active = serializers.BooleanField(default=True)

            def validate(self, attrs):
                name = attrs.get('name', '').strip()
                address = attrs.get('address', '').strip()
                if not name:
                    invalid('El nombre de la sede es obligatorio.')
                if not address:
                    invalid('La direccion de la sede es obligatoria.')
                attrs['name'] = name
                attrs['address'] = address
                attrs['city'] = attrs.get('city', '').strip()
                lat, lon = validate_coordinates(attrs.get('latitude'), attrs.get('longitude'))
                attrs['latitude'] = lat
                attrs['longitude'] = lon
                if 'opening_hours' in attrs:
                    attrs['opening_hours'] = validate_opening_hours(attrs['opening_hours'])
                if 'timezone' in attrs:
                    attrs['timezone'] = validate_timezone(attrs['timezone'])
                return attrs

        class BusinessUpdateSerializer(serializers.Serializer):
            locations = LocationSerializer(many=True, required=False, max_length=30)

            def validate_locations(self, value):
                if len({(row['name'], row['address'], row['city']) for row in value}) != len(value):
                    invalid('Las sedes no pueden estar duplicadas.')
                return value

            name = serializers.CharField(max_length=160, required=False)
            category = serializers.CharField(max_length=120, required=False)
            description = serializers.CharField(max_length=3000, required=False, allow_blank=True, allow_null=True)
            address = serializers.CharField(max_length=300, required=False, allow_blank=True, allow_null=True)
            city = serializers.CharField(max_length=120, required=False, allow_blank=True, allow_null=True)
            logo_url = serializers.CharField(max_length=500, required=False, allow_blank=True, allow_null=True)
            is_published = serializers.BooleanField(required=False)
            timezone = serializers.CharField(max_length=64, required=False)
            opening_hours = serializers.DictField(required=False)

            def validate_name(self, value):
                if value is not None and not value.strip():
                    invalid('El nombre del comercio no puede estar vacio.')
                return value.strip() if value else value

            def validate_category(self, value):
                return normalize_category(value)

            def validate_logo_url(self, value):
                return validate_logo_url(value)

            def validate_timezone(self, value):
                return validate_timezone(value)

            def validate_opening_hours(self, value):
                return validate_opening_hours(value)

        serializer = BusinessUpdateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        if not serializer.validated_data:
            invalid('No se enviaron datos para actualizar.')

        with transaction.atomic():
            b = Business.objects.select_for_update().get(pk=business.pk)
            fields = dict(serializer.validated_data)
            locations = fields.pop('locations', None)
            for field, value in fields.items():
                setattr(b, field, value)
            if fields:
                b.save(update_fields=list(fields))
            if locations is not None:
                keep = []
                for location in locations:
                    details = dict(location)
                    loc_id = details.pop('id', None)
                    active = details.pop('active')
                    if loc_id:
                        row = get_object_or_404(BusinessLocation.objects.select_for_update(), pk=loc_id, business=b)
                        for key, val in details.items():
                            setattr(row, key, val)
                        row.active = active
                        row.updated_at = timezone.now()
                        row.save()
                    else:
                        row, created = BusinessLocation.objects.update_or_create(
                            business=b,
                            name=details['name'],
                            address=details['address'],
                            city=details['city'],
                            defaults={
                                'active': active,
                                'latitude': details.get('latitude'),
                                'longitude': details.get('longitude'),
                                'opening_hours': details.get('opening_hours', {}),
                                'timezone': details.get('timezone', b.timezone or 'America/Bogota'),
                                'is_primary': details.get('is_primary', False),
                                'updated_at': timezone.now(),
                            },
                        )
                    keep.append(row.pk)
                # Preserve historical locations and transactions: logical pause instead of delete.
                b.locations.exclude(pk__in=keep).update(active=False, updated_at=timezone.now())
            audit_success(request.user.id, b.id)
            return self.get(request, business_id=b.id)


class BusinessLocationsView(DomainView):
    def get(self, request, business_id, location_id=None):
        business = business_for(request.user, business_id, {'owner', 'manager', 'cashier'})
        rows = scoped_locations(request.user, business)
        if location_id:
            loc = get_object_or_404(rows, pk=location_id)
            return Response(_serialize_location(loc))
        return Response([_serialize_location(loc) for loc in rows[:100]])

    def post(self, request, business_id, location_id=None):
        if location_id:
            raise MethodNotAllowed('POST')
        business = business_for(request.user, business_id, {'owner'})
        allowed = {'name', 'address', 'city', 'latitude', 'longitude', 'opening_hours', 'timezone', 'is_primary', 'active'}
        strict(request.data, allowed)

        name = str(request.data.get('name') or '').strip()
        address = str(request.data.get('address') or '').strip()
        city = str(request.data.get('city') or '').strip()
        if not name or len(name) > 160:
            invalid('El nombre de la sede debe tener entre 1 y 160 caracteres.')
        if not address or len(address) > 300:
            invalid('La direccion de la sede debe tener entre 1 y 300 caracteres.')
        if len(city) > 120:
            invalid('La ciudad no puede superar 120 caracteres.')

        lat, lon = validate_coordinates(request.data.get('latitude'), request.data.get('longitude'))
        hours = validate_opening_hours(request.data.get('opening_hours', {}))
        tz = validate_timezone(request.data.get('timezone') or business.timezone or 'America/Bogota')
        is_primary = bool(request.data.get('is_primary', False))
        active = bool(request.data.get('active', True))

        with transaction.atomic():
            Business.objects.select_for_update().get(pk=business.pk)
            if BusinessLocation.objects.filter(business=business, name=name, address=address, city=city).exists():
                from .domain_services import Conflict
                raise Conflict('Ya existe una sede con ese nombre, direccion y ciudad.')
            if is_primary:
                BusinessLocation.objects.filter(business=business, is_primary=True).update(is_primary=False)
            loc = BusinessLocation.objects.create(
                business=business,
                name=name,
                address=address,
                city=city,
                latitude=lat,
                longitude=lon,
                opening_hours=hours,
                timezone=tz,
                is_primary=is_primary,
                active=active,
                updated_at=timezone.now(),
            )
            audit_success(request.user.id, business.id)
        return Response(_serialize_location(loc), status=201)

    def patch(self, request, business_id, location_id=None):
        if not location_id:
            raise MethodNotAllowed('PATCH')
        business = business_for(request.user, business_id, {'owner'})
        allowed = {'name', 'address', 'city', 'latitude', 'longitude', 'opening_hours', 'timezone', 'is_primary', 'active', 'expected_updated_at'}
        strict(request.data, allowed)

        with transaction.atomic():
            loc = get_object_or_404(BusinessLocation.objects.select_for_update(), pk=location_id, business=business)
            expected = request.data.get('expected_updated_at')
            if expected is not None and loc.updated_at and loc.updated_at.isoformat() != str(expected):
                from .domain_services import Conflict
                raise Conflict('La sede fue modificada por otra sesion. Recarga antes de guardar.')

            new_name = str(request.data['name']).strip() if 'name' in request.data else loc.name
            new_address = str(request.data['address']).strip() if 'address' in request.data else loc.address
            new_city = str(request.data.get('city') or '').strip() if 'city' in request.data else loc.city
            if not new_name or len(new_name) > 160:
                invalid('El nombre de la sede debe tener entre 1 y 160 caracteres.')
            if not new_address or len(new_address) > 300:
                invalid('La direccion de la sede debe tener entre 1 y 300 caracteres.')
            if len(new_city) > 120:
                invalid('La ciudad no puede superar 120 caracteres.')

            if 'latitude' in request.data or 'longitude' in request.data:
                lat_in = request.data.get('latitude') if 'latitude' in request.data else loc.latitude
                lon_in = request.data.get('longitude') if 'longitude' in request.data else loc.longitude
                lat, lon = validate_coordinates(lat_in, lon_in)
                loc.latitude = lat
                loc.longitude = lon
            if 'opening_hours' in request.data:
                loc.opening_hours = validate_opening_hours(request.data.get('opening_hours'))
            if 'timezone' in request.data:
                loc.timezone = validate_timezone(request.data.get('timezone'))
            if 'is_primary' in request.data:
                is_primary = bool(request.data.get('is_primary'))
                if is_primary:
                    BusinessLocation.objects.filter(business=business, is_primary=True).exclude(pk=loc.pk).update(is_primary=False)
                loc.is_primary = is_primary
            if 'active' in request.data:
                loc.active = bool(request.data.get('active'))

            if BusinessLocation.objects.filter(business=business, name=new_name, address=new_address, city=new_city).exclude(pk=loc.pk).exists():
                from .domain_services import Conflict
                raise Conflict('Ya existe otra sede con esos datos.')

            loc.name = new_name
            loc.address = new_address
            loc.city = new_city
            loc.updated_at = timezone.now()
            loc.save()
            audit_success(request.user.id, business.id)
        return Response(_serialize_location(loc), status=200)


class BusinessPreviewView(DomainView):
    def post(self, request, business_id):
        business = business_for(request.user, business_id, {'owner', 'manager'})
        allowed = {'name', 'category', 'description', 'address', 'city', 'logo_url', 'timezone', 'opening_hours'}
        strict(request.data, allowed)

        name = str(request.data.get('name') or business.name).strip()
        if not name:
            invalid('El nombre del comercio no puede estar vacio.')
        category = normalize_category(request.data['category']) if 'category' in request.data else business.category
        description = str(request.data.get('description') if 'description' in request.data else (business.description or '')).strip()
        address = str(request.data.get('address') if 'address' in request.data else (business.address or '')).strip()
        city = str(request.data.get('city') if 'city' in request.data else (business.city or '')).strip()
        logo_url = validate_logo_url(request.data['logo_url']) if 'logo_url' in request.data else business.logo_url
        tz = validate_timezone(request.data['timezone']) if 'timezone' in request.data else (business.timezone or 'America/Bogota')
        hours = validate_opening_hours(request.data['opening_hours']) if 'opening_hours' in request.data else (business.opening_hours or {})

        sedes = [_serialize_location(loc) for loc in business.locations.filter(active=True)]
        if address:
            sedes = [{
                'id': str(business.id),
                'name': 'Sede principal',
                'address': address,
                'city': city,
                'latitude': None,
                'longitude': None,
                'opening_hours': hours,
                'timezone': tz,
                'is_primary': True,
                'active': True,
                'maps_url': build_maps_url(address=address, city=city),
            }] + sedes

        return Response({
            'previewOnly': True,
            'isPublished': bool(business.is_published),
            'business': {
                'id': str(business.id),
                'slug': business.slug,
                'name': name,
                'category': category,
                'description': description,
                'address': address,
                'city': city,
                'logo_url': logo_url,
                'timezone': tz,
                'opening_hours': hours,
                'maps_url': build_maps_url(address=address, city=city),
                'sedes': sedes,
            },
        }, status=200)


class BusinessLogoUploadView(DomainView):
    def post(self, request, business_id):
        import base64
        business = business_for(request.user, business_id, {'owner'})
        strict(request.data, ['filename', 'contentType', 'dataBase64'])
        raw_b64 = request.data.get('dataBase64')
        if not isinstance(raw_b64, str) or not raw_b64.strip():
            invalid('Archivo de imagen requerido.')
        try:
            raw_bytes = base64.b64decode(raw_b64.strip(), validate=True)
        except Exception:
            invalid('Contenido de imagen codificado no valido.')
        result = validate_image_upload(
            filename=request.data.get('filename', ''),
            content_type=request.data.get('contentType', ''),
            data_bytes=raw_bytes,
        )
        return Response({'ok': True, 'validated': True, 'businessId': str(business.id), **result}, status=200)


class BusinessLogoWriteView(DomainView):
    def post(self, request, business_id):
        from .storage_media import upload_image

        business = business_for(request.user, business_id, {'owner'})
        url = upload_image(request.data, 'business-logos', f'{business.id}/logo',
                           authorization=request.headers.get('Authorization'))
        Business.objects.filter(pk=business.id).update(logo_url=url)
        return Response({'url': url})


class MyAvatarView(DomainView):
    def post(self, request):
        from .storage_media import upload_image

        authorization = request.headers.get('Authorization')
        if not authorization:
            raise PermissionDenied()
        url = upload_image(request.data, 'avatars', f'{request.user.id}/avatar.jpg',
                           authorization=authorization)
        return Response({'url': url})

    def delete(self, request):
        from .storage_media import remove_avatar

        remove_avatar(request.user.id, request.headers.get('Authorization'))
        return Response(status=204)


class MyMembershipsView(DomainView):
    def get(self, request):
        customer = customer_for(request.user)
        rows = BusinessMembership.objects.filter(customer=customer).select_related('business').order_by('business__name','pk')[:100]
        return Response([{'id':str(item.id),'businessId':str(item.business_id),
                          'businessName':item.business.name,'pointsAccumulated':item.points_balance,
                          'businessSlug':item.business.slug,'category':item.business.category,
                          'creditBalanceCents':item.credit_balance_cents,
                          **member_progress(item.points_balance, item.business), 'joinedAt':item.joined_at.isoformat()}
                         for item in rows])


class MerchantMembershipsView(DomainView):
    def get(self, request, business_id):
        business = business_for(request.user,business_id,{'owner','manager'})
        from django.db.models import OuterRef, Subquery, Sum, IntegerField, Value
        from django.db.models.functions import Coalesce
        class Filters(serializers.Serializer):
            q = serializers.CharField(max_length=100, required=False, allow_blank=True)
            tier = serializers.ChoiceField(choices=['Miembro','Frecuente','Distinguido','VIP'], required=False)
            page = serializers.IntegerField(min_value=1, max_value=100000, required=False)
        if set(request.query_params) - {'q','tier','page'} or any(len(values)!=1 for _,values in request.query_params.lists()):
            invalid('Filtros no admitidos.')
        filters = Filters(data=request.query_params)
        filters.is_valid(raise_exception=True)
        f = filters.validated_data
        rows = BusinessMembership.objects.filter(business=business).select_related('customer')
        if f.get('q'):
            rows = rows.filter(customer__full_name__icontains=f['q'])
        thresholds = current_policy(business)['thresholds']
        ranges = dict(zip(LEVELS, zip([0,*thresholds], [*thresholds,None])))
        if f.get('tier'):
            low, high = ranges[f['tier']]
            rows = rows.filter(points_balance__gte=low)
            if high is not None:
                rows = rows.filter(points_balance__lt=high)
        # Only active cards from the selected tenant; no contact data is exported.
        cards = StampCard.objects.filter(business=business,customer_id=OuterRef('customer_id'),active=True).order_by().values('customer_id').annotate(total=Sum('current_stamps')).values('total')
        rows = rows.annotate(stamps=Coalesce(Subquery(cards,output_field=IntegerField()),Value(0))).order_by('customer__full_name','pk')
        paged = 'page' in f
        page = f.get('page',1)
        start = (page-1)*100
        result = [{'id':str(item.id),'customerName':item.customer.full_name,
                   'pointsAccumulated':item.points_balance,**member_progress(item.points_balance,business),
                   'stamps':item.stamps,'status':'member','joinedAt':item.joined_at.isoformat()}
                  for item in rows[start:start+101]]
        if not paged:
            return Response(result[:100])
        return Response({'items':result[:100],'page':page,'hasNext':len(result)>100})


class MyPointsView(DomainView):
    def get(self, request):
        customer = customer_for(request.user)
        members = BusinessMembership.objects.filter(customer=customer).select_related('business').order_by('business_id')[:100]
        events = LoyaltyEvent.objects.filter(customer=customer).order_by('-created_at','id')[:100]
        return Response({'memberships':[{'businessId':str(m.business_id),'pointsAccumulated':m.points_balance,
                       **member_progress(m.points_balance, m.business)} for m in members],
            'events':[{'id':str(e.id),'businessId':str(e.business_id),
                      'type':e.event_type,'pointsDelta':e.points_delta,
                      'createdAt':e.created_at.isoformat()} for e in events]})


class MerchantPointsView(DomainView):
    def post(self, request, business_id):
        # Tenant/role authorization must precede payload parsing and validation.
        # Unauthorized customers receive 403 even if the body is incomplete.
        business = business_for(request.user, business_id, {'owner','manager','cashier'})
        strict(request.data, ['membershipId','pointsAwarded','stampsAdded','stampCardId','reason','purchaseCents','locationId','activityType'])
        class Activity(serializers.Serializer):
            membershipId = serializers.UUIDField()
            pointsAwarded = serializers.IntegerField(min_value=0, max_value=100000, required=False, allow_null=True)
            stampsAdded = serializers.IntegerField(min_value=0, max_value=20, required=False, allow_null=True)
            purchaseCents = serializers.IntegerField(min_value=0, max_value=2147483647, required=False)
            stampCardId = serializers.UUIDField(required=False, allow_null=True)
            locationId = serializers.UUIDField(required=False, allow_null=True)
            activityType = serializers.ChoiceField(choices=['purchase', 'visit'], required=False, default='purchase')
            reason = serializers.CharField(min_length=5, max_length=200, trim_whitespace=True)
        serializer = Activity(data=request.data)
        serializer.is_valid(raise_exception=True)
        key = request.headers.get('Idempotency-Key')
        if not key:
            invalid('Se requiere Idempotency-Key para registrar actividad.')
        value = serializer.validated_data
        staff_location(request.user, business, value.get('locationId'))
        receipt, created = record_confirmed_activity(business=business,
            membership_id=value['membershipId'], actor_id=request.user.id, reference=key,
            points=value.get('pointsAwarded'), stamps=value.get('stampsAdded'),
            card_id=value.get('stampCardId'), reason=value['reason'],
            purchase_cents=value.get('purchaseCents'),
            location_id=value.get('locationId'),
            activity_type=value.get('activityType', 'purchase'))
        return Response(activity_result(receipt), status=201 if created else 200)

    def get(self, request, business_id):
        business = business_for(request.user, business_id, {'owner','manager'})
        rows = ActivityReceipt.objects.filter(business=business)
        account = account_for(request.user)
        if account and business.owner_user_id != request.user.id and account.location_scope:
            rows = rows.filter(location_id__in=account.location_scope)
        rows = rows.order_by('-created_at','id')[:100]
        return Response([{'id': str(row.id), 'membershipCustomerId': str(row.customer_id),
                          'activityType': row.activity_type,
                          'status': row.status,
                          'pointsAwarded': row.points_awarded, 'stampsAwarded': row.stamps_awarded,
                          'ruleVersion': row.rule_version, 'xpAwarded': row.xp_awarded, 'actorId': str(row.actor_id),
                          'reversedBy': str(row.reversed_by) if row.reversed_by else None,
                          'locationSnapshot': row.location_snapshot or None,
                          'reversed': bool(row.reversed_at),
                          'reversedAt': row.reversed_at.isoformat() if row.reversed_at else None,
                          'reversalReason': row.reversal_reason,
                          'createdAt': row.created_at.isoformat()} for row in rows])


class MyMissionsView(DomainView):
    def get(self, request):
        customer = customer_for(request.user)
        qs = (CustomerMission.objects
              .select_related('mission', 'mission__business')
              .filter(customer=customer, mission__mission_scope='basic_mvp')
              .order_by('-updated_at', 'id'))
        business_id = request.query_params.get('businessId')
        if business_id:
            qs = qs.filter(mission__business_id=business_id)
        rows = list(qs[:100])
        completed_cm_ids = set(
            MissionCompletion.objects.filter(customer_mission_id__in=[r.id for r in rows])
            .values_list('customer_mission_id', flat=True)
        )
        return Response([
            {
                'id': str(r.mission_id),
                'missionId': str(r.mission_id),
                'customerMissionId': str(r.id),
                'businessId': str(r.mission.business_id),
                'businessName': r.mission.business.name,
                'businessSlug': r.mission.business.slug,
                'name': r.mission.name,
                'templateCode': r.mission.template_code,
                'missionScope': r.mission.mission_scope,
                'progress': r.progress,
                'goal': r.frozen_goal or r.mission.goal,
                'status': r.status,
                'rewardPoints': r.mission.reward_points,
                'completedAt': r.completed_at.isoformat() if r.completed_at else None,
                'hasCompletion': r.id in completed_cm_ids,
                'onlyConfirmedActivities': True,
            }
            for r in rows
        ])


class StampProgramInput(serializers.Serializer):
    expectedVersion = serializers.IntegerField(min_value=1)
    requiredStamps = serializers.IntegerField(min_value=1, max_value=100)
    rewardName = serializers.CharField(min_length=2, max_length=160)


class BusinessStampProgramView(DomainView):
    def get(self, request, business_id):
        from .domain_services import stamp_program
        business = business_for(request.user, business_id, {'owner', 'manager'})
        return Response(stamp_program(business))

    def put(self, request, business_id):
        from .domain_services import set_stamp_program
        business = business_for(request.user, business_id, {'owner', 'manager'})
        strict(request.data, StampProgramInput().fields)
        form = StampProgramInput(data=request.data)
        form.is_valid(raise_exception=True)
        terms = form.validated_data
        return Response(set_stamp_program(business, request.user.id, terms['expectedVersion'],
                                          terms['requiredStamps'], terms['rewardName']))


class BusinessTierRulesView(DomainView):
    def get(self, request, business_id):
        business = business_for(request.user,business_id,{'owner','manager'})
        return Response({**current_policy(business), 'history': business.local_tier_rules or [current_policy(business)]})

    def put(self, request, business_id):
        business = business_for(request.user,business_id,{'owner','manager'})
        strict(request.data,['expectedVersion','thresholds'])
        if type(request.data.get('expectedVersion')) is not int or not isinstance(request.data.get('thresholds'), list) or any(type(value) is not int for value in request.data['thresholds']):
            invalid('Los umbrales y la versión deben ser enteros.')
        class RuleInput(serializers.Serializer):
            expectedVersion = serializers.IntegerField(min_value=1)
            thresholds = serializers.ListField(child=serializers.IntegerField(min_value=1,max_value=2147483647),min_length=3,max_length=3)
        data = RuleInput(data=request.data)
        data.is_valid(raise_exception=True)
        return Response(set_local_tier_rule(business=business,actor_id=request.user.id,
            expected_version=data.validated_data['expectedVersion'],thresholds=data.validated_data['thresholds']))


class BusinessAwardRulesView(DomainView):
    def get(self, request, business_id):
        business = business_for(request.user, business_id, {'owner','manager','cashier'})
        rule = get_active_award_rule(business)
        return Response({
            'pointsPerPurchase': rule.points_per_purchase,
            'stampsPerPurchase': rule.stamps_per_purchase,
            'stampsEnabled': rule.stamps_enabled,
            'minPurchaseCents': rule.min_purchase_cents,
            'version': rule.version,
            'effectiveFrom': rule.effective_from.isoformat() if rule.effective_from else None,
        })

    def put(self, request, business_id):
        business = business_for(request.user, business_id, {'owner','manager'})
        strict(request.data, ['pointsPerPurchase','stampsPerPurchase','stampsEnabled','minPurchaseCents'])
        class AwardRuleInput(serializers.Serializer):
            pointsPerPurchase = serializers.IntegerField(min_value=0, max_value=100000)
            stampsPerPurchase = serializers.IntegerField(min_value=0, max_value=20)
            stampsEnabled = serializers.BooleanField(default=True)
            minPurchaseCents = serializers.IntegerField(min_value=0, max_value=2147483647, default=0, required=False)
        s = AwardRuleInput(data=request.data)
        s.is_valid(raise_exception=True)
        val = s.validated_data
        rule = set_business_award_rule(
            business=business,
            points_per_purchase=val['pointsPerPurchase'],
            stamps_per_purchase=val['stampsPerPurchase'],
            stamps_enabled=val['stampsEnabled'],
            min_purchase_cents=val.get('minPurchaseCents', 0),
            actor_id=request.user.id
        )
        return Response({
            'ok': True,
            'pointsPerPurchase': rule.points_per_purchase,
            'stampsPerPurchase': rule.stamps_per_purchase,
            'stampsEnabled': rule.stamps_enabled,
            'minPurchaseCents': rule.min_purchase_cents,
            'version': rule.version,
            'effectiveFrom': rule.effective_from.isoformat() if rule.effective_from else None,
        })


class ReverseActivityView(DomainView):
    def post(self, request, business_id, receipt_id):
        business = business_for(request.user, business_id, {'owner','manager'})
        strict(request.data, ['reason'])
        reason = request.data.get('reason', '')
        receipt = get_object_or_404(ActivityReceipt,business=business,pk=receipt_id)
        account = account_for(request.user)
        if account and business.owner_user_id != request.user.id and account.location_scope and str(receipt.location_id) not in account.location_scope:
            raise PermissionDenied('La actividad no pertenece a una sede autorizada.')
        result = reverse_confirmed_activity(business=business, receipt_id=receipt_id, actor_id=request.user.id, reason=reason)
        return Response(result, status=200)


class NoticePreference(serializers.Serializer):
    enabled = serializers.BooleanField()


class MyNoticesView(DomainView):
    def get(self, request):
        from django.db.models import Q
        customer = customer_for(request.user)
        if not customer.in_app_notices:
            return Response({'enabled': False, 'items': []})
        events = LoyaltyEvent.objects.filter(customer=customer).filter(
            Q(event_type='join') |
            Q(event_type='purchase', activityreceipt__status='confirmed') |
            Q(event_type__in=['reward_redeem', 'stamp', 'mission_progress'],
              metadata__has_key='claim_id')
        ).select_related('business').order_by('-created_at', '-id')[:50]
        titles = {'join': 'Te uniste al comercio', 'purchase': 'Actividad confirmada',
                  'reward_redeem': 'Canje aplicado', 'stamp': 'Sello confirmado',
                  'mission_progress': 'Promoción aplicada'}
        return Response({'enabled': True, 'items': [
            {'id': str(event.id), 'title': titles[event.event_type],
             'businessName': event.business.name, 'createdAt': event.created_at.isoformat(),
             'pointsAwarded': max(0, event.points_delta),
             'stampsAwarded': event.metadata.get('stamps_awarded', int(event.event_type == 'stamp'))}
            for event in events
        ]})

    def patch(self, request):
        customer = customer_for(request.user)
        strict(request.data, NoticePreference().fields)
        form = NoticePreference(data=request.data)
        form.is_valid(raise_exception=True)
        customer.in_app_notices = form.validated_data['enabled']
        customer.save(update_fields=['in_app_notices'])
        return Response({'enabled': customer.in_app_notices})


class PushConsentInput(serializers.Serializer):
    token = serializers.RegexField(r'^(?:ExpoPushToken|ExponentPushToken)\[[A-Za-z0-9_-]{8,100}\]$', max_length=128)


class MyPushConsentView(DomainView):
    def get(self, request):
        from .expo_push import is_configured
        customer = customer_for(request.user)
        session_id = getattr(request.user, 'session_id', None)
        enabled = bool(session_id and PushSubscription.objects.filter(customer=customer, session_id=session_id).exists())
        return Response({'enabled': enabled, 'available': is_configured()})

    def post(self, request):
        from rest_framework.exceptions import APIException
        from .expo_push import is_configured
        from .push_services import register_device
        customer = customer_for(request.user)
        if not is_configured():
            problem = APIException('Los avisos push no están disponibles por ahora.')
            problem.status_code = 503
            raise problem
        if not getattr(request.user, 'session_id', None):
            invalid('Inicia sesión de nuevo para activar los avisos push.')
        strict(request.data, PushConsentInput().fields)
        form = PushConsentInput(data=request.data)
        form.is_valid(raise_exception=True)
        register_device(customer, request.user, form.validated_data['token'])
        return Response({'enabled': True})

    def delete(self, request):
        customer = customer_for(request.user)
        strict(request.data, [])
        session_id = getattr(request.user, 'session_id', None)
        if session_id:
            PushSubscription.objects.filter(customer=customer, session_id=session_id).delete()
        return Response(status=204)


class MyStampCardsView(DomainView):
    def get(self, request):
        customer = customer_for(request.user)
        cards = StampCard.objects.filter(customer=customer).order_by('business_id','pk')[:100]
        return Response([{'id':str(card.id),'businessId':str(card.business_id),
            'rewardName':card.reward_name,'currentStamps':card.current_stamps,
            'requiredStamps':card.required_stamps,'active':card.active,
            'completedCycles':StampCompletion.objects.filter(card=card).count()} for card in cards])


class MerchantStampCardsView(DomainView):
    def get(self, request, business_id):
        business = business_for(request.user,business_id,{'owner','manager'})
        cards = StampCard.objects.filter(business=business).order_by('customer_id','id')[:100]
        return Response([{'id':str(card.id),'customerId':str(card.customer_id),
            'rewardName':card.reward_name,'currentStamps':card.current_stamps,
            'requiredStamps':card.required_stamps,'active':card.active} for card in cards])

    def post(self, request, business_id):
        business=business_for(request.user,business_id,{'owner','manager'})
        strict(request.data,['membershipId','rewardName','requiredStamps'])
        class StampData(serializers.Serializer):
            membershipId=serializers.UUIDField()
            rewardName=serializers.CharField(max_length=160,min_length=2,trim_whitespace=True)
            requiredStamps=serializers.IntegerField(min_value=1,max_value=100)
        value=StampData(data=request.data)
        value.is_valid(raise_exception=True)
        with transaction.atomic():
            membership=get_object_or_404(BusinessMembership.objects.select_for_update(),
                pk=value.validated_data['membershipId'],business=business)
            card, created = StampCard.objects.get_or_create(business=business,
                customer_id=membership.customer_id,reward_name=value.validated_data['rewardName'],
                defaults={'required_stamps':value.validated_data['requiredStamps']})
            if not created and card.required_stamps != value.validated_data['requiredStamps']:
                invalid('Ya existe esta tarjeta con un objetivo diferente.')
            if created:
                audit_success(request.user.id,business.id)
        return Response({'id':str(card.id),'requiredStamps':card.required_stamps},
                        status=201 if created else 200)


class IdentityIssueView(DomainView):
    throttle_classes = [PrincipalScopedThrottle]
    throttle_scope = 'loyloop_identity'

    def post(self, request):
        strict(request.data,['businessId'])
        class Selector(serializers.Serializer):
            businessId=serializers.UUIDField()
        value=Selector(data=request.data)
        value.is_valid(raise_exception=True)
        customer=customer_for(request.user)
        business=get_object_or_404(Business,pk=value.validated_data['businessId'])
        return Response(issue_identification(business=business, customer=customer),status=201)


class IdentityVerifyView(DomainView):
    throttle_classes = [PrincipalScopedThrottle]
    throttle_scope = 'loyloop_identity'

    def post(self, request, business_id):
        business=business_for(request.user,business_id,{'owner','manager','cashier'})
        strict(request.data,['code','locationId'])
        staff_location(request.user,business,request.data.get('locationId'))
        return Response(consume_identification(business=business,
                                               operator_id=request.user.id,
                                               submitted_code=request.data.get('code')))


PLAN_CODES=('STARTER','GROWTH','PRO')


class PlanCatalogView(DomainView):
    def get(self, request):
        return Response(catalog())


class BusinessPlanView(DomainView):
    def get(self,request,business_id):
        if not PlatformBusinessApprover.objects.filter(user_id=request.user.id).exists():
            business_for(request.user,business_id,{'owner','manager'})
        else:
            approver(request.user)
            get_object_or_404(Business,pk=business_id)
        plan=BusinessPlanAssignment.objects.filter(business_id=business_id).first()
        return Response({'businessId':str(business_id),'planCode':plan.plan_code if plan else None,
                         'status':plan.status if plan else 'unassigned'})

    def put(self,request,business_id):
        approver(request.user)
        business=get_object_or_404(Business,pk=business_id)
        strict(request.data,['planCode','status'])
        class PlanData(serializers.Serializer):
            planCode=serializers.ChoiceField(choices=PLAN_CODES)
            status=serializers.ChoiceField(choices=('trial','active','suspended','cancelled'))
        value=PlanData(data=request.data)
        value.is_valid(raise_exception=True)
        with transaction.atomic():
            Business.objects.select_for_update().get(pk=business.pk)
            plan = BusinessPlanAssignment.objects.filter(business=business).first()
            created = plan is None
            if created:
                plan = BusinessPlanAssignment(business=business)
            if created or (plan.plan_code, plan.status) != (value.validated_data['planCode'], value.validated_data['status']):
                now = timezone.now()
                plan.change_history = [*(plan.change_history or []), {'previousPlan': None if created else plan.plan_code, 'previousStatus': None if created else plan.status, 'planCode': value.validated_data['planCode'], 'status': value.validated_data['status'], 'actorId': str(request.user.id), 'at': now.isoformat()}]
                plan.plan_code = value.validated_data['planCode']
                plan.status = value.validated_data['status']
                plan.updated_by = request.user.id
                plan.updated_at = now
                plan.save()
                audit_success(request.user.id,business.id)
        return Response({'businessId':str(business.id),'planCode':plan.plan_code,
                         'status':plan.status},status=201 if created else 200)


class PlatformOverviewView(DomainView):
    def get(self,request):
        approver(request.user)
        return Response({'businessCount':Business.objects.count(),
                         'membershipCount':BusinessMembership.objects.count(),
                         'planAssignmentCount':BusinessPlanAssignment.objects.count(),
                         'activityReceiptCount':ActivityReceipt.objects.count()})
