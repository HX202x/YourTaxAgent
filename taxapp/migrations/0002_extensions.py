from django.conf import settings
from django.db import migrations, models
from django.db.models import deletion


class Migration(migrations.Migration):
    dependencies = [
        ("taxapp", "0001_initial"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]
    operations = [
        migrations.AddField(model_name="invoice", name="validation", field=models.JSONField(default=dict)),
        migrations.CreateModel(name="ExportJob", fields=[
            ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
            ("month", models.CharField(max_length=7)),
            ("rows", models.JSONField()),
            ("csv", models.BinaryField(null=True)),
            ("status", models.CharField(default="queued", max_length=12)),
            ("attempts", models.PositiveSmallIntegerField(default=0)),
            ("lease_until", models.DateTimeField(null=True)),
            ("created_at", models.DateTimeField(auto_now_add=True)),
            ("requested_by", models.ForeignKey(on_delete=deletion.PROTECT, to=settings.AUTH_USER_MODEL)),
        ]),
    ]
