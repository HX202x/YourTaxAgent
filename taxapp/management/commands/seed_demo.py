import hashlib
import os
from pathlib import Path

from django.contrib.auth.models import Group, User
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from taxapp.extensions import validate_xml
from taxapp.invoices import parse
from taxapp.models import Analysis, Invoice, Review
from taxapp.urls import ROLES

SAMPLE_PATH = Path(__file__).resolve().parents[2] / "fixtures" / "xrechnung-demo-2026-002.xml"
SAMPLE = SAMPLE_PATH.read_bytes()


class Command(BaseCommand):
    help = "Erstellt einen Einladungszugang und eine fiktive XRechnung im UBL-Format."

    @transaction.atomic
    def handle(self, *args, **options):
        password = os.getenv("DEMO_PASSWORD", "")
        if len(password) < 16:
            raise CommandError("DEMO_PASSWORD muss mindestens 16 Zeichen enthalten.")
        name = os.getenv("DEMO_USERNAME", "bewerbung")
        for role in ROLES:
            Group.objects.get_or_create(name=role)
        user, created = User.objects.get_or_create(username=name)
        if not created and (user.is_staff or user.is_superuser or not user.groups.filter(name="Erfassung").exists()):
            raise CommandError("Der Benutzername ist bereits vergeben.")
        if created or not user.check_password(password):
            user.set_password(password)
            user.save(update_fields=["password"])
        user.groups.add(*Group.objects.filter(name__in=["Erfassung", "Prüfung"]))
        kind, data, findings = parse(SAMPLE, SAMPLE_PATH.name)
        invoice, created = Invoice.objects.get_or_create(checksum=hashlib.sha256(SAMPLE).hexdigest(),
            defaults={"filename": SAMPLE_PATH.name, "original": SAMPLE, "format": kind,
                      "data": data, "findings": findings, "uploaded_by": user, "simulated": True})
        if created:
            Analysis.objects.create(invoice=invoice, category="Software-Abonnements",
                reason="Die Rechnungsposition beschreibt eine jährliche Softwarelizenz.",
                evidence="Software-Jahreslizenz", model="Beispielergebnis (simuliert)")
        if invoice.simulated and not invoice.validation and os.getenv("VALIDATOR_COMMAND"):
            result = validate_xml(SAMPLE)
            if result.get("status") != "accepted":
                raise CommandError("KoSIT hat die Demo-Rechnung nicht angenommen.")
            invoice.validation = result
            invoice.save(update_fields=["validation"])
        if invoice.simulated and os.getenv("BATCH_EXPORT_ENABLED") == "1" and not invoice.reviews.exists():
            Review.objects.create(invoice=invoice, analysis=invoice.analyses.last(), reviewer=user,
                                  category="Software-Abonnements", decision="freigegeben",
                                  note="Vorbereitete Freigabe für die fiktive Demo-Rechnung.")
