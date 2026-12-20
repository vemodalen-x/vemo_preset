import math
import subprocess
from copy import deepcopy
from pathlib import Path

from PIL import Image, ImageDraw, ImageOps
from PySide6.QtCore import QObject, QRunnable, Qt, QThreadPool, Signal
from PySide6.QtWidgets import QCheckBox, QDialog, QFileDialog, QInputDialog, QVBoxLayout

from .cloud import preview
from .develop import (
    STYLES,
    TIPS,
    accept_tiff,
    develop,
    export_preset,
    import_preset,
    recipe_for,
    render,
    retouch,
    send_tiff,
    settings,
)
from .images import SRGB_HASH, grid, read
from .studies import TONES
from .util import check_cancel, digest, fingerprint, uid, version_copy
from .widgets import Canvas, Form, ask, btn, combo, compare, label, num, openfile, row, show_image


class Ready(QObject):
    done = Signal(str, str)


class Preview(QRunnable):
    def __init__(self, signal, photo, k, edit, recipe, file):
        super().__init__()
        self.signal = signal
        self.args = photo, k, edit, recipe, file

    def run(self):
        photo, k, e, recipe, file = self.args
        try:
            im = read(e.get("return") or photo["thumb"], 460)
            if not e.get("return"):
                im = render(im, recipe, photo["f"])
            im = retouch(im, e.get("mask"), e.get("strength", 0))
            temp = file.with_suffix(".tmp")
            im.save(temp, format="JPEG", quality=90)
            temp.replace(file)
        except Exception:
            self.signal.done.emit(k, "")
            return
        self.signal.done.emit(k, str(file))


