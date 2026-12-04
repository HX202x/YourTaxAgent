import json
import logging
import os
from urllib.request import Request, urlopen

logger = logging.getLogger(__name__)


def validate_xml(xml):
    endpoint = os.getenv("VALIDATOR_URL")
    token = os.getenv("VALIDATOR_TOKEN")
    if not endpoint or not token:
        return {}
    request = Request(endpoint.rstrip("/") + "/validate", data=xml, headers={
        "Authorization": f"Bearer {token}", "Content-Type": "application/xml",
    })
    try:
        with urlopen(request, timeout=50) as response:
            result = json.loads(response.read(256 * 1024))
        accepted = result["accepted"]
        if not isinstance(accepted, bool) or not isinstance(result["findings"], list):
            raise ValueError("Invalid validator result")
        findings = []
        for item in result["findings"][:50]:
            findings.append({field: str(item.get(field, ""))[:1000] for field in ("code", "message", "location")})
        return {"status": "accepted" if accepted else "rejected", "findings": findings}
    except (OSError, ValueError, TypeError, KeyError, AttributeError):
        logger.warning("KoSIT validation unavailable")
        return {"status": "unavailable", "findings": []}
