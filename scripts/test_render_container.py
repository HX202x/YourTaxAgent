"""Verify the hosted demo in the same Docker image Render deploys."""

import http.cookiejar
import json
from urllib.request import HTTPCookieProcessor, Request, build_opener
from urllib.error import HTTPError
from io import BytesIO
from zipfile import ZipFile

ROOT = "http://127.0.0.1:8000"
cookies = http.cookiejar.CookieJar()
client = build_opener(HTTPCookieProcessor(cookies))


def get(path):
    with client.open(ROOT + path, timeout=10) as response:
        return response.read()


def post(path, payload):
    return send(path, json.dumps(payload).encode(), "application/json")


def send(path, body, content_type):
    csrf = next(cookie.value for cookie in cookies if cookie.name == "csrftoken")
    request = Request(ROOT + path, data=body,
                      headers={"Content-Type": content_type, "X-CSRFToken": csrf})
    with client.open(request, timeout=10) as response:
        return json.load(response)


def upload(raw):
    body = (b'--InvoiceDemoBoundary\r\nContent-Disposition: form-data; name="file"; filename="demo.xml"\r\n'
            b'Content-Type: application/xml\r\n\r\n' + raw + b'\r\n--InvoiceDemoBoundary--\r\n')
    return send("/api/upload", body, "multipart/form-data; boundary=InvoiceDemoBoundary")


def forbidden(action):
    try:
        action()
    except HTTPError as error:
        assert error.code == 403
    else:
        raise AssertionError("This role should not have access.")


def main():
    assert get("/healthz?demo=ready") == b"ok"
    get("/api/session")
    session = post("/api/login", {"username": "taxstaff", "password": "container-smoke-only-password"})
    assert session["demo"] and session["batch_export"] and session["roles"] == ["Erfassung"]
    invoices = json.loads(get("/api/invoices"))["invoices"]
    assert {invoice["number"] for invoice in invoices} == {
        "DEMO-2026-002", "DEMO-2026-003", "DEMO-2026-013", "DEMO-2026-019", "DEMO-2026-021",
    }
    assert len(invoices) == 5
    for sample_invoice in invoices:
        sample_detail = json.loads(get(f"/api/invoices/{sample_invoice['id']}"))
        assert sample_detail["analyses"]
    invoice = next(invoice for invoice in invoices if invoice["number"] == "DEMO-2026-002")
    detail = json.loads(get(f"/api/invoices/{invoice['id']}"))
    assert detail["simulated"] and detail["validation"]["status"] == "accepted"
    result = post(f"/api/invoices/{invoice['id']}/analyze", {})
    assert result["mode"] == "example" and result["analysis_id"] == detail["analyses"][0]["id"]
    sample = get("/api/demo/sample-invoice")
    with ZipFile(BytesIO(get("/api/demo/sample-pack"))) as archive:
        assert len([name for name in archive.namelist() if name.endswith(".xml")]) == 20
        assert "erwartete-kategorien.csv" in archive.namelist()
    try:
        upload(sample + b"\n")
    except HTTPError as error:
        assert error.code == 400
    else:
        raise AssertionError("Modified demo files must not be accepted.")
    uploaded = upload(sample)
    assert upload(sample)["id"] == uploaded["id"]
    result = post(f"/api/invoices/{uploaded['id']}/analyze", {})
    uploaded_detail = json.loads(get(f"/api/invoices/{uploaded['id']}"))
    assert uploaded_detail["data"]["number"] == "DEMO-2026-003"
    assert uploaded_detail["validation"]["status"] == "accepted"
    assert result["mode"] == "example" and uploaded_detail["analyses"][0]["category"] == "Büromaterial"
    assert get(f"/api/invoices/{uploaded['id']}/original") == sample
    url = f"/api/invoices/{uploaded['id']}"
    decision = {"decision": "freigegeben", "category": "Büromaterial", "note": "Geprüft im Container-Test."}
    forbidden(lambda: post(url + "/review", decision))
    forbidden(lambda: get("/api/reviewers"))

    post("/api/logout", {})
    for username in ("bewerbung", "demo-pruefung", "demo-admin"):
        try:
            post("/api/login", {"username": username, "password": "container-smoke-only-password"})
        except HTTPError as error:
            assert error.code == 401
        else:
            raise AssertionError(f"Retired demo account can still sign in: {username}")
    print("Hosted demo: taxstaff login, upload, classification and role restrictions verified.")


if __name__ == "__main__":
    main()
