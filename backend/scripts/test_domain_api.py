"""LL domain API integration, isolated PostgreSQL ONLY; all values are fake.

Run with LL235_ISOLATED_DATABASE=yes and the loopback postgres_ci profile.
Do NOT use Supabase or production credentials to run this script.
"""
import os
from pathlib import Path
import secrets
import sys
from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
os.environ['DJANGO_SETTINGS_MODULE'] = 'config.settings.postgres_ci'
os.environ.setdefault('DJANGO_SECRET_KEY', secrets.token_urlsafe(64))

import django
django.setup()
from django.core.management import call_command
from django.db import connection, connections
from rest_framework.test import APIClient as DRFClient
from config.authentication import Principal
from loyalty.models import (ActivityReceipt, AppUser, Business, BusinessLocation,
    BusinessMembership, BusinessPlanAssignment, Campaign, CampaignRedemption, ClaimRequest,
    CustomerIdentity, CustomerProfile, IdentityChallenge, LoyaltyEvent, Mission,
    PlatformBusinessApprover, Reward, StampCard, StampCompletion, RewardRedemption,
    BusinessAwardRule)

assert connection.settings_dict['NAME'] == 'loyloop_ll235'
assert connection.settings_dict['HOST'] == '127.0.0.1'
assert os.environ.get('LL235_ISOLATED_DATABASE') == 'yes'


class Client(DRFClient):
    def generic(self, *args, **kwargs):
        with connection.cursor() as cursor:
            cursor.execute('SET ROLE loyloop_backend')
        try:
            return super().generic(*args, **kwargs)
        finally:
            with connection.cursor() as cursor:
                cursor.execute('RESET ROLE')


