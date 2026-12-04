"""Verify the bundled demo with the official KoSIT CLI."""

import argparse
from pathlib import Path
import shutil
import subprocess
from xml.etree import ElementTree as ET

REPORT_NS = "{http://www.xoev.de/de/validator/varl/1}"
FIXTURE = Path(__file__).resolve().parents[1] / "taxapp/fixtures/xrechnung-demo-2026-002.xml"


def verify(jar, config, invoice, accepted):
    completed = subprocess.run(
        ["java", "-jar", str(jar), "-s", str(config / "scenarios.xml"),
         "-r", str(config), "-h", invoice.name],
        cwd=invoice.parent,
        check=False,
        timeout=120,
    )
    reports = list(invoice.parent.glob("*-report.xml"))
    if len(reports) != 1:
        raise SystemExit(f"Kein eindeutiger KoSIT-Bericht für {invoice.name} (Exit {completed.returncode}).")
    root = ET.parse(reports[0]).getroot()
    assessment = root.find(f"./{REPORT_NS}assessment")
    accept = assessment is not None and assessment.find(f"./{REPORT_NS}accept") is not None
    reject = assessment is not None and assessment.find(f"./{REPORT_NS}reject") is not None
    if (accept, reject) != (accepted, not accepted):
        for message in root.findall(f".//{REPORT_NS}message"):
            print(" ".join(" ".join(message.itertext()).split()))
        raise SystemExit(f"Unerwartete KoSIT-Entscheidung: {reports[0]}")
    if accepted and (completed.returncode != 0 or root.get("valid") != "true"):
        raise SystemExit(f"Die Demorechnung wurde nicht als konform bewertet: {reports[0]}")
    if not accepted and "BR-DE-15" not in reports[0].read_text(encoding="utf-8"):
        raise SystemExit(f"Erwartete Regel BR-DE-15 fehlt: {reports[0]}")
    print(f"{invoice.name}: {'angenommen' if accepted else 'wie erwartet abgelehnt'} ({reports[0]})")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--jar", required=True, type=Path)
    parser.add_argument("--config", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    jar, config, output = (path.resolve() for path in (args.jar, args.config, args.output))
    if not jar.is_file() or not (config / "scenarios.xml").is_file():
        parser.error("KoSIT-JAR oder scenarios.xml fehlt.")
    for folder in ("demo", "missing-buyer-reference"):
        (output / folder).mkdir(parents=True, exist_ok=False)

    demo = output / "demo" / FIXTURE.name
    shutil.copyfile(FIXTURE, demo)
    bad = output / "missing-buyer-reference" / "missing-buyer-reference.xml"
    tree = ET.parse(FIXTURE)
    root = tree.getroot()
    root.remove(root.find("./{*}BuyerReference"))
    tree.write(bad, encoding="utf-8", xml_declaration=True)
    verify(jar, config, demo, accepted=True)
    verify(jar, config, bad, accepted=False)


if __name__ == "__main__":
    main()
