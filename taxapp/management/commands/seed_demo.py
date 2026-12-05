import hashlib
import json
import os
from pathlib import Path

from django.contrib.auth.models import Group, User
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from taxapp.demo_upload import SAMPLES
from taxapp.invoices import parse
from taxapp.models import Analysis, Invoice
from taxapp.urls import DEMO_USERNAME, EXAMPLE_ANALYSIS_MODEL, ROLES, store_demo_invoice

SAMPLE_PATH = Path(__file__).resolve().parents[2] / "fixtures" / "xrechnung-demo-2026-002.xml"
SAMPLE = SAMPLE_PATH.read_bytes()
VALIDATION_ARTIFACT = Path("/opt/validator/demo-validation.json")


def demo_account(username, role, password):
    if len(password) < 16:
        raise CommandError(f"Das Passwort für {username} muss mindestens 16 Zeichen enthalten.")
    group = Group.objects.get(name=role)
    user, created = User.objects.get_or_create(username=username)
    if not created and (user.is_staff or user.is_superuser or not user.groups.filter(pk=group.pk).exists()):
        raise CommandError(f"Der Benutzername {username} ist bereits vergeben.")
    if created or not user.check_password(password):
        user.set_password(password)
        user.save(update_fields=["password"])
    user.groups.set([group])
    return user


class Command(BaseCommand):
    help = "Richtet den Demo-Zugang und eine fiktive XRechnung ein."

    @transaction.atomic
    def handle(self, *args, **options):
        for role in ROLES:
            Group.objects.get_or_create(name=role)
        previous = User.objects.filter(username="bewerbung").first()
        if previous:
            if (previous.is_staff or previous.is_superuser
                    or not previous.groups.filter(name="Erfassung").exists()
                    or User.objects.filter(username=DEMO_USERNAME).exists()):
                raise CommandError("Der bisherige Demo-Zugang kann nicht eindeutig umbenannt werden.")
            previous.username = DEMO_USERNAME
            previous.save(update_fields=["username"])
        user = demo_account(DEMO_USERNAME, "Erfassung", os.getenv("DEMO_PASSWORD", ""))
        for username, role in (("demo-pruefung", "Prüfung"), ("demo-admin", "Administration")):
            User.objects.filter(username=username, groups__name=role,
                                is_staff=False, is_superuser=False).update(is_active=False)
        kind, data, findings = parse(SAMPLE, SAMPLE_PATH.name)
        checksum = hashlib.sha256(SAMPLE).hexdigest()
        invoice, created = Invoice.objects.get_or_create(checksum=checksum,
            defaults={"filename": SAMPLE_PATH.name, "original": SAMPLE, "format": kind,
                      "data": data, "findings": findings, "uploaded_by": user, "simulated": True})
        if created:
            Analysis.objects.create(invoice=invoice, category="Software-Abonnements",
                reason="Die Rechnungsposition beschreibt eine jährliche Softwarelizenz.",
                evidence="Software-Jahreslizenz", model=EXAMPLE_ANALYSIS_MODEL)
        if invoice.simulated and os.getenv("VALIDATOR_COMMAND"):
            if VALIDATION_ARTIFACT.is_file():
                artifact = json.loads(VALIDATION_ARTIFACT.read_text(encoding="utf-8"))
                if artifact["sha256"] != checksum or artifact["result"].get("status") != "accepted":
                    raise CommandError("KoSIT-Prüfergebnis passt nicht zur Demo-Rechnung.")
                if invoice.validation != artifact["result"]:
                    invoice.validation = artifact["result"]
                    invoice.save(update_fields=["validation"])
            elif invoice.validation.get("status") != "accepted":
                invoice.validation = {"status": "pending", "findings": []}
                invoice.save(update_fields=["validation"])
        for sample in SAMPLES:
            store_demo_invoice(sample, user)
