"""Verify the hosted demo in the same Docker image Render deploys."""

import http.cookiejar
import json
import time
from urllib.request import HTTPCookieProcessor, Request, build_opener

ROOT = "http://127.0.0.1:8000"
cookies = http.cookiejar.CookieJar()
client = build_opener(HTTPCookieProcessor(cookies))


def get(path):
    with client.open(ROOT + path, timeout=10) as response:
        return response.read()


def post(path, payload):
    csrf = next(cookie.value for cookie in cookies if cookie.name == "csrftoken")
    request = Request(ROOT + path, data=json.dumps(payload).encode(),
                      headers={"Content-Type": "application/json", "X-CSRFToken": csrf})
    with client.open(request, timeout=10) as response:
        return json.load(response)


def main():
    assert get("/healthz?demo=ready") == b"ok"
    get("/api/session")
    session = post("/api/login", {"username": "bewerbung", "password": "container-smoke-only-password"})
    assert session["demo"] and session["batch_export"]
    invoice = json.loads(get("/api/invoices"))["invoices"][0]
    detail = json.loads(get(f"/api/invoices/{invoice['id']}"))
    assert detail["simulated"] and detail["validation"]["status"] == "accepted"
    result = post(f"/api/invoices/{invoice['id']}/analyze", {})
    assert result["mode"] == "example" and result["analysis_id"] == detail["analyses"][0]["id"]
    job = post("/api/exports", {})
    for _ in range(20):
        state = json.loads(get(f"/api/exports/{job['id']}"))["status"]
        if state == "ready":
            csv = get(f"/api/exports/{job['id']}/download").decode("utf-8-sig")
            assert "DEMO-2026-002" in csv and "Software-Abonnements" in csv
            print("Hosted demo: KoSIT result and Go CSV verified.")
            return
        if state == "failed":
            break
        time.sleep(2)
    raise SystemExit("Go export did not become ready.")


if __name__ == "__main__":
    main()
