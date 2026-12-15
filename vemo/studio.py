from collections import defaultdict
from copy import deepcopy
from datetime import date
from itertools import groupby
from pathlib import Path
from urllib.parse import urlsplit

from PIL import Image, ImageOps
from PySide6.QtCore import QDate, QLocale, Qt, QUrl
from PySide6.QtGui import QColor, QDesktopServices, QTextCharFormat
from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QCalendarWidget,
    QCheckBox,
    QFileDialog,
    QHeaderView,
    QInputDialog,
    QPlainTextEdit,
    QTableWidget,
    QTableWidgetItem,
)

from .coaching import stat, table
from .creator import body_for, editable, stash
from .develop import develop
from .images import read, similar
from .output import IG, RED, captions, compose, copy_text, export
from .publish import proof
from .ranking import eligible
from .studies import SHOTS, shot
from .study_tools import is_lesson_draft, validate_lesson_photos
from .util import uid
from .widgets import Form, ask, btn, combo, compare, label, num, openfile, panel, row, show_image


def merge_fields(old, new, locks):
    return {key: (old[key] if key in locks and key in old else text) for key, text in new.items()}


def metrics(leads):
    valid = [lead for lead in leads if lead["阶段"] != "无效"]
    booked = sum(lead["阶段"] in ("已预约", "已完成") for lead in valid)
    return len(valid), booked, f"{booked / len(valid):.0%}" if valid else "暂无数据"


def sequence_notes(shots):
    """Flag repetitive runs without treating an unlabelled frame as evidence."""
    notes = []
    start = 1
    for size, group in groupby(shots):
        count = sum(1 for _ in group)
        if size in SHOTS and count >= 3:
            tip = "可穿插环境或动作" if size == "近景" else "可穿插表情或细节"
            notes.append(f"第 {start}–{start + count - 1} 张连续{size}，{tip}")
        start += count
    if "待核对" in shots:
        notes.append("景别未完整评估，可手工标注，或在智能选片中运行 AI 复核。")
    else:
        for size in ["远景", "近景"]:
            if size not in shots:
                notes.append("可加入一张" + size)
    return notes


def revenue_by_source(leads):
    """Count user-recorded receipts once per inquiry, separately from social snapshots."""
    groups = defaultdict(list)
    for lead in leads:
        if lead["阶段"] != "无效":
            groups[lead["平台"], lead.get("帖子 ID 或链接") or "未归因"].append(lead)
    rows = []
    for (platform, post), records in groups.items():
        n, booked, ratio = metrics(records)
        paid = sum(int(rec.get("实收金额") or 0) for rec in records)
        rows.append((platform, post, n, booked, ratio, paid))
    return sorted(rows, key=lambda item: (-item[5], -item[3], -item[2]))


