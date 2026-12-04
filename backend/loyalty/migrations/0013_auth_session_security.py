"""Session revocation and per-business MFA policy enforcement (LL-96)."""
import django.contrib.postgres.functions
from django.db import migrations, models
import django.utils.timezone


TABLES = ('revoked_sessions', 'user_session_cutoffs')
CLIENT_ROLES = ('anon', 'authenticated')


def secure_auth_tables(apps, schema_editor):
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
        ('loyalty', '0012_business_locations_and_boundary'),
    ]

    operations = [
        migrations.AddField(
            model_name='business',
            name='mfa_required',
            field=models.BooleanField(db_default=False, default=False),
        ),
        migrations.CreateModel(
            name='RevokedSession',
            fields=[
                ('session_id', models.UUIDField(primary_key=True, serialize=False)),
                ('auth_user_id', models.UUIDField(db_index=True)),
                ('reason', models.CharField(db_default='logout', default='logout', max_length=32)),
                ('revoked_at', models.DateTimeField(db_default=django.contrib.postgres.functions.TransactionNow(), default=django.utils.timezone.now)),
                ('expires_at', models.DateTimeField(db_index=True)),
            ],
            options={
                'db_table': 'revoked_sessions',
            },
        ),
        migrations.CreateModel(
            name='UserSessionCutoff',
            fields=[
                ('auth_user_id', models.UUIDField(primary_key=True, serialize=False)),
                ('revoked_before', models.DateTimeField()),
                ('reason', models.CharField(db_default='global_logout', default='global_logout', max_length=32)),
                ('updated_at', models.DateTimeField(db_default=django.contrib.postgres.functions.TransactionNow(), default=django.utils.timezone.now)),
            ],
            options={
                'db_table': 'user_session_cutoffs',
            },
        ),
        migrations.RunPython(secure_auth_tables, migrations.RunPython.noop),
    ]
