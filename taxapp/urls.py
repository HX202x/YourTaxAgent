import csv
import hashlib
import json
import os
import re
from datetime import date
from functools import wraps

from django.conf import settings
from django.contrib.auth import authenticate, get_user_model, login, logout
from django.core.cache import cache
from django.db import DatabaseError, connection, transaction
from django.db.models import OuterRef, Subquery
from django.http import FileResponse, HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404
from django.urls import path
from django.utils import timezone
from django.views.decorators.csrf import ensure_csrf_cookie
from django.views.decorators.http import require_GET, require_POST
from io import BytesIO
from io import StringIO
from zipfile import ZIP_DEFLATED, ZipFile

from . import demo_upload
from .invoices import CATEGORIES, classify, classify_demo_batch, parse
from .extensions import validate_xml
from .models import Analysis, ExportJob, Invoice, Review

ROLES = {"Erfassung", "Prüfung", "Administration"}
DEMO_USERNAME = "taxstaff"
MAX_UPLOAD = 5 * 1024 * 1024
EXAMPLE_ANALYSIS_MODEL = "Beispielergebnis (simuliert)"


def roles(user):
    return sorted(ROLES.intersection(user.groups.values_list("name", flat=True))) if user.is_authenticated else []


def access(*allowed):
    def decorator(function):
        @wraps(function)
        def guarded(request, *args, **kwargs):
            if not request.user.is_authenticated:
                return error("Bitte anmelden.", 401)
            if not set(roles(request.user)).intersection(allowed or ROLES):
                return error("Keine Berechtigung.", 403)
            return function(request, *args, **kwargs)
        return guarded
    return decorator


def error(message, code=400):
    return JsonResponse({"error": message}, status=code)


def body(request):
    try:
        data = json.loads(request.body)
        return data if isinstance(data, dict) else {}
    except (UnicodeError, ValueError):
        return {}


@ensure_csrf_cookie
@require_GET
def index(request):
    file = settings.BASE_DIR / "web" / "index.html"
    if file.exists():
        return FileResponse(file.open("rb"), content_type="text/html; charset=utf-8",
                            headers={"Cache-Control": "no-cache"})
    return HttpResponse("Frontend: npm run build", status=503)


@ensure_csrf_cookie
@require_GET
def session(request):
    return session_state(request.user)


def session_state(user):
    return JsonResponse({"user": user.get_username() if user.is_authenticated else None,
                         "roles": roles(user), "categories": CATEGORIES, "demo": os.getenv("DEMO_MODE") == "1",
                         "batch_export": os.getenv("BATCH_EXPORT_ENABLED") == "1",
                         "live_analysis": bool(os.getenv("GEMINI_API_KEY"))})


@require_POST
def sign_in(request):
    key = f"login:{request.META.get('REMOTE_ADDR', '')}"
    cache.add(key, 0, 60)
    if cache.incr(key) > 20:
        return error("Bitte später erneut versuchen.", 429)
    data = body(request)
    name, password = data.get("username"), data.get("password")
    if not isinstance(name, str) or not isinstance(password, str) or len(name) > 150 or len(password) > 256:
        return error("Ungültige Zugangsdaten.", 401)
    if os.getenv("DEMO_MODE") == "1" and name != DEMO_USERNAME:
        return error("Ungültige Zugangsdaten.", 401)
    user = authenticate(request, username=name, password=password)
    if user is None or not roles(user):
        return error("Ungültige Zugangsdaten.", 401)
    login(request, user)
    return session_state(user)


@require_POST
def sign_out(request):
    logout(request)
    return JsonResponse({"ok": True})


def task_state(decision, reviewed_at, latest_analysis):
    if decision == "freigegeben":
        return "Fertig"
    if not latest_analysis or (decision == "zurückgestellt" and latest_analysis <= reviewed_at):
        return "Erfassung"
    return "Prüfung"


