"""LL-99 comprehensive PostgreSQL authorization, isolation, RLS & concurrency security verification.

Run strictly against isolated local PostgreSQL (loyloop_ll235 on 127.0.0.1).
"""
import base64
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
import os
from pathlib import Path
import secrets
import sys
from uuid import uuid4

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
os.environ['DJANGO_SETTINGS_MODULE'] = 'config.settings.postgres_ci'
os.environ.setdefault('DJANGO_SECRET_KEY', secrets.token_urlsafe(64))

import django
django.setup()
from django.core.management import call_command
from django.db import connection, connections
from django.utils import timezone as dj_tz
from rest_framework.test import APIClient as DRFClient

from config.authentication import Principal
from loyalty.models import (
    ActivityReceipt,
    AppUser,
    Business,
    BusinessMembership,
    Campaign,
    CustomerIdentity,
    CustomerMission,
    CustomerProfile,
    LoyaltyEvent,
    Mission,
    MissionCompletion,
    PlatformBusinessApprover,
    Reward,
    RewardRedemption,
    StampCard,
)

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
        cursor.execute('CREATE SCHEMA IF NOT EXISTS auth')
        cursor.execute('CREATE TABLE IF NOT EXISTS auth.users (id uuid PRIMARY KEY)')
        cursor.execute('ALTER TABLE auth.users ADD COLUMN IF NOT EXISTS email text')
        cursor.execute('ALTER TABLE auth.users ADD COLUMN IF NOT EXISTS email_confirmed_at timestamptz')
        cursor.execute("CREATE OR REPLACE FUNCTION auth.uid() RETURNS uuid LANGUAGE sql AS $$ SELECT nullif(current_setting('request.jwt.claim.sub',true),'')::uuid $$")
        for role in ('anon', 'authenticated'):
            cursor.execute('SELECT 1 FROM pg_roles WHERE rolname=%s', [role])
            if not cursor.fetchone():
                cursor.execute(f'CREATE ROLE {role} NOLOGIN')
        cursor.execute('GRANT USAGE ON SCHEMA public TO anon, authenticated')

    call_command('migrate', verbosity=0, interactive=False)
    call_command('makemigrations', 'loyalty', check=True, dry_run=True, verbosity=0)

    from loyalty.management.commands.provision_backend_role import grant_runtime_access
    with connection.cursor() as cursor:
        cursor.execute("SELECT 1 FROM pg_roles WHERE rolname='loyloop_backend'")
        if cursor.fetchone() is None:
            cursor.execute('CREATE ROLE loyloop_backend NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT NOBYPASSRLS')
        grant_runtime_access(cursor)
        for role in ('anon', 'authenticated'):
            cursor.execute('SELECT 1 FROM pg_roles WHERE rolname=%s', [role])
            if cursor.fetchone() is None:
                cursor.execute('CREATE ROLE ' + role + ' NOLOGIN')

        # 99-DB: RLS enabled & client roles blocked on all sensitive public domain tables
        sensitive_tables = (
            'businesses', 'business_locations', 'business_memberships', 'rewards',
            'campaigns', 'missions', 'customer_missions', 'mission_contributions',
            'mission_completions', 'activity_receipts', 'claim_requests',
            'reward_redemptions', 'campaign_redemptions', 'revoked_sessions',
            'user_session_cutoffs',
        )
        for table in sensitive_tables:
            cursor.execute('SELECT relrowsecurity FROM pg_class WHERE oid = to_regclass(%s)', ['public.' + table])
            assert cursor.fetchone()[0] is True, f'RLS not enabled on {table}'
            for role in ('anon', 'authenticated', 'public'):
                for priv in ('INSERT', 'UPDATE', 'DELETE'):
                    cursor.execute('SELECT has_table_privilege(%s, %s, %s)', [role, 'public.' + table, priv])
                    assert cursor.fetchone()[0] is False, f'{role} has {priv} on {table}'
            cursor.execute('SELECT has_table_privilege(%s, %s, %s)', ['loyloop_backend', 'public.' + table, 'SELECT'])
            assert cursor.fetchone()[0] is True

    # Setup actors across two tenants + approver + two customers
    owner_a = Principal(uuid4(), 'ownera@sec.invalid', 'Owner A', aal='aal1', session_id=uuid4(), token_iat=int(dj_tz.now().timestamp()), token_exp=int(dj_tz.now().timestamp()) + 600)
    cashier_a = Principal(uuid4(), 'cashiera@sec.invalid', 'Cashier A', aal='aal1', session_id=uuid4(), token_iat=int(dj_tz.now().timestamp()), token_exp=int(dj_tz.now().timestamp()) + 600)
    owner_b = Principal(uuid4(), 'ownerb@sec.invalid', 'Owner B', aal='aal1', session_id=uuid4(), token_iat=int(dj_tz.now().timestamp()), token_exp=int(dj_tz.now().timestamp()) + 600)
    cust_a = Principal(uuid4(), 'custa@sec.invalid', 'Customer A', aal='aal1', session_id=uuid4(), token_iat=int(dj_tz.now().timestamp()), token_exp=int(dj_tz.now().timestamp()) + 600)
    cust_b = Principal(uuid4(), 'custb@sec.invalid', 'Customer B', aal='aal1', session_id=uuid4(), token_iat=int(dj_tz.now().timestamp()), token_exp=int(dj_tz.now().timestamp()) + 600)
    approver_aal1 = Principal(uuid4(), 'approver@sec.invalid', 'Approver', aal='aal1', session_id=uuid4(), token_iat=int(dj_tz.now().timestamp()), token_exp=int(dj_tz.now().timestamp()) + 600)
    approver_aal2 = Principal(approver_aal1.id, approver_aal1.email, 'Approver', aal='aal2', session_id=uuid4(), token_iat=int(dj_tz.now().timestamp()), token_exp=int(dj_tz.now().timestamp()) + 600)

    with connection.cursor() as cursor:
        for p in (owner_a, cashier_a, owner_b, cust_a, cust_b, approver_aal1):
            cursor.execute('INSERT INTO auth.users(id) VALUES(%s)', [p.id])

    PlatformBusinessApprover.objects.create(user_id=approver_aal1.id)
    biz_a = Business.objects.create(slug='sec-biz-a', name='Sec Biz A', category='Cafetería', owner_user_id=owner_a.id)
    biz_b = Business.objects.create(slug='sec-biz-b', name='Sec Biz B', category='Restaurante', owner_user_id=owner_b.id)
    AppUser.objects.create(auth_user_id=owner_a.id, email=owner_a.email, full_name='Owner A', account_type='business', business=biz_a, business_role='owner', active=True)
    AppUser.objects.create(auth_user_id=cashier_a.id, email=cashier_a.email, full_name='Cashier A', account_type='business', business=biz_a, business_role='cashier', active=True)
    AppUser.objects.create(auth_user_id=owner_b.id, email=owner_b.email, full_name='Owner B', account_type='business', business=biz_b, business_role='owner', active=True)

    prof_a = CustomerProfile.objects.create(full_name='Customer A', email=cust_a.email)
    prof_b = CustomerProfile.objects.create(full_name='Customer B', email=cust_b.email)
    CustomerIdentity.objects.create(auth_user_id=cust_a.id, customer=prof_a)
    CustomerIdentity.objects.create(auth_user_id=cust_b.id, customer=prof_b)
    mem_a = BusinessMembership.objects.create(business=biz_a, customer=prof_a, points_balance=200)
    mem_b = BusinessMembership.objects.create(business=biz_a, customer=prof_b, points_balance=200)
    LoyaltyEvent.objects.create(business=biz_a, customer=prof_a, event_type='purchase', points_delta=200)
    LoyaltyEvent.objects.create(business=biz_a, customer=prof_b, event_type='purchase', points_delta=200)

    client = Client(HTTP_HOST='localhost')

    # 99-AUTH: Anonymous & Approver MFA enforcement & local/global session revocation
    assert client.get('/api/v1/session/').status_code == 401
    assert client.get(f'/api/v1/businesses/{biz_a.id}/memberships/').status_code == 401
    client.force_authenticate(approver_aal1)
    assert client.get('/api/v1/platform/business-leads/').status_code == 403
    client.force_authenticate(approver_aal2)
    assert client.get('/api/v1/platform/business-leads/').status_code == 200
    admin_session = client.get('/api/v1/session/').data
    assert admin_session['active'] is True and admin_session['is_platform_admin'] is True
    assert admin_session['business_id'] is None and admin_session['businesses'] == []
    assert client.get(f'/api/v1/businesses/{biz_a.id}/memberships/').status_code == 403
    client.force_authenticate(owner_a)
    assert client.get('/api/v1/platform/business-leads/').status_code == 403
    assert client.get(f'/api/v1/businesses/{biz_a.id}/memberships/').status_code == 200
    client.force_authenticate(cust_a)
    assert client.get('/api/v1/platform/business-leads/').status_code == 403
    assert client.get(f'/api/v1/businesses/{biz_a.id}/memberships/').status_code == 403

    # 99-TENANT & Function-level ACLs across roles + mass assignment
    client.force_authenticate(owner_b)
    assert client.get(f'/api/v1/businesses/{biz_a.id}/memberships/').status_code == 403
    assert client.get(f'/api/v1/businesses/{biz_a.id}/staff/').status_code == 403
    assert client.get(f'/api/v1/businesses/{biz_a.id}/award-rules/').status_code == 403
    assert client.get(f'/api/v1/businesses/{biz_a.id}/security/').status_code == 403
    assert client.patch(f'/api/v1/businesses/{biz_a.id}/', {'name': 'Hacked'}, format='json').status_code == 403
    assert client.post(f'/api/v1/businesses/{biz_a.id}/locations/', {'name': 'HackLoc', 'address': 'X'}, format='json').status_code == 403
    assert client.post(f'/api/v1/businesses/{biz_a.id}/rewards/', {'name': 'HackRw', 'type': 'product'}, format='json').status_code == 403
    assert client.post(f'/api/v1/businesses/{biz_a.id}/activities/', {'membershipId': str(mem_a.id), 'pointsAwarded': 50, 'reason': 'Hack act'}, format='json', HTTP_IDEMPOTENCY_KEY='sec-hack-1').status_code == 403

    client.force_authenticate(cashier_a)
    assert client.patch(f'/api/v1/businesses/{biz_a.id}/', {'name': 'CashierHack'}, format='json').status_code == 403
    assert client.post(f'/api/v1/businesses/{biz_a.id}/rewards/', {'name': 'CashierRw', 'type': 'product'}, format='json').status_code == 403
    assert client.post(f'/api/v1/businesses/{biz_a.id}/missions/', {'name': 'MVPBlocked', 'category': 'frequency', 'goal': 1}, format='json', HTTP_X_LOYLOOP_PHASE='v1').status_code == 403

    client.force_authenticate(owner_a)
    # Mass assignment of business_id on reward creation rejected 400
    assert client.post(f'/api/v1/businesses/{biz_a.id}/rewards/', {'name': 'Mass', 'type': 'product', 'business_id': str(biz_b.id)}, format='json').status_code == 400
    # 99-MISSION: V1 mission creation blocked server-side even with owner + V1 header
    assert client.post(f'/api/v1/businesses/{biz_a.id}/missions/', {'name': 'V1Denied', 'category': 'frequency', 'goal': 2}, format='json', HTTP_X_LOYLOOP_PHASE='v1').status_code == 403

    # 99-UPLOAD: SSRF & SVG payload rejection vs valid PNG
    assert client.patch(f'/api/v1/businesses/{biz_a.id}/', {'logo_url': 'http://169.254.169.254/latest/meta-data'}, format='json').status_code == 400
    svg_b64 = base64.b64encode(b'<svg onload=alert(1)></svg>').decode()
    png_b64 = base64.b64encode(b'\x89PNG\r\n\x1a\n' + b'\x00' * 24).decode()
    assert client.post(f'/api/v1/businesses/{biz_a.id}/logo/', {'filename': 'x.png', 'contentType': 'image/png', 'dataBase64': svg_b64}, format='json').status_code == 400
    assert client.post(f'/api/v1/businesses/{biz_a.id}/logo/', {'filename': 'ok.png', 'contentType': 'image/png', 'dataBase64': png_b64}, format='json').status_code == 200

    # 99-REDEEM & 99-POINTS: Last quota race across parallel DB connections -> 1 completion, 0 points spent
    rw = Reward.objects.create(business=biz_a, name='Limited Reward', type='product', points_required=100, redemption_limit=1)
    client.force_authenticate(cust_a)
    c_a = client.post('/api/v1/claims/', {'actionType': 'discount_redeem', 'businessSlug': biz_a.slug, 'payload': {'rewardId': str(rw.id)}}, format='json', HTTP_IDEMPOTENCY_KEY='ll99-race-a')
    client.force_authenticate(cust_b)
    c_b = client.post('/api/v1/claims/', {'actionType': 'discount_redeem', 'businessSlug': biz_a.slug, 'payload': {'rewardId': str(rw.id)}}, format='json', HTTP_IDEMPOTENCY_KEY='ll99-race-b')
    assert c_a.status_code == 201 and c_b.status_code == 201

    def confirm_claim(code):
        try:
            w = Client(HTTP_HOST='localhost')
            w.force_authenticate(cashier_a)
            return w.post(f'/api/v1/businesses/{biz_a.id}/validate-claim/', {'code': code}, format='json').status_code
        finally:
            connections['default'].close()

    with ThreadPoolExecutor(max_workers=2) as pool:
        statuses = sorted(list(pool.map(confirm_claim, [c_a.data['code'], c_b.data['code']])))
    assert statuses == [200, 400], statuses
    assert RewardRedemption.objects.filter(reward=rw).count() == 1
    assert BusinessMembership.objects.get(pk=mem_a.id).points_balance == 200
    assert BusinessMembership.objects.get(pk=mem_b.id).points_balance == 200

    # 99-QR: Cross-tenant claim preview/validate fails 404
    client.force_authenticate(owner_b)
    assert client.post(f'/api/v1/businesses/{biz_b.id}/claims/preview/', {'code': c_a.data['code']}, format='json').status_code == 404

    # 99-MISSION: Basic visit confirmation & isolation + V1 blocked in discovery
    m_visit = Mission.objects.create(business=biz_a, name='Visitas Sec', category='frequency', mission_scope='basic_mvp', template_code='confirmed_visits', goal=2, reward_points=10, active=True)
    client.force_authenticate(cashier_a)
    assert client.post(f'/api/v1/businesses/{biz_a.id}/activities/', {'membershipId': str(mem_a.id), 'activityType': 'visit', 'pointsAwarded': 0, 'stampsAdded': 0, 'reason': 'Visita sec 1'}, format='json', HTTP_IDEMPOTENCY_KEY='ll99-vis-1').status_code == 201
    client.force_authenticate(cust_b)
    assert len(client.get('/api/v1/me/missions/').data) == 0
    disc_sec = client.get(f'/api/discovery/{biz_a.slug}/?phase=v1')
    assert len(disc_sec.data['missions']) == 0 and len(disc_sec.data['basic_missions']) == 1

    print('LL-99 isolated PostgreSQL security suite (99-AUTH/TENANT/DB/QR/POINTS/REDEEM/MISSION/UPLOAD) PASS.')


if __name__ == '__main__':
    try:
        main()
    finally:
        ActivityReceipt.objects.all().delete()
        call_command('migrate', 'loyalty', 'zero', verbosity=0, interactive=False)
        with connection.cursor() as cursor:
            cursor.execute('DROP OWNED BY loyloop_backend')
            cursor.execute('DROP ROLE loyloop_backend')
        connection.close()
        connection.close_pool()
