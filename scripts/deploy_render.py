"""Deploy the tested GitHub commit to Render and verify its health."""

import json
import os
import re
import time
from urllib.error import URLError
from urllib.parse import urlsplit
from urllib.request import Request, urlopen


def deploy(service_id, key, commit, repository, repository_id):
    base = f"https://api.render.com/v1/services/{service_id}"

    def api(url, payload=None):
        body = json.dumps(payload).encode() if payload is not None else None
        request = Request(url, data=body, headers={
            "Authorization": f"Bearer {key}", "Content-Type": "application/json",
        })
        with urlopen(request, timeout=20) as response:
            return json.load(response)

    service = api(base)
    linked_repo = service.get("repo", "").rstrip("/").removesuffix(".git")
    if linked_repo.casefold() != f"https://github.com/{repository}".casefold():
        match = re.fullmatch(r"https://github\.com/([\w.-]+)/([\w.-]+)", linked_repo, re.IGNORECASE | re.ASCII)
        if not match:
            raise SystemExit("Render service is not connected to a GitHub repository.")
        repo_request = Request(f"https://api.github.com/repos/{match[1]}/{match[2]}",
                               headers={"Accept": "application/vnd.github+json"})
        with urlopen(repo_request, timeout=20) as response:
            linked_repo_id = str(json.load(response)["id"])
        if linked_repo_id != repository_id:
            raise SystemExit("Render service is connected to a different GitHub repository.")
    url = service["serviceDetails"]["url"]
    if urlsplit(url).scheme != "https":
        raise SystemExit("Render service URL must use HTTPS.")
    result = api(f"{base}/deploys", {"commitId": commit})
    deploy_id = result["id"]
    if not re.fullmatch(r"dep-[a-zA-Z0-9]+", deploy_id):
        raise SystemExit("Invalid deployment ID from Render.")
    pending = {"created", "queued", "build_in_progress", "update_in_progress", "pre_deploy_in_progress"}
    deadline = time.monotonic() + 16 * 60
    while time.monotonic() < deadline:
        result = api(f"{base}/deploys/{deploy_id}")
        status = result["status"]
        print(f"Render {deploy_id}: {status}", flush=True)
        if status == "live":
            if result.get("commit", {}).get("id") != commit:
                raise SystemExit("Render deployed a different commit.")
            break
        if status not in pending:
            raise SystemExit(f"Render deployment ended with status {status}.")
        time.sleep(15)
    else:
        raise SystemExit("Timed out waiting for Render deployment.")

    for _ in range(18):
        try:
            with urlopen(f"{url.rstrip('/')}/healthz?demo=ready", timeout=10) as response:
                if response.status == 200 and response.read(32) == b"ok":
                    print(f"Deployment and health check passed: {url}")
                    return
        except (URLError, TimeoutError):
            pass
        time.sleep(8)
    raise SystemExit("Render deployment is live, but the demo readiness check did not pass.")


if __name__ == "__main__":
    service_id = os.getenv("RENDER_SERVICE_ID", "")
    key = os.getenv("RENDER_API_KEY", "")
    commit = os.getenv("GITHUB_SHA", "")
    if not key or not re.fullmatch(r"srv-[a-zA-Z0-9]+", service_id):
        raise SystemExit("Configure the RENDER_API_KEY secret and RENDER_SERVICE_ID Actions variable.")
    if not re.fullmatch(r"[a-f0-9]{40}", commit):
        raise SystemExit("GITHUB_SHA is not a valid Git commit SHA.")
    deploy(service_id, key, commit, os.environ["GITHUB_REPOSITORY"], os.environ["GITHUB_REPOSITORY_ID"])
