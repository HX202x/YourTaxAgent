"""Verify the bundled fictional invoice at image build time."""

import hashlib
import json
from pathlib import Path

from taxapp import demo_upload
from taxapp.extensions import validate_xml


def main():
    sample = Path("taxapp/fixtures/xrechnung-demo-2026-002.xml").read_bytes()
    invoices = [
        (sample, Path("/opt/validator/demo-validation.json")),
        (demo_upload.SAMPLE, demo_upload.VALIDATION_ARTIFACT),
    ]
    for raw, path in invoices:
        result = validate_xml(raw)
        if result.get("status") != "accepted":
            raise SystemExit(f"KoSIT did not accept the bundled invoice for {path.name}.")
        artifact = {"sha256": hashlib.sha256(raw).hexdigest(), "result": result}
        path.write_text(json.dumps(artifact), encoding="utf-8")


if __name__ == "__main__":
    main()
