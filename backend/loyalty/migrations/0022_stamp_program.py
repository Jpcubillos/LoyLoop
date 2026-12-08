from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [('loyalty', '0021_platform_suspension')]
    operations = [
        migrations.AddField(model_name='business', name='stamp_program_rules',
                            field=models.JSONField(default=list, db_default=[])),
        migrations.AddField(model_name='stampcard', name='program_snapshot',
                            field=models.JSONField(default=dict, db_default={})),
        migrations.AddField(model_name='stampcompletion', name='program_snapshot',
                            field=models.JSONField(default=dict, db_default={})),
    ]
