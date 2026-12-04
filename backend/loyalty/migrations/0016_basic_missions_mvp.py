"""Basic MVP missions schema, version snapshots, contributions and completions."""
import django.contrib.postgres.functions
from django.db import migrations, models
from django.db.models import Q
import django.db.models.deletion
import django.utils.timezone
import uuid


TABLES = ('mission_contributions', 'mission_completions')
CLIENT_ROLES = ('anon', 'authenticated')


def secure_mission_tables(apps, schema_editor):
    if schema_editor.connection.vendor != 'postgresql':
        return
    with schema_editor.connection.cursor() as cursor:
        cursor.execute('SELECT rolname FROM pg_roles WHERE rolname = ANY(%s)',
                       [list(CLIENT_ROLES) + ['loyloop_backend']])
        roles = {role for role, in cursor.fetchall()}
        for name in TABLES:
            table = 'public.' + schema_editor.quote_name(name)
            cursor.execute(f'ALTER TABLE {table} ENABLE ROW LEVEL SECURITY')
            cursor.execute(f'REVOKE ALL PRIVILEGES ON TABLE {table} FROM PUBLIC')
            for role in roles.intersection(CLIENT_ROLES):
                cursor.execute(f'REVOKE ALL PRIVILEGES ON TABLE {table} FROM {schema_editor.quote_name(role)}')
            if 'loyloop_backend' in roles:
                cursor.execute(f'GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE {table} TO loyloop_backend')
                cursor.execute(f'DROP POLICY IF EXISTS loyloop_django_runtime ON {table}')
                cursor.execute(
                    f'CREATE POLICY loyloop_django_runtime ON {table} '
                    'FOR ALL TO loyloop_backend USING (true) WITH CHECK (true)'
                )


class Migration(migrations.Migration):

    dependencies = [
        ('loyalty', '0015_commercial_benefits_mvp'),
    ]

    operations = [
        migrations.RemoveConstraint(
            model_name='activityreceipt',
            name='activity_nonzero_grant_ck',
        ),
        migrations.AddField(
            model_name='activityreceipt',
            name='activity_type',
            field=models.CharField(choices=[('purchase', 'purchase'), ('visit', 'visit')], db_default='purchase', default='purchase', max_length=16),
        ),
        migrations.AddField(
            model_name='activityreceipt',
            name='status',
            field=models.CharField(choices=[('confirmed', 'confirmed'), ('reversed', 'reversed')], db_default='confirmed', default='confirmed', max_length=16),
        ),
        migrations.AddConstraint(
            model_name='activityreceipt',
            constraint=models.CheckConstraint(
                condition=Q(points_awarded__gt=0) | Q(stamps_awarded__gt=0) | Q(activity_type='visit'),
                name='activity_nonzero_grant_ck',
            ),
        ),
        migrations.AddField(
            model_name='mission',
            name='mission_scope',
            field=models.CharField(choices=[('basic_mvp', 'basic_mvp'), ('v1_custom', 'v1_custom')], db_default='v1_custom', default='v1_custom', max_length=16),
        ),
        migrations.AddField(
            model_name='mission',
            name='redemption_limit',
            field=models.PositiveIntegerField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name='mission',
            name='rule_version',
            field=models.PositiveIntegerField(db_default=1, default=1),
        ),
        migrations.AddField(
            model_name='mission',
            name='template_code',
            field=models.CharField(blank=True, choices=[('confirmed_visits', 'confirmed_visits'), ('confirmed_purchases', 'confirmed_purchases')], max_length=32, null=True),
        ),
        migrations.AddConstraint(
            model_name='mission',
            constraint=models.CheckConstraint(condition=Q(mission_scope__in=['basic_mvp', 'v1_custom']), name='missions_scope_check'),
        ),
        migrations.AddConstraint(
            model_name='mission',
            constraint=models.CheckConstraint(
                condition=Q(mission_scope='v1_custom') | Q(template_code__in=['confirmed_visits', 'confirmed_purchases']),
                name='missions_basic_template_ck',
            ),
        ),
        migrations.AddConstraint(
            model_name='mission',
            constraint=models.UniqueConstraint(
                condition=Q(active=True, mission_scope='basic_mvp'),
                fields=['business', 'template_code'],
                name='missions_basic_active_tpl_uk',
            ),
        ),
        migrations.AddField(
            model_name='customermission',
            name='frozen_goal',
            field=models.IntegerField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name='customermission',
            name='frozen_rule_snapshot',
            field=models.JSONField(db_default={}, default=dict),
        ),
        migrations.AddField(
            model_name='customermission',
            name='frozen_rule_version',
            field=models.PositiveIntegerField(db_default=1, default=1),
        ),
        migrations.AddField(
            model_name='customermission',
            name='status',
            field=models.CharField(choices=[('pending', 'pending'), ('completed', 'completed')], db_default='pending', default='pending', max_length=16),
        ),
        migrations.CreateModel(
            name='MissionContribution',
            fields=[
                ('id', models.UUIDField(db_default=django.contrib.postgres.functions.RandomUUID(), default=uuid.uuid4, primary_key=True, serialize=False)),
                ('reversed_at', models.DateTimeField(blank=True, null=True)),
                ('reversal_reason', models.TextField(blank=True, null=True)),
                ('reversed_by_user_id', models.UUIDField(blank=True, null=True)),
                ('created_at', models.DateTimeField(db_default=django.contrib.postgres.functions.TransactionNow(), default=django.utils.timezone.now)),
                ('activity_receipt', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='mission_contributions', to='loyalty.activityreceipt')),
                ('business', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, to='loyalty.business')),
                ('customer', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, to='loyalty.customerprofile')),
                ('customer_mission', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='contributions', to='loyalty.customermission')),
                ('mission', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, to='loyalty.mission')),
            ],
            options={
                'db_table': 'mission_contributions',
            },
        ),
        migrations.CreateModel(
            name='MissionCompletion',
            fields=[
                ('id', models.UUIDField(db_default=django.contrib.postgres.functions.RandomUUID(), default=uuid.uuid4, primary_key=True, serialize=False)),
                ('completed_at', models.DateTimeField(db_default=django.contrib.postgres.functions.TransactionNow(), default=django.utils.timezone.now)),
                ('reward_points_awarded', models.IntegerField(db_default=0, default=0)),
                ('result_snapshot', models.JSONField(db_default={}, default=dict)),
                ('business', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, to='loyalty.business')),
                ('customer', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, to='loyalty.customerprofile')),
                ('customer_mission', models.OneToOneField(on_delete=django.db.models.deletion.CASCADE, related_name='completion', to='loyalty.customermission')),
                ('mission', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, to='loyalty.mission')),
            ],
            options={
                'db_table': 'mission_completions',
            },
        ),
        migrations.AddConstraint(
            model_name='missioncontribution',
            constraint=models.UniqueConstraint(fields=['customer_mission', 'activity_receipt'], name='mission_contrib_cm_receipt_uk'),
        ),
        migrations.AddIndex(
            model_name='missioncontribution',
            index=models.Index(fields=['business', 'customer'], name='mission_contrib_biz_cust_idx'),
        ),
        migrations.AddIndex(
            model_name='missioncompletion',
            index=models.Index(fields=['business', 'customer'], name='mission_comp_biz_cust_idx'),
        ),
        migrations.RunPython(secure_mission_tables, migrations.RunPython.noop),
    ]
