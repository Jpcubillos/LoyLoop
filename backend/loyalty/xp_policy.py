"""LL-251 provisional v1 policy; no conversion of local loyalty points."""
from django.db.models import Sum

VERSION = 1
AWARDS = {'visit': 10, 'purchase': 20}
LEVELS = ((0, 'Bronce'), (1000, 'Plata'), (2500, 'Oro'), (5000, 'Platino'))


def activity_xp(activity_type):
    return AWARDS.get(activity_type, 0)


def progress(total):
    if total < 0:
        raise ValueError('XP ledger is inconsistent')
    index = max(i for i, (minimum, _) in enumerate(LEVELS) if total >= minimum)
    next_level = LEVELS[min(index + 1, len(LEVELS) - 1)]
    return {'xp': total, 'level': LEVELS[index][1], 'nextLevel': next_level[1],
            'nextXp': next_level[0], 'atMaxLevel': index == len(LEVELS)-1, 'ruleVersion': VERSION}


def customer_progress(customer):
    from .models import ActivityReceipt
    # Each receipt is an immutable grant snapshot; reversed_at is its unique compensating entry.
    # One aggregate over confirmed receipts is equivalent to sum(grants)-sum(reversals).
    total = ActivityReceipt.objects.filter(customer=customer, status='confirmed',
        reversed_at__isnull=True).aggregate(total=Sum('xp_awarded'))['total'] or 0
    return progress(total)
