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

from . import demo_upload
from .invoices import CATEGORIES, classify, parse
from .extensions import validate_xml
from .models import Analysis, ExportJob, Invoice, Review

ROLES = {"Erfassung", "Prüfung", "Administration"}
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
        return FileResponse(file.open("rb"), content_type="text/html; charset=utf-8")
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
    user = authenticate(request, username=name, password=password)
    if user is None or not roles(user):
        return error("Ungültige Zugangsdaten.", 401)
    login(request, user)
    return session_state(user)


@require_POST
def sign_out(request):
    logout(request)
    return JsonResponse({"ok": True})


def summary(invoice, review):
    return {"id": invoice.id, "format": invoice.format, "number": invoice.data["number"],
            "supplier": invoice.data["supplier"], "amount": invoice.data["amount"],
            "currency": invoice.data["currency"], "decision": review.decision if review else "offen"}


@require_GET
@access()
def listing(request):
    invoices = Invoice.objects.defer("original").order_by("-id")[:100]
    return JsonResponse({"invoices": [summary(invoice, invoice.reviews.last()) for invoice in invoices]})


@require_GET
@access()
def detail(request, pk):
    invoice = get_object_or_404(Invoice.objects.defer("original"), pk=pk)
    analyses = list(invoice.analyses.values("id", "category", "reason", "evidence", "model", "created_at"))
    reviews = list(invoice.reviews.values("category", "decision", "note", "reviewer__username", "created_at"))
    return JsonResponse({"id": pk, "data": invoice.data, "format": invoice.format, "filename": invoice.filename,
                         "checksum": invoice.checksum, "findings": invoice.findings, "simulated": invoice.simulated,
                         "analyses": analyses, "reviews": reviews, "validation": invoice.validation})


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
    if demo and checksum != demo_upload.CHECKSUM:
        return error("Bitte laden Sie die bereitgestellte fiktive XML-Beispielrechnung herunter und unverändert hoch.", 400)
    filename = demo_upload.FILENAME if demo else file.name
    try:
        kind, data, findings = parse(raw, filename)
    except Exception:
        return error("Die Rechnung konnte nicht gelesen werden. Unterstützt: Rechnungs-XML und ZUGFeRD-PDF.")
    with transaction.atomic():
        invoice, created = Invoice.objects.get_or_create(checksum=checksum,
            defaults={"filename": filename, "original": raw, "format": kind, "data": data,
                      "findings": findings, "uploaded_by": request.user, "simulated": demo,
                      "validation": demo_upload.saved_validation() if demo else {}})
        if demo and not invoice.simulated:
            return error("Diese Rechnung ist im Demo-Modus nicht verfügbar.", 409)
        if demo and created:
            Analysis.objects.create(invoice=invoice, category="Büromaterial",
                reason="Die Rechnungsposition nennt Ordner und Kopierpapier.",
                evidence="Ordner und Kopierpapier", model=EXAMPLE_ANALYSIS_MODEL)
    if not demo and kind == "XRechnung" and invoice.validation.get("status") not in {"accepted", "rejected"}:
        validation = validate_xml(raw)
        if validation:
            Invoice.objects.filter(pk=invoice.pk, validation=invoice.validation).update(validation=validation)
    return JsonResponse({"id": invoice.pk}, status=201 if created else 200)


@require_GET
@access("Erfassung")
def download_demo_upload(request):
    if os.getenv("DEMO_MODE") != "1":
        return error("Keine Demo-Rechnung verfügbar.", 404)
    return FileResponse(BytesIO(demo_upload.SAMPLE), as_attachment=True,
                        filename=demo_upload.FILENAME, content_type="application/xml")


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
    if os.getenv("DEMO_MODE") == "1":
        return error("Die Online-Demo ist schreibgeschützt.", 403)
    data = body(request)
    decision, category, note = data.get("decision"), data.get("category"), data.get("note", "")
    if (category not in CATEGORIES or decision not in ("freigegeben", "zurückgestellt")
            or not isinstance(note, str) or len(note) > 2000):
        return error("Bitte Kategorie und Entscheidung prüfen.")
    with transaction.atomic():
        invoice = get_object_or_404(Invoice.objects.select_for_update().defer("original"), pk=pk)
        if (invoice.findings or invoice.validation.get("status") == "rejected") and decision == "freigegeben" and not note.strip():
            return error("Bitte begründen Sie die Freigabe trotz Prüfhinweis.")
        Review.objects.create(invoice=invoice, analysis=invoice.analyses.last(), reviewer=request.user,
                              category=category, decision=decision, note=note)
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
    path("api/exports", queue_export), path("api/exports/<int:pk>", export_job),
    path("api/exports/<int:pk>/download", export_download),
    path("api/invoices/<int:pk>", detail), path("api/invoices/<int:pk>/original", original),
    path("api/invoices/<int:pk>/analyze", analyze), path("api/invoices/<int:pk>/review", review),
]