def summary(invoice):
    return {"id": invoice.id, "format": invoice.format, "number": invoice.data["number"],
            "supplier": invoice.data["supplier"], "amount": invoice.data["amount"],
            "currency": invoice.data["currency"], "decision": invoice.last_decision or "offen",
            "demo_pack": invoice.simulated and invoice.checksum in demo_upload.BY_CHECKSUM,
            "task": task_state(invoice.last_decision, invoice.last_reviewed, invoice.last_analyzed),
            "assigned_reviewer": invoice.assigned_reviewer.get_username() if invoice.assigned_reviewer else None}


@require_GET
@access()
def listing(request):
    review = Review.objects.filter(invoice=OuterRef("pk")).order_by("-id")
    analysis = Analysis.objects.filter(invoice=OuterRef("pk")).order_by("-id")
    invoices = Invoice.objects.select_related("assigned_reviewer").defer("original").annotate(
        last_decision=Subquery(review.values("decision")[:1]),
        last_reviewed=Subquery(review.values("created_at")[:1]),
        last_analyzed=Subquery(analysis.values("created_at")[:1]),
    ).order_by("-id")
    if os.getenv("DEMO_MODE") == "1":
        invoices = invoices.filter(simulated=True, checksum__in=demo_upload.SHOWCASE_CHECKSUMS)
    return JsonResponse({"invoices": [summary(invoice) for invoice in invoices[:100]]})


@require_GET
@access()
def detail(request, pk):
    invoice = get_object_or_404(Invoice.objects.select_related("uploaded_by", "assigned_reviewer").defer("original"), pk=pk)
    analyses = list(invoice.analyses.order_by("id").values(
        "id", "category", "reason", "evidence", "model", "created_at", "policy_reference",
    ))
    reviews = list(invoice.reviews.order_by("id").values("category", "decision", "note", "reviewer__username", "created_at"))
    review = reviews[-1] if reviews else {}
    task = task_state(review.get("decision"), review.get("created_at"), analyses[-1]["created_at"] if analyses else None)
    return JsonResponse({"id": pk, "data": invoice.data, "format": invoice.format, "filename": invoice.filename,
                         "checksum": invoice.checksum, "findings": invoice.findings, "simulated": invoice.simulated,
                         "analyses": analyses, "reviews": reviews, "validation": invoice.validation, "task": task,
                         "uploaded_by": invoice.uploaded_by.get_username(),
                         "assigned_reviewer": invoice.assigned_reviewer.get_username() if invoice.assigned_reviewer else None})


@require_GET
@access()
def original(request, pk):
    invoice = get_object_or_404(Invoice, pk=pk)
    return FileResponse(BytesIO(invoice.original), as_attachment=True, filename=invoice.filename,
                        content_type="application/octet-stream")


@require_POST
@access("Erfassung")
def upload(request):
    demo = os.getenv("DEMO_MODE") == "1"
    file = request.FILES.get("file")
    if not file or file.size > MAX_UPLOAD:
        return error("Bitte eine Datei bis 5 MB auswählen.")
    raw = file.read()
    checksum = hashlib.sha256(raw).hexdigest()
    if demo:
        sample = demo_upload.BY_CHECKSUM.get(checksum)
        if not sample:
            return error("Der Demo-Upload akzeptiert nur unveränderte Demo-XML-Dateien. Die integrierte Gemini-Demo benötigt keinen Upload.", 400)
        try:
            with transaction.atomic():
                invoice, created = store_demo_invoice(sample, request.user)
        except ValueError as exc:
            return error(str(exc), 409)
        return JsonResponse({"id": invoice.pk}, status=201 if created else 200)
    try:
        kind, data, findings = parse(raw, file.name)
    except Exception:
        return error("Die Rechnung konnte nicht gelesen werden. Unterstützt: Rechnungs-XML und ZUGFeRD-PDF.")
    invoice, created = Invoice.objects.get_or_create(checksum=checksum,
        defaults={"filename": file.name, "original": raw, "format": kind, "data": data,
                  "findings": findings, "uploaded_by": request.user})
    if kind == "XRechnung" and invoice.validation.get("status") not in {"accepted", "rejected"}:
        validation = validate_xml(raw)
        if validation:
            Invoice.objects.filter(pk=invoice.pk, validation=invoice.validation).update(validation=validation)
    return JsonResponse({"id": invoice.pk}, status=201 if created else 200)


