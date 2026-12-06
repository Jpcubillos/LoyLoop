from django.db import migrations, models
from django.contrib.postgres.functions import RandomUUID, TransactionNow
from django.utils import timezone
import uuid


def seed_xp(apps, schema_editor):
    # Freeze v1 amounts here, never import mutable application policy into a migration.
    receipt = apps.get_model('loyalty', 'ActivityReceipt')
    for activity, amount in [('visit', 10), ('purchase', 20)]:
        receipt.objects.using(schema_editor.connection.alias).filter(activity_type=activity).update(xp_awarded=amount, xp_rule_version=1)


def secure_audit(apps, editor):
    if editor.connection.vendor != 'postgresql':
        return
    with editor.connection.cursor() as cursor:
        cursor.execute('ALTER TABLE public.security_audit_events ENABLE ROW LEVEL SECURITY')
        cursor.execute('REVOKE ALL ON TABLE public.security_audit_events FROM PUBLIC')
        cursor.execute("SELECT rolname FROM pg_roles WHERE rolname IN ('anon','authenticated','loyloop_backend')")
        roles = {row[0] for row in cursor.fetchall()}
        for role in roles:
            cursor.execute('REVOKE ALL ON TABLE public.security_audit_events FROM '+editor.quote_name(role))
        if 'loyloop_backend' in roles:
            cursor.execute('GRANT SELECT, INSERT ON TABLE public.security_audit_events TO loyloop_backend')
            cursor.execute('CREATE POLICY loyloop_audit_read ON public.security_audit_events FOR SELECT TO loyloop_backend USING (true)')
            cursor.execute('CREATE POLICY loyloop_audit_append ON public.security_audit_events FOR INSERT TO loyloop_backend WITH CHECK (true)')


class Migration(migrations.Migration):
    dependencies = [('loyalty', '0019_local_tier_rules')]
    operations = [
        migrations.AddField(model_name='appuser', name='location_scope', field=models.JSONField(default=list, db_default=[])),
        migrations.AddField(model_name='activityreceipt', name='xp_awarded', field=models.PositiveIntegerField(default=0, db_default=0)),
        migrations.AddField(model_name='activityreceipt', name='xp_rule_version', field=models.PositiveIntegerField(default=1, db_default=1)),
        migrations.AddField(model_name='businessplanassignment', name='change_history', field=models.JSONField(default=list, db_default=[])),
        migrations.AddField(model_name='claimrequest', name='offer_snapshot', field=models.JSONField(default=dict, db_default={})),
        migrations.AddField(model_name='reward', name='offer_version', field=models.PositiveIntegerField(default=1, db_default=1)),
        migrations.AddField(model_name='campaign', name='offer_version', field=models.PositiveIntegerField(default=1, db_default=1)),
        *[operation for model in ('reward', 'campaign') for operation in (
            migrations.AddField(model_name=model, name='minimum_tier', field=models.CharField(max_length=16, default='Miembro', db_default='Miembro', choices=[(v,v) for v in ('Miembro','Frecuente','Distinguido','VIP')])),
            migrations.AddField(model_name=model, name='minimum_stamps', field=models.PositiveIntegerField(default=0, db_default=0)),
            migrations.AddField(model_name=model, name='location_scope', field=models.JSONField(default=list, db_default=[])),
        )],
        migrations.CreateModel(name='SecurityAuditEvent',fields=[
            ('id',models.UUIDField(primary_key=True,default=uuid.uuid4,db_default=RandomUUID(),serialize=False)),
            ('event',models.CharField(max_length=40)),('outcome',models.CharField(max_length=16)),
            ('actor_id',models.UUIDField(null=True)),('tenant_id',models.UUIDField(null=True)),
            ('origin',models.CharField(max_length=200,blank=True,default='',db_default='')),
            ('trace_id',models.CharField(max_length=32,blank=True,default='',db_default='')),
            ('created_at',models.DateTimeField(default=timezone.now,db_default=TransactionNow())),
        ],options={'db_table':'security_audit_events','indexes':[models.Index(fields=['tenant_id','created_at'],name='security_audit_tenant_ts_idx')]}),
        migrations.RunPython(secure_audit,migrations.RunPython.noop),
        migrations.RunPython(seed_xp, migrations.RunPython.noop),
    ]
