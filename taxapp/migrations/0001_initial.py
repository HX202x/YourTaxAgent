from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion as deletion


class Migration(migrations.Migration):
    initial = True
    dependencies = [migrations.swappable_dependency(settings.AUTH_USER_MODEL)]
    operations = [
        migrations.CreateModel(name="Invoice", fields=[
            ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
            ("filename", models.CharField(max_length=255)),
            ("original", models.BinaryField()),
            ("checksum", models.CharField(max_length=64, unique=True)),
            ("format", models.CharField(max_length=24)),
            ("data", models.JSONField()),
            ("findings", models.JSONField()),
            ("simulated", models.BooleanField(default=False)),
            ("uploaded_at", models.DateTimeField(auto_now_add=True)),
            ("uploaded_by", models.ForeignKey(on_delete=deletion.PROTECT, to=settings.AUTH_USER_MODEL)),
        ]),
        migrations.CreateModel(name="Analysis", fields=[
            ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
            ("category", models.CharField(max_length=80)),
            ("reason", models.TextField()),
            ("evidence", models.TextField(blank=True)),
            ("model", models.CharField(max_length=100)),
            ("created_at", models.DateTimeField(auto_now_add=True)),
            ("invoice", models.ForeignKey(on_delete=deletion.CASCADE, related_name="analyses", to="taxapp.invoice")),
        ]),
        migrations.CreateModel(name="Review", fields=[
            ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
            ("category", models.CharField(max_length=80)),
            ("decision", models.CharField(max_length=16)),
            ("note", models.TextField(blank=True)),
            ("created_at", models.DateTimeField(auto_now_add=True)),
            ("analysis", models.ForeignKey(null=True, on_delete=deletion.PROTECT, to="taxapp.analysis")),
            ("invoice", models.ForeignKey(on_delete=deletion.CASCADE, related_name="reviews", to="taxapp.invoice")),
            ("reviewer", models.ForeignKey(on_delete=deletion.PROTECT, to=settings.AUTH_USER_MODEL)),
        ]),
    ]