def store_demo_invoice(sample, user):
    kind, data, findings = parse(sample.original, sample.filename)
    invoice, created = Invoice.objects.get_or_create(checksum=sample.checksum,
        defaults={"filename": sample.filename, "original": sample.original, "format": kind, "data": data,
                  "findings": findings, "uploaded_by": user, "simulated": True,
                  "validation": demo_upload.saved_validation(sample.checksum)})
    if not invoice.simulated:
        raise ValueError("Diese Rechnung ist im Demo-Modus nicht verfügbar.")
    if created or not invoice.analyses.exists():
        Analysis.objects.create(invoice=invoice, category=sample.category,
            reason="Vorbereitete Beispielklassifizierung.", evidence=sample.item, model=EXAMPLE_ANALYSIS_MODEL)
    return invoice, created


@require_GET
@access("Erfassung")
def download_demo_upload(request):
    if os.getenv("DEMO_MODE") != "1":
        return error("Keine Demo-Rechnung verfügbar.", 404)
    return FileResponse(BytesIO(demo_upload.SAMPLE), as_attachment=True,
                        filename=demo_upload.FILENAME, content_type="application/xml")


@require_GET
@access("Erfassung")
def download_demo_pack(request):
    if os.getenv("DEMO_MODE") != "1":
        return error("Keine Demo-Rechnungen verfügbar.", 404)
    buffer = BytesIO()
    expected = StringIO()
    writer = csv.writer(expected, delimiter=";")
    writer.writerow(["Datei", "Rechnungsnummer", "Rechnungsposition", "Erwartete Kostenkategorie"])
    with ZipFile(buffer, "w", ZIP_DEFLATED) as archive:
        for sample in demo_upload.SAMPLES:
            archive.writestr(sample.filename, sample.original)
            writer.writerow([sample.filename, sample.number, sample.item, sample.category])
        archive.writestr("erwartete-kategorien.csv", expected.getvalue().encode("utf-8-sig"))
    buffer.seek(0)
    return FileResponse(buffer, as_attachment=True, filename="20-demo-xrechnungen.zip",
                        content_type="application/zip")


@require_POST
@access("Erfassung")
def analyze_demo_pack(request):
    if os.getenv("DEMO_MODE") != "1":
        return error("Der Demo-Stapel ist nicht verfügbar.", 404)
    if not os.getenv("GEMINI_API_KEY"):
        return error("Für den Stapel ist eine Live-KI-Verbindung erforderlich.", 503)
    if not cache.add(f"analysis:{request.user.pk}", 1, 60):
        return error("Bitte kurz warten.", 429)
    samples = demo_upload.SAMPLES
    try:
        results = classify_demo_batch({sample.number: [sample.item] for sample in samples})
        with transaction.atomic():
            rows = []
            for sample in samples:
                invoice, _ = store_demo_invoice(sample, request.user)
                result = results[sample.number]
                Analysis.objects.create(invoice=invoice, **result)
                rows.append({"id": invoice.pk, "number": sample.number, "item": sample.item,
                             "expected": sample.category, **result})
    except ValueError as exc:
        return error(str(exc), 503)
    return JsonResponse({"results": rows})


@require_POST
@access("Erfassung")
def analyze(request, pk):
    invoice = get_object_or_404(Invoice.objects.defer("original"), pk=pk)
    demo = os.getenv("DEMO_MODE") == "1"
    if demo and not invoice.simulated:
        return error("In der Demo können nur Beispieldaten analysiert werden.", 403)
    live = bool(os.getenv("GEMINI_API_KEY"))
    if live:
        if not cache.add(f"analysis:{request.user.pk}", 1, 15):
            return error("Bitte kurz warten.", 429)
        try:
            result = classify(invoice.data["items"])
        except ValueError as exc:
            message = str(exc)
        else:
            analysis = Analysis.objects.create(invoice=invoice, **result)
            return JsonResponse({"ok": True, "mode": "live", "analysis_id": analysis.pk})
    else:
        message = "Live-Klassifizierung ist derzeit nicht verfügbar."
    if demo:
        example = invoice.analyses.filter(model=EXAMPLE_ANALYSIS_MODEL).last()
        if example:
            return JsonResponse({"ok": True, "mode": "example", "analysis_id": example.pk})
    return error(message, 503)


