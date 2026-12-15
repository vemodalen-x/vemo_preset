import hashlib
from io import BytesIO
from pathlib import Path
from urllib.parse import urlparse

import httpx
from PIL import Image, ImageOps
from PySide6.QtCore import QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QFileDialog, QLineEdit, QListWidget

from .bridge import Bridge
from .cloud import Cloud, preview, secret
from .develop import recipe_for, settings
from .images import convert, grid, read
from .publish import Broker, Instagram, https_origin
from .util import check_cancel, digest, uid
from .widgets import Form, ask, btn, compare, num, openfile, row


class Connections:
    def setting(self, k):
        default = dict(
            bridge=str(self.db.root / "lightroom"),
            origin="https://api.openai.com",
            model="gpt-4o-mini",
            budget=3,
            version="v24.0",
        )
        return self.config.value(k, default.get(k, ""))

    def connections(self):
        d = Form(self, "连接与设置", 650, 795)
        fields = {}

        def entry(k, title, select=""):
            w = QLineEdit(str(self.setting(k)))
            fields[k] = w

            def browse():
                path = (
                    QFileDialog.getExistingDirectory(d, "选择任务目录")
                    if select == "dir"
                    else QFileDialog.getOpenFileName(d, "选择可信任的编辑器", filter="应用 (*.exe)")[0]
                )
                if path:
                    w.setText(path)

            if select:
                d.form.addRow(title, row(w, btn("选择", browse)))
            else:
                d.form.addRow(title, w)

        def password(name):
            w = d.field(name)
            w.setEchoMode(QLineEdit.Password)
            w.setPlaceholderText("留空不变 · 系统凭据管理器")
            return w

        d.note("Lightroom Classic   /   本机文件队列", "accent")
        entry("bridge", "私有任务目录", "dir")
        entry("editor", "外部 TIFF 编辑器", "file")
        d.note("请仅选择可信任的应用。第三方宿主插件需要在宿主中手动操作。")
        d.note("云端 AI   /   OpenAI 或兼容 Chat Completions 的服务", "accent")
        entry("origin", "HTTPS 根地址")
        entry("model", "模型 ID")
        token = password("AI 密钥")
        budget = d.field("每次最多请求", num(int(self.setting("budget")), 1, 50))
        d.note("Instagram   /   专业账号，需自建 HTTPS 中转服务", "accent")
        entry("relay", "中转根地址")
        entry("version", "Graph API 版本")
        relay = password("中转密钥")
        d.note("已验证账号  " + (self.setting("account") or "无") + "   ·   小红书仅手动发布包")

        def save():
            origin = https_origin(fields["origin"].text().strip())
            url = fields["relay"].text().strip()
            if url:
                url = https_origin(url)
            if token.text():
                secret("ai:" + origin, token.text())
            if relay.text() and url:
                secret("relay:" + url, relay.text())
            if url != self.setting("relay"):
                self.ticket = None
                self.config.setValue("account", "")
            for k, w in fields.items():
                self.config.setValue(k, w.text().strip())
            self.config.setValue("budget", budget.value())
            self.config.sync()
            Bridge(self.setting("bridge"))

        def action(fn):
            save()
            d.accept()
            fn()

        d.form.addRow(
            row(
                btn("测试 AI", lambda: action(self.check_ai)),
                btn("检测 LrC", lambda: action(self.check_lrc)),
                btn("打开队列", lambda: action(lambda: openfile(self.setting("bridge")))),
            )
        )
        d.form.addRow(
            row(
                btn("授权 IG", lambda: action(self.authorize)),
                btn("接收授权", lambda: action(self.receive)),
                btn("核对账号", lambda: action(self.check_account)),
            )
        )
        d.form.addRow(
            row(
                btn("读取本人主页", lambda: action(self.own_grid)),
                btn("查询近期帖子", lambda: action(self.recent_posts)),
            )
        )
        d.l.addStretch()
        d.outer.addWidget(
            row(
                None,
                btn("关闭", d.reject),
                btn("保存", lambda: action(lambda: self.note("设置已保存")), "primary"),
            )
        )
        d.exec()

    def ai(self):
        url = https_origin(self.setting("origin"))
        return Cloud(
            self.db, url, self.setting("model"), secret("ai:" + url), int(self.setting("budget"))
        )

    def check_ai(self):
        self.run(
            "读取模型列表",
            lambda p, c: self.ai().test(),
            lambda _: self.note("已找到模型 · 尚未调用推理"),
        )

    def analyze(self):
        ids = self.selected()
        if not ids:
            return self.inform("请先选择候选照片")
        s = self.s
        refs = s["reference"]
        batches = [ids[i : i + 4] for i in range(0, len(ids), 4)]
        if len(batches) > int(self.setting("budget")):
            return self.inform("超过单次请求预算，请减少照片数量或修改设置")
        files = "\n".join(Path(self.photos[k]["path"]).name for k in ids)
        text = f"{self.setting('origin')} · {self.setting('model')}\n最多 {len(batches)} 次请求，可能产生费用。上传以下去元数据预览与用途、主题，长边不超过 960px。"
        if refs:
            text += "\n每次还会上传整张参考图 " + Path(refs).name
        if not ask(self, "授权本次云端分析？", text + "\n" + files):
            return
        result = {}

        def work(p, c):
            ai = self.ai()
            for i, batch in enumerate(batches):
                try:
                    p(i, len(batches), "正在分析候选组")
                    images = {k: preview(self.photos[k]["thumb"]) for k in batch}
                    if refs:
                        images["仅参考"] = preview(refs)
                    result.update(
                        ai.query(
                            "vision",
                            dict(theme=s["theme"], purpose=s["purpose"], grid=s["refs"][:12]),
                            batch,
                            images,
                            c,
                        )
                    )
                except Exception as e:
                    return str(e)
            return ""

        def done(error):
            for k, v in result.items():
                s["ai"].setdefault(k, {})[s["purpose"]] = v
            self.save(f"云端分析 {len(result)} 张")
            if error:
                self.inform(error)

        self.run("准备上传", work, done)

    def explain(self):
        ids = self.s["order"]
        if not ids:
            return
        if not ask(
            self,
            "云端排序解释",
            f"{self.setting('origin')} · 1 次付费请求，发送 {len(ids)} 张照片的编号、评分和理由，不含照片。",
        ):
            return

        def work(p, c):
            return self.ai().query("explain", {k: self.scores[k] for k in ids}, ids, cancel=c)

        def done(reasons):
            self.s["why"] = reasons
            self.save("AI 排序解释")

        self.run("解释组图", work, done)

    def broker(self):
        url = https_origin(self.setting("relay"))
        return Broker(url, secret("relay:" + url))

    def instagram(self):
        b = self.broker()
        return Instagram(self.setting("version"), secret("ig:" + b.root), b)

    def authorize(self):
        def done(info):
            self.ticket = info["ticket"]
            QDesktopServices.openUrl(QUrl(info["url"]))
            self.inform("请在浏览器中完成授权，随后在连接设置点击「接收授权」。")

        self.run("创建授权请求", lambda p, c: self.broker().login(), done)

    def receive(self):
        if not self.ticket:
            return self.inform("请先发起 IG 授权")

        def work(p, c):
            b = self.broker()
            info = b.call("/token", json={"ticket": self.ticket})
            secret("ig:" + b.root, info["access_token"])
            return self.instagram().account()

        self.run("接收并核对账号", work, self.remember_account)

    def remember_account(self, value):
        self.config.setValue("account", value)
        self.note("已验证 " + value)

    def check_account(self):
        self.run("核对专业账号", lambda p, c: self.instagram().account(), self.remember_account)

    def recent_posts(self):
        self.run(
            "核对近期发布",
            lambda p, c: self.instagram().recent(),
            lambda items: self.inform(
                "\n".join(str(x["id"]) + "  " + x.get("permalink", "") for x in items) or "暂无帖子"
            ),
        )

    def own_grid(self):
        handle = self.setting("account").split("@")[-1]
        source = self.s["url"]
        if source and (
            urlparse(source).hostname not in ("instagram.com", "www.instagram.com")
            or urlparse(source).path.strip("/").casefold() != handle.casefold()
        ):
            return self.inform("此链接不是授权账号的主页，请在风格参考中上传截图")

        def work(p, c):
            api = self.instagram()
            if api.account() != self.setting("account"):
                raise ValueError("请重新核对账号")
            posts = api.read("me/media", "id,media_type,media_url,permalink")["data"]
            photos = [
                x
                for x in posts
                if x.get("media_type") == "IMAGE" and x.get("media_url", "").startswith("https://")
            ][:9]
            if not photos:
                raise ValueError("没有可用的单图帖子")
            page = Image.new("RGB", (900, 300 * ((len(photos) + 2) // 3)))
            for i, item in enumerate(photos):
                check_cancel(c)
                p(i, len(photos), "下载本人帖子预览")
                r = httpx.get(item["media_url"], timeout=20)
                if not r.is_success:
                    raise ValueError("无法下载引用图")
                page.paste(
                    ImageOps.fit(Image.open(BytesIO(r.content)).convert("RGB"), (300, 300)),
                    (i % 3 * 300, i // 3 * 300),
                )
            dest = self.db.root / "versions" / (uid() + ".jpg")
            page.save(dest)
            return page, photos, dest

        def done(value):
            im, posts, dest = value
            compare(self, [("按 API 返回顺序，仅单图，末尾黑格忽略", im)], "授权账号参考图")
            if ask(self, "采用这些参考图？", "\n".join(x.get("permalink", x["id"]) for x in posts)):
                rows = im.height // 300
                self.s.update(
                    reference=str(dest),
                    refs=grid(im, 3, rows, (0, 0, *im.size), range(len(posts) + 1, rows * 3 + 1)),
                    ai={},
                )
                self.use_theme()
                self.save("主页风格参考")

        self.run("读取授权账号", work, done)

    def check_lrc(self):
        info = Bridge(self.setting("bridge")).connection()
        self.inform(f"上次握手 · {info.get('version', '')}\n{info['catalog']}\n不代表当前在线。")

    def lightroom(self):
        q = Bridge(self.setting("bridge"))
        d = Form(self, "Lightroom Classic · 本机队列", 710, 660)
        d.note(str(q.root))
        try:
            d.note("上次握手目录  " + q.connection()["catalog"], "chip")
        except ValueError as e:
            d.note(str(e))
        d.note(
            "先应用选中配方再提交。请在 LrC 中选中匹配的虚拟副本，运行「回传试片」。采用试片后，可批量处理同一配方。队列有效期 24 小时。"
        )
        jobs = QListWidget()
        jobs.setMinimumHeight(185)
        d.form.addRow(jobs)
        records = list(reversed(self.s["tasks"]))

        def refresh():
            idx = jobs.currentRow()
            jobs.clear()
            for j in records:
                info = self.s["tasks"][j]
                try:
                    text = q.summary(j)
                    if text == "ok":
                        text = "已回传 · 查看时校验原片"
                except Exception as e:
                    text = str(e)
                jobs.addItem(f"{j[:7]} · {info['name']} · {info['operation']} · {text}")
            jobs.setCurrentRow(max(idx, 0))

        refresh()

        def selected():
            if jobs.currentRow() < 0:
                raise ValueError("请选择任务")
            return records[jobs.currentRow()]

        def cancel():
            q.cancel(selected())
            refresh()

        def view():
            j = selected()
            data = self.s["tasks"][j]
            k = data["k"]
            recipe = digest(recipe_for(self.s, k))
            if data["recipe"] != recipe:
                return self.inform("当前配方已变更，请重新试片")
            d.accept()

            def preview_result(p, c):
                result = q.status(j)
                if result["status"] != "ok":
                    raise ValueError(result.get("message", result["status"]))
                if result["photo"] != k or result["recipe"] != recipe:
                    raise ValueError("照片或配方与本项目记录不符，请重新试片")
                raw = Path(result["file"]).read_bytes()
                if hashlib.sha256(raw).hexdigest() != result["sha256"]:
                    raise ValueError("回传文件正在变化，请重新核对")
                with Image.open(BytesIO(raw)) as im:
                    im.thumbnail((1500, 1500))
                    pairs = [
                        ("原图", read(self.photos[k]["thumb"])),
                        ("Lightroom 实际回传", convert(im)),
                    ]
                check_cancel(c)
                return result, pairs

            def adopted(version):
                if data["operation"] == "trial":
                    self.s["trial"] = j
                file, info = version
                self.use_return(k, file, "Lightroom 实际回传", info)

            def review(bundle):
                result, pairs = bundle
                compare(self, pairs, "试片确认")
                params = "\n".join(f"{a}   {b}" for a, b in result.get("params", {}).items())
                if ask(self, "采用此回传版本？", params + "\n将替换本地预览，原版本可从历史恢复。"):
                    self.run(
                        "复核原片与回传版本",
                        lambda p, c: q.copy_return(
                            j,
                            k,
                            digest(recipe_for(self.s, k)),
                            result["sha256"],
                            self.db.root / "versions",
                            cancel=c,
                        ),
                        adopted,
                    )

            self.run("校验原片与 Lightroom 回传", preview_result, review)

        def enqueue(op):
            ids = [self.current] if op == "trial" else self.selected()
            q.connection()
            trial = self.s.get("trial")
            if op == "apply" and (
                not trial
                or not ask(d, "确认批量应用？", f"将处理 {len(ids)} 张，只对同配方虚拟副本生效。")
            ):
                if not trial:
                    self.inform("请先采用 LrC 回传试片")
                return
            d.accept()
            tasks = {}

            def work(p, c):
                errors = []
                for i, k in enumerate(ids):
                    if c():
                        break
                    photo = self.photos[k]
                    name = Path(photo["path"]).name
                    p(i, len(ids), name)
                    edit = self.edit(k)
                    rec = recipe_for(self.s, k)
                    try:
                        job = q.enqueue(
                            photo["path"],
                            k,
                            settings(rec, photo["f"]),
                            digest(rec),
                            op,
                            edit.get("stars", 0),
                            {"保留": 1, "排除": -1}.get(edit.get("flag"), 0),
                            trial,
                        )
                        tasks[job] = dict(k=k, name=name, operation=op, recipe=digest(rec))
                    except Exception as exc:
                        errors.append(name + " " + str(exc))
                return errors

            def done(errors):
                self.s["tasks"].update(tasks)
                self.save(f"LrC 队列 {len(tasks)} 张")
                if errors:
                    self.inform("\n".join(errors))

            self.run("检查照片版本", work, done)

        d.form.addRow(
            row(
                btn("刷新", refresh),
                btn("查看回传", view),
                btn("取消待办", cancel),
                btn("队列目录", lambda: openfile(q.root)),
            )
        )
        d.form.addRow(
            row(
                btn("提交单张试片", lambda: enqueue("trial"), "primary"),
                btn("批量提交选中", lambda: enqueue("apply")),
            )
        )
        d.outer.addWidget(btn("关闭", d.accept))
        d.exec()
