"""Content-bound consent, durable receipts, Meta Graph API with Instagram Login."""

import hashlib
import json
import re
import sqlite3
import time
from contextlib import closing, contextmanager
from io import BytesIO
from urllib.parse import urlsplit

import httpx
from PIL import Image, UnidentifiedImageError

from .specs import limits
from .util import check_cancel, digest, fingerprint


def https_origin(url):
    parts = urlsplit(url)
    if (
        parts.scheme != "https"
        or not parts.hostname
        or parts.username
        or parts.password
        or parts.query
        or parts.fragment
        or parts.path not in ("", "/")
    ):
        raise ValueError("请填写 HTTPS 服务根地址")
    return url.rstrip("/")


def read_response(r):
    if not r.is_success:
        raise RuntimeError(f"服务返回 HTTP {r.status_code}，请检查权限和请求配置")
    return r.json()


class Broker:
    def __init__(self, root, secret, client=None):
        if not secret:
            raise ValueError("请先保存中转服务密钥")
        self.root = https_origin(root)
        self.secret = secret
        self.client = client or httpx.Client(timeout=45)

    def call(self, path, **kwargs):
        return read_response(
            self.client.post(
                self.root + path, headers={"Authorization": "Bearer " + self.secret}, **kwargs
            )
        )

    def upload(self, data):
        url = self.call("/upload", content=data)["url"]
        if not url.startswith(self.root + "/media/"):
            raise ValueError("临时文件域名错误")
        return url

    def login(self):
        info = self.call("/login")
        if not info["url"].startswith("https://www.instagram.com/oauth/authorize?"):
            raise ValueError("授权地址错误")
        return info


class Instagram:
    def __init__(self, version, token, broker, client=None, delay=6):
        if not re.fullmatch(r"v[0-9]{2}\.0", version):
            raise ValueError("请设置获准的 Graph API 版本，例如 v24.0")
        if not token:
            raise ValueError("请先完成 Instagram 授权")
        self.url = "https://graph.instagram.com/" + version + "/"
        self.client = client or httpx.Client(timeout=45)
        self.auth = {"Authorization": "Bearer " + token}
        self.broker = broker
        self.delay = delay

    def read(self, path, fields):
        return read_response(
            self.client.get(self.url + path, params={"fields": fields}, headers=self.auth)
        )

    def account(self):
        a = self.read("me", "user_id,username,account_type")
        if (
            a["account_type"] not in ("BUSINESS", "MEDIA_CREATOR", "CREATOR")
            or not str(a["user_id"]).isdigit()
        ):
            raise ValueError("需要 Instagram 专业账号")
        return f"{a['user_id']} @{a['username']}"

    def recent(self):
        return self.read("me/media", "id,caption,permalink,timestamp")["data"]

    def status(self, container):
        if not str(container).isdigit():
            raise ValueError("无效容器")
        return self.read(str(container), "status_code")["status_code"]

    def create(self, uid, action, **data):
        result = read_response(
            self.client.post(self.url + uid + "/" + action, headers=self.auth, data=data)
        )
        item = str(result["id"])
        if not item.isdigit():
            raise ValueError("无效的媒体 ID")
        return item

    def ready(self, item, cancel):
        for _ in range(15):
            check_cancel(cancel)
            status = self.status(item)
            if status == "FINISHED":
                return
            if status != "IN_PROGRESS":
                raise ValueError("平台处理异常 " + status)
            time.sleep(self.delay)
        raise TimeoutError("素材处理超时，尚未请求发布")

    def send(self, draft, photos, report, cancel=None):
        if self.account() != draft["account"]:
            raise ValueError("当前授权账号已变更")
        uid = draft["account"].split()[0]
        parts = []
        for img in photos:
            check_cancel(cancel)
            url = self.broker.upload(img)
            params = {"is_carousel_item": "true"} if len(photos) > 1 else {"caption": draft["caption"]}
            child = self.create(uid, "media", image_url=url, **params)
            parts.append(child)
            report("平台处理中", child)
            self.ready(child, cancel)
        root = parts[0]
        if len(parts) > 1:
            root = self.create(
                uid, "media", media_type="CAROUSEL", children=",".join(parts), caption=draft["caption"]
            )
            report("平台处理中", root)
            self.ready(root, cancel)
        check_cancel(cancel)
        report("提交中", root)
        return self.create(uid, "media_publish", creation_id=root)