@require_POST
@access("Prüfung")
def review(request, pk):
    data = body(request)
    decision, category, note = data.get("decision"), data.get("category"), data.get("note", "")
    if (category not in CATEGORIES or decision not in ("freigegeben", "zurückgestellt")
            or not isinstance(note, str) or len(note) > 2000):
        return error("Bitte Kategorie und Entscheidung prüfen.")
    with transaction.atomic():
        invoice = get_object_or_404(Invoice.objects.select_for_update().defer("original"), pk=pk)
        if os.getenv("DEMO_MODE") == "1" and not invoice.simulated:
            return error("In der Online-Demo sind nur fiktive Rechnungen freigegeben.", 403)
        if invoice.assigned_reviewer_id not in (None, request.user.pk):
            return error("Diese Rechnung ist einer anderen prüfenden Person zugewiesen.", 403)
        if (invoice.findings or invoice.validation.get("status") == "rejected") and decision == "freigegeben" and not note.strip():
            return error("Bitte begründen Sie die Freigabe trotz Prüfhinweis.")
        Review.objects.create(invoice=invoice, analysis=invoice.analyses.last(), reviewer=request.user,
                              category=category, decision=decision, note=note)
    return JsonResponse({"ok": True})


def available_reviewers():
    users = get_user_model().objects.filter(is_active=True, groups__name="Prüfung").order_by("username")
    if os.getenv("DEMO_MODE") == "1":
        users = users.filter(username="demo-pruefung")
    return users


@require_GET
@access("Administration")
def reviewer_list(request):
    return JsonResponse({"reviewers": list(available_reviewers().values("id", "username"))})


@require_POST
@access("Administration")
def assign_reviewer(request, pk):
    data = body(request)
    if "reviewer_id" not in data:
        return error("Bitte eine prüfende Person auswählen.")
    reviewer_id = data["reviewer_id"]
    if reviewer_id is not None and (type(reviewer_id) is not int or reviewer_id < 1):
        return error("Bitte eine prüfende Person auswählen.")
    reviewer = get_object_or_404(available_reviewers(), pk=reviewer_id) if reviewer_id else None
    with transaction.atomic():
        invoice = get_object_or_404(Invoice.objects.select_for_update().defer("original"), pk=pk)
        if os.getenv("DEMO_MODE") == "1" and not invoice.simulated:
            return error("In der Online-Demo sind nur fiktive Rechnungen freigegeben.", 403)
        invoice.assigned_reviewer = reviewer
        invoice.save(update_fields=["assigned_reviewer"])
    return JsonResponse({"ok": True})


@require_GET
@access("Prüfung")
def export(request):
    def cell(value):
        return "'" + value if value.lstrip().startswith(("=", "+", "-", "@")) or value.startswith(("\t", "\r", "\n")) else value
    response = HttpResponse(content_type="text/csv; charset=utf-8",
                            headers={"Content-Disposition": 'attachment; filename="freigegebene-rechnungen.csv"'})
    response.write("\ufeff")
    writer = csv.writer(response, delimiter=";")
    writer.writerow(["Rechnungsnummer", "Lieferant", "Betrag", "Währung", "Kategorie"])
    for invoice in Invoice.objects.defer("original").order_by("id"):
        latest = invoice.reviews.last()
        if latest and latest.decision == "freigegeben":
            writer.writerow([cell(invoice.data[field]) for field in ("number", "supplier", "amount", "currency")] + [latest.category])
    return response


