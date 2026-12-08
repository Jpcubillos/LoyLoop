from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [('loyalty', '0020_mvp_batch2')]
    operations = [
        migrations.AddField(
            model_name='business', name='platform_suspended',
            field=models.BooleanField(default=False, db_default=False),
        ),
    ]
