"""Append-only runtime audit sink. Never persist request bodies, JWT or raw URLs."""
from django.db import connection, transaction, DatabaseError
from django.conf import settings
from prometheus_client import Counter
import logging

FAILURES = Counter('loyloop_audit_storage_failures_total','Failed durable audit writes')


def persist_audit(*, event, outcome, actor_id, tenant_id, origin='', trace_id=''):
    if not settings.configured or 'loyalty' not in settings.INSTALLED_APPS or connection.vendor != 'postgresql':
        return
    from .models import SecurityAuditEvent
    try:
        with transaction.atomic():
            SecurityAuditEvent.objects.create(event=event,outcome=outcome,actor_id=actor_id,
                tenant_id=tenant_id,origin=origin[:200],trace_id=trace_id or '')
    except DatabaseError:
        # The domain write may already have committed. Alert, do not report a false rollback.
        FAILURES.inc()
        logging.getLogger('loyloop.audit').error('{"event":"audit_storage_failure"}')
