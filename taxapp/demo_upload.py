import hashlib
import json
from pathlib import Path

FILENAME = "xrechnung-demo-2026-003.xml"
ORIGINAL = (Path(__file__).parent / "fixtures" / "xrechnung-demo-2026-002.xml").read_bytes()
SAMPLE = ORIGINAL.replace(b"DEMO-2026-002", b"DEMO-2026-003").replace(
    b"Software-Jahreslizenz", b"Ordner und Kopierpapier",
).replace(b"Nordlicht Software Demo GmbH", b"Nordlicht Buero Demo GmbH")
CHECKSUM = hashlib.sha256(SAMPLE).hexdigest()
VALIDATION_ARTIFACT = Path("/opt/validator/demo-upload-validation.json")


def saved_validation():
    if not VALIDATION_ARTIFACT.is_file():
        return {}
    artifact = json.loads(VALIDATION_ARTIFACT.read_text(encoding="utf-8"))
    if artifact["sha256"] != CHECKSUM or artifact["result"].get("status") != "accepted":
        raise ValueError("KoSIT-Prüfergebnis passt nicht zur Upload-Beispielrechnung.")
    return artifact["result"]
