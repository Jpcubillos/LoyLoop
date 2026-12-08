from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [('loyalty', '0022_stamp_program')]
    operations = [
        migrations.AddField(model_name='customerprofile', name='in_app_notices',
                            field=models.BooleanField(default=True, db_default=True)),
    ]
