import json

import httpx
import pytest

from vemo.cloud import Cloud
from vemo.store import Library


def test_bounded_ai(tmp_path):
    db = Library(tmp_path)
    calls = []

    def call(req):
        calls.append(req)
        v = dict(story=60, portrait=70, fit=80, reason="构图", shot="近景")
        return httpx.Response(
            200, json={"choices": [{"message": {"content": json.dumps(dict(photo=v))}}]}
        )

    c = Cloud(
        db, "https://example.org", "model", "mock", 2, httpx.Client(transport=httpx.MockTransport(call))
    )
    for _ in range(2):
        assert c.query("vision", {}, ["photo"])["photo"]["story"] == 60
    assert len(calls) == 1
    with pytest.raises(ValueError, match="编号"):
        c.query("vision", {}, ["unknown"])
    with pytest.raises(ValueError, match="预算"):
        c.query("copy", {}, ["title"])
    assert len(calls) == 2


@pytest.mark.parametrize("error", [httpx.ReadTimeout("test"), 429, 401, "bad-json"])
def test_ai_failures(tmp_path, error):
    def call(req):
        if isinstance(error, Exception):
            raise error
        if isinstance(error, int):
            return httpx.Response(error)
        return httpx.Response(200, text=error)

    db = Library(tmp_path)
    with pytest.raises(ValueError):
        Cloud(db, "https://example.org", "m", "", 1)
    c = Cloud(
        db, "https://example.org", "m", "mock", 1, httpx.Client(transport=httpx.MockTransport(call))
    )
    with pytest.raises((httpx.ReadTimeout, RuntimeError, ValueError)):
        c.query("vision", {}, ["k"])
    assert db.projects()


def test_analytics_screenshot(tmp_path):
    from vemo.cloud import validate

    db = Library(tmp_path)
    replies = [{"曝光": "837", "触达": ""}, {"曝光": "0", "触达": "7"}]

    def call(request):
        assert "data:image/jpeg;base64," in request.content.decode()
        return httpx.Response(
            200, json={"choices": [{"message": {"content": json.dumps(replies.pop(0))}}]}
        )

    c = Cloud(
        db,
        "https://example.org",
        "vision",
        "mock",
        2,
        httpx.Client(transport=httpx.MockTransport(call)),
    )

    def read():
        return c.query("analytics", {}, ["曝光", "触达"], {"截图": "data:image/jpeg;base64,dGVzdA=="})

    assert read() == {"曝光": "837", "触达": ""}
    assert read()["触达"] == "7"
    for bad in ["12.4万", "-1", 100, "1" * 13]:
        with pytest.raises(ValueError):
            validate({"曝光": bad}, "analytics", ["曝光"])
