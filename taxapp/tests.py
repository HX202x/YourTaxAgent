import hashlib
import os
from io import BytesIO
from zipfile import ZipFile
import re
from unittest.mock import patch
from xml.etree import ElementTree

from django.contrib.auth.models import Group, User
from django.conf import settings
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client, TestCase
from django.utils import timezone
from unittest import skipUnless

from .management.commands.seed_demo import SAMPLE
from .demo_upload import SAMPLES
from .invoices import classify, classify_demo_batch, parse
from .models import Invoice, Review


class InvoiceWorkflowTests(TestCase):
    def setUp(self):
        self.addCleanup(patch.stopall)
        patch.dict(os.environ, {"DEMO_MODE": "0"}).start()
        self.uploader = User.objects.create_user("erfassung")
        self.reviewer = User.objects.create_user("pruefung")
        self.outsider = User.objects.create_user("extern")
        self.uploader.groups.add(Group.objects.create(name="Erfassung"))
        self.reviewer.groups.add(Group.objects.create(name="Prüfung"))

    def test_permissions_and_original_retention(self):
        self.assertEqual(self.client.get("/api/invoices").status_code, 401)
        self.client.force_login(self.outsider)
        self.assertEqual(self.client.get("/api/invoices").status_code, 403)
        self.client.force_login(self.uploader)
        document = ElementTree.fromstring(SAMPLE)
        document.remove(document.find("./{*}InvoicePeriod"))
        raw = ElementTree.tostring(document, encoding="utf-8", xml_declaration=True)
        created = self.client.post("/api/upload", {"file": SimpleUploadedFile("test.xml", raw)})
        self.assertEqual(created.status_code, 201)
        invoice = Invoice.objects.get(pk=created.json()["id"])
        self.assertEqual(invoice.checksum, hashlib.sha256(raw).hexdigest())
        self.assertTrue(any(finding["field"] == "service_date" for finding in invoice.findings))
        url = f"/api/invoices/{invoice.pk}"
        download = self.client.get(f"{url}/original")
        self.assertEqual(b"".join(download.streaming_content), raw)
        decision = {"decision": "freigegeben", "category": "Software-Abonnements", "note": ""}
        self.assertEqual(self.client.post(f"{url}/review", decision, content_type="application/json").status_code, 403)
        self.client.force_login(self.reviewer)
        self.assertEqual(self.client.post(f"{url}/review", decision, content_type="application/json").status_code, 400)
        decision["note"] = "Leistungszeitraum separat geprüft."
        self.assertEqual(self.client.post(f"{url}/review", decision, content_type="application/json").status_code, 200)
        self.assertEqual(Review.objects.get().reviewer, self.reviewer)
        self.assertContains(self.client.get("/api/export"), "DEMO-2026-002")

    def test_demo_xrechnung_service_period(self):
        kind, data, findings = parse(SAMPLE, "xrechnung.xml")
        self.assertEqual(kind, "XRechnung")
        self.assertEqual(data["amount"], "119.00")
        self.assertEqual(data["service_date"], "2026-11-01")
        self.assertEqual(findings, [])

    def test_analysis_retrieves_policy_and_rejects_an_unknown_citation(self):
        response = {"category": "Büromaterial", "reason": "Büroverbrauchsmaterial",
                    "evidence": "Kopierpapier", "policy_id": "KAT-02"}
        with patch("taxapp.invoices.generate_classification", return_value=(response, "mock-model")) as provider:
            result = classify(["Ordner und Kopierpapier"])
        policy_ids = [policy["id"] for policy in provider.call_args.args[0]["policies"]]
        self.assertEqual(policy_ids, ["KAT-02", "KAT-00"])
        self.assertEqual(result["policy_reference"]["id"], "KAT-02")
        with patch("taxapp.invoices.generate_classification",
                   return_value=({**response, "policy_id": "KAT-01"}, "mock-model")):
            with self.assertRaises(ValueError):
                classify(["Ordner und Kopierpapier"])

    def test_batch_retrieves_independent_policy_context(self):
        rows = [
            {"number": "A", "category": "Büromaterial", "reason": "Verbrauchsmaterial",
             "evidence": "Kopierpapier", "policy_id": "KAT-02"},
            {"number": "B", "category": "Externe Dienstleistungen", "reason": "Externe Beratung",
             "evidence": "Beratung", "policy_id": "KAT-03"},
        ]
        with patch("taxapp.invoices.generate_classification", return_value=(rows, "mock-model")) as provider:
            results = classify_demo_batch({"A": ["Kopierpapier"], "B": ["Beratung zur Software-Einführung"]})
        contexts = provider.call_args.args[0]
        self.assertEqual(contexts[0]["policies"][0]["id"], "KAT-02")
        self.assertIn("KAT-03", [policy["id"] for policy in contexts[1]["policies"]])
        self.assertEqual(results["B"]["policy_reference"]["id"], "KAT-03")

    def test_demo_batch_download_and_classification(self):
        self.client.force_login(self.uploader)
        expected = {sample.number: {"category": sample.category, "reason": "Beispiel für den Integrationstest.",
                    "evidence": sample.item, "model": "mock-model"} for sample in SAMPLES}
        with patch.dict(os.environ, {"DEMO_MODE": "1", "GEMINI_API_KEY": "test-key"}):
            archive = self.client.get("/api/demo/sample-pack")
            with ZipFile(BytesIO(b"".join(archive.streaming_content))) as package:
                self.assertEqual(len([name for name in package.namelist() if name.endswith(".xml")]), 20)
            with patch("taxapp.urls.classify_demo_batch", return_value=expected) as provider:
                result = self.client.post("/api/demo/analyze-pack", {}, content_type="application/json")
            provider.assert_called_once_with({sample.number: [sample.item] for sample in SAMPLES})
        self.assertEqual(result.status_code, 200)
        self.assertEqual(len(result.json()["results"]), 20)
        self.assertEqual(Invoice.objects.filter(simulated=True, analyses__model="mock-model").count(), 20)

    @skipUnless(os.getenv("GO_EXPORT_BINARY"), "Go exporter not built")
    def test_batch_export_with_go(self):
        from .management.commands.run_export_worker import process_next

        self.client.force_login(self.uploader)
        validation = {"status": "accepted", "findings": []}
        with patch("taxapp.urls.validate_xml", return_value=validation):
            invoice = self.client.post("/api/upload", {"file": SimpleUploadedFile("test.xml", SAMPLE)}).json()["id"]
        self.assertEqual(self.client.get(f"/api/invoices/{invoice}").json()["validation"], validation)
        self.client.force_login(self.reviewer)
        decision = {"decision": "freigegeben", "category": "Software-Abonnements"}
        self.assertEqual(self.client.post(f"/api/invoices/{invoice}/review", decision, content_type="application/json").status_code, 200)
        with patch.dict(os.environ, {"BATCH_EXPORT_ENABLED": "1"}):
            month = timezone.localdate().strftime("%Y-%m")
            job = self.client.post("/api/exports", {"month": month}, content_type="application/json")
        self.assertEqual(job.status_code, 202)
        self.assertTrue(process_next(os.environ["GO_EXPORT_BINARY"]))
        url = f"/api/exports/{job.json()['id']}"
        self.assertEqual(self.client.get(url).json()["status"], "ready")
        download = self.client.get(f"{url}/download")
        self.assertIn(b"DEMO-2026-002", b"".join(download.streaming_content))
        other = User.objects.create_user("other-reviewer")
        other.groups.add(Group.objects.get(name="Prüfung"))
        self.client.force_login(other)
        self.assertEqual(self.client.get(f"{url}/download").status_code, 404)

    def test_invited_login_requires_csrf_and_department_role(self):
        self.uploader.set_password("test-password-for-invited-user")
        self.uploader.save(update_fields=["password"])
        self.outsider.set_password("test-password-for-other-user")
        self.outsider.save(update_fields=["password"])
        browser = Client(enforce_csrf_checks=True)
        url = "/api/login"
        credentials = {"username": self.uploader.username, "password": "test-password-for-invited-user"}
        self.assertEqual(browser.post(url, credentials, content_type="application/json").status_code, 403)
        self.assertIsNone(browser.get("/api/session").json()["user"])
        headers = {"HTTP_X_CSRFTOKEN": browser.cookies["csrftoken"].value}
        self.assertEqual(browser.post(url, {"username": self.outsider.username,
            "password": "test-password-for-other-user"}, content_type="application/json", **headers).status_code, 401)
        self.assertEqual(browser.post(url, credentials, content_type="application/json", **headers).status_code, 200)
        self.assertEqual(browser.get("/api/session").json()["roles"], ["Erfassung"])

    def test_built_frontend_is_served_with_its_assets(self):
        if not (settings.BASE_DIR / "web" / "index.html").exists():
            self.skipTest("React-Build fehlt. npm run build")
        if not settings.STATIC_ROOT.exists():
            self.skipTest("Statische Dateien fehlen. python manage.py collectstatic")
        page = self.client.get("/")
        self.assertEqual(page.status_code, 200)
        html = b"".join(page.streaming_content).decode()
        self.assertIn('lang="de"', html)
        script = re.search(r'<script[^>]+src="(/assets/[^"]+\.js)"', html)
        self.assertIsNotNone(script, "JavaScript-Einstiegspunkt fehlt im React-Build")
        self.assertEqual(self.client.get(script.group(1)).status_code, 200)