def proof(draft, files):
    if not draft["account"].strip() or not draft["rights"]:
        raise ValueError("请检查账号和照片展示授权")
    if draft["platform"] != "Instagram":
        raise ValueError("小红书未获得直发权限，请使用手动发布包")
    rules = limits()
    if any(f.stat().st_size > rules["relay_max_bytes"] for f in files):
        raise ValueError("图片超过中转服务文件限制")
    if (
        not 1 <= len(files) <= rules["instagram_images"]
        or len(draft["caption"]) > rules["instagram_caption"]
    ):
        raise ValueError("请检查图片数量或文案长度")
    return digest([draft, [fingerprint(f) for f in files]])


def account_id(account):
    # Instagram Login returns "<numeric id> @<mutable username>".
    number, sep, _ = account.partition(" @")
    return number if sep and number.isdigit() else account


def legacy_layout(draft):
    """Old receipts only stored rendering inputs. Ignore invisible cover controls."""
    names = ("ids", "versions", "ratio", "anchor")
    if not all(k in draft for k in names):
        return None
    cover = draft.get("cover") or {}
    return [
        *(draft[k] for k in names),
        cover if cover.get("text") else {},
        draft.get("layout") or "photo",
    ]


def rendered_key(draft, images, hashes):
    # The exporter always renders sRGB. ICC creation dates and JPEG comments
    # affect the exact approval hash, but do not create another visible post.
    frames = []
    try:
        for data in images:
            with Image.open(BytesIO(data)) as im:
                frames.append((im.size, hashlib.sha256(im.convert("RGB").tobytes()).hexdigest()))
    except UnidentifiedImageError:
        # Opaque connector payloads have no decodable pixels.
        frames = legacy_layout(draft) or hashes
    return "render:" + digest(
        [draft["platform"], account_id(draft["account"]), draft["caption"], frames]
    )


