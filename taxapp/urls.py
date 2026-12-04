import csv
import hashlib
import json
import os
from functools import wraps

from django.conf import settings
from django.contrib.auth import authenticate, login, logout
from django.core.cache import cache
from django.db import DatabaseError, connection, transaction
from django.http import FileResponse, HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404
from django.urls import path
from django.views.decorators.csrf import ensure_csrf_cookie
from django.views.decorators.http import require_GET, require_POST
from io import BytesIO

from .invoices import CATEGORIES, classify, parse
from .models import Analysis, Invoice, Review

ROLES = {"Erfassung", "Prüfung", "Administration"}
MAX_UPLOAD = 5 * 1024 * 1024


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
                         "roles": roles(user), "categories": CATEGORIES, "demo": os.getenv("DEMO_MODE") == "1"})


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
                         "analyses": analyses, "reviews": reviews})


@require_GET
@access()
def original(request, pk):
    invoice = get_object_or_404(Invoice, pk=pk)
    return FileResponse(BytesIO(invoice.original), as_attachment=True, filename=invoice.filename,
                        content_type="application/octet-stream")


@require_POST
@access("Erfassung")
def upload(request):
    if os.getenv("DEMO_MODE") == "1":
        return error("Die Online-Demo verwendet vorbereitete Beispielrechnungen.", 403)
    file = request.FILES.get("file")
    if not file or file.size > MAX_UPLOAD:
        return error("Bitte eine Datei bis 5 MB auswählen.")
    raw = file.read()
    try:
        kind, data, findings = parse(raw, file.name)
    except Exception:
        return error("Die Rechnung konnte nicht gelesen werden. Unterstützt: Rechnungs-XML und ZUGFeRD-PDF.")
    invoice, created = Invoice.objects.get_or_create(checksum=hashlib.sha256(raw).hexdigest(),
        defaults={"filename": file.name, "original": raw, "format": kind, "data": data,
                  "findings": findings, "uploaded_by": request.user})
    return JsonResponse({"id": invoice.pk}, status=201 if created else 200)


@require_POST
@access("Erfassung")
def analyze(request, pk):
    invoice = get_object_or_404(Invoice.objects.defer("original"), pk=pk)
    if os.getenv("DEMO_MODE") == "1" and not invoice.simulated:
        return error("In der Demo können nur Beispieldaten analysiert werden.", 403)
    if not cache.add(f"analysis:{request.user.pk}", 1, 15):
        return error("Bitte kurz warten.", 429)
    try:
        result = classify(invoice.data["items"])
    except ValueError as exc:
        return error(str(exc), 503)
    Analysis.objects.create(invoice=invoice, **result)
    return JsonResponse({"ok": True})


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
        if invoice.findings and decision == "freigegeben" and not note.strip():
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


@require_GET
def health(request):
    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT 1")
    except DatabaseError:
        return HttpResponse("unavailable", status=503)
    return HttpResponse("ok")


urlpatterns = [
    path("", index), path("healthz", health),
    path("api/session", session), path("api/login", sign_in), path("api/logout", sign_out),
    path("api/invoices", listing), path("api/upload", upload), path("api/export", export),
    path("api/invoices/<int:pk>", detail), path("api/invoices/<int:pk>/original", original),
    path("api/invoices/<int:pk>/analyze", analyze), path("api/invoices/<int:pk>/review", review),
]
