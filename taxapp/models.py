from django.conf import settings
from django.db import models


class Invoice(models.Model):
    filename = models.CharField(max_length=255)
    original = models.BinaryField()
    checksum = models.CharField(max_length=64, unique=True)
    format = models.CharField(max_length=24)
    data = models.JSONField()
    findings = models.JSONField()
    validation = models.JSONField(default=dict)
    simulated = models.BooleanField(default=False)
    uploaded_at = models.DateTimeField(auto_now_add=True)
    uploaded_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    assigned_reviewer = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True,
                                          on_delete=models.SET_NULL, related_name="assigned_invoices")


class Analysis(models.Model):
    invoice = models.ForeignKey(Invoice, on_delete=models.CASCADE, related_name="analyses")
    category = models.CharField(max_length=80)
    reason = models.TextField()
    evidence = models.TextField(blank=True)
    model = models.CharField(max_length=100)
    policy_reference = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)


class Review(models.Model):
    invoice = models.ForeignKey(Invoice, on_delete=models.CASCADE, related_name="reviews")
    analysis = models.ForeignKey(Analysis, null=True, on_delete=models.PROTECT)
    reviewer = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    category = models.CharField(max_length=80)
    decision = models.CharField(max_length=16)
    note = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)


class ExportJob(models.Model):
    requested_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    month = models.CharField(max_length=7)
    rows = models.JSONField()
    csv = models.BinaryField(null=True)
    status = models.CharField(max_length=12, default="queued")
    attempts = models.PositiveSmallIntegerField(default=0)
    lease_until = models.DateTimeField(null=True)
    created_at = models.DateTimeField(auto_now_add=True)
