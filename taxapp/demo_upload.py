import hashlib
import json
from dataclasses import dataclass
from pathlib import Path
from xml.sax.saxutils import escape

ORIGINAL = (Path(__file__).parent / "fixtures" / "xrechnung-demo-2026-002.xml").read_bytes()
VALIDATION_ARTIFACT = Path("/opt/validator/demo-upload-validation.json")


@dataclass(frozen=True)
class DemoInvoice:
    number: str
    category: str
    item: str
    supplier: str

    @property
    def filename(self):
        return f"xrechnung-{self.number.lower()}.xml"

    @property
    def original(self):
        return (ORIGINAL.decode("utf-8").replace("DEMO-2026-002", self.number)
                .replace("Software-Jahreslizenz", escape(self.item))
                .replace("Nordlicht Software Demo GmbH", escape(self.supplier))).encode("utf-8")

    @property
    def checksum(self):
        return hashlib.sha256(self.original).hexdigest()


_GROUPS = (
    ("Büromaterial", "Nordlicht Buero Demo GmbH", (
        "Ordner und Kopierpapier", "Kugelschreiber und Textmarker", "Versandumschläge und Etiketten",
        "Druckerpapier und Haftnotizen", "Register und Heftklammern",
    )),
    ("Software-Abonnements", "Nordlicht Software Demo GmbH", (
        "Jahresabonnement für Buchhaltungssoftware", "Monatliche SaaS-Nutzerlizenzen für Projektmanagement",
        "Software-Abonnement für Passwortverwaltung", "Jahreslizenz für eine Cloud-Office-Suite",
        "Monatliche Lizenz für eine digitale Signaturplattform",
    )),
    ("Externe Dienstleistungen", "Fjord Service Demo GmbH", (
        "Externe Beratung zur Einführung einer Beschaffungssoftware",
        "Gebäudereinigung durch einen Dienstleister", "Übersetzung eines technischen Handbuchs",
        "Externe Schulung zur Datenanalyse", "Installation von Netzwerkgeräten durch einen Techniker",
    )),
    ("Sonstiges", "Elbmarkt Demo GmbH", (
        "Mineralwasser und Kaffee für die Teeküche", "Bahnticket für eine Dienstreise",
        "Stromlieferung für das Büro", "Kfz-Haftpflichtversicherung für ein Firmenfahrzeug",
        "Hotelübernachtung während einer Dienstreise",
    )),
)
SAMPLES = tuple(DemoInvoice(f"DEMO-2026-{index:03}", category, item, supplier)
                for index, (category, supplier, item) in enumerate(
                    ((category, supplier, item) for category, supplier, items in _GROUPS for item in items), 3))
BY_CHECKSUM = {sample.checksum: sample for sample in SAMPLES}
BY_NUMBER = {sample.number: sample for sample in SAMPLES}
FILENAME = SAMPLES[0].filename
SAMPLE = SAMPLES[0].original
CHECKSUM = SAMPLES[0].checksum
SHOWCASE_CHECKSUMS = (
    hashlib.sha256(ORIGINAL).hexdigest(),
    BY_NUMBER["DEMO-2026-003"].checksum,
    BY_NUMBER["DEMO-2026-013"].checksum,
    BY_NUMBER["DEMO-2026-019"].checksum,
    BY_NUMBER["DEMO-2026-021"].checksum,
)


def saved_validation(checksum):
    if not VALIDATION_ARTIFACT.is_file():
        return {}
    artifact = json.loads(VALIDATION_ARTIFACT.read_text(encoding="utf-8"))
    result = artifact.get(checksum, {})
    if result.get("status") != "accepted":
        raise ValueError("KoSIT-Prüfergebnis passt nicht zur Upload-Beispielrechnung.")
    return result
