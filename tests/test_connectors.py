"""All Adobe and Meta responses in this module are simulated."""

from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest
from lupa.lua51 import LuaRuntime
from PIL import Image

from broker import create_app
from vemo.bridge import Bridge
from vemo.publish import Instagram, Ledger, proof
from vemo.util import atomic, digest, encoded, fingerprint


def test_plugin_lua():
    lua = LuaRuntime()
    for p in Path("VemoBridge.lrplugin").glob("*.lua"):
        lua.compile(p.read_text(encoding="utf-8"))
    codec = lua.execute(Path("VemoBridge.lrplugin/json.lua").read_text(encoding="utf-8"))
    assert codec.decode('{"path":"人像/一.jpg"}').path == "人像/一.jpg"


def test_queue(tmp_path):
    q = Bridge(tmp_path)
    with pytest.raises(ValueError):
        q.connection()
    atomic(tmp_path / "connection.json", encoded(dict(protocol=1, catalog="demo")))
    src = tmp_path / "图.jpg"
    Image.new("RGB", (20, 30)).save(src)
    args = (src, fingerprint(src), {"GrainAmount": 3}, "v1")
    j = q.enqueue(*args)
    assert q.enqueue(*args) == j
    assert q.status(j)["status"] == "queued"
    with pytest.raises(ValueError):
        q.enqueue(*args, operation="apply", trial_id=j)
    q.cancel(j)
    job = q.enqueue(*args)
    assert job != j

    def receipt(j, status):
        info = q.details(j)
        info.update(status=status)
        atomic(tmp_path / "done" / (j + ".json"), encoded(info))
        if status == "ok":
            atomic(tmp_path / "out" / info["output"], src.read_bytes())

    receipt(job, "ok")
    assert q.status(job)["file"]
    task = q.enqueue(*args, operation="apply", trial_id=job)
    receipt(task, "failed")
    assert q.enqueue(*args, operation="apply", trial_id=job) != task


def test_return_identity_and_preview_binding(tmp_path):
    from vemo.develop import develop

    q = Bridge(tmp_path)
    atomic(tmp_path / "connection.json", encoded(dict(protocol=1, catalog="demo")))
    source = tmp_path / "原片.jpg"
    versions = tmp_path / "versions"
    versions.mkdir()
    Image.new("RGB", (40, 60), "blue").save(source)
    original = source.read_bytes()
    photo = fingerprint(source)
    job = q.enqueue(source, photo, {}, "recipe")
    receipt = dict(q.details(job), status="ok")
    atomic(tmp_path / "done" / (job + ".json"), encoded(receipt))
    output = tmp_path / "out" / receipt["output"]
    Image.new("RGB", (40, 60), "red").save(output)
    expected = q.status(job)["sha256"]
    source.write_bytes(original[:-1] + b"0")
    with pytest.raises(ValueError, match="原片"):
        q.status(job)
    with pytest.raises(ValueError, match="原片"):
        q.copy_return(job, photo, "recipe", expected, versions)
    source.write_bytes(original)
    with pytest.raises(ValueError, match="配方"):
        q.copy_return(job, photo, "changed", expected, versions)
    output.write_bytes(original)
    with pytest.raises(ValueError, match="预览后"):
        q.copy_return(job, photo, "recipe", expected, versions)
    assert not list(versions.iterdir())
    version, info = q.copy_return(job, photo, "recipe", q.status(job)["sha256"], versions)
    assert info == dict(task=job, photo=photo, recipe="recipe", sha256=fingerprint(version))
    state = {"edits": {photo: {"return": version, "return_info": info}}}
    assert develop({}, photo, state).size == (40, 60)
    Path(version).write_bytes(b"changed")
    with pytest.raises(ValueError, match="回传"):
        develop({}, photo, state)


def test_relay(tmp_path):
    app = create_app(
        dict(
            IG_APP_ID="1",
            IG_APP_SECRET="fake",
            RELAY_SECRET="x" * 32,
            PUBLIC_ORIGIN="https://example.org",
        ),
        httpx.Client(
            transport=httpx.MockTransport(lambda r: httpx.Response(200, json={"access_token": "test"}))
        ),
    )
    c = app.test_client()
    headers = {"Authorization": "Bearer " + "x" * 32}
    assert c.post("/login").status_code == 403
    auth = c.post("/login", headers=headers).json
    state = parse_qs(urlsplit(auth["url"]).query)["state"][0]
    url = "/callback?state=" + state + "&code=test"
    assert c.get(url).status_code == 200 and c.get(url).status_code == 400
    assert c.post("/token", json=auth, headers=headers).json["access_token"] == "test"
    assert c.post("/token", json=auth, headers=headers).status_code == 404
    f = tmp_path / "test.jpg"
    Image.new("RGB", (40, 50)).save(f)
    res = c.post("/upload", data=f.read_bytes(), headers=headers)
    assert c.get(urlsplit(res.json["url"]).path).data == f.read_bytes()


