"""Authenticated bridge for the existing Supabase account-closure contract."""
import json
from django.db import connection, transaction, DatabaseError
from django.utils import timezone
from rest_framework.exceptions import APIException, PermissionDenied
from rest_framework.response import Response
from .api import AuthenticatedView, ensure_customer
from .customer_api import strict
from .access import account_for
from .models import AppUser, PushSubscription, SecurityAuditEvent
from config.telemetry import trace
from django.db.migrations.recorder import MigrationRecorder


class ProfileUnavailable(APIException):
    status_code=503
    default_detail='El servicio de perfil no esta disponible. Intentalo mas tarde.'


def require_recent_password(principal):
    now = int(timezone.now().timestamp())
    when = getattr(principal, 'password_verified_at', 0)
    if not 0 <= now - when <= 300:
        raise PermissionDenied('Verifica tu contraseña antes de cerrar esta cuenta.')


def preserve_activity_totals(cursor, customer_id):
    # Group by tenant, calendar month and movement type. Drop actor, customer,
    # notes, codes and event IDs. Merge into the tenant's previous totals.
    cursor.execute("""
        INSERT INTO public.closed_account_activity
            (id, business_id, month, activity, count, points_delta, credit_delta_cents)
        SELECT gen_random_uuid(), business_id, date_trunc('month', created_at AT TIME ZONE 'UTC')::date,
            event_type, count(*), sum(points_delta), sum(credit_delta_cents)
        FROM public.loyalty_events WHERE customer_id = %s
        GROUP BY business_id, date_trunc('month', created_at AT TIME ZONE 'UTC')::date, event_type
        ORDER BY business_id, date_trunc('month', created_at AT TIME ZONE 'UTC')::date, event_type
        ON CONFLICT (business_id, month, activity) DO UPDATE SET
            count = closed_account_activity.count + EXCLUDED.count,
            points_delta = closed_account_activity.points_delta + EXCLUDED.points_delta,
            credit_delta_cents = closed_account_activity.credit_delta_cents + EXCLUDED.credit_delta_cents
    """, [customer_id])


def account_operation(principal, delete=False):
    # Fixed identifiers only. Session-local claims are generated from the
    # independently verified Auth principal, never from client-provided IDs.
    function='delete_loyloop_account' if delete else 'check_loyloop_account_deletion'
    try:
        with transaction.atomic():
            customer = ensure_customer(principal)
            account=account_for(principal)
            if account:
                account=AppUser.objects.select_for_update().get(pk=account.pk)
                if account.account_type=='business' and account.business_role=='owner':
                    raise PermissionDenied('Transfiere o cierra el comercio antes de eliminar esta cuenta.')
            if delete:
                PushSubscription.objects.filter(customer=customer).delete()
            with connection.cursor() as cursor:
                if delete:
                    preserve_activity_totals(cursor, customer.pk)
                cursor.execute('SELECT to_regprocedure(%s)',['public.'+function+'()'])
                if cursor.fetchone()[0] is None:
                    raise ProfileUnavailable()
                cursor.execute("SELECT set_config('request.jwt.claim.sub',%s,true),set_config('request.jwt.claims',%s,true)",
                    [str(principal.id),json.dumps({'sub':str(principal.id),'role':'authenticated'})])
                cursor.execute('SELECT public.'+function+'()')
            if delete:
                SecurityAuditEvent.objects.create(event='customer_account_closed', outcome='success',
                    actor_id=principal.id, origin='account_closure', trace_id=trace.get() or '')

    except DatabaseError:
        # PostgreSQL exception details can include email or row values.
        raise PermissionDenied('No pudimos cerrar esta cuenta. Revisa si administras un comercio o contacta al soporte.') from None


class AccountDeletionCheckView(AuthenticatedView):
    def post(self,request):
        strict(request.data,[])
        account_operation(request.user)
        return Response({'ok':True})


class AccountView(AuthenticatedView):
    def delete(self,request):
        strict(request.data,[])
        require_recent_password(request.user)
        account_operation(request.user,delete=True)
        return Response(status=204)


class AccountReadinessView(AuthenticatedView):
    def get(self,request):
        ready=MigrationRecorder(connection).migration_qs.filter(app='loyalty',name='0008_backend_account_closure').exists()
        return Response({'ready':ready})