class Studio:
    def portfolio_controls(self, add):
        order = self.s["order"]
        add(label(f"{len(order)} 张作品  ·  三列主页模拟", "chip"))
        add(label("每张为独立帖子，假设新帖在前。单条轮播在发布页单独编排。", "muted"))
        add(
            row(
                btn("前移", lambda: self.move_one(-1)),
                btn("后移", lambda: self.move_one(1)),
                btn("移出", self.remove_selected),
            )
        )
        add(
            row(
                btn("跨项目", self.attach_project),
                btn("系列简介", self.brand_form),
                btn("分析", self.series_review),
            )
        )
        add(
            row(
                btn("网格预演", self.mock_grid),
                btn("轮播预览", self.carousel),
                btn("AI 解释", self.explain),
            )
        )
        add(
            row(
                btn("授权选中", self.approve),
                btn("全组授权", lambda: self.approve(True)),
                btn("撤销授权", lambda: self.modify("rights", False)),
            )
        )
        add(btn("导出离线作品集", self.portfolio, "primary"))
        add(btn("从作品生成多篇内容", lambda: self.go(7), "link"))
        add(btn("下一步 · 平台发布", lambda: self.go(4), "link"))
        if self.current:
            add(label(self.s["why"].get(self.current, "手动选择"), "accent"))
            add(btn("照片说明与替代文本", lambda: self.edit_text("alt", "替代文本")))

    def attach_project(self):
        projects = {
            f"{name} · {pid[:5]}": pid for pid, name in self.db.projects().items() if pid != self.pid
        }
        if not projects:
            return self.inform("请先创建另一个拍摄项目")
        name, ok = QInputDialog.getItem(
            self, "跨项目加入", "引用项目内的已选作品，保留独立编辑版本", list(projects), 0, False
        )
        if not ok:
            return
        other = self.db.state(projects[name])
        self.db.attach(self.pid, other["order"])
        for k in other["order"]:
            if k not in self.s["order"]:
                self.s["order"].append(k)
                if k not in self.s["edits"]:
                    self.s["edits"][k] = {**other["edits"].get(k, {}), "rights": False}
                    self.s["edits"][k].setdefault("recipe", other["recipe"])
        self.save("跨项目引用", False)
        self.load()
        self.go(3)

    def approve(self, all_=False):
        ids = self.s["order"] if all_ else self.selected()
        if ids and ask(
            self,
            "确认展示授权",
            f"我确认有权公开展示这 {len(ids)} 张作品，相关人物已同意展示。此操作不会发布。",
        ):
            for k in ids:
                self.s["edits"].setdefault(k, {})["rights"] = True
            self.save("确认展示授权")

    def portfolio(self):
        folder = QFileDialog.getExistingDirectory(self, "导出独立作品集文件夹")
        if folder:

            def done(out):
                self.db.export_log(self.pid, out[0])
                self.note("已生成作品集和联系表")
                openfile(out[0])

            self.run(
                "导出已授权作品",
                lambda p, c: export(folder, self.photos, self.s, self.s["order"], progress=p, cancel=c),
                done,
            )

    def series_review(self):
        order = self.s["order"]
        if not order:
            return self.inform("请先添加作品")
        problems = []
        for i, k in enumerate(order):
            if any(similar(self.photos[j]["f"], self.photos[k]["f"]) for j in order[:i]):
                problems.append(f"第 {i + 1} 张与前面画面相似")
            style = self.scores[k]["parts"][3]
            if style is not None and style < 50:
                problems.append(f"第 {i + 1} 张与参考风格差异较大，检查色调和构图")
        problems.extend(sequence_notes([shot(self.s, k)[0] for k in order]))
        pool = [
            k
            for k in self.scores
            if k not in order and self.edit(k).get("flag") not in ["排除", "暂缓"]
        ]
        self.inform(
            "\n".join(
                problems
                + ["建议候补  " + ", ".join(Path(self.photos[k]["path"]).name for k in pool[:3])]
            ),
            "系列检查",
        )

    def mock_grid(self):
        order = self.s["order"]
        if not order:
            return
        d = Form(self, "主页模拟 · 不会发帖", 510, 360)
        aspect = d.field("裁切比例", combo(["3:4", "1:1", "4:5"]))
        pinned = d.field("置顶位置数量", num(len(self.s.get("pins", [])), 0, 3))
        d.note("将从本地选择已有帖子，前几张视为置顶。其余老帖排在新帖后面。")
        if not d.finish("选择已有帖子，可跳过"):
            return
        files = QFileDialog.getOpenFileNames(
            self, "已有帖子，取消则不添加", filter="图片 (*.jpg *.png *.jpeg)"
        )[0]
        n = min(len(files), pinned.value())
        all_files = files[:n] + [self.preview_path(k) for k in order] + files[n:]
        w, h = 216, {"3:4": 288, "1:1": 216, "4:5": 270}[aspect.currentText()]
        board = Image.new("RGB", ((w + 3) * 3, (h + 3) * ((len(all_files) + 2) // 3)), "#17191c")
        for i, path in enumerate(all_files):
            board.paste(ImageOps.fit(read(path, 400), (w, h)), (i % 3 * (w + 3), i // 3 * (h + 3)))
        pairs = [("主页模拟 · 按作品编号倒序发布", board)]
        if self.s["reference"]:
            pairs.insert(0, ("参考网格", read(self.s["reference"], 1200)))
        compare(self, pairs, "三列主页 · " + aspect.currentText() + " · 仅模拟")

    def carousel(self, platform=IG):
        ids = self.draft_ids(platform)
        if not ids:
            return self.inform("请先挑选作品")
        d = Form(self, "单帖轮播预览", 620, 755)
        view = label("")
        d.form.addRow(view)
        index = num(1, 1, len(ids))

        def update():
            i = index.value() - 1
            im = develop(self.photos[ids[i]], ids[i], self.s, 1280)
            draft = self.s["drafts"].get(platform, {})
            before = read(self.photos[ids[i]]["path"], 1280) if draft.get("layout") == "split" else None
            show_image(
                view, compose(im, {"fields": {}, **draft, "platform": platform}, i, before), 520, 550
            )

        index.valueChanged.connect(update)
        update()
        d.outer.addWidget(
            row(
                btn("上一张", index.stepDown),
                index,
                label(f"/ {len(ids)}"),
                btn("下一张", index.stepUp),
                btn("关闭", d.accept),
            )
        )
        d.exec()

    def brand_form(self):
        d = Form(self, "个人品牌与系列资料", 580, 740)
        d.note("摄影师、城市、系列、简介、公开联系会写入离线作品集。其他字段供文案参考。")
        for k in [
            "摄影师",
            "城市",
            "系列",
            "简介",
            "公开联系",
            "服务",
            "风格偏好",
            "品牌语气",
            "故事",
            "受众",
            "行动",
        ]:
            d.field(k, self.s["brand"].get(k, ""), k in ["简介", "故事"])
        if d.finish():
            self.s["brand"] = d.values()
            self.save("系列资料")

    def draft_ids(self, platform):
        draft = self.s["drafts"].get(platform, {})
        return draft.get("ids", self.s["order"][:6])

    def draft_form(self, platform):
        order = self.s["order"]
        if not order:
            return self.inform("请先加入作品集")
        old = editable(self.s["drafts"].get(platform, {}))
        d = Form(self, platform + " · 编辑草稿", 690, 820)
        selected = self.draft_ids(platform)
        missing = [k for k in selected if k not in order]
        practice = is_lesson_draft(old)

        def filenames(keys):
            return "、".join(
                Path(self.photos[k]["path"]).name if k in self.photos else "已移除" for k in keys
            )

        if missing:
            selected = []
            d.note(
                f"原草稿有 {len(missing)} 张已移出作品集。请重新填写完整顺序，或取消后恢复原作品。",
                "accent",
            )
            d.note("原稿顺序 · " + filenames(old["ids"]))
            d.note("当前可选 · " + "　".join(f"{i} {filenames([k])}" for i, k in enumerate(order, 1)))
        elif old and old.get("versions") != [self.edit_signature(k) for k in selected]:
            d.note("成片版本已变，请核对新版本和正文后保存。", "accent")
        ids = d.field("作品编号与顺序", ",".join(str(order.index(k) + 1) for k in selected))
        d.note("按作品集编号，逗号分隔。首图为封面。单个编号即单图。")
        account = d.field(
            "目标账号", self.setting("account") if platform == IG else old.get("account", "")
        )
        if platform == IG:
            account.setReadOnly(True)
            account.setPlaceholderText("请先在连接设置核对专业账号")
        timing = d.field("日历提醒", old.get("reminder", date.today().isoformat()))
        timing.setPlaceholderText("YYYY-MM-DD，仅提醒")
        ratios = {"4:5": 0.8, "1:1": 1.0, "3:4": 0.75, "横向 1.5:1": 1.5}
        if platform == IG:
            ratios.pop("3:4")
        ratio = d.field(
            "平台裁切",
            combo(ratios, next((k for k, v in ratios.items() if v == old.get("ratio", 0.8)), "4:5")),
        )
        center = d.field("裁切起点 %", num(old.get("anchor", 0.5) * 100))
        choices = ["中文", "英文"] if platform == IG else ["作品展示", "拍摄经验", "同城约拍"]
        angle = d.field("文案方向", combo(choices, old.get("angle", choices[0])))

        def template():
            return captions(
                platform,
                self.s["theme"],
                self.s["brand"],
                len(ids.text().split(",")),
                angle.currentText(),
                angle.currentText() == "英文",
            )

        boxes = {}
        checks = {}
        d.note("锁定的段落会保留。复制后请核对事实、话题和平台引流规范。")
        for k, v in template().items():
            line = QPlainTextEdit(old.get("fields", {}).get(k, v))
            line.setFixedHeight(76 if k in ("故事", "正文") else 56)
            lock = QCheckBox("锁定")
            lock.setChecked(k in old.get("locks", []))
            boxes[k] = line
            checks[k] = lock
            d.form.addRow(
                k,
                row(
                    line,
                    lock,
                    btn("复制", lambda w=line: QApplication.clipboard().setText(w.toPlainText())),
                ),
            )
        if platform == RED:
            titles = combo(
                [
                    template()["标题"],
                    f"{self.s['theme']}｜我会把哪一张放在封面？",
                    f"一组{self.s['theme']}，从选片到成片",
                ]
            )
            titles.activated.connect(
                lambda _: boxes["标题"].setPlainText(titles.currentText())
                if not checks["标题"].isChecked()
                else None
            )
            d.form.addRow("备选标题", titles)

        def values():
            return {k: w.toPlainText().strip() for k, w in boxes.items()}

        def locks():
            return [k for k, c in checks.items() if c.isChecked()]

        def regen():
            for k, v in merge_fields(values(), template(), locks()).items():
                boxes[k].setPlainText(v)

        d.form.addRow(btn("重新生成未锁定段落", regen))

        def build():
            parts = ids.text().replace("，", ",").split(",")
            if not all(x.strip().isdecimal() and len(x.strip()) <= 9 for x in parts):
                raise ValueError("请用逗号分隔作品编号，保留完整顺序")
            indexes = [int(x.strip()) - 1 for x in parts]
            if len(set(indexes)) != len(indexes) or min(indexes) < 0 or max(indexes) >= len(order):
                raise ValueError("请以逗号分隔有效且不重复的作品编号")
            try:
                date.fromisoformat(timing.text())
            except ValueError as exc:
                raise ValueError("请填写有效的提醒日期，例如 2026-06-01") from exc
            chosen = [order[i] for i in indexes]
            if any(not eligible(self.s, k) for k in chosen):
                raise ValueError("请移除已排除或暂缓的照片，或先调整选片标记")
            if platform == RED and any(
                word in copy_text(values()).lower()
                for word in ("微信", "加我", "手机号", "返现", "vx:")
            ):
                self.inform("文案可能包含站外联系方式或引流内容，请按小红书当前规则复核。")
            if old.get("layout") == "split" and len(chosen) != 1:
                raise ValueError("原片对比仅支持一张照片")
            versions = [self.edit_signature(k) for k in chosen]
            fields = values()
            changed = old and (chosen != old["ids"] or versions != old.get("versions"))
            if practice:
                validate_lesson_photos(self.s, platform, chosen)
            if changed and (practice or missing or not old.get("kind")):
                body = fields["正文" if platform == RED else "故事"]
                if not ask(
                    d,
                    "确认更新草稿的照片和版本？",
                    "原稿  "
                    + filenames(old["ids"])
                    + "\n本次  "
                    + filenames(chosen)
                    + "\n\n照片、顺序或编辑版本已改变。请确认以下正文仍与成片相符。\n"
                    + body,
                ):
                    return None
            if changed and old.get("kind") and not practice:
                current = body_for(self.s, self.photos, old["kind"], chosen)
                field = "正文" if platform == RED else "故事"
                if old["kind"] in ("调色拆解", "构图笔记", "作品展示") and fields[field] != current:
                    if field in locks() or fields[field] != old["fields"][field]:
                        if not ask(
                            self,
                            "素材已更改，确认保留手写内容？",
                            "请核对数字和文字。当前画面对应的参考文案为\n"
                            + current
                            + "\n\n保留的文案为\n"
                            + fields[field],
                        ):
                            return
                    elif ask(
                        self,
                        "更新正文中的作品信息？",
                        "将用当前照片的信息替换正文，其他段落保持原样。\n" + current,
                    ):
                        fields[field] = current
                    else:
                        return
            return dict(
                old,
                platform=platform,
                account=account.text(),
                ids=chosen,
                fields=fields,
                locks=locks(),
                angle=angle.currentText(),
                ratio=ratios[ratio.currentText()],
                anchor=center.value() / 100,
                reminder=timing.text(),
                versions=versions,
            )

        draft = d.collect("保存草稿", build)
        if not draft:
            return
        self.s["drafts"][platform] = draft
        stash(self.s, platform)
        self.save("编辑 " + platform)

    def ai_copy(self, platform):
        draft = self.s["drafts"].get(platform)
        if not draft:
            return self.inform("请先编辑并保存草稿")
        fields = {k: v for k, v in draft["fields"].items() if k not in draft["locks"]}
        if not fields:
            return self.inform("所有段落均已锁定")
        info = dict(
            platform=platform,
            language=draft["angle"],
            fields=fields,
            voice=self.s["brand"].get("品牌语气", ""),
        )
        if not ask(
            self,
            "确认云端改写？",
            self.setting("origin") + " · 1 次请求，可能产生费用。仅发送以下内容\n" + str(info),
        ):
            return

        def done(new):
            revision = editable(draft)
            revision["fields"].update(new)
            self.s["drafts"][platform] = revision
            stash(self.s, platform)
            self.save("AI 改写 · " + platform)

        self.run("改写文案", lambda p, c: self.ai().query("copy", info, list(fields), cancel=c), done)

    def prepare(self, platform, send=False):
        draft = deepcopy(self.s["drafts"].get(platform))
        if not draft:
            return self.inform("请先编辑并保存草稿")
        ids = draft["ids"]
        if not all(k in self.s["order"] for k in ids) or draft["versions"] != [
            self.edit_signature(k) for k in ids
        ]:
            return self.inform("作品或编辑版本已变，请重新检查并保存草稿")
        if any(not eligible(self.s, k) for k in ids):
            return self.inform("草稿包含已排除或暂缓的照片，请重新选片")
        if send and draft.get("posted"):
            return self.inform("这篇已登记发布。请先在内容工厂另起一篇。")
        if send and (not draft["account"] or self.setting("account") != draft["account"]):
            return self.inform("请在连接设置中核对授权账号，并重存草稿")
        before = draft.get("layout") == "split"
        if before and not ask(
            self,
            "确认展示调色前的画面？",
            "此帖的 JPEG 会包含原片预览。请确认人物同意展示处理前的照片。不会导出 RAW 文件。",
        ):
            return
        target = (
            (self.db.root / "versions")
            if send
            else QFileDialog.getExistingDirectory(self, "保存平台发布包")
        )
        if not target:
            return

        def work(p, c):
            return export(
                target,
                self.photos,
                self.s,
                ids,
                platform,
                draft["fields"],
                draft["ratio"],
                draft["anchor"],
                p,
                c,
                draft=draft,
                allow_before=before,
            )

        def done(out):
            folder, files = out
            self.db.export_log(self.pid, folder)
            draft.update(
                platform=platform,
                caption=copy_text(draft["fields"]),
                rights=True,
                visibility="按账号公开设置",
                project=self.pid,
            )
            if not send:
                self.ledger.log(uid(), draft, "已导出待手动发布", str(folder))
                self.dashboard()
                openfile(folder)
                return
            draft.update(time="立即", origin=self.setting("relay"), api=self.setting("version"))
            signature = proof(draft, files)
            d = Form(self, "最后核对 · Instagram", 640, 780)
            d.note("目标账号  " + draft["account"] + "  ·  立即发布  ·  按账号公开设置", "accent")
            d.note(
                f"展示授权已确认 · {len(ids)} 张 · {len(draft['caption'])} 字符 · 临时上传至 {draft['origin']}，保留至多约 1 小时。"
            )
            d.note(draft["caption"], "chip")
            for i, f in enumerate(files):
                image = label("")
                show_image(image, read(f, 500), 495, 370)
                d.form.addRow(str(i + 1), image)
            if not d.finish("确认发布到此账号"):
                return

            def sent(post):
                self.s["drafts"][platform]["posted"] = post
                stash(self.s, platform)
                self.s["published"] = list(dict.fromkeys(self.s["published"] + ids))
                self.save("Instagram 已发布")
                self.inform("帖子 ID " + post)

            self.run(
                "提交 Instagram 发布",
                lambda p, c: self.ledger.send(draft, files, signature, self.instagram(), c),
                sent,
            )

        self.run("生成本地发布素材", work, done)

    def manual(self):
        d = Form(self, "手工登记已发布帖子", 520, 390)
        platform = d.field("平台", combo([RED, IG]))
        account = d.field("账号")
        link = d.field("帖子链接")
        match = d.field("关联此平台当前草稿", QCheckBox())
        d.note("仅用于记录已经在平台完成的发布，不会向平台发送数据。")
        if d.finish("登记"):
            host = urlsplit(link.text()).hostname or ""
            names = (
                ["instagram.com"]
                if platform.currentText() == IG
                else ["xiaohongshu.com", "xhslink.com"]
            )
            if (
                not account.text().strip()
                or not link.text().startswith("https://")
                or not any(host == n or host.endswith("." + n) for n in names)
            ):
                raise ValueError("请填写平台账号和有效 HTTPS 帖子链接")
            extra = {}
            if match.isChecked():
                current = self.s["drafts"].get(platform.currentText())
                if not current:
                    raise ValueError("没有可关联的草稿")
                if current.get("posted"):
                    raise ValueError("这篇草稿已登记，请选择其他草稿")
                extra = dict(
                    kind=current.get("kind", "作品展示"), variant=current.get("variant", "原版")
                )
                current["posted"] = link.text()
                stash(self.s, platform.currentText())
                self.save("关联已发布帖子", False)
            self.ledger.log(
                uid(),
                dict(
                    platform=platform.currentText(), account=account.text(), project=self.pid, **extra
                ),
                "已发布（手工）",
                link.text(),
            )
            self.dashboard()

    def lead(self):
        d = Form(self, "咨询与预约记录", 575, 685)
        d.note("仅保留必要备注，无需记录真实姓名。咨询记录不会进入作品集或云端 AI。")
        existing = self.s["leads"]
        index = d.field("记录", combo(["新增"] + [str(i + 1) for i in range(len(existing))]))
        d.field("平台", combo([RED, IG, "其他"]))
        d.field("帖子 ID 或链接")
        d.field("业务", combo(["摄影约拍", "商业拍摄", "品牌合作", "预设", "课程", "其他"]))
        d.field("阶段", combo(["有效咨询", "跟进中", "已预约", "已完成", "无效"]))
        d.field("报价金额", num(0, 0, 100000000))
        d.field("实收金额", num(0, 0, 100000000))
        d.note("金额为人民币整数，实收填这条咨询的累计到账金额。退款后手动修正。无效记录不计入统计。")
        d.field("跟进日期", date.today().isoformat())
        d.field("备注", "", True)

        defaults = d.values()
        defaults.pop("记录")

        def load(i):
            data = {**defaults, **(existing[i - 1] if i else {})}
            for k, v in data.items():
                w = d.fields[k]
                if hasattr(w, "setCurrentText"):
                    w.setCurrentText(v)
                elif hasattr(w, "setPlainText"):
                    w.setPlainText(v)
                elif hasattr(w, "setValue"):
                    w.setValue(int(v))
                else:
                    w.setText(v)

        index.activated.connect(load)
        if d.finish():
            data = d.values()
            data.pop("记录")
            data["跟进日期"] = date.fromisoformat(data["跟进日期"]).isoformat()
            if data["阶段"] == "无效" and data["实收金额"]:
                raise ValueError("无效记录不能保留实收金额，请核对阶段")
            if index.currentIndex():
                existing[index.currentIndex() - 1] = data
            else:
                existing.append(data)
            self.save("咨询记录")

    def engagement(self):
        d = Form(self, "手工记录互动", 500, 380)
        d.field("平台", combo([IG, RED]))
        d.field("帖子 ID 或链接")
        d.field("互动", num(0, 0, 100000000))
        d.field("收藏", num(0, 0, 100000000))
        if d.finish():
            data = d.values()
            key = data["帖子 ID 或链接"].strip()
            if not key:
                raise ValueError("请填写帖子")
            self.s.setdefault("metrics", {})[key] = data
            self.save("手工更新互动")

    def dashboard(self):
        self.clear_layout(self.special_layout)
        add = self.special_layout.addWidget
        self.status.setText(f"  当前项目 · {len(self.s['order'])} 张作品")
        if self.page == 4:
            columns = []
            for platform in (IG, RED):
                card, layout_box = panel("side", 12)
                columns.append(card)
                draft = self.s["drafts"].get(platform)
                ids = self.draft_ids(platform)
                layout_box.addWidget(label(platform, "heading"))
                layout_box.addWidget(
                    label(
                        "专业账号 · 官方接口待验证" if platform == IG else "官方创作平台 · 手动发布",
                        "muted",
                    )
                )
                if draft and (
                    any(k not in self.s["order"] or not eligible(self.s, k) for k in ids)
                    or draft.get("versions") != [self.edit_signature(k) for k in ids]
                ):
                    layout_box.addWidget(label("照片或版本已变，请编辑草稿并核对图文。", "accent"))
                elif ids:
                    shot = label("")
                    k = ids[0]
                    path = self.preview_path(k)
                    im = read(path, 480)
                    if draft:
                        try:
                            before = (
                                read(self.photos[k]["thumb"])
                                if draft.get("layout") == "split"
                                else None
                            )
                            im = compose(im, {**draft, "platform": platform}, 0, before)
                        except ValueError:
                            self.note("封面文案过长")
                    show_image(shot, im, 215, 170)
                    layout_box.addWidget(shot)
                fields = (
                    draft["fields"]
                    if draft
                    else captions(platform, self.s["theme"], self.s["brand"], len(ids))
                )
                text = copy_text(fields)
                layout_box.addWidget(
                    label(
                        f"{len(ids)} 张  ·  {len(text)} 字符  ·  " + ("草稿" if draft else "本地建议"),
                        "accent",
                    )
                )
                layout_box.addWidget(label(text[:320]))
                layout_box.addStretch()
                layout_box.addWidget(
                    row(
                        btn("编辑草稿", lambda t=platform: self.draft_form(t)),
                        btn("AI 改写", lambda t=platform: self.ai_copy(t)),
                    )
                )
                layout_box.addWidget(
                    row(
                        btn("翻页预览", lambda t=platform: self.carousel(t)),
                        btn("发布包", lambda t=platform: self.prepare(t)),
                    )
                )
                if draft:
                    layout_box.addWidget(btn("封面与标题实验室", lambda v=draft: self.cover_lab(v)))
                if platform == IG:
                    layout_box.addWidget(btn("核对并发布", lambda: self.prepare(IG, True), "primary"))
                else:
                    layout_box.addWidget(
                        btn(
                            "打开小红书创作平台",
                            lambda: QDesktopServices.openUrl(QUrl("https://creator.xiaohongshu.com/")),
                        )
                    )
            add(row(*columns))
            add(label("发布记录  /  跨项目", "heading"))
            self.rows = self.ledger.records()
            if any(r[3] == "结果待核实" for r in self.rows):
                add(
                    label(
                        "存在待核实的提交。请选中对应行，点击右侧“核对选中回执”，再决定是否重新发布。",
                        "accent",
                    )
                )
            self.table = QTableWidget(len(self.rows), 4)
            self.table.setHorizontalHeaderLabels(["平台", "账号", "状态", "结果 / 容器"])
            self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
            self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
            self.table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
            self.table.setMinimumHeight(145)
            for i, r in enumerate(self.rows):
                for j, value in enumerate(r[1:5]):
                    self.table.setItem(i, j, QTableWidgetItem(value))
            add(self.table)
        else:
            count, booked, percent = metrics(self.s["leads"])
            add(row(stat("有效咨询", count), stat("已预约", booked), stat("预约率", percent)))
            add(
                label(
                    "手工数据 · 预约率按已预约或完成的人数除以有效咨询人数计算，每条记录代表一位客户。",
                    "muted",
                )
            )
            sources = revenue_by_source(self.s["leads"])
            add(
                row(
                    label("累计实收 / 元", "heading"),
                    None,
                    label(f"{sum(r[-1] for r in sources):,}" if sources else "暂无数据", "number"),
                )
            )
            add(label("按来源帖子查看转化", "heading"))
            add(
                label("使用同一帖子 ID 或完整链接归类。仅统计当前项目，不合并增长复盘的指标。", "muted")
            )
            if sources:
                add(table(["平台", "帖子", "咨询", "预约", "预约率", "实收 / 元"], sources, 152))
            else:
                add(label("记录首次咨询的来源帖子，后续跟进时更新预约和到账金额。", "chip"))
            add(label("帖子表现  /  手工录入", "heading"))
            if not self.s.get("metrics"):
                add(label("暂无数据", "muted"))
            for k, v in self.s.get("metrics", {}).items():
                add(label(f"{v['平台']}  {k}    互动 {v['互动']}    收藏 {v['收藏']}"))
            add(label("跟进记录", "heading"))
            for n, item in enumerate(self.s["leads"]):
                add(
                    label(
                        f"{n + 1}    {item['平台']} · {item.get('业务', '摄影约拍')} · {item['阶段']} · {item.get('跟进日期', '')}\n报价 ¥{item.get('报价金额', 0)}    实收 ¥{item.get('实收金额', 0)}    {item.get('帖子 ID 或链接', '')}\n{item.get('备注', '')}",
                        "chip",
                    )
                )
            add(label("日历  /  仅提醒，无自动发布", "heading"))
            cal = QCalendarWidget()
            cal.setLocale(QLocale(QLocale.Chinese, QLocale.China))
            cal.setVerticalHeaderFormat(QCalendarWidget.NoVerticalHeader)
            cal.setGridVisible(False)
            cal.setStyleSheet(
                "QCalendarWidget QTableView {background:#20242a;color:#eaeaea;selection-background-color:#805d38} QCalendarWidget QWidget#qt_calendar_navigationbar {background:#22272d} QCalendarWidget QToolButton {color:#ffdbaf}"
            )
            scheduled = [v for v in self.creator["queue"].values() if not v.get("posted")]
            followups = [lead for lead in self.s["leads"] if lead["阶段"] not in ("无效", "已完成")]
            marked = QTextCharFormat()
            marked.setBackground(QColor("#344d47"))
            marked.setForeground(QColor("#d3f5e2"))
            for day in {v["reminder"] for v in scheduled} | {lead["跟进日期"] for lead in followups}:
                value = QDate.fromString(day, Qt.ISODate)
                if value.isValid():
                    cal.setDateTextFormat(value, marked)
            add(cal)
            info = label("")

            def events():
                dt = cal.selectedDate().toString("yyyy-MM-dd")
                entries = [
                    v["platform"] + " · " + v.get("kind", "草稿") + " 待核对"
                    for v in scheduled
                    if v["reminder"] == dt
                ]
                entries.extend(
                    "跟进 " + lead["平台"] + " · " + lead["备注"]
                    for lead in followups
                    if lead["跟进日期"] == dt
                )
                info.setText("\n".join(entries) or "当天没有安排")

            cal.selectionChanged.connect(events)
            events()
            add(info)
        self.special_layout.addStretch()

    def studio_side(self, add):
        add(label("个人品牌", "heading"))
        add(
            label(
                "  ·  ".join(v for k, v in self.s["brand"].items() if k in ("城市", "服务", "摄影师"))
                or "还没有填写摄影师资料",
                "muted",
            )
        )
        add(btn("编辑品牌与系列", self.brand_form))
        if self.page == 4:

            def reconcile():
                i = self.table.currentRow()
                if i < 0:
                    return self.inform("请选择需要核对的记录")
                key = self.rows[i][0]
                self.run(
                    "查询处理状态",
                    lambda p, c: self.ledger.reconcile(key, self.instagram()),
                    lambda state: (
                        self.dashboard(),
                        self.note(
                            {
                                "PUBLISHED": "平台已确认发布。记录中保留容器编号，可手动登记帖子链接。",
                                "EXPIRED": "容器已过期，可重新确认发布",
                                "ERROR": "平台处理失败，可重新确认发布",
                            }.get(state, "发布结果仍待核实，请稍后再查")
                        ),
                    ),
                )

            add(btn("手动登记链接", self.manual))
            add(btn("核对选中回执", reconcile))
            add(label("实际发送前将再次确认。导出文件或打开编辑器不代表发布成功。", "muted"))
        else:
            add(btn("新增或更新咨询", self.lead, "primary"))
            add(btn("查看增长复盘", lambda: self.go(8)))
            add(btn("登记帖子表现", self.engagement))
        add(label("草稿提醒", "accent"))
        for k, v in self.s["drafts"].items():
            if not v.get("posted"):
                add(label(k + "  " + v["reminder"]))
