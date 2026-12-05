# YourTaxHelper

[![CI checks](https://github.com/HX202x/YourTaxHelper/actions/workflows/xrechnung.yml/badge.svg?branch=main&event=push)](https://github.com/HX202x/YourTaxHelper/actions/workflows/xrechnung.yml)

[Deutsch](README.md) · **English**

YourTaxHelper is a German-language full-stack application for in-house tax teams reviewing incoming electronic invoices. It uses React and TypeScript, Django, PostgreSQL, and optional AI-assisted expense categorization.

## What the demo shows

Open the fictional invoice **DEMO-2026-002** with an invited account. The review page shows the original invoice, the extracted fields, a suggested expense category, and results from selected invoice field checks. The preloaded category suggestion is labeled as simulated.

The [sample invoice](taxapp/fixtures/xrechnung-demo-2026-002.xml) uses UBL 2.1 with the XRechnung 3.0 profile. It represents an annual software license and includes the service period, net amount, VAT, and gross amount.

## How it works

- **Invoice intake.** Django parses selected UBL and CII fields and reads the embedded XML in ZUGFeRD PDFs. The database stores the original file bytes, their SHA-256 checksum, and the extracted data.
- **AI assistance.** With a server-side `GEMINI_API_KEY`, Gemini 2.5 Flash-Lite (`gemini-2.5-flash-lite`) receives short line-item descriptions and suggests an internal expense category with a German explanation and supporting text.
- **Tax review.** Django checks selected invoice fields relevant to section 14(4) of the German VAT Act (`§ 14 Abs. 4 UStG`). The reviewer records the decision alongside the most recent category suggestion. The implemented checks cover preliminary review.
- **Access control.** The application uses Django accounts and role-based permissions. Account provisioning is internal.

| Group in the app | Permissions |
|---|---|
| Erfassung | View and download invoices, upload files, and request classification |
| Prüfung | View and download invoices, record review decisions, and export CSV |
| Administration | View invoices and their review history |

Users may belong to more than one group. The hosted demo has three separate accounts and permits uploads and reviews of its fictional invoices.

## Run locally

```sh
npm install
npm run build
python -m pip install -r requirements.txt
python manage.py migrate
```

In PowerShell, set a demo password of at least 16 characters, seed the example, and start Django.

```powershell
$env:DEMO_PASSWORD = "replace-with-a-local-demo-password"
python manage.py seed_demo
python manage.py runserver
```

Open [localhost:8000](http://127.0.0.1:8000) and sign in as `bewerbung`. Local development defaults to SQLite. Set `DATABASE_URL` to connect PostgreSQL. Use fictional invoices for Gemini free-tier testing.

## Automated checks

[GitHub Actions](https://github.com/HX202x/YourTaxHelper/actions) builds the React frontend and tests authentication, permissions, original-file retention, review, and CSV export against PostgreSQL. A separate job uses KoSIT Validator 1.6.3 and the XRechnung 3.0.2 configuration to validate the sample and confirm that removing its buyer reference triggers BR-DE-15. XML and HTML reports are available from the workflow run.

To repeat the KoSIT checks locally, use Java 11 or later and the [official KoSIT files](https://github.com/itplr-kosit/validator-configuration-xrechnung/blob/master/docs/usage.md). Use a new output directory for each run.

```sh
python scripts/check_xrechnung.py --jar /path/to/validator.jar --config /path/to/config --output reports
```

## Deploy to Render

Create a separate PostgreSQL database on Neon and enter its SSL connection URL as `DATABASE_URL` when creating the Render Blueprint from [`render.yaml`](render.yaml). Render generates `DEMO_PASSWORD` for the `bewerbung` account. Share the deployed URL and credentials separately with invited reviewers. The saved classification example works without an API key. Live classification requires a server-side `GEMINI_API_KEY`.

In the GitHub repository's Actions settings, add the Render API credential as the `RENDER_API_KEY` secret and the web service ID as the `RENDER_SERVICE_ID` variable. The CI/CD workflow deploys the tested commit on `main` after both checks pass. It verifies Render's live deployment status and the database-backed `/healthz` endpoint before reporting success.

## Optional invoice validation and batch export

The JVM service uses Java to run KoSIT and Kotlin/Spring Boot to expose an authenticated XML validation endpoint. Build it with Java 21 and `mvn -f services/validator/pom.xml package`. Set `KOSIT_JAR`, `KOSIT_CONFIG` (the directory with scenarios.xml), and a shared `VALIDATOR_TOKEN`. Run the resulting JAR and configure Django with the same token and `VALIDATOR_URL`. Keep the validator private. Django stores the validation result separately from its tax checks and AI suggestion. This integration validates incoming XRechnung XML.

Build the exporter with `go build` inside `services/exporter`. Set `GO_EXPORT_BINARY` to its absolute path and run `python manage.py run_export_worker` against the same Django database. Enable `BATCH_EXPORT_ENABLED=1` in the web service. Reviewers can queue a monthly export by approval date and download their completed CSV. The worker retries failed exports up to three attempts. Run Django migrations before starting the new version.

The Render image includes the Go worker and runs the Java/Kotlin validator on demand. The image build validates the fictional invoice with Java/Kotlin and KoSIT. At startup, Django verifies that the result matches the original invoice and prepares the sample approval. The reviewer can generate and download the sample CSV. The hosted demo accepts the supplied fictional XML invoice. Uploading it starts categorization and users can open a readable invoice preview. The reviewer can record decisions for fictional invoices.

### Hosted demo accounts

| Username | Responsibility | Render password variable |
|---|---|---|
| `bewerbung` | Upload and classify | `DEMO_PASSWORD` |
| `demo-pruefung` | Review, approve, or return | `DEMO_REVIEW_PASSWORD` |
| `demo-admin` | Assign reviewers | `DEMO_ADMIN_PASSWORD` |
