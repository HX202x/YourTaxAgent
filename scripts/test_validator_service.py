import json
import os
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen
from xml.etree import ElementTree


def validate(raw, token):
    request = Request("http://127.0.0.1:8081/validate", data=raw, headers={
        "Content-Type": "application/xml", "Authorization": f"Bearer {token}",
    })
    with urlopen(request, timeout=50) as result:
        return json.load(result)


def main():
    sample = Path("taxapp/fixtures/xrechnung-demo-2026-002.xml").read_bytes()
    token = os.environ["VALIDATOR_TOKEN"]
    try:
        validate(sample, "")
    except HTTPError as error:
        assert error.code == 401
    else:
        raise AssertionError("Anonymous validator request was accepted")
    assert validate(sample, token)["accepted"] is True
    root = ElementTree.fromstring(sample)
    root.remove(root.find("./{*}BuyerReference"))
    invalid = validate(ElementTree.tostring(root), token)
    assert invalid["accepted"] is False
    assert "BR-DE-15" in json.dumps(invalid)


if __name__ == "__main__":
    main()
