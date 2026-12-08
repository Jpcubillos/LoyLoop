"""Anonymize retained security events of accounts beyond their approved retention."""
from datetime import timedelta

from django.core.management.base import BaseCommand, CommandError
from django.db import DatabaseError, transaction
from django.utils import timezone

from loyalty.models import SecurityAuditEvent


def retained_rows(days, *, now=None):
    cutoff = (now or timezone.now()) - timedelta(days=days)
    closed = (SecurityAuditEvent.objects.filter(event='customer_account_closed',
        outcome='success', created_at__lte=cutoff, actor_id__isnull=False)
        .order_by().values('actor_id'))
    return SecurityAuditEvent.objects.filter(actor_id__in=closed, created_at__lte=cutoff)


class Command(BaseCommand):
    help = 'Count or anonymize expired actor identifiers of closed customer accounts.'

    def add_arguments(self, parser):
        parser.add_argument('--retention-days', type=int, required=True)
        parser.add_argument('--apply', action='store_true')

    def handle(self, *args, **options):
        days = options['retention_days']
        if not 1 <= days <= 36500:
            raise CommandError('Retention must be 1–36500 days.')
        rows = retained_rows(days)
        if not options['apply']:
            self.stdout.write(f'Eligible rows: {rows.count()}')
            return
        try:
            with transaction.atomic():
                updated = rows.update(actor_id=None)
        except DatabaseError:
            raise CommandError('The maintenance role could not apply retention.') from None
        self.stdout.write(f'Anonymized rows: {updated}')
