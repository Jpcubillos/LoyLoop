"""Commercial benefits validity windows, quotas, and idempotency (LL-126)."""
from django.db import migrations, models
from django.db.models import F, Q


class Migration(migrations.Migration):

    dependencies = [
        ('loyalty', '0014_business_settings_locations'),
    ]

    operations = [
        migrations.AddField(
            model_name='reward',
            name='ends_at',
            field=models.DateTimeField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name='reward',
            name='idempotency_fingerprint',
            field=models.CharField(blank=True, max_length=64, null=True),
        ),
        migrations.AddField(
            model_name='reward',
            name='idempotency_key',
            field=models.CharField(blank=True, max_length=128, null=True),
        ),
        migrations.AddField(
            model_name='reward',
            name='starts_at',
            field=models.DateTimeField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name='campaign',
            name='idempotency_fingerprint',
            field=models.CharField(blank=True, max_length=64, null=True),
        ),
        migrations.AddField(
            model_name='campaign',
            name='idempotency_key',
            field=models.CharField(blank=True, max_length=128, null=True),
        ),
        migrations.AddConstraint(
            model_name='reward',
            constraint=models.CheckConstraint(
                condition=Q(starts_at__isnull=True) | Q(ends_at__isnull=True) | Q(ends_at__gt=F('starts_at')),
                name='rewards_valid_window_ck',
            ),
        ),
        migrations.AddConstraint(
            model_name='reward',
            constraint=models.CheckConstraint(
                condition=Q(redemption_limit__isnull=True) | Q(redemption_limit__gte=1),
                name='rewards_redemption_limit_ck',
            ),
        ),
        migrations.AddConstraint(
            model_name='reward',
            constraint=models.UniqueConstraint(
                condition=Q(idempotency_key__isnull=False),
                fields=['business', 'idempotency_key'],
                name='rewards_biz_idem_uk',
            ),
        ),
        migrations.AddConstraint(
            model_name='campaign',
            constraint=models.CheckConstraint(
                condition=Q(starts_at__isnull=True) | Q(ends_at__isnull=True) | Q(ends_at__gt=F('starts_at')),
                name='campaigns_valid_window_ck',
            ),
        ),
        migrations.AddConstraint(
            model_name='campaign',
            constraint=models.CheckConstraint(
                condition=Q(redemption_limit__isnull=True) | Q(redemption_limit__gte=1),
                name='campaigns_redemption_limit_ck',
            ),
        ),
        migrations.AddConstraint(
            model_name='campaign',
            constraint=models.UniqueConstraint(
                condition=Q(idempotency_key__isnull=False),
                fields=['business', 'idempotency_key'],
                name='campaigns_biz_idem_uk',
            ),
        ),
    ]
