"""LL-17: store append-only local level threshold history on existing tenant row."""
from django.db import migrations, models

class Migration(migrations.Migration):
    dependencies = [('loyalty', '0018_business_logo_bucket')]
    operations = [migrations.AddField(model_name='business', name='local_tier_rules',
        field=models.JSONField(default=list, db_default=[]))]
