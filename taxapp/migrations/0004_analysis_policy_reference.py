from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("taxapp", "0003_invoice_assigned_reviewer")]
    operations = [
        migrations.AddField(model_name="analysis", name="policy_reference",
                            field=models.JSONField(blank=True, default=dict)),
    ]