@pytest.mark.parametrize("n", [1, 3])
@pytest.mark.parametrize("timeout", [True, False])
def test_consent(tmp_path, n, timeout):
    log = Ledger(tmp_path / "posts.sqlite")
    files = [tmp_path / f"{i}.jpg" for i in range(n)]
    for i, f in enumerate(files):
        f.write_bytes(bytes([i]))
    calls = []

    def handler(req):
        calls.append(req.url.path)
        if req.url.path.endswith("/me"):
            return httpx.Response(
                200, json=dict(user_id=12, username="user", account_type="MEDIA_CREATOR")
            )
        if req.url.path.endswith("media_publish") and timeout:
            raise httpx.ReadTimeout("test")
        if req.method == "GET":
            return httpx.Response(200, json=dict(status_code="FINISHED"))
        return httpx.Response(200, json=dict(id="42"))

    class Relay:
        def upload(self, data):
            return "https://example.org/photo"

    ig = Instagram("v24.0", "test", Relay(), httpx.Client(transport=httpx.MockTransport(handler)), 0)
    d = dict(platform="Instagram", rights=True, account="12 @user", caption="test", time="now")
    consent = proof(d, files)
    for bad in [
        {**d, "caption": "changed"},
        {**d, "account": "13"},
        {**d, "time": "later"},
        {**d, "platform": "小红书"},
    ]:
        with pytest.raises(ValueError):
            log.send(bad, files, consent, ig)
    with pytest.raises(ValueError):
        log.send(d, files, None, ig)
    files[0].write_bytes(b"changed")
    with pytest.raises(ValueError):
        log.send(d, files, consent, ig)
    files[0].write_bytes(bytes([0]))
    assert not calls
    if timeout:
        with pytest.raises(httpx.ReadTimeout):
            log.send(d, files, consent, ig)
        assert log.records()[0][3] == "结果待核实"
    else:
        assert log.send(d, files, consent, ig) == "42"
    log.log("other", dict(platform="小红书", account="test"), "失败")
    with pytest.raises(ValueError):
        log.send(d, files, consent, ig)
    assert sum(c.endswith("media_publish") for c in calls) == 1
    assert sum(c.endswith("/media") for c in calls) == n + int(n > 1)


def test_reconcile_after_restart(tmp_path):
    ledger = Ledger(tmp_path / "posts")
    file = tmp_path / "photo.jpg"
    file.write_bytes(b"simulated")
    d = dict(
        platform="Instagram",
        account="test",
        rights=True,
        caption="cap",
        ids=["asset"],
        versions=["v"],
        ratio=0.8,
        anchor=0.5,
    )

    class API:
        def send(self, draft, images, report, cancel):
            report("提交中", "42")
            raise TimeoutError()

        def account(self):
            return "test"

        def status(self, container):
            return "PUBLISHED"

    with pytest.raises(TimeoutError):
        ledger.send(d, [file], proof(d, [file]), API())
    new = Ledger(tmp_path / "posts")
    assert new.reconcile(new.records()[0][0], API()) == "PUBLISHED"
    file.write_bytes(b"simulated-icc-change")
    with pytest.raises(ValueError, match="重复请求"):
        new.send(d, [file], proof(d, [file]), API())
    assert len(new.records()) == 1


def instagram_draft():
    return dict(
        platform="Instagram",
        rights=True,
        account="123 @test",
        caption="同一组画面",
        ids=["1"],
        versions=["initial"],
        ratio=0.8,
        anchor=0.5,
        layout="photo",
        cover={},
    )


def test_rendered_post_identity(tmp_path):
    from vemo.output import compose

    log = Ledger(tmp_path / "db")
    draft = instagram_draft()
    file = tmp_path / "post.jpg"
    calls = []

    class Timeout:
        def send(self, value, photos, report, cancel):
            calls.append(photos)
            report("提交中", "42")
            raise TimeoutError()

    def submit(value, files):
        log.send(value, files, proof(value, files), Timeout())

    image = Image.new("RGB", (120, 150), "teal")
    compose(image, draft, 0).save(file)
    original = fingerprint(file)
    with pytest.raises(TimeoutError):
        submit(draft, [file])
    changed = dict(
        draft,
        cover={"text": "", "color": "#ffffff", "size": 74, "band": False},
        reminder="2026-01-01",
        variant="A",
    )
    compose(image, changed, 0).save(file)
    assert original == fingerprint(file)
    with pytest.raises(ValueError, match="重复请求"):
        submit(changed, [file])
    compose(image, changed, 0).save(file, comment=b"metadata-only edit")
    assert original != fingerprint(file)
    with pytest.raises(ValueError, match="重复请求"):
        submit(dict(changed, account="123 @renamed", versions=["new-id"]), [file])
    assert len(calls) == 1
    other = tmp_path / "other.jpg"
    compose(Image.new("RGB", (120, 150), "red"), draft, 0).save(other)
    pair = dict(draft, ids=["1", "2"], versions=["v1", "v2"])
    for value, files in [
        (draft, [other]),
        (pair, [file, other]),
        (pair, [other, file]),
        (dict(draft, caption="另一个故事"), [file]),
        (dict(draft, account="456 @other"), [file]),
    ]:
        with pytest.raises(TimeoutError):
            submit(value, files)
    assert len(calls) == 6