class Editing:
    def preview_path(self, k):
        if not hasattr(self, "pool"):
            self.pool = QThreadPool(self)
            self.pool.setMaxThreadCount(2)
            self.ready = Ready()
            self.ready.done.connect(self.preview_loaded)
            self.waiting = {}
        e = self.edit(k)
        recipe = recipe_for(self.s, k)
        inputs = [k, e.get("return"), e.get("mask"), e.get("strength"), recipe]
        # A repaired RAW thumbnail invalidates derived previews, but not external returns.
        if not e.get("return") and "raw_preview" in self.photos[k]["f"]:
            inputs.append(self.photos[k]["f"]["raw_preview"])
        file = self.db.thumbs / (digest(inputs) + ".jpg")
        if file.exists():
            return str(file)
        if str(file) not in self.waiting:
            self.waiting[str(file)] = k
            self.pool.start(Preview(self.ready, self.photos[k], k, deepcopy(e), deepcopy(recipe), file))
        return self.photos[k]["thumb"]

    def preview_loaded(self, k, file):
        if not file:
            self.waiting = {p: key for p, key in self.waiting.items() if key != k}
            self.note("部分预览生成失败，请检查原图")
            return
        self.waiting.pop(file, None)
        if (
            self.page == 4
            and k in self.photos
            and any(k in self.draft_ids(p)[:1] for p in self.s["drafts"])
        ):
            self.dashboard()
            return
        if self.page not in (2, 3) or k not in self.photos:
            return
        for i in range(self.wall.count()):
            item = self.wall.item(i)
            if item.data(Qt.UserRole) == k:
                if self.preview_path(k) == file:
                    data = item.data(Qt.UserRole + 1)
                    data["file"] = file
                    item.setData(Qt.UserRole + 1, data)
                break

    def use_theme(self):
        match = next((k for k in STYLES if k in self.s["theme"]), None)
        if match:
            self.s["recipe"] = dict(name=match, amount=80, protect=True)
        if self.s["refs"]:
            self.s["recipe"]["target"] = [
                round(sum(f["rgb"][i] for f in self.s["refs"]) / len(self.s["refs"])) for i in range(3)
            ]
            self.s["recipe"]["color"] = self.s["color"]
        else:
            self.s["recipe"].pop("target", None)

    def style_form(self):
        d = Form(self, "风格参考与网格", 620, 760)
        s = self.s
        theme = d.field("主题", s["theme"])
        link = d.field("Instagram 链接", s["url"])
        d.note("链接保留来源。可在连接设置中读取自己获授权的主页。其他主页请上传有使用权的截图。")
        pending = {"file": s["reference"], "refs": s["refs"]}
        source = d.note(Path(s["reference"]).name if s["reference"] else "未选择参考图")
        cols = d.field("列数 · 单图填 1", num(3, 1, 12))
        rows = d.field("行数 · 0 自动", num(0, 0, 30))
        crop = d.field("裁切框 px", "")
        crop.setPlaceholderText("可选，左,上,右,下")
        excluded = d.field("排除格子", "")
        excluded.setPlaceholderText("从 1 开始，逗号分隔")
        summary = d.note("")
        contact = label("")
        d.form.addRow(contact)

        def show():
            cells = pending["refs"]
            if not cells:
                summary.setText("使用文字主题")
                contact.clear()
                return
            sheet = Image.new("RGB", (480, 146 * math.ceil(len(cells) / 5)), "#141619")
            draw = ImageDraw.Draw(sheet)
            orig = read(pending["file"]) if Path(pending["file"]).is_file() else None
            for i, f in enumerate(cells):
                x, y = i % 5 * 96, i // 5 * 146
                if orig:
                    sheet.paste(ImageOps.fit(orig.crop(f["box"]), (88, 72)), (x, y))
                y += 75
                for j, color in enumerate(f["palette"]):
                    draw.rectangle((x + 22 * j, y, x + 22 * j + 21, y + 15), fill=color)
                draw.text(
                    (x + 3, y + 19), f"#{f['index']}  L{f['brightness']}\nS{f['sat']}  {f['empty']:.0%}"
                )
            show_image(contact, sheet, 480, 350)
            temp = sum(c["rgb"][0] - c["rgb"][2] for c in cells) / len(cells)
            summary.setText(
                f"{len(cells)} 格 · {'偏暖' if temp > 5 else '偏冷' if temp < -5 else '中性'} · 依次为色板、亮度 L、饱和度 S 与留白估计。纹理重心只能近似构图，人物与情绪需复核。"
            )

        def split():
            if not pending["file"]:
                return

            def numbers(w):
                return [int(t) for t in w.text().replace("，", ",").split(",") if t.strip()]

            pending["refs"] = grid(
                read(pending["file"]),
                cols.value(),
                rows.value(),
                numbers(crop) or None,
                numbers(excluded),
            )
            show()

        def browse():
            p = QFileDialog.getOpenFileName(
                d, "单张或主页截图", filter="图片 (*.jpg *.jpeg *.png *.tif *.tiff)"
            )[0]
            if p:
                pending["file"] = p
                source.setText(Path(p).name)
                split()

        def clear():
            pending.update(file="", refs=[])
            source.setText("无参考图片")
            show()

        def load_card():
            name, ok = QInputDialog.getItem(d, "载入风格卡", "风格卡", list(s["cards"]), 0, False)
            if ok:
                card = s["cards"][name]
                theme.setText(card["theme"])
                link.setText(card["url"])
                pending.update(file=card["reference"], refs=card["refs"])
                source.setText(Path(pending["file"]).name)
                for k, w in sliders.items():
                    w.setValue(card[k])
                show()

        show()

        def reference_ai():
            cells = pending["refs"]
            if not cells or len(cells) > 12:
                return self.inform("请选择 1 至 12 个参考格，再运行分析")
            if not ask(
                d,
                "分析参考排布？",
                f"{self.setting('origin')} · 仅发送 {len(cells)} 张拆格预览与主题，最多 1 次请求，可能产生费用。",
            ):
                return
            d.accept()
            topic = theme.text()
            card = dict(
                theme=topic,
                url=link.text().strip(),
                reference=pending["file"],
                refs=deepcopy(cells),
                **{k: w.value() for k, w in sliders.items()},
            )

            def work(p, c):
                im = read(pending["file"])
                parts = {
                    str(cell["index"]): preview(ImageOps.fit(im.crop(cell["box"]), (448, 448)))
                    for cell in cells
                }
                return self.ai().query("reference", {"theme": topic}, list(parts), parts, c)

            def done(result):
                for cell in card["refs"]:
                    cell["ai"] = result[str(cell["index"])]
                s.update(card, ai={})
                self.use_theme()
                self.save("AI 网格分析")
                self.style_form()

            self.run("分析参考网格", work, done)

        d.form.addRow(
            row(
                btn("选择图片", browse),
                btn("重新拆格", split),
                btn("清除", clear),
                btn("载入卡片", load_card),
            )
        )
        sliders = {
            k: d.field(t + " %", num(s[k]))
            for k, t in [("color", "颜色参考"), ("composition", "构图参考"), ("rhythm", "排布参考")]
        }
        d.form.addRow(btn("应用并用 AI 分析景别与节奏", reference_ai))
        for cell in s["refs"]:
            if "ai" in cell:
                a = cell["ai"]
                d.note(
                    f"格 {cell['index']} · AI 推测 {a['subject']} {a['shot']} · 置信 {a['confidence']}% · {a['advice']}"
                )
        save = d.field("另存卡片名", "")
        if d.finish("应用风格"):
            card = dict(
                theme=theme.text().strip() or "自然人像",
                url=link.text().strip(),
                reference=pending["file"],
                refs=pending["refs"],
                **{k: w.value() for k, w in sliders.items()},
            )
            if save.text().strip():
                s["cards"][save.text().strip()] = deepcopy(card)
            if (s["theme"], s["refs"]) != (card["theme"], card["refs"]):
                s["ai"] = {}
            s.update(card)
            self.use_theme()
            self.save("应用风格卡")

    def develop_controls(self, add):
        if not self.current:
            return
        k = self.current
        e = self.edit(k)
        rec = recipe_for(self.s, k)
        add(label(e.get("source", "本地近似预览"), "chip"))
        presets = combo(list(STYLES) + list(TONES) + list(self.s["custom"]), rec["name"])
        if rec.get("learned"):
            title = "个人学习 · " + rec["learned"]["style"]
            presets.addItem(title)
            presets.setCurrentText(title)
        amount = num(rec["amount"])
        protect = QCheckBox("保护肤色")
        protect.setChecked(rec.get("protect", True))
        add(row(presets, amount))

        def tip(name):
            if name in TONES:
                return "研习室原创练习" + (
                    " · 强度 100 时为黑白" if TONES[name].get("Saturation") == -100 else ""
                )
            return TIPS.get(name, "自定义配方")

        hint = label(tip(rec["name"]) + " · 强度 %", "muted")
        presets.currentTextChanged.connect(lambda t: hint.setText(tip(t) + " · 强度 %"))
        add(hint)
        add(protect)

        def recipe():
            name = presets.currentText()
            if rec.get("learned") and name == title:
                return dict(rec, amount=amount.value(), protect=protect.isChecked())
            result = dict(name=name, amount=amount.value(), protect=protect.isChecked())
            if name in self.s["custom"]:
                result["params"] = self.s["custom"][name]
            elif name in TONES:
                result["params"] = dict(TONES[name])
            if "target" in self.s["recipe"] and name not in TONES:
                result.update(target=self.s["recipe"]["target"], color=self.s["color"])
            return result

        def apply(scope):
            ids = (
                self.selected()
                if scope == 0
                else [i for i in self.photos if self.group(i) == self.group(k)]
            )
            value = recipe()
            if value.get("learned") and any(photo != k for photo in ids):
                return self.apply_personal_group(ids, value)
            count = 0
            for photo in ids:
                if self.edit(photo).get("return"):
                    continue
                self.s["edits"].setdefault(photo, {})["recipe"] = deepcopy(value)
                count += 1
            self.save(f"调色 {count} 张 · 回传片保留")

        def save():
            name, ok = QInputDialog.getText(self, "另存预设", "名称")
            if ok and name.strip() and name.strip() not in STYLES and name.strip() not in TONES:
                p = settings(recipe(), self.photos[k]["f"])
                p.pop("Exposure2012", None)
                self.s["custom"][name.strip()] = p
                self.save("另存风格参数")

        def send():
            folder = QFileDialog.getExistingDirectory(self, "选择导出目录")
            if folder:
                openfile(
                    export_preset(
                        folder, presets.currentText(), settings(recipe(), self.photos[k]["f"])
                    )
                )

        add(
            row(
                btn("三种小样", lambda: self.samples(amount.value(), protect.isChecked())),
                btn("应用选中", lambda: apply(0), "primary"),
            )
        )
        add(row(btn("应用本组", lambda: apply(1)), btn("还原选中", self.reset_edits)))
        add(row(btn("载入 XMP", self.load_xmp), btn("导出", send), btn("另存", save)))
        add(row(btn("画笔精修", self.mask_dialog), btn("TIFF 送修", self.tiff_out)))
        add(row(btn("接收 TIFF", self.tiff_in), btn("Lightroom", self.lightroom)))
        add(label("Lightroom 使用已应用的配方。颜色匹配与蒙版仅用于本地。", "muted"))

    def samples(self, amount, protect):
        k = self.current

        def work(p, c):
            photo = self.photos[k]
            im = read(photo["path"], 1400)
            pairs = [("原图", im)]
            for name in STYLES:
                result = render(im, dict(name=name, amount=amount, protect=protect), photo["f"], c)
                hist = result.convert("L").histogram()
                chars = "▁▂▃▄▅▆▇█"
                bars = [sum(hist[i : i + 16]) for i in range(0, 256, 16)]
                pairs.append(
                    (
                        name
                        + f" · 高光 {sum(hist[251:]) / sum(hist):.1%}\n"
                        + "".join(chars[round(7 * v / max(bars))] for v in bars),
                        result,
                    )
                )
            return pairs

        self.run("计算三种效果", work, lambda pairs: compare(self, pairs, "本地近似预览 · 明度直方图"))

    def reset_edits(self):
        for k in self.selected():
            e = self.s["edits"].setdefault(k, {})
            for key in ["return", "return_info", "mask", "source", "strength", "face_regions"]:
                e.pop(key, None)
            e["recipe"] = dict(name="自然人像", amount=0, protect=True)
        self.save("还原原片")

    def load_xmp(self):
        p = QFileDialog.getOpenFileName(self, "选择预设", filter="XMP (*.xmp)")[0]
        if not p:
            return
        params, unknown = import_preset(p)
        name = "XMP · " + Path(p).stem
        self.inform("可用 " + ", ".join(params) + "\n无法预览 " + (", ".join(unknown) or "无"))
        self.s["custom"][name] = params
        self.s["edits"].setdefault(self.current, {})["recipe"] = dict(
            name=name, params=params, amount=100
        )
        self.save("导入 XMP")

    def mask_dialog(self):
        k = self.current

        def edit(im):
            d = QDialog(self)
            d.resize(950, 750)
            d.setWindowTitle("局部精修")
            layout_box = QVBoxLayout(d)
            layout_box.addWidget(
                label(
                    "左键涂抹皮肤，右键排除眼眉、鼻唇与头发。可分区涂抹多个人物。本次画笔替换之前的蒙版。"
                )
            )
            v = Canvas(im, True)
            v.zoomed.connect(lambda n: v.scale(n, n))
            layout_box.addWidget(v)
            strength = num(38)
            mode = combo(["自然", "精细", "关闭"])
            mode.activated.connect(lambda i: strength.setValue([38, 68, 0][i]))
            size = num(35, 2, 140)
            size.valueChanged.connect(lambda x: setattr(v, "radius", x / 1000))

            def view():
                compare(
                    d,
                    [("原始成片", im), ("局部柔化", retouch(im, v.strokes, strength.value()))],
                    "局部精修 · 仅蒙版内",
                )

            layout_box.addWidget(
                row(
                    mode,
                    label("强度"),
                    strength,
                    label("笔刷"),
                    size,
                    btn("100%", v.resetTransform),
                    btn("适应", v.fit),
                    btn("对比", view),
                    btn("应用", d.accept, "primary"),
                )
            )
            if d.exec():
                self.s["edits"].setdefault(k, {}).update(mask=v.strokes, strength=strength.value())
                self.save("局部肤色精修")

        self.run(
            "载入全尺寸照片",
            lambda p, c: develop(
                self.photos[k], k, {**self.s, "edits": {k: {**self.edit(k), "mask": []}}}, cancel=c
            ),
            edit,
        )

    def tiff_out(self):
        k = self.current
        path = self.db.root / "versions" / (uid() + ".tif")

        def work(p, c):
            return send_tiff(self.photos[k], k, self.s, path, c)

        def done(result):
            size, depth = result
            e = self.s["edits"].setdefault(k, {})
            e["sent"] = dict(
                path=str(path), size=size, version=self.edit_signature(k), icc=SRGB_HASH, depth=depth
            )
            self.save(f"送修 {depth} 位 TIFF")
            editor = self.config.value("editor", "")
            if editor and ask(self, "在外部编辑器中打开？", editor + "\n只发送刚生成的 TIFF 副本"):
                subprocess.Popen([editor, str(path)])
            else:
                openfile(path.parent)

        self.run("生成 sRGB TIFF 副本", work, done)

    def edit_signature(self, k):
        e = self.edit(k)
        version = e.get("return_info") or e.get("return")
        return digest([recipe_for(self.s, k), version, e.get("mask"), e.get("strength")])

    def tiff_in(self):
        k = self.current
        sent = self.edit(k).get("sent")
        if not sent or sent["version"] != self.edit_signature(k):
            return self.inform("请先送修当前版本")
        path = QFileDialog.getOpenFileName(
            self, "接收送修结果", str(Path(sent["path"]).parent), "TIFF (*.tif *.tiff)"
        )[0]
        if not path:
            return

        def work(p, c):
            with version_copy(path, self.db.root / "versions", ".tif") as dest:
                accept_tiff(dest, sent["size"], sent.get("icc"), sent.get("depth"))
                info = dict(photo=k, version=sent["version"], sha256=fingerprint(dest))
                check_cancel(c)
                return str(dest), info

        self.run(
            "验证送修文件",
            work,
            lambda result: self.use_return(k, result[0], "外部精修 TIFF", result[1]),
        )

    def use_return(self, k, file, source, info):
        self.s["edits"].setdefault(k, {}).update(
            {"return": file, "return_info": info, "mask": [], "source": source}
        )
        self.save("采用 " + source)
