import json
import logging
import os
import subprocess
from threading import Lock
from urllib.request import Request, urlopen

logger = logging.getLogger(__name__)
local_slot = Lock()


def local_result(command, xml):
    if not local_slot.acquire(blocking=False):
        raise ValueError("Validator busy")
    try:
        return subprocess.run([command], input=xml, capture_output=True, check=True, timeout=155).stdout
    finally:
        local_slot.release()


def validate_xml(xml):
    endpoint = os.getenv("VALIDATOR_URL")
    token = os.getenv("VALIDATOR_TOKEN")
    command = os.getenv("VALIDATOR_COMMAND")
    if not command and not (endpoint and token):
        return {}
    try:
        if endpoint and token:
            request = Request(endpoint.rstrip("/") + "/validate", data=xml, headers={
                "Authorization": f"Bearer {token}", "Content-Type": "application/xml",
            })
            with urlopen(request, timeout=50) as response:
                raw = response.read(256 * 1024)
        else:
            raw = local_result(command, xml)
        result = json.loads(raw)
        accepted = result["accepted"]
        if not isinstance(accepted, bool) or not isinstance(result["findings"], list):
            raise ValueError("Invalid validator result")
        findings = []
        for item in result["findings"][:50]:
            findings.append({field: str(item.get(field, ""))[:1000] for field in ("code", "message", "location")})
        return {"status": "accepted" if accepted else "rejected", "findings": findings}
    except (OSError, ValueError, TypeError, KeyError, AttributeError, subprocess.SubprocessError):
        logger.warning("KoSIT validation unavailable")
        return {"status": "unavailable", "findings": []}
