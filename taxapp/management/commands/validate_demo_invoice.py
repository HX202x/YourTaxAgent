import hashlib

from django.core.management.base import BaseCommand

from taxapp.extensions import validate_xml
from taxapp.management.commands.seed_demo import SAMPLE
from taxapp.models import Invoice


class Command(BaseCommand):
    help = "Validiert die vorbereitete Demo-Rechnung im Hintergrund."

    def handle(self, *args, **options):
        pending = Invoice.objects.filter(
            checksum=hashlib.sha256(SAMPLE).hexdigest(),
            simulated=True, validation__status="pending",
        )
        if pending.exists():
            result = validate_xml(SAMPLE)
            pending.update(validation=result or {"status": "unavailable", "findings": []})
            self.stdout.write(f"Demo-Rechnung: {result.get('status', 'unavailable')}")
