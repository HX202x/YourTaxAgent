"""Verify the bundled fictional invoice at image build time."""

import hashlib
import json
import os
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory
from xml.etree import ElementTree

from taxapp import demo_upload
from taxapp.extensions import validate_xml


def main():
    sample = Path("taxapp/fixtures/xrechnung-demo-2026-002.xml").read_bytes()
    result = validate_xml(sample)
    if result.get("status") != "accepted":
        raise SystemExit("KoSIT did not accept the bundled invoice.")
    artifact = {"sha256": hashlib.sha256(sample).hexdigest(), "result": result}
    Path("/opt/validator/demo-validation.json").write_text(json.dumps(artifact), encoding="utf-8")

    reports = {}
    with TemporaryDirectory() as work:
        folder = Path(work)
        config = Path(os.environ["KOSIT_CONFIG"])
        for invoice in demo_upload.SAMPLES:
            (folder / invoice.filename).write_bytes(invoice.original)
        subprocess.run(["java", "-Xmx256m", "-XX:+UseSerialGC", "-jar", os.environ["KOSIT_JAR"],
                        "-s", str(config / "scenarios.xml"), "-r", str(config),
                        *(invoice.filename for invoice in demo_upload.SAMPLES)],
                       cwd=folder, check=True, timeout=180)
        report_ns = "{http://www.xoev.de/de/validator/varl/1}"
        for invoice in demo_upload.SAMPLES:
            root = ElementTree.parse(folder / (Path(invoice.filename).stem + "-report.xml")).getroot()
            if root.get("valid") != "true" or root.find(f"./{report_ns}assessment/{report_ns}accept") is None:
                raise SystemExit(f"KoSIT did not accept {invoice.filename}.")
            reports[invoice.checksum] = {"status": "accepted", "findings": []}
    demo_upload.VALIDATION_ARTIFACT.write_text(json.dumps(reports), encoding="utf-8")


if __name__ == "__main__":
    main()