def main():
    with connection.cursor() as cursor:
        cursor.execute('CREATE SCHEMA storage')
        cursor.execute('CREATE TABLE storage.buckets (id text PRIMARY KEY, name text, public boolean, file_size_limit integer, allowed_mime_types text[])')
        cursor.execute('CREATE TABLE storage.objects (bucket_id text, name text)')
        cursor.execute('ALTER TABLE storage.objects ENABLE ROW LEVEL SECURITY')
        cursor.execute('GRANT USAGE ON SCHEMA storage TO authenticated')
        cursor.execute('GRANT SELECT, INSERT, UPDATE ON storage.objects TO authenticated')
        cursor.execute("CREATE OR REPLACE FUNCTION auth.jwt() RETURNS jsonb LANGUAGE sql AS $$ SELECT coalesce(nullif(current_setting('request.jwt.claims',true),''),'{}')::jsonb $$")
    call_command('migrate', verbosity=0, interactive=False)
    call_command('makemigrations', 'loyalty', check=True, dry_run=True, verbosity=0)
    from loyalty.management.commands.provision_backend_role import grant_runtime_access
    with connection.cursor() as cursor:
        cursor.execute("SELECT 1 FROM pg_roles WHERE rolname='loyloop_backend'")
        if cursor.fetchone() is None:
            cursor.execute('CREATE ROLE loyloop_backend NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT NOBYPASSRLS')
        grant_runtime_access(cursor)
        for role in ('anon','authenticated'):
            cursor.execute('SELECT 1 FROM pg_roles WHERE rolname=%s',[role])
            if cursor.fetchone() is None:
                cursor.execute('CREATE ROLE '+role+' NOLOGIN')
        for table in ('activity_receipts','identity_challenges','stamp_completions','business_plan_assignments','reward_redemptions','business_award_rules','business_locations'):
            cursor.execute('SELECT has_table_privilege(%s,%s,%s)', ['authenticated','public.'+table,'INSERT'])
            assert cursor.fetchone()[0] is False
            cursor.execute('SELECT has_table_privilege(%s,%s,%s)', ['loyloop_backend','public.'+table,'INSERT'])
            assert cursor.fetchone()[0] is True

    actors={name:Principal(uuid4(),name+'@example.invalid',name.title()) for name in ('owner','cashier','other','customer')}
    with connection.cursor() as cursor:
        for principal in actors.values():
            cursor.execute('INSERT INTO auth.users(id) VALUES(%s)',[principal.id])
    business=Business.objects.create(slug='domain-fixture',name='Fixture',category='Test',owner_user_id=actors['owner'].id)
    other=Business.objects.create(slug='domain-other',name='Other',category='Test',owner_user_id=actors['other'].id)

    # LL-97: separate database connections share the same atomic quota.
    from loyalty.rate_windows import take_slot
    from time import time
    minute = int(time()) // 60 * 60
    bucket = uuid4().hex
    def independent_slot(_):
        try:
            with connection.cursor() as cursor:
                cursor.execute('SET ROLE loyloop_backend')
            return take_slot(connection, bucket, minute, minute + 60, 3)
        finally:
            with connection.cursor() as cursor:
                cursor.execute('RESET ROLE')
            connections.close_all()

    with ThreadPoolExecutor(max_workers=4) as pool:
        assert sum(pool.map(independent_slot, range(12))) == 3
    with connection.cursor() as cursor:
        for role in ('anon', 'authenticated'):
            for table in ('api_rate_windows', 'push_subscriptions', 'push_deliveries', 'closed_account_activity'):
                cursor.execute('SELECT has_table_privilege(%s,%s,%s)', [role, 'public.' + table, 'SELECT'])
                assert cursor.fetchone() == (False,)
    # LL-27: administrative changes require platform MFA and audit every effective transition.
    from loyalty.models import SecurityAuditEvent
    admin = Principal(actors['other'].id, actors['other'].email, 'Platform', aal='aal2')
    PlatformBusinessApprover.objects.create(user_id=admin.id)
    operator = Client(HTTP_HOST='localhost')
    operator.force_authenticate(actors['owner'])
    assert operator.get('/api/v1/platform/records/?kind=business').status_code == 403
    operator.force_authenticate(actors['other'])
    assert operator.get('/api/v1/platform/records/?kind=business').status_code == 403
    operator.force_authenticate(admin)
    path = f'/api/v1/platform/records/business/{business.id}/'
    assert operator.get('/api/v1/platform/records/?kind=business&q=Fixture').data[0]['id'] == str(business.id)
    assert operator.patch(path, {'active':False}, format='json').status_code == 400
    assert operator.patch(path, {'active':False,'reason':'security'}, format='json').status_code == 200
    assert operator.patch(path, {'active':False,'reason':'security'}, format='json').status_code == 200
    assert SecurityAuditEvent.objects.filter(event='platform_business_access',tenant_id=business.id).count() == 1
    assert Client(HTTP_HOST='localhost').get('/api/discovery/domain-fixture/').status_code == 404
    assert operator.patch(path, {'active':True,'reason':'resolved'}, format='json').status_code == 200
    assert Client(HTTP_HOST='localhost').get('/api/discovery/domain-fixture/').status_code == 200
    PlatformBusinessApprover.objects.filter(user_id=admin.id).delete()

    # LL-118: a location QR is issued by authorized staff and preserves the original site once.
    join_site = BusinessLocation.objects.create(business=business,name='Entrada',address='Calle de prueba')
    operator.force_authenticate(actors['owner'])
    qr_route = f'/api/v1/businesses/{business.id}/membership-qr/'
    qr = operator.post(qr_route, {'locationId':str(join_site.id)}, format='json')
    assert qr.status_code == 200, qr.data
    assert qr.data['slug'] == business.slug
    # Distinct malformed issuance attempts count, while a different principal retains its quota.
    from django.core.cache import cache
    from unittest.mock import patch
    from loyalty.throttles import PrincipalScopedThrottle
    cache.clear()
    operator.force_authenticate(actors['customer'])
    with patch.dict(PrincipalScopedThrottle.THROTTLE_RATES, {'loyloop_claim_issue':'2/min'}):
        for _ in range(2):
            assert operator.post('/api/v1/claims/', {}, format='json').status_code == 400
        limited = operator.post('/api/v1/claims/', {}, format='json')
        assert limited.status_code == 429 and limited['Retry-After']
        operator.force_authenticate(actors['other'])
        assert operator.post('/api/v1/claims/', {}, format='json').status_code == 400
    cache.clear()

    operator.force_authenticate(actors['customer'])
    assert operator.post(qr_route, {'locationId':str(join_site.id)}, format='json').status_code == 403
    assert operator.post(f'/api/v1/memberships/{other.id}/', {'joinCode':qr.data['joinCode']}, format='json').status_code == 400
    assert operator.post(f'/api/v1/memberships/{business.id}/', {'joinCode':qr.data['joinCode'] + 'x'}, format='json').status_code == 400

    # Storage RLS applies owner identity and MFA to exact scoped object paths.
    from django.db import transaction
    with transaction.atomic(), connection.cursor() as cursor:
        cursor.execute('SET LOCAL ROLE authenticated')
        cursor.execute("SELECT set_config('request.jwt.claim.sub',%s,true)", [str(actors['owner'].id)])
        cursor.execute('INSERT INTO storage.objects(bucket_id,name) VALUES (%s,%s)', ['business-logos', f'{business.id}/logo'])
        cursor.execute('SELECT public.loyloop_can_write_business_logo(%s)', [f'{other.id}/logo'])
        assert cursor.fetchone() == (False,)
    with transaction.atomic(), connection.cursor() as cursor:
        cursor.execute('UPDATE businesses SET mfa_required=TRUE WHERE id=%s', [business.id])
        cursor.execute('SET LOCAL ROLE authenticated')
        cursor.execute("SELECT set_config('request.jwt.claim.sub',%s,true)", [str(actors['owner'].id)])
        cursor.execute('SELECT public.loyloop_can_write_business_logo(%s)', [f'{business.id}/logo'])
        assert cursor.fetchone() == (False,)
        cursor.execute("SELECT set_config('request.jwt.claims','{\"aal\":\"aal2\"}',true)")
        cursor.execute('SELECT public.loyloop_can_write_business_logo(%s)', [f'{business.id}/logo'])
        assert cursor.fetchone() == (True,)
        transaction.set_rollback(True)
    for role in ('owner','cashier'):
        AppUser.objects.create(auth_user_id=actors[role].id,email=actors[role].email,
            full_name=role.title(),account_type='business',business=business,business_role=role,active=True)
    customer=CustomerProfile.objects.create(full_name='Customer',email=actors['customer'].email)
    CustomerIdentity.objects.create(auth_user_id=actors['customer'].id,customer=customer)
    AppUser.objects.create(auth_user_id=actors['customer'].id,email=actors['customer'].email,
        full_name='Customer',account_type='customer',customer=customer,active=True)
    membership=BusinessMembership.objects.create(business=business,customer=customer,points_balance=180)
    visitor = Principal(uuid4(), 'qr-visitor@example.invalid', 'QR Visitor', session_id=uuid4())
    with connection.cursor() as cursor:
        cursor.execute('INSERT INTO auth.users(id) VALUES(%s)',[visitor.id])
    operator.force_authenticate(visitor)
    from loyalty.models import PushDelivery, PushSubscription
    from loyalty.push_services import step
    from loyalty.expo_push import SEND_URL, RECEIPTS_URL
    from django.utils import timezone as delivery_clock

    push_route = '/api/v1/me/notices/push/'
    with patch.dict(os.environ, {'LOYLOOP_EXPO_PUSH_ACCESS_TOKEN': ''}):
        assert operator.get(push_route).data == {'enabled': False, 'available': False}
        assert operator.post(push_route, {'token': 'invalid'}, format='json').status_code == 503
    with patch.dict(os.environ, {'LOYLOOP_EXPO_PUSH_ACCESS_TOKEN': 'isolated-provider-not-used'}):
        assert operator.get(push_route).data == {'enabled': False, 'available': True}
        assert operator.post(push_route, {'token': 'invalid'}, format='json').status_code == 400
        subscription = {'token': 'ExpoPushToken[test_device_not_real]'}
        assert operator.post(push_route, subscription, format='json').data == {'enabled': True}
        assert operator.post(push_route, subscription, format='json').data == {'enabled': True}
    join_route = f'/api/v1/memberships/{business.id}/'
    assert operator.post(join_route, {'joinCode':qr.data['joinCode']}, format='json').status_code == 201
    assert operator.post(join_route, {'joinCode':qr.data['joinCode']}, format='json').status_code == 200
    visitor_customer = CustomerIdentity.objects.get(auth_user_id=visitor.id).customer
    assert LoyaltyEvent.objects.get(customer=visitor_customer,event_type='join').metadata['location']['id'] == str(join_site.id)
    inbox = '/api/v1/me/notices/'
    items = operator.get(inbox).data['items']
    assert len(items) == 1 and items[0]['title'] == 'Te uniste al comercio'
    assert operator.patch(inbox, {'enabled':False}, format='json').status_code == 200
    assert operator.get(inbox).data == {'enabled':False,'items':[]}
    assert operator.patch(inbox, {'enabled':True}, format='json').status_code == 200
    assert operator.get(inbox).data['items'] == items
    push_delivery = PushDelivery.objects.get(subscription__customer=visitor_customer)
    deliveries = []
    def provider(url, payload):
        deliveries.append(url)
        if url == SEND_URL:
            assert payload['body'] == 'Tienes una novedad en la app.'
            assert set(payload) == {'to', 'title', 'body', 'channelId', 'ttl'}
            return {'data': {'status': 'ok', 'id': 'mock-receipt'}}
        assert url == RECEIPTS_URL and payload == {'ids': ['mock-receipt']}
        return {'data': {'mock-receipt': {'status': 'ok'}}}
    assert step(provider) and not step(provider)
    PushDelivery.objects.filter(pk=push_delivery.pk).update(available_at=delivery_clock.now())
    assert step(provider) and not step(provider)
    push_delivery.refresh_from_db()
    assert deliveries == [SEND_URL, RECEIPTS_URL] and push_delivery.status == 'delivered'
    assert operator.delete(push_route).status_code == 204
    assert not PushSubscription.objects.filter(customer=visitor_customer).exists()
    assert not PushDelivery.objects.filter(pk=push_delivery.pk).exists()
    assert operator.get(inbox).data['items'] == items
    visitor_customer.delete()
    card=StampCard.objects.create(business=business,customer=customer,reward_name='Cafe gratis con 10 sellos',required_stamps=3)
    client=Client(HTTP_HOST='localhost')

    # No auth; no supplied user/tenant ID may widen a query.
    assert client.get('/api/v1/me/profile/').status_code == 401
    client.force_authenticate(actors['customer'])
    assert client.get('/api/v1/me/profile/').status_code == 200
    assert client.patch('/api/v1/me/profile/',{'email':'forged@example.invalid'},format='json').status_code == 400
    assert client.get('/api/v1/me/memberships/?customerId='+str(uuid4())).data[0]['id'] == str(membership.id)
    assert client.get('/api/v1/me/points/').status_code == 200
    assert client.get('/api/v1/me/stamps/').status_code == 200
    assert client.post(f'/api/v1/businesses/{business.id}/activities/',{},format='json').status_code == 403
    # A malformed payload must not mask missing tenant/role permissions.
    assert client.post(f'/api/v1/businesses/{business.id}/stamps/',{},format='json').status_code == 403
    assert client.post(f'/api/v1/businesses/{business.id}/identify/',{},format='json').status_code == 403
    assert client.post(f'/api/v1/businesses/{business.id}/validate-claim/',{},format='json').status_code == 403

    # LL-17/LL-125: real tenant-scoped list, progress at boundaries and minimal export fields.
    list_url = f'/api/v1/businesses/{business.id}/memberships/'
    for who in ('customer','cashier','other'):
        client.force_authenticate(actors[who])
        assert client.get(list_url+'?page=1').status_code == 403
    client.force_authenticate(actors['owner'])
    listing = client.get(list_url+'?q=Customer&tier=Frecuente&page=1')
    assert listing.status_code == 200, listing.data
    assert listing.data['page'] == 1 and listing.data['hasNext'] is False
    assert len(listing.data['items']) == 1
    entry = listing.data['items'][0]
    assert entry['id'] == str(membership.id) and entry['pointsAccumulated'] == 180
    assert entry['tier'] == 'Frecuente' and entry['stamps'] == 0
    assert 'email' not in entry and 'phone' not in entry
    assert client.get(list_url+'?q=unknown&page=1').data['items'] == []
    assert client.get(list_url+'?page=0').status_code == 400
    assert client.get(list_url+'?page=1&page=2').status_code == 400
    # Update another tenant's policy; never change this fixture's points or tier rules.
    other_policy = f'/api/v1/businesses/{other.id}/tier-rules/'
    assert client.put(other_policy,{'expectedVersion':1,'thresholds':[50,150,300]},format='json').status_code == 403
    client.force_authenticate(actors['other'])
    assert client.get(other_policy).data['version'] == 1
    assert client.put(other_policy,{'expectedVersion':1,'thresholds':[50,50,300]},format='json').status_code == 400
    updated = client.put(other_policy,{'expectedVersion':1,'thresholds':[50,150,300]},format='json')
    assert updated.status_code == 200 and updated.data['version'] == 2, updated.data
    assert client.put(other_policy,{'expectedVersion':1,'thresholds':[100,250,500]},format='json').status_code == 409
    assert len(client.get(other_policy).data['history']) == 2
    client.force_authenticate(actors['owner'])
    assert client.get(f'/api/v1/businesses/{business.id}/tier-rules/').data['thresholds'] == [100,250,500]
    # LL-119: duplicate join returns the existing membership, without another join event.
    client.force_authenticate(actors['customer'])
    before_join = LoyaltyEvent.objects.filter(business=business,customer=customer,event_type='join').count()
    join_url=f'/api/v1/memberships/{business.id}/'
    assert client.post(join_url,{},format='json').status_code == 200
    assert client.post(join_url,{},format='json').data['id'] == str(membership.id)
    assert LoyaltyEvent.objects.filter(business=business,customer=customer,event_type='join').count() == before_join
    # LL-21: non-member cannot issue identity for an unrelated merchant.
    assert client.post('/api/v1/identity/issue/',{'businessId':str(other.id)},format='json').status_code == 404

    biz_url = f'/api/v1/businesses/{business.id}/'
    assert client.get(biz_url).status_code == 200
    public_business = client.get(biz_url).data
    assert public_business['name'] == business.name
    assert 'vip_purchase_threshold' not in public_business and 'status' not in public_business
    assert client.patch(biz_url, {'name': 'Hacked'}, format='json').status_code == 403
    client.force_authenticate(actors['cashier'])
    assert client.patch(biz_url, {'name': 'Hacked'}, format='json').status_code == 403
    client.force_authenticate(actors['owner'])
    patch_res = client.patch(biz_url, {
        'name': 'Updated Business Name',
        'category': 'Restaurante',
        'address': 'Calle 100 #15-20, Bogota',
        'city': 'Bogota',
        'description': 'Programa oficial de fidelizacion',
        'locations': [
            {'name': 'Sede Norte', 'address': 'Calle 98', 'city': 'Bogota'},
            {'name': 'Sede cerrada', 'address': 'Calle 23', 'active': False},
        ]
    }, format='json')
    assert patch_res.status_code == 200, patch_res.data
    assert patch_res.data['name'] == 'Updated Business Name'
    saved_location = next(row for row in patch_res.data['locations'] if row['active'])
    assert saved_location['name'] == 'Sede Norte'
    discovery = client.get(f'/api/discovery/{business.slug}/')
    assert discovery.status_code == 200, discovery.data
    assert [location['name'] for location in discovery.data['business']['sedes']] == [
        'Sede principal', 'Sede Norte']
    repeated = client.patch(biz_url, {'locations': [
        {'name': 'Sede Norte', 'address': 'Calle 98', 'city': 'Bogota'}]}, format='json')
    assert repeated.status_code == 200, repeated.data
    norte_after = next(row for row in repeated.data['locations'] if row['name'] == 'Sede Norte')
    cerrada_after = next(row for row in repeated.data['locations'] if row['name'] == 'Sede cerrada')
    assert norte_after['id'] == saved_location['id'] and norte_after['active'] is True
    assert cerrada_after['active'] is False
    assert 'vip_purchase_threshold' in client.get(biz_url).data
    client.force_authenticate(actors['other'])
    foreign_business = client.get(biz_url).data
    assert 'vip_purchase_threshold' not in foreign_business
    assert all(location['active'] for location in foreign_business['locations'])
    client.force_authenticate(actors['owner'])
    assert patch_res.data['address'] == 'Calle 100 #15-20, Bogota'
    business.refresh_from_db()
    assert business.name == 'Updated Business Name'
    assert business.address == 'Calle 100 #15-20, Bogota'
    assert client.patch(biz_url, {'name': '   '}, format='json').status_code == 400

    activity_url=f'/api/v1/businesses/{business.id}/activities/'
    data={'membershipId':str(membership.id),'pointsAwarded':7,'stampsAdded':1,
          'stampCardId':str(card.id),'reason':'Confirmed POS purchase'}
    client.force_authenticate(actors['other'])
    assert client.post(activity_url,data,format='json',HTTP_IDEMPOTENCY_KEY='receipt-test-001').status_code == 403
    client.force_authenticate(actors['cashier'])
    assert client.post(activity_url,data,format='json').status_code == 400
    first=client.post(activity_url,data,format='json',HTTP_IDEMPOTENCY_KEY='receipt-test-001')
    assert first.status_code == 201,first.data
    replay=client.post(activity_url,data,format='json',HTTP_IDEMPOTENCY_KEY='receipt-test-001')
    assert replay.status_code == 200,replay.data
    assert replay.data['eventId'] == first.data['eventId']
    altered={**data,'pointsAwarded':999}
    assert client.post(activity_url,altered,format='json',HTTP_IDEMPOTENCY_KEY='receipt-test-001').status_code == 409
    membership.refresh_from_db();card.refresh_from_db()
    assert membership.points_balance == 187 and card.current_stamps == 1

    # Same reference from 8 independent workers must be applied exactly once.
    def duplicate(_):
        try:
            worker=Client(HTTP_HOST='localhost')
            worker.force_authenticate(actors['cashier'])
            return worker.post(activity_url,data,format='json',
                               HTTP_IDEMPOTENCY_KEY='receipt-test-002').status_code
        finally:
            connections['default'].close()
    with ThreadPoolExecutor(max_workers=8) as pool:
        statuses=list(pool.map(duplicate,range(8)))
    assert statuses.count(201)==1 and statuses.count(200)==7,statuses
    membership.refresh_from_db();card.refresh_from_db()
    assert membership.points_balance==194 and card.current_stamps==2
    assert ActivityReceipt.objects.filter(business=business).count()==2
    assert LoyaltyEvent.objects.filter(business=business,customer=customer,event_type='purchase').count()==2

    client.force_authenticate(actors['owner'])
    program_route = f'/api/v1/businesses/{business.id}/stamp-program/'
    assert client.put(program_route,{'expectedVersion':1,'requiredStamps':4,'rewardName':'Premio de prueba'},format='json').status_code == 200
    assert client.put(program_route,{'expectedVersion':1,'requiredStamps':4,'rewardName':'Premio de prueba'},format='json').status_code == 409
    card.refresh_from_db()
    assert card.required_stamps == 3

    # Third stamp and a redemption: exactly one completed cycle, no points spent.
    assert client.post(activity_url,{**data,'pointsAwarded':1},format='json',
                       HTTP_IDEMPOTENCY_KEY='receipt-test-003').status_code==201
    membership.refresh_from_db();assert membership.points_balance==195
    client.force_authenticate(actors['customer'])
    claim=client.post('/api/v1/claims/',{'actionType':'stamp_redeem',
        'businessSlug':'domain-fixture','payload':{}},format='json',HTTP_IDEMPOTENCY_KEY='claim-test-001')
    assert claim.status_code==201,claim.data
    assert claim.data['manualCode'].isdigit() and len(claim.data['manualCode'])==16
    repeat=client.post('/api/v1/claims/',{'actionType':'stamp_redeem',
        'businessSlug':'domain-fixture','payload':{}},format='json',HTTP_IDEMPOTENCY_KEY='claim-test-001')
    assert repeat.status_code==200 and repeat.data['code']==claim.data['code']
    assert repeat.data['manualCode'] == claim.data['manualCode']
    grouped_code = ' '.join(claim.data['manualCode'][i:i+4] for i in range(0, 16, 4))
    assert client.post('/api/v1/claims/',{'actionType':'stamp_add',
        'businessSlug':'domain-fixture','payload':{}},format='json',HTTP_IDEMPOTENCY_KEY='claim-test-001').status_code==409
    client.force_authenticate(actors['cashier'])
    route=f'/api/v1/businesses/{business.id}/validate-claim/'
    preview_route=f'/api/v1/businesses/{business.id}/claims/preview/'
    preview=client.post(preview_route,{'code':grouped_code},format='json')
    assert preview.status_code==200,preview.data
    assert preview.data['customerName']=='Customer' and preview.data['canConfirm'] is True
    membership.refresh_from_db();card.refresh_from_db()
    assert membership.points_balance==195 and card.current_stamps==card.required_stamps
    client.force_authenticate(actors['customer'])
    assert client.post(preview_route,{'code':claim.data['manualCode']},format='json').status_code==403
    client.force_authenticate(actors['cashier'])
    assert client.post(route,{'code':grouped_code},format='json').status_code==200
    assert client.post(route,{'code':claim.data['code']},format='json').status_code==409
    assert client.post(preview_route,{'code':claim.data['manualCode']},format='json').status_code==409
    membership.refresh_from_db();card.refresh_from_db()
    assert membership.points_balance==195 and card.current_stamps==0
    completed = StampCompletion.objects.get(card=card)
    assert completed.program_snapshot['requiredStamps'] == 3 and card.required_stamps == 4
    assert card.program_snapshot['rewardName'] == 'Premio de prueba'
    Business.objects.filter(pk=business.pk).update(stamp_program_rules=[])
    StampCard.objects.filter(pk=card.pk).update(program_snapshot={}, required_stamps=3)
    client.force_authenticate(actors['customer'])
    fresh = client.post('/api/v1/claims/', {'actionType':'stamp_add', 'businessSlug':business.slug, 'payload':{}},
                        format='json', HTTP_IDEMPOTENCY_KEY='claim-preview-no-card')
    assert fresh.status_code == 201, fresh.data
    original_name = card.reward_name
    card.reward_name = 'Fixture card outside preview'; card.save(update_fields=['reward_name'])
    client.force_authenticate(actors['cashier'])
    count = StampCard.objects.count()
    first_preview = client.post(preview_route, {'code':fresh.data['manualCode']}, format='json')
    assert first_preview.status_code == 200 and StampCard.objects.count() == count, first_preview.data
    card.reward_name = original_name; card.save(update_fields=['reward_name'])


    # Capacity is rechecked while the reward row is locked; no local points spent.
    reward=Reward.objects.create(business=business,name='Free item',type='product',
                                 audience_segment='active',points_required=100,
                                 redemption_limit=1)
    client.force_authenticate(actors['customer'])
    benefit_payload={'actionType':'discount_redeem','businessSlug':'domain-fixture',
                     'payload':{'rewardId':str(reward.id)}}
    benefit=client.post('/api/v1/claims/',benefit_payload,format='json',
                        HTTP_IDEMPOTENCY_KEY='reward-test-001')
    assert benefit.status_code==201,benefit.data
    client.force_authenticate(actors['cashier'])
    assert client.post(route,{'code':benefit.data['code']},format='json').status_code==200
    assert client.post(route,{'code':benefit.data['code']},format='json').status_code==409
    assert RewardRedemption.objects.filter(reward=reward).count()==1
    membership.refresh_from_db();assert membership.points_balance==195
    client.force_authenticate(actors['customer'])
    assert client.post('/api/v1/claims/',benefit_payload,format='json',
                       HTTP_IDEMPOTENCY_KEY='reward-test-002').status_code==400
    assert client.post('/api/v1/claims/',benefit_payload,format='json',
                       HTTP_IDEMPOTENCY_KEY='reward-test-001').status_code==200

    # Two customers issue claims before a one-unit campaign is redeemed.
    # The locked campaign row ensures only one confirmation consumes capacity.
    follower=Principal(uuid4(),'follower@example.invalid','Follower')
    with connection.cursor() as cursor:
        cursor.execute('INSERT INTO auth.users(id) VALUES(%s)',[follower.id])
    follower_profile=CustomerProfile.objects.create(full_name='Follower',email=follower.email)
    CustomerIdentity.objects.create(auth_user_id=follower.id,customer=follower_profile)
    AppUser.objects.create(auth_user_id=follower.id,email=follower.email,full_name='Follower',
                           account_type='customer',customer=follower_profile,active=True)
    BusinessMembership.objects.create(business=business,customer=follower_profile)
    # Segment must be active for this explicit campaign fixture.
    LoyaltyEvent.objects.create(business=business,customer=follower_profile,event_type='purchase',points_delta=0)
    campaign=Campaign.objects.create(business=business,name='One unit',type='discount_redeem',
        audience_segment='active',discount_percent=5,redemption_limit=1)
    inputs={'actionType':'discount_redeem','businessSlug':business.slug,
            'payload':{'campaignId':str(campaign.id)}}
    client.force_authenticate(actors['customer'])
    c1=client.post('/api/v1/claims/',inputs,format='json',HTTP_IDEMPOTENCY_KEY='campaign-one-001')
    client.force_authenticate(follower)
    c2=client.post('/api/v1/claims/',inputs,format='json',HTTP_IDEMPOTENCY_KEY='campaign-two-001')
    assert c1.status_code==201 and c2.status_code==201,(c1.data,c2.data)
    def redeem_campaign(code):
        try:
            worker=Client(HTTP_HOST='localhost')
            worker.force_authenticate(actors['cashier'])
            return worker.post(route,{'code':code},format='json').status_code
        finally:
            connections['default'].close()
    with ThreadPoolExecutor(max_workers=2) as pool:
        campaign_status=list(pool.map(redeem_campaign,[c1.data['code'],c2.data['code']]))
    assert sorted(campaign_status)==[200,400],campaign_status
    assert CampaignRedemption.objects.filter(campaign=campaign).count()==1
    membership.refresh_from_db();assert membership.points_balance==195

    # Different business cannot validate an existing claim or identify customer.
    client.force_authenticate(actors['customer'])
    ticket=client.post('/api/v1/identity/issue/',{'businessId':str(business.id)},format='json')
    assert ticket.status_code==201,ticket.data
    assert ticket.data['token'] not in str(list(IdentityChallenge.objects.values('token_hash')))
    client.force_authenticate(actors['other'])
    assert client.post(f'/api/v1/businesses/{other.id}/identify/',
                       {'code':ticket.data['token']},format='json').status_code==404
    client.force_authenticate(actors['cashier'])
    verify=client.post(f'/api/v1/businesses/{business.id}/identify/',
                       {'code':ticket.data['manualCode']},format='json')
    assert verify.status_code==200,verify.data
    assert verify.data['membershipId']==str(membership.id)
    assert client.post(f'/api/v1/businesses/{business.id}/identify/',
                       {'code':ticket.data['token']},format='json').status_code==409

    # Platform-only plan assignment; requires MFA (aal2), no unapproved prices or billing automation.
    plan_url=f'/api/v1/businesses/{business.id}/plan/'
    assert client.put(plan_url,{'planCode':'GROWTH','status':'active'},format='json').status_code==403
    PlatformBusinessApprover.objects.create(user_id=actors['owner'].id)
    client.force_authenticate(actors['owner'])
    assert client.put(plan_url,{'planCode':'GROWTH','status':'active'},format='json').status_code==403
    assert client.get('/api/v1/platform/overview/').status_code==403
    owner_mfa = Principal(actors['owner'].id, actors['owner'].email, actors['owner'].full_name, aal='aal2')
    client.force_authenticate(owner_mfa)
    assert client.put(plan_url,{'planCode':'GROWTH','status':'active'},format='json').status_code==201
    assert client.get(plan_url).data['planCode']=='GROWTH'
    assert client.get('/api/v1/platform/overview/').status_code==200
    assert client.get('/api/v1/plans/').data[0]['price'] is None
    assert client.get(f'/api/v1/businesses/{other.id}/memberships/').status_code==403

    # LL-25: Discovery catalog distinguishes rewards, campaigns, missions, shows eligibility & quota.
    client.force_authenticate(actors['customer'])
    Mission.objects.create(business=business, name='Visita dos veces', category='frequency',
                           goal=2, reward_points=40, audience_segment='active')
    reward_eligible = Reward.objects.create(business=business, name='Postre de cortesía', type='product',
                                            audience_segment='active', points_required=150, redemption_limit=5)
    reward_locked = Reward.objects.create(business=business, name='Cena premium', type='product',
                                          audience_segment='active', points_required=500, redemption_limit=2)

    disc_res = client.get(f'/api/v1/discovery/{business.slug}/')
    assert disc_res.status_code == 200, disc_res.data
    disc_data = disc_res.data
    assert 'rewards' in disc_data and 'campaigns' in disc_data and 'missions' in disc_data
    assert 'stamps' in disc_data and 'membership' in disc_data and 'activity' in disc_data

    # Points balance is permanent and acts strictly as qualification threshold
    assert disc_data['membership']['points_balance'] == 195
    postre = next(r for r in disc_data['rewards'] if r['id'] == str(reward_eligible.id))
    assert postre['eligible'] is True
    assert postre['remaining_quota'] == 5
    assert 'Requiere 150 puntos' in postre['condition']

    cena = next(r for r in disc_data['rewards'] if r['id'] == str(reward_locked.id))
    assert cena['eligible'] is False
    assert cena['remaining_quota'] == 2

    # Stamps are separate from points balance
    assert disc_data['stamps']['current_stamps'] == 0
    assert disc_data['stamps']['required_stamps'] == 3
    assert disc_data['stamps']['eligible'] is False

    # Activity only reflects confirmed events, no unvalidated/phantom claims
    for ev in disc_data['activity']:
        assert ev['event_type'] in {'purchase', 'stamp', 'reward_redeem', 'mission_progress'}

    # LL-18: Configurable, versioned award rules, idempotent granting, level advancement and audited reversal
    award_url = f'/api/v1/businesses/{business.id}/award-rules/'
    client.force_authenticate(actors['customer'])
    assert client.get(award_url).status_code == 403
    assert client.put(award_url, {'pointsPerPurchase': 20, 'stampsPerPurchase': 1, 'stampsEnabled': True, 'minPurchaseCents': 0}, format='json').status_code == 403

    client.force_authenticate(actors['owner'])
    default_rules = client.get(award_url)
    assert default_rules.status_code == 200
    assert default_rules.data['pointsPerPurchase'] == 10 and default_rules.data['version'] == 1

    # Update to version 2
    update_res = client.put(award_url, {
        'pointsPerPurchase': 25,
        'stampsPerPurchase': 2,
        'stampsEnabled': True,
        'minPurchaseCents': 0
    }, format='json')
    assert update_res.status_code == 200, update_res.data
    assert update_res.data['version'] == 2
    assert update_res.data['pointsPerPurchase'] == 25

    # Awarding an activity inherits active rule version 2 and updates local tier
    client.force_authenticate(actors['cashier'])
    membership.refresh_from_db()
    prev_points = membership.points_balance  # 195
    act_data = {'membershipId': str(membership.id), 'stampsAdded': 0, 'reason': 'Rule-based purchase'}
    act_res = client.post(activity_url, act_data, format='json', HTTP_IDEMPOTENCY_KEY='receipt-v2-001')
    assert act_res.status_code == 201, act_res.data
    assert act_res.data['ruleVersion'] == 2
    receipt_id = act_res.data['id']
    xp_receipt=ActivityReceipt.objects.get(pk=receipt_id)
    assert xp_receipt.xp_awarded==20 and xp_receipt.xp_rule_version==1
    client.force_authenticate(actors['customer'])
    xp_before_reverse=client.get('/api/v1/me/xp/')
    assert xp_before_reverse.status_code==200 and xp_before_reverse.data['xp']>=20
    client.force_authenticate(actors['cashier'])

    membership.refresh_from_db()
    assert membership.points_balance == prev_points + 25  # 220
    assert membership.tier == 'Frecuente'

    # Updating rule to version 3 does NOT rewrite historical receipts or points
    client.force_authenticate(actors['owner'])
    v3_res = client.put(award_url, {
        'pointsPerPurchase': 50,
        'stampsPerPurchase': 1,
        'stampsEnabled': True,
        'minPurchaseCents': 0
    }, format='json')
    assert v3_res.status_code == 200
    assert v3_res.data['version'] == 3

    # Historical receipt remains version 2 with 25 points
    old_receipt = ActivityReceipt.objects.get(pk=receipt_id)
    assert old_receipt.rule_version == 2
    assert old_receipt.points_awarded == 25
    client.force_authenticate(actors['cashier'])
    retry = client.post(activity_url, act_data, format='json', HTTP_IDEMPOTENCY_KEY='receipt-v2-001')
    assert retry.status_code == 200 and retry.data['id'] == receipt_id, retry.data
    assert retry.data['ruleVersion'] == 2 and retry.data['pointsAwarded'] == 25

    membership.refresh_from_db()
    assert membership.points_balance == 220

    # Exceptional reversal audited, decrements points, but is NEVER presented as a points redemption
    reverse_url = f'/api/v1/businesses/{business.id}/activities/{receipt_id}/reverse/'
    client.force_authenticate(actors['customer'])
    assert client.post(reverse_url, {'reason': 'Ticket anulado por error de caja'}, format='json').status_code == 403

    client.force_authenticate(actors['owner'])
    rev_res = client.post(reverse_url, {'reason': 'Ticket anulado por error de caja'}, format='json')
    assert rev_res.status_code == 200, rev_res.data
    assert rev_res.data['ok'] is True
    client.force_authenticate(actors['customer'])
    assert client.get('/api/v1/me/xp/').data['xp']==xp_before_reverse.data['xp']-20
    client.force_authenticate(actors['owner'])

    # Reversal cannot be repeated
    assert client.post(reverse_url, {'reason': 'Ticket anulado por error de caja'}, format='json').status_code == 409

    # Reversal event is purchase adjustment, NOT reward_redeem
    reversal_event = LoyaltyEvent.objects.filter(business=business, metadata__reversed_receipt_id=str(receipt_id)).first()
    assert reversal_event is not None
    assert reversal_event.event_type == 'purchase'
    assert reversal_event.event_type != 'reward_redeem'
    assert reversal_event.points_delta == -25
    assert reversal_event.metadata['reversal'] is True

    # Membership points correctly decremented back to 195
    membership.refresh_from_db()
    assert membership.points_balance == 195

    # LL-117: Discovery catalog with search, category filter, pagination, inactive exclusion, and membership distinction
    inactive_biz = Business.objects.create(slug='biz-suspended', name='Negocio Suspendido', category='Cafeteria')
    BusinessPlanAssignment.objects.create(business=inactive_biz, plan_code='STARTER', status='suspended', updated_by=actors['owner'].id)

    # Anonymous discovery
    anon_client = Client(HTTP_HOST='localhost')
    disc_anon = anon_client.get('/api/discovery/')
    assert disc_anon.status_code == 200, disc_anon.status_code
    biz_slugs = [b['slug'] for b in disc_anon.data['catalog']]
    assert 'biz-suspended' not in biz_slugs
    assert business.slug in biz_slugs
    # Inactive biz directly accessed returns 404
    assert anon_client.get('/api/discovery/biz-suspended/').status_code == 404

    # Authenticated customer discovery distinguishes membership
    client.force_authenticate(actors['customer'])
    disc_auth = client.get('/api/discovery/')
    assert disc_auth.status_code == 200
    cat_item = next(b for b in disc_auth.data['catalog'] if b['slug'] == business.slug)
    assert cat_item['is_member'] is True
    assert cat_item['points_balance'] == 195
    assert cat_item['is_available'] is True

    # Search filter
    disc_search = client.get(f'/api/discovery/?q={business.name[:4]}')
    assert disc_search.status_code == 200
    assert any(b['slug'] == business.slug for b in disc_search.data['catalog'])

    # Category filter
    disc_cat = client.get(f'/api/discovery/?category={business.category}')
    assert disc_cat.status_code == 200
    assert all(b['category'] == business.category for b in disc_cat.data['catalog'])

    # Pagination
    disc_page = client.get('/api/discovery/?page=1&page_size=1')
    assert disc_page.status_code == 200
    assert len(disc_page.data['catalog']) <= 1
    assert 'pagination' in disc_page.data
    assert disc_page.data['pagination']['page'] == 1
    assert disc_page.data['pagination']['pageSize'] == 1

    # LL-120: Ficha de comercio para miembro y no miembro
    # Inactive biz cannot be joined
    assert client.post(f'/api/memberships/{inactive_biz.id}/', {}, format='json').status_code == 404

    # Member detail query
    detail_res = client.get(f'/api/discovery/{business.slug}/')
    assert detail_res.status_code == 200
    assert 'business' in detail_res.data
    assert detail_res.data['business']['is_member'] is True
    assert detail_res.data['business']['points_balance'] == 195
    assert len(detail_res.data['missions']) == 0 # MVP hides missions

    # Server-side gating: ?phase=v1 must NOT unlock V1 missions when LOYLOOP_V1_MISSIONS_ENABLED is False
    from django.test.utils import override_settings
    detail_v1_blocked = client.get(f'/api/discovery/{business.slug}/?phase=v1')
    assert detail_v1_blocked.status_code == 200 and len(detail_v1_blocked.data['missions']) == 0
    with override_settings(LOYLOOP_V1_MISSIONS_ENABLED=True):
        detail_v1 = client.get(f'/api/discovery/{business.slug}/?phase=v1')
        assert detail_v1.status_code == 200
        assert len(detail_v1.data['missions']) >= 1

    # LL-123: Benefits catalog in discovery classifies rewards and campaigns with calculated eligibility
    assert 'rewards' in disc_auth.data
    assert 'campaigns' in disc_auth.data
    assert len(disc_auth.data['missions']) == 0 # MVP hides missions
    if len(disc_auth.data['rewards']) > 0:
        r_item = disc_auth.data['rewards'][0]
        assert 'condition' in r_item
        assert 'eligible' in r_item
        assert 'business_name' in r_item
    disc_benefits_v1 = client.get('/api/discovery/?phase=v1')
    assert disc_benefits_v1.status_code == 200

    # Rule defaults apply on confirmed purchases, including separately counted stamps.
    client.force_authenticate(actors['owner'])
    saved_rule = client.put(award_url, {
        'pointsPerPurchase': 5, 'stampsPerPurchase': 2,
        'stampsEnabled': True, 'minPurchaseCents': 1000,
    }, format='json')
    assert saved_rule.status_code == 200, saved_rule.data
    client.force_authenticate(actors['cashier'])
    purchase = {'membershipId': str(membership.id), 'reason': 'Compra confirmada'}
    assert client.post(activity_url, {**purchase, 'purchaseCents': 999}, format='json',
                       HTTP_IDEMPOTENCY_KEY='purchase-minimum-test').status_code == 400
    qualified = client.post(activity_url, {**purchase, 'purchaseCents': 1000}, format='json',
                            HTTP_IDEMPOTENCY_KEY='purchase-minimum-test')
    assert qualified.status_code == 201, qualified.data
    assert qualified.data['pointsAwarded'] == 5 and qualified.data['stampsAwarded'] == 2
    card.refresh_from_db()
    membership.refresh_from_db()
    assert card.current_stamps == 2 and membership.points_balance == 200

    # LL-96: MFA policy enforcement, session revocation (local/global), RLS and non-enumerating auth guard.
    from config.authentication import is_session_revoked
    import time
    for sec_table in ('revoked_sessions', 'user_session_cutoffs'):
        with connection.cursor() as cursor:
            cursor.execute('SELECT has_table_privilege(%s,%s,%s)', ['authenticated', 'public.' + sec_table, 'INSERT'])
            assert cursor.fetchone()[0] is False
            cursor.execute('SELECT has_table_privilege(%s,%s,%s)', ['loyloop_backend', 'public.' + sec_table, 'INSERT'])
            assert cursor.fetchone()[0] is True

    sec_url = f'/api/v1/businesses/{business.id}/security/'
    client.force_authenticate(actors['cashier'])
    assert client.get(sec_url).status_code == 403
    assert client.patch(sec_url, {'mfaRequired': True}, format='json').status_code == 403
    client.force_authenticate(actors['owner'])
    assert client.get(sec_url).data['mfaRequired'] is False
    assert client.patch(sec_url, {'mfaRequired': True}, format='json').status_code == 200
    # Once mfaRequired=True, cashier/owner without aal2 cannot access merchant endpoints or disable MFA.
    assert client.get(f'/api/v1/businesses/{business.id}/memberships/').status_code == 403
    assert client.patch(sec_url, {'mfaRequired': False}, format='json').status_code == 403
    sess_aal1 = client.get('/api/v1/session/')
    assert sess_aal1.status_code == 200
    assert sess_aal1.data['mfa_required'] is True and sess_aal1.data['mfa_satisfied'] is False
    # With aal2, access is restored and policy can be updated.
    client.force_authenticate(owner_mfa)
    assert client.get(f'/api/v1/businesses/{business.id}/memberships/').status_code == 200
    assert client.patch(sec_url, {'mfaRequired': False}, format='json').status_code == 200

    # Local and global session revocation checks
    sid_local = uuid4()
    local_p = Principal(actors['cashier'].id, actors['cashier'].email, 'Cashier', aal='aal1',
                        session_id=sid_local, token_iat=int(time.time()), token_exp=int(time.time()) + 300)
    client.force_authenticate(local_p)
    assert is_session_revoked(local_p.id, sid_local, local_p.token_iat) is False
    assert client.post('/api/v1/session/revoke/', {'scope': 'local', 'reason': 'logout'}, format='json').status_code == 200
    assert is_session_revoked(local_p.id, sid_local, local_p.token_iat) is True
    # Another session of same user remains valid after local revoke, until global revoke
    sid_other = uuid4()
    assert is_session_revoked(local_p.id, sid_other, local_p.token_iat) is False
    assert client.post('/api/v1/session/revoke/', {'scope': 'global', 'reason': 'recovery'}, format='json').status_code == 200
    assert is_session_revoked(local_p.id, sid_other, local_p.token_iat) is True
    assert is_session_revoked(local_p.id, uuid4(), int(time.time()) + 60) is False

    # Public auth guard returns neutral 200 and throttles abuse without revealing account existence
    anon_client = Client(HTTP_HOST='localhost')
    for idx in range(10):
        res_guard = anon_client.post('/api/v1/auth/guard/', {'action': 'recovery', 'email': f'nobody-{idx}@example.invalid'}, format='json')
        assert res_guard.status_code == 200 and res_guard.data == {'ok': True}
    for _ in range(12):
        res_same = anon_client.post('/api/v1/auth/guard/', {'action': 'login', 'email': 'victim@example.invalid'}, format='json')
    assert res_same.status_code == 429

    # LL-129: Business public config, locations, hours, image validation, preview & historical location snapshot
    import base64
    client.force_authenticate(actors['owner'])
    locs_url = f'/api/v1/businesses/{business.id}/locations/'
    # Invalid canonical category, SSRF logo URL, invalid timezone, invalid hours -> 400
    assert client.patch(biz_url, {'category': 'Categoria Inventada'}, format='json').status_code == 400
    assert client.patch(biz_url, {'logo_url': 'http://127.0.0.1/logo.png'}, format='json').status_code == 400
    assert client.patch(biz_url, {'timezone': 'Mars/Olympus'}, format='json').status_code == 400
    assert client.patch(biz_url, {'opening_hours': {'mon': {'closed': False, 'ranges': [{'open': '18:00', 'close': '08:00'}]}}}, format='json').status_code == 400

    valid_hours = {
        'mon': {'closed': False, 'ranges': [{'open': '08:00', 'close': '12:00'}, {'open': '14:00', 'close': '19:00'}]},
        'sun': {'closed': True, 'ranges': []},
    }
    res_ll129_cfg = client.patch(biz_url, {
        'category': 'Cafetería',
        'logo_url': 'https://cdn.example.com/cafe-central.png',
        'timezone': 'America/Bogota',
        'opening_hours': valid_hours,
        'is_published': True,
    }, format='json')
    assert res_ll129_cfg.status_code == 200, res_ll129_cfg.data
    assert res_ll129_cfg.data['category'] == 'Cafetería'
    assert res_ll129_cfg.data['opening_hours']['mon']['ranges'][0]['open'] == '08:00'

    # Location validation: single coord invalid, out-of-range invalid, (0.0, 0.0) valid, roles enforced
    assert client.post(locs_url, {'name': 'Coja', 'address': 'Cra 1', 'latitude': 4.6}, format='json').status_code == 400
    assert client.post(locs_url, {'name': 'Fuera', 'address': 'Cra 1', 'latitude': 95.0, 'longitude': -74.0}, format='json').status_code == 400
    client.force_authenticate(actors['cashier'])
    assert client.post(locs_url, {'name': 'Cajero', 'address': 'Cra 1'}, format='json').status_code == 403
    client.force_authenticate(actors['other'])
    assert client.post(locs_url, {'name': 'Ajeno', 'address': 'Cra 1'}, format='json').status_code == 403

    client.force_authenticate(actors['owner'])
    loc_zero = client.post(locs_url, {
        'name': 'Sede Ecuador',
        'address': 'Lat Zero #1',
        'city': 'Quito',
        'latitude': 0.0,
        'longitude': 0.0,
        'opening_hours': valid_hours,
        'is_primary': True,
    }, format='json')
    assert loc_zero.status_code == 201, loc_zero.data
    assert loc_zero.data['latitude'] == 0.0 and loc_zero.data['longitude'] == 0.0

    # Stale optimistic concurrency lock returns 409
    assert client.patch(f"{locs_url}{loc_zero.data['id']}/", {
        'name': 'Otro',
        'expected_updated_at': '2020-01-01T00:00:00+00:00',
    }, format='json').status_code == 409

    # Activity on active location saves immutable snapshot, surviving logical pause & rename
    loc_act = client.post(activity_url, {
        'membershipId': str(membership.id),
        'locationId': loc_zero.data['id'],
        'purchaseCents': 20000,
        'pointsAwarded': 5,
        'stampsAdded': 0,
        'reason': 'Compra en Sede Ecuador',
    }, format='json', HTTP_IDEMPOTENCY_KEY='ll129-loc-snapshot-1')
    assert loc_act.status_code == 201, loc_act.data
    assert loc_act.data['locationSnapshot']['name'] == 'Sede Ecuador'

    pause_res = client.patch(f"{locs_url}{loc_zero.data['id']}/", {
        'name': 'Sede Cerrada Temporal',
        'active': False,
    }, format='json')
    assert pause_res.status_code == 200 and pause_res.data['active'] is False
    receipt_snap = ActivityReceipt.objects.get(business=business, reference='ll129-loc-snapshot-1')
    assert receipt_snap.location_snapshot.get('name') == 'Sede Ecuador'
    assert str(receipt_snap.location_id) == loc_zero.data['id']

    # Paused location disappears from public discovery sedes
    disc_sedes = client.get(f'/api/discovery/{business.slug}/')
    assert disc_sedes.status_code == 200
    assert all(s['id'] != loc_zero.data['id'] for s in disc_sedes.data['business']['sedes'])

    # Logo binary magic-bytes validation
    logo_url_ep = f'/api/v1/businesses/{business.id}/logo/'
    png_b64 = base64.b64encode(b'\x89PNG\r\n\x1a\n' + b'\x00' * 32).decode('ascii')
    svg_b64 = base64.b64encode(b'<svg><script>alert(1)</script></svg>').decode('ascii')
    assert client.post(logo_url_ep, {'filename': 'logo.png', 'contentType': 'image/png', 'dataBase64': png_b64}, format='json').status_code == 200
    assert client.post(logo_url_ep, {'filename': 'evil.png', 'contentType': 'image/png', 'dataBase64': svg_b64}, format='json').status_code == 400
    assert client.post(logo_url_ep, {'filename': 'evil.svg', 'contentType': 'image/svg+xml', 'dataBase64': svg_b64}, format='json').status_code == 400

    # Non-mutating preview + pause/publish hides business without deleting ledger
    prev_res = client.post(f'/api/v1/businesses/{business.id}/preview/', {
        'name': 'Draft Temporal',
        'category': 'Restaurante',
    }, format='json')
    assert prev_res.status_code == 200 and prev_res.data['previewOnly'] is True
    assert prev_res.data['business']['name'] == 'Draft Temporal'
    business.refresh_from_db()
    assert business.name == 'Updated Business Name'

    assert client.patch(biz_url, {'is_published': False}, format='json').status_code == 200
    client.force_authenticate(actors['customer'])
    assert client.get(f'/api/discovery/{business.slug}/').status_code == 404
    assert client.post(f'/api/memberships/{business.id}/', {}, format='json').status_code == 404
    client.force_authenticate(actors['owner'])
    assert client.patch(biz_url, {'is_published': True}, format='json').status_code == 200
    client.force_authenticate(actors['customer'])
    assert client.get(f'/api/discovery/{business.slug}/').status_code == 200

    # LL-126: Commercial benefits CRUD, idempotency, MVP gating, validity, quota & concurrent last quota
    from datetime import timedelta
    from django.utils import timezone as dj_tz
    rewards_ep = f'/api/v1/businesses/{business.id}/rewards/'
    campaigns_ep = f'/api/v1/businesses/{business.id}/campaigns/'
    offer_prev_ep = f'/api/v1/businesses/{business.id}/offers/preview/'
    now_dt = dj_tz.now()

    # 126-P1 & 126-F1: tenant/role isolation + MVP blocking V1 segmentation & legacy credit reward creation
    client.force_authenticate(actors['cashier'])
    assert client.post(rewards_ep, {'name': 'NoCashier', 'type': 'product'}, format='json').status_code == 403
    client.force_authenticate(actors['other'])
    assert client.post(campaigns_ep, {'name': 'NoOther', 'type': 'discount_redeem', 'discount_percent': 10}, format='json').status_code == 403

    client.force_authenticate(actors['owner'])
    assert client.post(rewards_ep, {'name': 'SegVIP', 'type': 'product', 'audience_segment': 'vip'}, format='json').status_code == 400
    assert client.post(rewards_ep, {'name': 'CreditMVP', 'type': 'credit', 'credit_amount_cents': 500}, format='json').status_code == 400
    assert client.post(campaigns_ep, {'name': 'SegRisk', 'type': 'discount_redeem', 'discount_percent': 10, 'audience_segment': 'at_risk'}, format='json').status_code == 400

    # 126-V1 & 126-V2: inverted dates, invalid discount, zero/negative quota
    assert client.post(rewards_ep, {
        'name': 'BadDates', 'type': 'product',
        'starts_at': (now_dt + timedelta(days=2)).isoformat(),
        'ends_at': (now_dt + timedelta(days=1)).isoformat(),
    }, format='json').status_code == 400
    assert client.post(rewards_ep, {'name': 'ZeroLimit', 'type': 'product', 'redemption_limit': 0}, format='json').status_code == 400
    assert client.post(campaigns_ep, {'name': 'BadPct', 'type': 'discount_redeem', 'discount_percent': 120}, format='json').status_code == 400

    # 126-C1: idempotent create, replay 200, conflict 409, edit & pause
    r_payload = {
        'name': 'Café de cortesía LL126',
        'type': 'product',
        'points_required': 50,
        'redemption_limit': 2,
        'starts_at': (now_dt - timedelta(hours=1)).isoformat(),
        'ends_at': (now_dt + timedelta(days=5)).isoformat(),
    }
    r_create = client.post(rewards_ep, r_payload, format='json', HTTP_IDEMPOTENCY_KEY='ll126-reward-idem-1')
    assert r_create.status_code == 201, r_create.data
    assert r_create.data['claim_action'] == 'discount_redeem' and r_create.data['remaining_quota'] == 2
    r_replay = client.post(rewards_ep, r_payload, format='json', HTTP_IDEMPOTENCY_KEY='ll126-reward-idem-1')
    assert r_replay.status_code == 200 and r_replay.data['id'] == r_create.data['id']
    assert client.post(rewards_ep, {**r_payload, 'name': 'Changed'}, format='json', HTTP_IDEMPOTENCY_KEY='ll126-reward-idem-1').status_code == 409

    # 126-E1 & 126-E2: server read-only preview matches eligibility and never mutates or debits points
    other_mem = BusinessMembership.objects.create(business=other, customer=follower_profile, points_balance=500)
    assert client.post(offer_prev_ep, {'kind': 'reward', 'offerId': r_create.data['id'], 'membershipId': str(other_mem.id)}, format='json').status_code == 404
    prev_ok = client.post(offer_prev_ep, {'kind': 'reward', 'offerId': r_create.data['id'], 'membershipId': str(membership.id)}, format='json')
    assert prev_ok.status_code == 200 and prev_ok.data['previewOnly'] is True and prev_ok.data['eligible'] is True and prev_ok.data['pointsDebited'] == 0
    follower_mem = BusinessMembership.objects.get(business=business, customer=follower_profile)
    prev_low = client.post(offer_prev_ep, {'kind': 'reward', 'offerId': r_create.data['id'], 'membershipId': str(follower_mem.id)}, format='json')
    assert prev_low.status_code == 200 and prev_low.data['eligible'] is False and len(prev_low.data['reasons']) >= 1
    preview_member = BusinessMembership.objects.create(
        business=business, customer=CustomerProfile.objects.create(full_name='Preview fixture'),
    )
    draft_preview = client.post(offer_prev_ep, {
        'kind': 'reward', 'membershipId': str(preview_member.id),
        'draft': {'name': 'Visita previa', 'type': 'product', 'points_required': 0},
    }, format='json')
    assert draft_preview.status_code == 200 and draft_preview.data['eligible'] is False, draft_preview.data
    assert any('Segmento' in reason for reason in draft_preview.data['reasons']), draft_preview.data
    assert RewardRedemption.objects.filter(reward_id=r_create.data['id']).count() == 0

    # Expired reward hidden from discovery and rejected at claim
    exp_r = Reward.objects.create(business=business, name='Expired reward', type='product',
                                  audience_segment='active', ends_at=now_dt - timedelta(minutes=5))
    client.force_authenticate(actors['customer'])
    disc_now = client.get(f'/api/discovery/{business.slug}/')
    assert disc_now.status_code == 200
    assert all(row['id'] != str(exp_r.id) for row in disc_now.data['rewards'])
    exp_claim = client.post('/api/v1/claims/', {'actionType': 'discount_redeem', 'businessSlug': business.slug, 'payload': {'rewardId': str(exp_r.id)}}, format='json', HTTP_IDEMPOTENCY_KEY='ll126-exp-1')
    assert exp_claim.status_code == 400

    # Pause while pending claim exists prevents validation without redeeming or consuming quota
    pause_cl = client.post('/api/v1/claims/', {'actionType': 'discount_redeem', 'businessSlug': business.slug, 'payload': {'rewardId': r_create.data['id']}}, format='json', HTTP_IDEMPOTENCY_KEY='ll126-pause-pending')
    assert pause_cl.status_code == 201
    client.force_authenticate(actors['owner'])
    assert client.patch(f"{rewards_ep}{r_create.data['id']}/", {'active': False}, format='json').status_code == 200
    client.force_authenticate(actors['cashier'])
    assert client.post(route, {'code': pause_cl.data['code']}, format='json').status_code == 400
    assert RewardRedemption.objects.filter(reward_id=r_create.data['id']).count() == 0

    # Lowering quota below confirmed redemptions is rejected (400) while preserving history
    client.force_authenticate(actors['owner'])
    assert client.patch(f"{rewards_ep}{r_create.data['id']}/", {'active': True}, format='json').status_code == 200
    client.force_authenticate(actors['customer'])
    c_lim1 = client.post('/api/v1/claims/', {'actionType': 'discount_redeem', 'businessSlug': business.slug, 'payload': {'rewardId': r_create.data['id']}}, format='json', HTTP_IDEMPOTENCY_KEY='ll126-lim-1')
    c_lim2 = client.post('/api/v1/claims/', {'actionType': 'discount_redeem', 'businessSlug': business.slug, 'payload': {'rewardId': r_create.data['id']}}, format='json', HTTP_IDEMPOTENCY_KEY='ll126-lim-2')
    assert c_lim1.status_code == 201 and c_lim2.status_code == 201, (c_lim1.data, c_lim2.data)
    client.force_authenticate(actors['cashier'])
    assert client.post(route, {'code': c_lim1.data['code']}, format='json').status_code == 200
    assert client.post(route, {'code': c_lim2.data['code']}, format='json').status_code == 200
    client.force_authenticate(actors['owner'])
    assert client.patch(f"{rewards_ep}{r_create.data['id']}/", {'redemption_limit': 1}, format='json').status_code == 400
    assert RewardRedemption.objects.filter(reward_id=r_create.data['id']).count() == 2

    # 126-Q1 & 126-H1: concurrent last quota race across 2 customers + preserve historical redemptions on edit/delete
    client.force_authenticate(actors['owner'])
    race_r = client.post(rewards_ep, {'name': 'Ultimo cupo', 'type': 'product', 'redemption_limit': 1}, format='json', HTTP_IDEMPOTENCY_KEY='ll126-race-rw')
    assert race_r.status_code == 201
    race_id = race_r.data['id']
    pts_before_c = BusinessMembership.objects.get(pk=membership.id).points_balance
    pts_before_f = follower_mem.points_balance
    client.force_authenticate(actors['customer'])
    cl_a = client.post('/api/v1/claims/', {'actionType': 'discount_redeem', 'businessSlug': business.slug, 'payload': {'rewardId': race_id}}, format='json', HTTP_IDEMPOTENCY_KEY='ll126-race-a')
    client.force_authenticate(follower)
    cl_b = client.post('/api/v1/claims/', {'actionType': 'discount_redeem', 'businessSlug': business.slug, 'payload': {'rewardId': race_id}}, format='json', HTTP_IDEMPOTENCY_KEY='ll126-race-b')
    assert cl_a.status_code == 201 and cl_b.status_code == 201

    def validate_race(claim_code):
        try:
            w = Client(HTTP_HOST='localhost')
            w.force_authenticate(actors['cashier'])
            return w.post(route, {'code': claim_code}, format='json').status_code
        finally:
            connections['default'].close()

    with ThreadPoolExecutor(max_workers=2) as pool:
        race_statuses = sorted(list(pool.map(validate_race, [cl_a.data['code'], cl_b.data['code']])))
    assert race_statuses == [200, 400], race_statuses
    assert RewardRedemption.objects.filter(reward_id=race_id).count() == 1
    assert BusinessMembership.objects.get(pk=membership.id).points_balance == pts_before_c
    assert BusinessMembership.objects.get(pk=follower_mem.id).points_balance == pts_before_f

    # Physical delete with redemptions returns 409; pausing keeps historical redemption
    client.force_authenticate(actors['owner'])
    assert client.delete(f'{rewards_ep}{race_id}/').status_code == 409
    assert client.patch(f'{rewards_ep}{race_id}/', {'active': False}, format='json').status_code == 200
    assert RewardRedemption.objects.filter(reward_id=race_id).count() == 1
    # Lowering quota below redemptions (2 -> 0 or adding redemption then lowering) is blocked; pause/unpublish preserves history
    other_mem.delete()

    # MVP Phase 4A (MIS-01..MIS-12): Basic missions from confirmed visits & purchases + atomic reversals
    from loyalty.models import CustomerMission, MissionCompletion, MissionContribution
    client.force_authenticate(actors['owner'])
    visit_mission = Mission.objects.create(
        business=business, name='3 visitas confirmadas', category='frequency',
        mission_scope='basic_mvp', template_code='confirmed_visits',
        goal=3, reward_points=30, active=True,
    )
    purchase_mission = Mission.objects.create(
        business=business, name='2 compras confirmadas', category='frequency',
        mission_scope='basic_mvp', template_code='confirmed_purchases',
        goal=2, reward_points=40, active=True,
    )
    other_visit_mission = Mission.objects.create(
        business=other, name='Visita otro tenant', category='frequency',
        mission_scope='basic_mvp', template_code='confirmed_visits',
        goal=1, reward_points=25, active=True,
    )

    # MIS-02 & MIS-04: QR/preview/unauthorized actor produce zero mission increment
    client.force_authenticate(actors['customer'])
    assert client.post(activity_url, {'membershipId': str(membership.id), 'activityType': 'visit', 'reason': 'No cliente'}, format='json', HTTP_IDEMPOTENCY_KEY='mis-unauth-1').status_code == 403
    assert CustomerMission.objects.filter(customer=customer, mission=visit_mission).count() == 0

    # MIS-01 & MIS-03: Visit activity increments ONLY confirmed_visits; replay with different activityType raises 409
    client.force_authenticate(actors['cashier'])
    v1 = client.post(activity_url, {
        'membershipId': str(membership.id), 'activityType': 'visit', 'pointsAwarded': 0, 'stampsAdded': 0,
        'reason': 'Visita confirmada #1',
    }, format='json', HTTP_IDEMPOTENCY_KEY='mis-visit-001')
    assert v1.status_code == 201 and v1.data['activityType'] == 'visit'
    assert client.post(activity_url, {
        'membershipId': str(membership.id), 'activityType': 'visit', 'pointsAwarded': 0, 'stampsAdded': 0,
        'reason': 'Visita confirmada #1',
    }, format='json', HTTP_IDEMPOTENCY_KEY='mis-visit-001').status_code == 200
    assert client.post(activity_url, {
        'membershipId': str(membership.id), 'activityType': 'purchase', 'pointsAwarded': 10, 'stampsAdded': 0,
        'reason': 'Visita confirmada #1',
    }, format='json', HTTP_IDEMPOTENCY_KEY='mis-visit-001').status_code == 409
    cm_visit = CustomerMission.objects.get(mission=visit_mission, customer=customer)
    assert cm_visit.progress == 1 and cm_visit.status == 'pending'
    assert CustomerMission.objects.filter(mission=purchase_mission, customer=customer).count() == 0
    assert CustomerMission.objects.filter(mission=other_visit_mission, customer=customer).count() == 0

    # MIS-05: Concurrent completion on purchase_mission (goal=2) issues MissionCompletion and reward points ONCE
    pts_pre_mis = BusinessMembership.objects.get(pk=membership.id).points_balance
    def fire_purchase(idx):
        try:
            w = Client(HTTP_HOST='localhost')
            w.force_authenticate(actors['cashier'])
            return w.post(activity_url, {
                'membershipId': str(membership.id), 'activityType': 'purchase',
                'purchaseCents': 5000, 'pointsAwarded': 5, 'stampsAdded': 0,
                'reason': f'Compra concurrente {idx}',
            }, format='json', HTTP_IDEMPOTENCY_KEY=f'mis-purch-race-{idx}').status_code
        finally:
            connections['default'].close()

    with ThreadPoolExecutor(max_workers=2) as pool:
        p_statuses = list(pool.map(fire_purchase, [1, 2]))
    assert p_statuses == [201, 201], p_statuses
    cm_purch = CustomerMission.objects.get(mission=purchase_mission, customer=customer)
    assert cm_purch.progress == 2 and cm_purch.status == 'completed'
    assert MissionCompletion.objects.filter(customer_mission=cm_purch).count() == 1
    assert BusinessMembership.objects.get(pk=membership.id).points_balance == pts_pre_mis + 10 + 40

    # MIS-06 & MIS-07: Authorized reversal adjusts progress across goal boundary; repeat reversal fails 409; re-reaching goal never duplicates completion reward
    client.force_authenticate(actors['cashier'])
    p_receipt_id = ActivityReceipt.objects.get(business=business, reference='mis-purch-race-1').id
    rev_ep = f'/api/v1/businesses/{business.id}/activities/{p_receipt_id}/reverse/'
    assert client.post(rev_ep, {'reason': 'No autorizado cajero'}, format='json').status_code == 403
    client.force_authenticate(actors['owner'])
    rev_res = client.post(rev_ep, {'reason': 'Devolución de compra'}, format='json')
    assert rev_res.status_code == 200 and rev_res.data['status'] == 'reversed'
    assert client.post(rev_ep, {'reason': 'Doble reverso'}, format='json').status_code == 409
    cm_purch.refresh_from_db()
    assert cm_purch.progress == 1 and cm_purch.status == 'pending'
    assert MissionCompletion.objects.filter(customer_mission=cm_purch).count() == 1  # Audit preserved!
    pts_after_rev = BusinessMembership.objects.get(pk=membership.id).points_balance

    # Re-reaching goal with new confirmed purchase moves back to completed without awarding 40 mission points again
    client.force_authenticate(actors['cashier'])
    re_purch = client.post(activity_url, {
        'membershipId': str(membership.id), 'activityType': 'purchase',
        'purchaseCents': 5000, 'pointsAwarded': 5, 'stampsAdded': 0,
        'reason': 'Nueva compra confirmada',
    }, format='json', HTTP_IDEMPOTENCY_KEY='mis-purch-recomplete-1')
    assert re_purch.status_code == 201
    cm_purch.refresh_from_db()
    assert cm_purch.progress == 2 and cm_purch.status == 'completed'
    assert MissionCompletion.objects.filter(customer_mission=cm_purch).count() == 1
    assert BusinessMembership.objects.get(pk=membership.id).points_balance == pts_after_rev + 5  # +5 activity only, NO +40 duplicate!

    # MIS-10 & MIS-11: /api/v1/me/missions/ and discovery basic_missions isolate customers while blocking ?phase=v1 when disabled
    client.force_authenticate(actors['customer'])
    me_mis = client.get('/api/v1/me/missions/')
    assert me_mis.status_code == 200 and len(me_mis.data) == 2
    disc_basic = client.get(f'/api/discovery/{business.slug}/?phase=v1')
    assert disc_basic.status_code == 200
    assert len(disc_basic.data['basic_missions']) == 2
    assert len(disc_basic.data['missions']) == 0  # Server flag still False!
    client.force_authenticate(follower)
    follower_mis = client.get('/api/v1/me/missions/')
    assert follower_mis.status_code == 200 and len(follower_mis.data) == 0

    # V1 Phase 4B (LL-30 & V1 Discovery): Server-gated configurable & versioned missions
    missions_ep = f'/api/v1/businesses/{business.id}/missions/'
    client.force_authenticate(actors['owner'])
    # Disabled in MVP: POST/PATCH/DELETE blocked 403 regardless of headers
    assert client.post(missions_ep, {'name': 'VIP Bonus', 'category': 'frequency', 'goal': 2, 'reward_points': 50}, format='json', HTTP_X_LOYLOOP_PHASE='v1').status_code == 403

    with override_settings(LOYLOOP_V1_MISSIONS_ENABLED=True):
        Mission.objects.filter(business=business, name='Visita dos veces').update(active=False)
        m_v1 = client.post(missions_ep, {
            'name': 'Frecuencia V1 Versionada',
            'category': 'frequency',
            'goal': 2,
            'reward_points': 50,
            'audience_segment': 'active',
        }, format='json')
        assert m_v1.status_code == 201 and m_v1.data['rule_version'] == 1, m_v1.data
        m_v1_id = m_v1.data['id']

        # Participant 1 starts on rule v1 (goal=2, reward=50)
        client.force_authenticate(actors['cashier'])
        a1 = client.post(activity_url, {
            'membershipId': str(membership.id), 'activityType': 'purchase',
            'purchaseCents': 5000, 'pointsAwarded': 5, 'stampsAdded': 0, 'reason': 'V1 paso 1',
        }, format='json', HTTP_IDEMPOTENCY_KEY='ll30-step1-c1')
        assert a1.status_code == 201
        cm_c1 = CustomerMission.objects.get(mission_id=m_v1_id, customer=customer)
        assert cm_c1.progress == 1 and cm_c1.frozen_goal == 2 and cm_c1.frozen_rule_version == 1

        # Owner edits rules -> mission bumps to rule_version=2, leaving cm_c1 frozen at goal=2
        client.force_authenticate(actors['owner'])
        m_v2 = client.patch(f'{missions_ep}{m_v1_id}/', {'goal': 5, 'reward_points': 120}, format='json')
        assert m_v2.status_code == 200 and m_v2.data['rule_version'] == 2
        cm_c1.refresh_from_db()
        assert cm_c1.frozen_goal == 2 and cm_c1.frozen_rule_version == 1

        # Changing the start to the future only affects new participants.
        future = (dj_tz.now() + timedelta(hours=1)).isoformat()
        rescheduled = client.patch(f'{missions_ep}{m_v1_id}/', {'starts_at': future}, format='json')
        assert rescheduled.status_code == 200
        # Customer 1 finishes under frozen v1 (goal=2, reward=+50, NOT +120)
        pts_pre_v1 = BusinessMembership.objects.get(pk=membership.id).points_balance
        client.force_authenticate(actors['cashier'])
        a2 = client.post(activity_url, {
            'membershipId': str(membership.id), 'activityType': 'purchase',
            'purchaseCents': 5000, 'pointsAwarded': 5, 'stampsAdded': 0, 'reason': 'V1 paso 2',
        }, format='json', HTTP_IDEMPOTENCY_KEY='ll30-step2-c1')
        assert a2.status_code == 201
        cm_c1.refresh_from_db()
        assert cm_c1.status == 'completed' and cm_c1.progress == 2
        assert BusinessMembership.objects.get(pk=membership.id).points_balance == pts_pre_v1 + 5 + 50

        client.force_authenticate(actors['owner'])
        rescheduled = client.patch(f'{missions_ep}{m_v1_id}/', {'starts_at': None}, format='json')
        assert rescheduled.status_code == 200
        client.force_authenticate(actors['cashier'])

        # New participant enrolls under the latest open version
        b1 = client.post(activity_url, {
            'membershipId': str(follower_mem.id), 'activityType': 'purchase',
            'purchaseCents': 5000, 'pointsAwarded': 5, 'stampsAdded': 0, 'reason': 'V1 follower paso 1',
        }, format='json', HTTP_IDEMPOTENCY_KEY='ll30-step1-f')
        assert b1.status_code == 201
        cm_f = CustomerMission.objects.get(mission_id=m_v1_id, customer=follower_profile)
        assert cm_f.frozen_goal == 5 and cm_f.frozen_rule_version == rescheduled.data['rule_version'] and cm_f.status == 'pending'

        # Cannot delete mission with participants (409); expired mission leaves active discovery while remaining in history
        client.force_authenticate(actors['owner'])
        assert client.delete(f'{missions_ep}{m_v1_id}/').status_code == 409
        exp_ms = Mission.objects.create(
            business=business, name='Expirada V1', category='frequency',
            mission_scope='v1_custom', goal=3, reward_points=10,
            ends_at=dj_tz.now() - timedelta(minutes=10), active=True,
        )
        CustomerMission.objects.create(
            mission=exp_ms, customer=customer, progress=1,
            frozen_goal=3, frozen_rule_version=1, status='pending',
        )
        client.force_authenticate(actors['customer'])
        v1_disc = client.get(f'/api/discovery/{business.slug}/?phase=v1')
        assert v1_disc.status_code == 200
        assert all(row['id'] != str(exp_ms.id) for row in v1_disc.data['missions'])
        assert any(row['mission_id'] == str(exp_ms.id) and row['expired'] is True for row in v1_disc.data['mission_history'])
        hub_history = client.get('/api/discovery/?phase=v1').data['mission_history']
        assert any(row['mission_id'] == str(exp_ms.id) and row['expired'] for row in hub_history)
        assert all(row['business_slug'] and row['business_id'] for row in hub_history)
        assert Client(HTTP_HOST='localhost').get('/api/discovery/?phase=v1').data['mission_history'] == []

    # Cleanup test business
    inactive_biz.delete()

    # SQL account closure must also cascade the NEW domain ledger rows.
    # Old Django-only on_delete would have blocked the Supabase SQL function.
    with connection.cursor() as cursor:
        cursor.execute('UPDATE auth.users SET email=%s,email_confirmed_at=now() WHERE id=%s',
                       [actors['customer'].email,actors['customer'].id])
    client.force_authenticate(actors['customer'])
    assert client.delete('/api/v1/me/account/',format='json').status_code==403
    from dataclasses import replace
    from django.utils import timezone as account_clock
    client.force_authenticate(replace(actors['customer'],password_verified_at=int(account_clock.now().timestamp())))
    from loyalty.models import ClosedAccountActivity
    from django.db.models import Sum, Count
    expected = LoyaltyEvent.objects.filter(customer_id=customer.id).aggregate(
        events=Count('pk'), points=Sum('points_delta'), credits=Sum('credit_delta_cents'),
    )
    assert client.delete('/api/v1/me/account/',format='json').status_code==204
    archived = ClosedAccountActivity.objects.aggregate(events=Sum('count'), points=Sum('points_delta'), credits=Sum('credit_delta_cents'))
    assert archived == expected
    assert not LoyaltyEvent.objects.filter(customer_id=customer.id).exists()
    assert not PushSubscription.objects.filter(customer_id=customer.id).exists()
    from datetime import timedelta
    from io import StringIO
    old = account_clock.now() - timedelta(days=10)
    actor = actors['customer'].id
    closure_record = SecurityAuditEvent.objects.get(event='customer_account_closed', actor_id=actor)
    SecurityAuditEvent.objects.filter(pk=closure_record.pk).update(created_at=old)
    old_event = SecurityAuditEvent.objects.create(event='test_audit', outcome='success', actor_id=actor, created_at=old)
    active_event = SecurityAuditEvent.objects.create(event='test_audit', outcome='success',
        actor_id=actors['owner'].id, created_at=old)
    dry_run = StringIO()
    call_command('anonymize_closed_account_audit', retention_days=5, stdout=dry_run)
    assert 'Eligible rows: 2' in dry_run.getvalue()
    old_event.refresh_from_db()
    assert old_event.actor_id == actor
    call_command('anonymize_closed_account_audit', retention_days=5, apply=True, stdout=StringIO())
    old_event.refresh_from_db()
    active_event.refresh_from_db()
    assert old_event.actor_id is None and active_event.actor_id == actors['owner'].id


    assert ActivityReceipt.objects.filter(customer_id=customer.id).count()==0
    assert MissionContribution.objects.filter(customer_id=customer.id).count()==0
    assert MissionCompletion.objects.filter(customer_id=customer.id).count()==0
    assert RewardRedemption.objects.filter(customer_id=customer.id).count()==0
    assert IdentityChallenge.objects.filter(customer_id=customer.id).count()==0
    assert not BusinessMembership.objects.filter(customer_id=customer.id).exists()

    with connection.cursor() as cursor:
        cursor.execute("SELECT has_table_privilege('loyloop_backend','public.security_audit_events','INSERT'), has_table_privilege('loyloop_backend','public.security_audit_events','UPDATE'), has_table_privilege('authenticated','public.security_audit_events','INSERT')")
        assert cursor.fetchone()==(True,False,False)
    print('LL domain API/PG: contract, tenant/role isolation, idempotency, concurrency, cycles, QR and plans PASS.')


if __name__=='__main__':
    try:
        main()
    finally:
        # CI-only destructive teardown, guarded by the exact isolated DB above.
        ActivityReceipt.objects.all().delete()
        call_command('migrate','loyalty','zero',verbosity=0,interactive=False)
        with connection.cursor() as cursor:
            cursor.execute('DROP SCHEMA IF EXISTS storage CASCADE')
            cursor.execute('DROP OWNED BY loyloop_backend')
            cursor.execute('DROP ROLE loyloop_backend')
        connection.close()
        connection.close_pool()
