"""Deliver committed loyalty events after explicit, device-specific opt-in."""
from datetime import timedelta

from django.db import connection, transaction
from django.utils import timezone

from . import expo_push
from .models import PushDelivery, PushSubscription


EXPIRATION = timedelta(days=1)


def enqueue_notice(event):
    subscriptions = PushSubscription.objects.filter(customer_id=event.customer_id)
    PushDelivery.objects.bulk_create(
        [PushDelivery(subscription_id=pk, event=event)
         for pk in subscriptions.values_list('pk', flat=True)],
        ignore_conflicts=True,
    )


def register_device(customer, principal, token):
    with transaction.atomic():
        with connection.cursor() as cursor:
            cursor.execute('SELECT pg_advisory_xact_lock(hashtextextended(%s, 85))', [token])
        existing = PushSubscription.objects.select_for_update().filter(token=token).first()
        if existing and existing.session_id == principal.session_id and existing.customer_id == customer.pk:
            return
        if existing:
            existing.delete()
        PushSubscription.objects.create(customer=customer, auth_user_id=principal.id,
                                        session_id=principal.session_id, token=token)


def step(send=expo_push.post):
    now = timezone.now()
    with transaction.atomic():
        row = (PushDelivery.objects.select_for_update(skip_locked=True).select_related('subscription')
               .filter(status__in=('queued', 'accepted'), available_at__lte=now, created_at__gte=now-EXPIRATION)
               .order_by('available_at', 'id').first())
        if row is None:
            return False
        sending = row.status == 'queued'
        # Record an attempt before calling Expo. If the process loses an ambiguous
        # response, retain the inbox alert without sending a second copy.
        if sending:
            row.status = 'attempted'
        row.available_at = now + timedelta(minutes=2)
        row.save(update_fields=['status', 'available_at'])
        subscription_id = row.subscription_id
        receipt_id = row.receipt_id
    if not PushSubscription.objects.filter(pk=subscription_id).exists():
        return True
    if sending:
        response = send(expo_push.SEND_URL, {
            'to': row.subscription.token, 'title': 'LoyLoop', 'body': 'Tienes una novedad en la app.',
            'channelId': 'loyloop-activity', 'ttl': 3600,
        })
        data = response.get('data') if isinstance(response, dict) else None
        outcome, receipt_id = expo_push.classify(data)
        if outcome == 'accepted' and not receipt_id:
            outcome = 'failed'
    else:
        response = send(expo_push.RECEIPTS_URL, {'ids': [receipt_id]})
        data = response.get('data') if isinstance(response, dict) else None
        if not isinstance(data, dict) or receipt_id not in data:
            return True
        outcome, _ = expo_push.classify(data[receipt_id])
        outcome = 'delivered' if outcome == 'accepted' else outcome
    if outcome == 'unregistered':
        PushSubscription.objects.filter(pk=subscription_id).delete()
    else:
        if outcome == 'retry':
            outcome = 'queued' if sending else 'accepted'
        PushDelivery.objects.filter(pk=row.pk).update(status=outcome, receipt_id=receipt_id)
    return True
