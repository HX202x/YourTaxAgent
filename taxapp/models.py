from django.conf import settings
from django.db import models


class Invoice(models.Model):
    filename = models.CharField(max_length=255)
    original = models.BinaryField()
    checksum = models.CharField(max_length=64, unique=True)
    format = models.CharField(max_length=24)
    data = models.JSONField()
    findings = models.JSONField()
    simulated = models.BooleanField(default=False)
    uploaded_at = models.DateTimeField(auto_now_add=True)
    uploaded_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)


class Analysis(models.Model):
    invoice = models.ForeignKey(Invoice, on_delete=models.CASCADE, related_name="analyses")
    category = models.CharField(max_length=80)
    reason = models.TextField()
    evidence = models.TextField(blank=True)
    model = models.CharField(max_length=100)
    created_at = models.DateTimeField(auto_now_add=True)


class Review(models.Model):
    invoice = models.ForeignKey(Invoice, on_delete=models.CASCADE, related_name="reviews")
    analysis = models.ForeignKey(Analysis, null=True, on_delete=models.PROTECT)
    reviewer = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    category = models.CharField(max_length=80)
    decision = models.CharField(max_length=16)
    note = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
