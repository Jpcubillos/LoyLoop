"""Enforce PostgreSQL-level ON DELETE CASCADE for mission contribution and completion tables."""
from django.db import migrations


MISSION_FKS = {
    'mission_contributions': {
        'business_id': ('businesses', 'CASCADE'),
        'customer_id': ('customer_profiles', 'CASCADE'),
        'mission_id': ('missions', 'CASCADE'),
        'customer_mission_id': ('customer_missions', 'CASCADE'),
        'activity_receipt_id': ('activity_receipts', 'CASCADE'),
    },
    'mission_completions': {
        'business_id': ('businesses', 'CASCADE'),
        'customer_id': ('customer_profiles', 'CASCADE'),
        'mission_id': ('missions', 'CASCADE'),
        'customer_mission_id': ('customer_missions', 'CASCADE'),
    },
}


def enforce_mission_fk_deletes(apps, schema_editor):
    if schema_editor.connection.vendor != 'postgresql':
        return
    q = schema_editor.quote_name
    with schema_editor.connection.cursor() as cursor:
        for name, mapping in MISSION_FKS.items():
            for column, (target, action) in mapping.items():
                cursor.execute(
                    '''SELECT c.conname FROM pg_constraint c
                       JOIN pg_attribute a ON a.attrelid=c.conrelid AND a.attnum=c.conkey[1]
                       WHERE c.conrelid=to_regclass(%s) AND c.contype='f'
                         AND c.confrelid=to_regclass(%s)
                         AND cardinality(c.conkey)=1 AND a.attname=%s''',
                    ['public.' + name, 'public.' + target, column],
                )
                rows = cursor.fetchall()
                if len(rows) != 1:
                    raise RuntimeError(
                        f'Expected one FK public.{name}.{column} -> public.{target}(id), found {len(rows)}.'
                    )
                table = 'public.' + q(name)
                constraint_name = q(rows[0][0])
                cursor.execute('ALTER TABLE ' + table + ' DROP CONSTRAINT ' + constraint_name)
                cursor.execute(
                    'ALTER TABLE ' + table + ' ADD CONSTRAINT ' + constraint_name +
                    ' FOREIGN KEY (' + q(column) + ') REFERENCES public.' + q(target) +
                    ' (id) ON DELETE ' + action + ' DEFERRABLE INITIALLY DEFERRED'
                )


class Migration(migrations.Migration):

    dependencies = [
        ('loyalty', '0016_basic_missions_mvp'),
    ]

    operations = [
        migrations.RunPython(enforce_mission_fk_deletes, migrations.RunPython.noop),
    ]
