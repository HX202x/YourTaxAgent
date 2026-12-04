"""Verify the bundled fictional invoice at image build time."""

import hashlib
import json
from pathlib import Path

from taxapp.extensions import validate_xml


def main():
    sample = Path("taxapp/fixtures/xrechnung-demo-2026-002.xml").read_bytes()
    result = validate_xml(sample)
    if result.get("status") != "accepted":
        raise SystemExit("KoSIT did not accept the bundled demo invoice.")
    artifact = {"sha256": hashlib.sha256(sample).hexdigest(), "result": result}
    Path("/opt/validator/demo-validation.json").write_text(json.dumps(artifact), encoding="utf-8")


if __name__ == "__main__":
    main()
