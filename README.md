# YourTaxHelper

[![CI checks](https://github.com/HX202x/YourTaxHelper/actions/workflows/xrechnung.yml/badge.svg?branch=main&event=push)](https://github.com/HX202x/YourTaxHelper/actions/workflows/xrechnung.yml)

**Deutsch** · [English](README.en.md)

Deutschsprachige Full-Stack-Anwendung für die interne Prüfung elektronischer Eingangsrechnungen. React und TypeScript, Django, PostgreSQL und optional Gemini.

## Einladungsdemo

Einladungszugang anfordern und die fiktive Rechnung **DEMO-2026-002** öffnen. Die Anwendung zeigt den gespeicherten Kostenkategorievorschlag, die Rechnungsdaten und die implementierten Feldprüfungen. Das vorbefüllte KI-Beispiel ist als simuliert gekennzeichnet.

Die XML-Datei in `taxapp/fixtures/` verwendet UBL 2.1 mit XRechnung-3.0-Profilkennung. Sie enthält einen Leistungszeitraum, eine Softwarelizenz sowie Netto-, Umsatzsteuer- und Bruttobeträge.

Der GitHub-Workflow **Anwendung und XRechnung prüfen** baut die React-Oberfläche und testet den Django-Login, Rollenrechte, die Speicherung der Originaldatei sowie die Freigabe und den CSV-Export mit PostgreSQL. Parallel prüft KoSIT Validator 1.6.3 mit der XRechnung-3.0.2-Konfiguration vom 31. August 2026 die Demorechnung. Der Job erwartet deren Annahme und die Ablehnung einer Variante ohne Käuferreferenz (BR-DE-15). Er veröffentlicht die XML- und HTML-Berichte als Workflow-Artefakt.

Mit Java 11 oder neuer und den [offiziellen KoSIT-Dateien](https://github.com/itplr-kosit/validator-configuration-xrechnung/blob/master/docs/usage.md) lässt sich dieselbe Prüfung lokal starten. Das Ausgabeverzeichnis muss für jeden Lauf neu sein.

```sh
python scripts/check_xrechnung.py --jar /pfad/validator.jar --config /pfad/config --output pruefberichte
```

## Lokal starten

```sh
npm install
npm run build
python -m pip install -r requirements.txt
python manage.py migrate
```

In PowerShell ein eigenes Demo-Passwort setzen und die Daten anlegen.

```powershell
$env:DEMO_PASSWORD = "lokales-passwort-ersetzen"
python manage.py seed_demo
python manage.py runserver
```

Danach http://127.0.0.1:8000 öffnen und als `bewerbung` anmelden. Lokal wird standardmäßig SQLite verwendet. Für PostgreSQL die Verbindungs-URL als `DATABASE_URL` bereitstellen. Optional `GEMINI_API_KEY` serverseitig setzen und nur fiktive Daten mit dem kostenlosen Tarif verwenden.

## Berechtigungen

| Gruppe | Rechte |
|---|---|
| Erfassung | Rechnungen lesen, Originale herunterladen, hochladen und klassifizieren |
| Prüfung | Rechnungen lesen, Originale herunterladen, Entscheidung speichern und CSV exportieren |
| Administration | Rechnungen und deren Prüfverlauf lesen |

Gruppen können kombiniert werden. Benutzer werden intern über Django provisioniert. Es gibt keine öffentliche Registrierung. Die Render-Demo verwendet drei getrennte Zugänge. Upload und Prüfung sind auf die fiktiven Beispielrechnungen beschränkt.

## Architektur

- Django interpretiert ausgewählte UBL- und CII-Felder. Bei ZUGFeRD wird die eingebettete XML-Datei gelesen. Originalbytes und SHA-256 werden separat vom strukturierten Datensatz gespeichert.
- Die implementierten Feldprüfungen zeigen ausgewählte Prüfindikatoren zu § 14 Abs. 4 UStG. Sie sind eine Vorprüfung. XML-Schemavalidierung, Sonderfälle, Unternehmens-SSO und ein vollständiger Nachweis zum Vorsteuerabzug sind offen.
- Gemini erhält kurze Positionsbeschreibungen und schlägt eine interne Kostenkategorie vor. Entscheidungen werden zusammen mit dem jeweils letzten Vorschlag und dem Prüfer gespeichert.

## Render

Eine eigene PostgreSQL-Datenbank bei Neon anlegen und beim Erstellen des Render-Blueprints aus `render.yaml` die SSL-Verbindungs-URL als `DATABASE_URL` hinterlegen. Render erzeugt `DEMO_PASSWORD` für das Konto `bewerbung`. URL und Zugang separat an eingeladene Personen geben. Die Demo zeigt das gespeicherte Klassifizierungsbeispiel. Mit `GEMINI_API_KEY` kann sie die fiktive Rechnung live klassifizieren.

In GitHub Actions den Render-API-Schlüssel als Secret `RENDER_API_KEY` und die Web-Service-ID als Variable `RENDER_SERVICE_ID` hinterlegen. Nach erfolgreichen Prüfungen stellt der CI/CD-Workflow den geprüften Commit von `main` bereit. Er überprüft, ob der Commit auf Render live ist und der datenbankgestützte Endpunkt `/healthz` antwortet.

## Optionale XRechnung-Validierung und Stapelexport

Java führt KoSIT aus, Kotlin und Spring Boot stellen den authentifizierten XML-Endpunkt bereit. Mit Java 21 und `mvn -f services/validator/pom.xml package` bauen. `KOSIT_JAR`, `KOSIT_CONFIG` (Ordner mit scenarios.xml) und ein gemeinsames `VALIDATOR_TOKEN` setzen. Das JAR starten und in Django denselben Token sowie `VALIDATOR_URL` hinterlegen. Den Validierungsdienst privat betreiben. Django speichert das Ergebnis für XRechnung-XML unabhängig von Feldprüfungen und KI-Vorschlag.

Mit `go build` in `services/exporter` den CSV-Exporter bauen. Den absoluten Programmpfad als `GO_EXPORT_BINARY` setzen und `python manage.py run_export_worker` mit derselben Datenbank starten. Im Webdienst `BATCH_EXPORT_ENABLED=1` setzen. Prüfende können monatliche Exporte nach Freigabedatum anfordern und ihre fertigen CSV-Dateien herunterladen. Fehlgeschlagene Exporte werden bis zu dreimal versucht. Vor dem Start die Django-Migrationen ausführen.

Das Render-Image enthält den Go-Worker und startet den Java-/Kotlin-Validator bei Bedarf. Beim Image-Build wird die fiktive Rechnung mit Java/Kotlin und KoSIT validiert. Beim Start gleicht Django das Ergebnis mit der Originaldatei ab und legt eine Beispielfreigabe an. Prüfende können die Beispiel-CSV erstellen und herunterladen. Die Online-Demo akzeptiert die bereitgestellte fiktive XML-Datei. Nach dem Upload startet die Klassifizierung und die Rechnung lässt sich in einer Lesansicht öffnen. Die Steuerprüfung kann fiktive Rechnungen freigeben oder zurückstellen.

### Rollen der Online-Demo

| Konto | Aufgabe | Render-Variable für das Passwort |
|---|---|---|
| `bewerbung` | Erfassen und klassifizieren | `DEMO_PASSWORD` |
| `demo-pruefung` | Steuerlich prüfen, freigeben oder zurückstellen | `DEMO_REVIEW_PASSWORD` |
| `demo-admin` | Prüfende zuweisen | `DEMO_ADMIN_PASSWORD` |