class Ledger:
    """Intentionally independent of editable/undoable project history."""

    def __init__(self, db):
        self.db = str(db)
        with self._connection() as con:
            con.execute(
                "CREATE TABLE IF NOT EXISTS posts (key TEXT PRIMARY KEY, platform TEXT, account TEXT, status TEXT, result TEXT, stamp INTEGER, draft TEXT)"
            )
        with self._exclusive(optional=True) as acquired:
            if acquired:
                self._recover()

    @contextmanager
    def _connection(self):
        # SQLite's transaction context commits or rolls back but leaves the
        # file open. Windows needs the handle closed before library cleanup.
        with closing(sqlite3.connect(self.db)) as con, con:
            yield con

    @contextmanager
    def _exclusive(self, optional=False):
        # A separate SQLite lock is released by the OS even on process death.
        # Keep the project DB writable for receipts while a network call is running.
        with closing(sqlite3.connect(self.db + ".publish-lock", timeout=0)) as lock:
            try:
                lock.execute("BEGIN IMMEDIATE")
            except sqlite3.OperationalError as exc:
                if exc.sqlite_errorcode not in (sqlite3.SQLITE_BUSY, sqlite3.SQLITE_LOCKED):
                    raise
                if not optional:
                    raise ValueError("已有发布或核对任务进行中，请稍后再试") from exc
                yield False
            else:
                yield True

    def _recover(self):
        # Instagram.send durably reports 提交中 *before* calling media_publish.
        # No automatic retry, even if a crash happened before the request.
        with self._connection() as con:
            con.execute(
                "UPDATE posts SET status='失败', result='提交前中断，可重新确认发布' "
                "WHERE platform='Instagram' AND status IN ('发送中','平台处理中')"
            )
            con.execute(
                "UPDATE posts SET status='结果待核实' WHERE platform='Instagram' AND status='提交中'"
            )

    def _check_previous(self, draft, hashes):
        # A 2.1 database lacks decoded pixel hashes. Keep its blocking receipts
        # effective after upgrading, including the original / plain-A cover pair.
        layout = legacy_layout(draft)
        with self._connection() as con:
            rows = con.execute(
                "SELECT key,account,draft,status FROM posts WHERE platform=? AND "
                "(status IN ('结果待核实','提交中') OR (key NOT LIKE 'render:%' "
                "AND status IN ('已发布','已发布（容器确认）')))",
                (draft["platform"],),
            )
            for key, account, raw, status in rows:
                if account_id(account) != account_id(draft["account"]):
                    continue
                old = json.loads(raw)
                if (
                    status in ("结果待核实", "提交中")
                    and draft.get("id")
                    and draft["id"] == old.get("id")
                    and draft.get("project") == old.get("project")
                ):
                    raise ValueError("重复请求已拦截，此草稿有待核实的提交，请先核对回执")
                if key.startswith("render:") or old.get("caption") != draft["caption"]:
                    continue
                if (layout and legacy_layout(old) == layout) or key == digest(
                    [draft["platform"], account, draft["caption"], hashes]
                ):
                    raise ValueError("重复请求已拦截，请先查询旧版发布记录")

    def records(self):
        with self._connection() as con:
            return con.execute("SELECT * FROM posts ORDER BY stamp DESC,rowid DESC").fetchall()

    def update(self, key, status, result):
        with self._connection() as con:
            con.execute(
                "UPDATE posts SET status=?,result=?,stamp=? WHERE key=?",
                (status, str(result), int(time.time()), key),
            )

    def log(self, key, draft, status, result=""):
        with self._connection() as con:
            con.execute(
                "INSERT INTO posts VALUES(?,?,?,?,?,?,?)",
                (
                    key,
                    draft["platform"],
                    draft["account"],
                    status,
                    result,
                    int(time.time()),
                    json.dumps(draft, ensure_ascii=False),
                ),
            )

    def send(self, draft, files, confirmation, connector, cancel=None):
        draft = json.loads(json.dumps(draft))
        if not confirmation or proof(draft, files) != confirmation:
            raise ValueError("发布内容已变更，需重新确认")
        images = [f.read_bytes() for f in files]
        hashes = [hashlib.sha256(im).hexdigest() for im in images]
        if digest([draft, hashes]) != confirmation:
            raise ValueError("图片已变更")
        key = rendered_key(draft, images, hashes)
        with self._exclusive():
            self._recover()
            self._check_previous(draft, hashes)
            return self._submit(key, draft, images, connector, cancel)

    def _submit(self, key, draft, images, connector, cancel):
        with self._connection() as con:
            if not con.execute(
                "INSERT INTO posts VALUES(?,?,?,?,?,?,?) ON CONFLICT(key) DO UPDATE SET "
                "status=excluded.status,account=excluded.account,result='',stamp=excluded.stamp,"
                "draft=excluded.draft WHERE posts.status='失败'",
                (
                    key,
                    draft["platform"],
                    draft["account"],
                    "发送中",
                    "",
                    int(time.time()),
                    json.dumps(draft, ensure_ascii=False),
                ),
            ).rowcount:
                raise ValueError("重复请求已拦截，请先查询发布记录")
        stage = "发送中"
        container = ""

        def report(s, ident):
            nonlocal stage, container
            stage, container = s, ident
            self.update(key, s, ident)

        try:
            ident = connector.send(draft, images, report, cancel)
        except Exception:
            self.update(key, "结果待核实" if stage == "提交中" else "失败", container)
            raise
        self.update(key, "已发布", ident)
        return ident

    def reconcile(self, key, connector):
        with self._exclusive():
            self._recover()
            row = next((r for r in self.records() if r[0] == key), None)
            if (
                not row
                or row[3] != "结果待核实"
                or account_id(row[2]) != account_id(connector.account())
            ):
                raise ValueError("请选择同账号待核实的记录")
            state = connector.status(row[4])
            if state == "PUBLISHED":
                self.update(key, "已发布（容器确认）", row[4])
            if state in ("ERROR", "EXPIRED"):
                self.update(key, "失败", row[4])
            return state
