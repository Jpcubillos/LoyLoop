"""Business public settings, hours, location coordinates, and historical location snapshots (LL-129)."""
import django.contrib.postgres.functions
from django.db import migrations, models
from django.db.models import Q
import django.db.models.deletion
import django.utils.timezone


class Migration(migrations.Migration):

    dependencies = [
        ('loyalty', '0013_auth_session_security'),
    ]

    operations = [
        migrations.AddField(
            model_name='business',
            name='is_published',
            field=models.BooleanField(db_default=True, default=True),
        ),
        migrations.AddField(
            model_name='business',
            name='opening_hours',
            field=models.JSONField(db_default={}, default=dict),
        ),
        migrations.AddField(
            model_name='business',
            name='timezone',
            field=models.CharField(db_default='America/Bogota', default='America/Bogota', max_length=64),
        ),
        migrations.AddField(
            model_name='businesslocation',
            name='is_primary',
            field=models.BooleanField(db_default=False, default=False),
        ),
        migrations.AddField(
            model_name='businesslocation',
            name='latitude',
            field=models.FloatField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name='businesslocation',
            name='longitude',
            field=models.FloatField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name='businesslocation',
            name='opening_hours',
            field=models.JSONField(db_default={}, default=dict),
        ),
        migrations.AddField(
            model_name='businesslocation',
            name='timezone',
            field=models.CharField(db_default='America/Bogota', default='America/Bogota', max_length=64),
        ),
        migrations.AddField(
            model_name='businesslocation',
            name='updated_at',
            field=models.DateTimeField(db_default=django.contrib.postgres.functions.TransactionNow(), default=django.utils.timezone.now),
        ),
        migrations.AddConstraint(
            model_name='businesslocation',
            constraint=models.CheckConstraint(
                condition=Q(latitude__isnull=True) | (Q(latitude__gte=-90.0) & Q(latitude__lte=90.0)),
                name='business_location_lat_range_ck',
            ),
        ),
        migrations.AddConstraint(
            model_name='businesslocation',
            constraint=models.CheckConstraint(
                condition=Q(longitude__isnull=True) | (Q(longitude__gte=-180.0) & Q(longitude__lte=180.0)),
                name='business_location_lon_range_ck',
            ),
        ),
        migrations.AddConstraint(
            model_name='businesslocation',
            constraint=models.CheckConstraint(
                condition=(Q(latitude__isnull=True) & Q(longitude__isnull=True))
                | (Q(latitude__isnull=False) & Q(longitude__isnull=False)),
                name='business_location_coords_pair_ck',
            ),
        ),
        migrations.AddField(
            model_name='claimrequest',
            name='location',
            field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='+', to='loyalty.businesslocation'),
        ),
        migrations.AddField(
            model_name='claimrequest',
            name='location_snapshot',
            field=models.JSONField(db_default={}, default=dict),
        ),
        migrations.AddField(
            model_name='activityreceipt',
            name='location',
            field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='+', to='loyalty.businesslocation'),
        ),
        migrations.AddField(
            model_name='activityreceipt',
            name='location_snapshot',
            field=models.JSONField(db_default={}, default=dict),
        ),
    ]