@require_POST
@access("Prüfung")
def queue_export(request):
    if os.getenv("BATCH_EXPORT_ENABLED") != "1":
        return error("Stapelexport ist nicht verfügbar.", 403)
    demo = os.getenv("DEMO_MODE") == "1"
    latest = Review.objects.filter(invoice=OuterRef("pk")).order_by("-id")
    invoices = Invoice.objects.annotate(
        decision=Subquery(latest.values("decision")[:1]),
        reviewed=Subquery(latest.values("created_at")[:1]),
        category=Subquery(latest.values("category")[:1]),
    ).filter(decision="freigegeben").order_by("id")
    if demo:
        month = timezone.localdate().strftime("%Y-%m")
        invoices = invoices.filter(simulated=True)
    else:
        month = body(request).get("month")
        if not isinstance(month, str) or not re.fullmatch(r"[0-9]{4}-(0[1-9]|1[0-2])", month):
            return error("Bitte einen Monat wählen.")
        year, number = map(int, month.split("-"))
        if not 2000 <= year <= 2099:
            return error("Bitte einen Monat zwischen 2000 und 2099 wählen.")
        first = date(year, number, 1)
        end = date(year + (number == 12), number % 12 + 1, 1)
        invoices = invoices.filter(reviewed__date__gte=first, reviewed__date__lt=end)
    rows = [[data[field] for field in ("number", "supplier", "amount", "currency")] + [category]
            for data, category in invoices.values_list("data", "category")[:10001]]
    if len(rows) > 10000:
        return error("Der Export enthält mehr als 10.000 Rechnungen.")
    with transaction.atomic():
        get_user_model().objects.select_for_update().get(pk=request.user.pk)
        jobs = ExportJob.objects.filter(requested_by=request.user)
        if demo:
            existing = jobs.filter(month=month, status__in=["queued", "running", "ready"]).last()
            if existing:
                return JsonResponse({"id": existing.pk, "status": existing.status})
        if jobs.filter(status__in=["queued", "running"]).exists():
            return error("Ein Export ist bereits in Arbeit.", 409)
        job = ExportJob.objects.create(requested_by=request.user, month=month, rows=rows)
    return JsonResponse({"id": job.pk, "status": job.status}, status=202)


@require_GET
@access("Prüfung")
def export_job(request, pk):
    job = get_object_or_404(ExportJob.objects.defer("rows", "csv"), pk=pk, requested_by=request.user)
    return JsonResponse({"id": job.pk, "status": job.status})


@require_GET
@access("Prüfung")
def export_download(request, pk):
    job = get_object_or_404(ExportJob.objects.defer("rows"), pk=pk, requested_by=request.user, status="ready")
    return FileResponse(BytesIO(job.csv), as_attachment=True, filename=f"freigegeben-{job.month}.csv",
                        content_type="text/csv; charset=utf-8")


@require_GET
def health(request):
    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT 1")
        if request.GET.get("demo") == "ready" and os.getenv("DEMO_MODE") == "1":
            if not Invoice.objects.filter(simulated=True, validation__status="accepted").exists():
                return HttpResponse("pending", status=503)
    except DatabaseError:
        return HttpResponse("unavailable", status=503)
    return HttpResponse("ok")


urlpatterns = [
    path("", index), path("healthz", health),
    path("api/session", session), path("api/login", sign_in), path("api/logout", sign_out),
    path("api/invoices", listing), path("api/upload", upload), path("api/export", export),
    path("api/demo/sample-invoice", download_demo_upload),
    path("api/demo/sample-pack", download_demo_pack), path("api/demo/analyze-pack", analyze_demo_pack),
    path("api/exports", queue_export), path("api/exports/<int:pk>", export_job),
    path("api/exports/<int:pk>/download", export_download),
    path("api/invoices/<int:pk>", detail), path("api/invoices/<int:pk>/original", original),
    path("api/invoices/<int:pk>/analyze", analyze), path("api/invoices/<int:pk>/review", review),
    path("api/reviewers", reviewer_list), path("api/invoices/<int:pk>/assignment", assign_reviewer),
]
