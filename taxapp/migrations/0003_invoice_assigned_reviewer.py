from django.conf import settings
from django.db import migrations, models
from django.db.models import deletion


class Migration(migrations.Migration):
    dependencies = [
        ("taxapp", "0002_extensions"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]
    operations = [
        migrations.AddField(
            model_name="invoice",
            name="assigned_reviewer",
            field=models.ForeignKey(blank=True, null=True, on_delete=deletion.SET_NULL,
                                    related_name="assigned_invoices", to=settings.AUTH_USER_MODEL),
        ),
    ]
