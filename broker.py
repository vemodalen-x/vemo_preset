"""Single-user, one-process Instagram OAuth and temporary media relay.
Run behind TLS with access logging disabled. No desktop app secret.
"""

import os
from io import BytesIO
from secrets import compare_digest, token_urlsafe
from threading import Lock
from time import time
from urllib.parse import urlencode

import httpx
from flask import Flask, Response, abort, request
from PIL import Image

from vemo.publish import https_origin, read_response


def create_app(config=None, client=None):
    cfg = os.environ if config is None else config
    origin = https_origin(cfg["PUBLIC_ORIGIN"])
    callback = origin + "/callback"
    secret = cfg["RELAY_SECRET"]
    if len(secret) < 32:
        raise ValueError("RELAY_SECRET must be random and at least 32 characters")
    api = client or httpx.Client(timeout=30)
    app = Flask(__name__)
    app.config["MAX_CONTENT_LENGTH"] = 8 * 1024 * 1024
    pending, media, tokens = {}, {}, {}
    lock = Lock()

    def purge():
        with lock:
            for pool in (pending, media, tokens):
                for k in list(pool):
                    if pool[k][0] < time():
                        del pool[k]

    from threading import Timer

    def periodic():
        purge()
        t = Timer(60, periodic)
        t.daemon = True
        t.start()

    periodic()

    @app.before_request
    def check():
        if request.endpoint not in ("callback_view", "serve") and not compare_digest(
            request.headers.get("Authorization", ""), "Bearer " + secret
        ):
            abort(403)
        purge()

    @app.after_request
    def secure(r):
        r.headers["Cache-Control"] = "no-store"
        r.headers["Referrer-Policy"] = "no-referrer"
        return r

    @app.post("/login")
    def login():
        state = token_urlsafe(32)
        ticket = token_urlsafe(32)
        with lock:
            pending[state] = (time() + 600, ticket)
        args = dict(
            client_id=cfg["IG_APP_ID"],
            redirect_uri=callback,
            response_type="code",
            scope="instagram_business_basic,instagram_business_content_publish",
            state=state,
        )
        return {"ticket": ticket, "url": "https://www.instagram.com/oauth/authorize?" + urlencode(args)}

    @app.get("/callback")
    def callback_view():
        with lock:
            item = pending.pop(request.args.get("state"), None)
        if not item or not request.args.get("code"):
            abort(400)
        data = dict(
            client_id=cfg["IG_APP_ID"],
            client_secret=cfg["IG_APP_SECRET"],
            redirect_uri=callback,
            grant_type="authorization_code",
            code=request.args["code"],
        )
        try:
            info = read_response(
                api.post(
                    "https://api.instagram.com/oauth/access_token",
                    files={k: (None, v) for k, v in data.items()},
                )
            )
            token = info["access_token"]
        except Exception:
            abort(502)
        with lock:
            tokens[item[1]] = (time() + 180, token)
        return "已授权，请在 3 分钟内回到 Vemo 点击「接收授权」。"

    @app.post("/token")
    def token():
        with lock:
            item = tokens.pop(request.json["ticket"], None)
        if not item:
            abort(404)
        return {"access_token": item[1]}

    @app.post("/upload")
    def upload():
        raw = request.get_data()
        try:
            with Image.open(BytesIO(raw)) as im:
                if im.format != "JPEG" or max(im.size) > 4096:
                    abort(400)
                im.verify()
        except Exception:
            abort(400)
        name = token_urlsafe(32) + ".jpg"
        with lock:
            if len(media) >= 80:
                abort(429)
            media[name] = (time() + 3600, raw)
        return {"url": origin + "/media/" + name}

    @app.get("/media/<name>")
    def serve(name):
        with lock:
            item = media.get(name)
        if not item:
            abort(404)
        return Response(item[1], mimetype="image/jpeg")

    return app