def test_legacy_receipt_survives_upgrade(tmp_path):
    draft = instagram_draft()
    file = tmp_path / "photo.jpg"
    Image.new("RGB", (24, 30)).save(file)
    identity = [draft[k] for k in ("ids", "versions", "ratio", "anchor", "cover", "layout")] + [None]
    key = digest([draft["platform"], draft["account"], draft["caption"], identity])
    Ledger(tmp_path / "db").log(key, draft, "提交中", "42")
    changed = dict(draft, cover={"text": "", "size": 74})
    with pytest.raises(ValueError, match="旧版发布记录"):
        Ledger(tmp_path / "db").send(changed, [file], proof(changed, [file]), None)


@pytest.mark.parametrize("step", ["发送中", "平台处理中", "提交中"])
def test_crash_recovery_and_second_window(tmp_path, step):
    path = tmp_path / "db"
    draft = instagram_draft()
    file = tmp_path / "photo.jpg"
    Image.new("RGB", (24, 30)).save(file)
    consent = proof(draft, [file])
    seen = []

    class API:
        def send(self, value, photos, report, cancel):
            if seen:
                return "987"
            if step != "发送中":
                report(step, "42")
            other = Ledger(path)
            assert other.records()[0][3] == step
            with pytest.raises(ValueError, match="进行中"):
                other.send(draft, [file], consent, self)
            seen.append(step)
            raise SystemExit()

        def account(self):
            return draft["account"]

        def status(self, ident):
            assert ident == "42"
            return "EXPIRED"

    with pytest.raises(SystemExit):
        Ledger(path).send(draft, [file], consent, API())
    new = Ledger(path)
    row = new.records()[0]
    if step == "提交中":
        assert row[3:5] == ("结果待核实", "42")
        with pytest.raises(ValueError, match="重复请求"):
            new.send(draft, [file], consent, API())
        assert new.reconcile(row[0], API()) == "EXPIRED"
    assert new.records()[0][3] == "失败"
    assert new.send(draft, [file], consent, API()) == "987"
    assert new.records()[0][3:5] == ("已发布", "987")
    assert len(new.records()) == 1


def test_os_exit_after_submit_keeps_draft_pending(tmp_path):
    import subprocess
    import sys

    path = tmp_path / "posts.db"
    photo = tmp_path / "post.jpg"
    Image.new("RGB", (25, 25), "red").save(photo)
    d = dict(instagram_draft(), id="draft-id", project="first")
    # Simulate a process death with no Python exception unwinding or cleanup.
    child = """
import json,os,sys
from pathlib import Path
from vemo.publish import Ledger,proof
class Crash:
    def send(self,d,images,report,cancel):
        report("提交中", "888")
        os._exit(23)
draft=json.loads(sys.argv[3])
files=[Path(sys.argv[2])]
Ledger(sys.argv[1]).send(draft,files,proof(draft,files),Crash())
"""
    result = subprocess.run([sys.executable, "-c", child, str(path), str(photo), encoded(d).decode()])
    assert result.returncode == 23
    restarted = Ledger(path)
    row = restarted.records()[0]
    assert row[3:5] == ("结果待核实", "888")
    changed = dict(d, caption="重新编辑过的文字")
    with pytest.raises(ValueError, match="待核实"):
        restarted.send(changed, [photo], proof(changed, [photo]), None)

    class Pending:
        def account(self):
            return "123 @renamed"

        def status(self, key):
            return "FINISHED"

    assert restarted.reconcile(row[0], Pending()) == "FINISHED"
    assert restarted.records()[0][3] == "结果待核实"


def test_ledger_releases_database_before_windows_cleanup(tmp_path, monkeypatch):
    import sqlite3

    handles = []
    connect = sqlite3.connect

    def track(*args, **kwargs):
        db = connect(*args, **kwargs)
        handles.append(db)  # Keep references alive so GC cannot hide leaked handles.
        return db

    monkeypatch.setattr(sqlite3, "connect", track)
    path = tmp_path / "studio.sqlite"
    ledger = Ledger(path)
    draft = instagram_draft()
    ledger.log("id", draft, "发送中")
    ledger.update("id", "失败", "中断")
    with pytest.raises(sqlite3.IntegrityError):
        ledger.log("id", draft, "发送中")
    assert ledger.records()[0][3] == "失败"
    assert handles
    for db in handles:
        with pytest.raises(sqlite3.ProgrammingError):
            db.execute("SELECT 1")
    path.rename(tmp_path / "renamed.sqlite")
