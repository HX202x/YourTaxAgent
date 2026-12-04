import json
import os
import subprocess
import time
from datetime import timedelta

from django.core.management.base import BaseCommand, CommandError
from django.db.models import Q
from django.utils import timezone

from taxapp.models import ExportJob

MAX_ATTEMPTS = 3


def process_next(binary):
    now = timezone.now()
    expired = Q(status="running", lease_until__lte=now)
    ExportJob.objects.filter(expired, attempts__gte=MAX_ATTEMPTS).update(status="failed", lease_until=None)
    job = ExportJob.objects.filter(Q(status="queued") | expired, attempts__lt=MAX_ATTEMPTS).defer("csv").order_by("id").first()
    if not job:
        return False
    attempt = job.attempts + 1
    lease = now + timedelta(seconds=90)
    filters = ExportJob.objects.filter(pk=job.pk, status=job.status, attempts=job.attempts)
    if not filters.update(status="running", attempts=attempt, lease_until=lease):
        return True
    active_attempt = ExportJob.objects.filter(pk=job.pk, status="running", attempts=attempt)
    try:
        result = subprocess.run([binary], input=json.dumps(job.rows).encode(),
                                capture_output=True, check=True, timeout=45)
    except (OSError, subprocess.SubprocessError):
        active_attempt.update(status="failed" if attempt >= MAX_ATTEMPTS else "queued", lease_until=None)
    else:
        active_attempt.update(status="ready", csv=result.stdout, rows=[], lease_until=None)
    return True


class Command(BaseCommand):
    help = "Verarbeitet wartende CSV-Exporte mit dem Go-Programm."

    def add_arguments(self, parser):
        parser.add_argument("--once", action="store_true")

    def handle(self, *args, **options):
        binary = os.getenv("GO_EXPORT_BINARY")
        if not binary:
            raise CommandError("GO_EXPORT_BINARY muss auf das Exportprogramm zeigen.")
        if options["once"]:
            process_next(binary)
            return
        while True:
            if not process_next(binary):
                time.sleep(2)
