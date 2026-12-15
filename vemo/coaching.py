"""Creator onboarding and the 30-day workbench."""

import json
from copy import deepcopy
from datetime import date
from pathlib import Path

from PySide6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QFileDialog,
    QHeaderView,
    QInputDialog,
    QProgressBar,
    QTableWidget,
    QTableWidgetItem,
)

from .cloud import preview as cloud_preview
from .creator import (
    DIRECTIONS,
    FORMATS,
    activate,
    compare_reference,
    direction,
    editable,
    eligibility,
    make_batch,
    make_draft,
    plan,
    positioning,
    potential,
    shooting_list,
    title_options,
)
from .develop import develop
from .images import read
from .insights import (
    COUNTS,
    FIELDS,
    GOALS,
    RATIOS,
    WINDOWS,
    Insights,
    breakdown,
    normalized,
    parse_csv,
    pct,
    rate,
    report_text,
)
from .output import IG, RED, compose
from .studies import active
from .study_tools import is_lesson_draft
from .widgets import Form, ask, btn, combo, label, num, panel, row, show_image


def today():
    return date.today().isoformat()


def stat(caption, value, foot=""):
    card, body = panel("tile", 14)
    body.addWidget(label(caption, "muted"))
    body.addWidget(label(value, "big"))
    if foot:
        body.addWidget(label(foot, "muted"))
    return card


def table(headers, rows, height=200):
    box = QTableWidget(len(rows), len(headers))
    box.setHorizontalHeaderLabels(headers)
    box.verticalHeader().setVisible(False)
    box.setEditTriggers(QAbstractItemView.NoEditTriggers)
    box.setSelectionBehavior(QAbstractItemView.SelectRows)
    box.setSelectionMode(QAbstractItemView.SingleSelection)
    box.setAlternatingRowColors(True)
    box.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
    box.setMinimumHeight(height)
    for i, values in enumerate(rows):
        for j, value in enumerate(values):
            item = QTableWidgetItem(str(value))
            item.setToolTip(str(value))
            box.setItem(i, j, item)
    if rows:
        box.selectRow(0)
    return box


def selected(box, rows):
    if box.currentRow() < 0:
        raise ValueError("请先选中一条记录")
    return rows[box.currentRow()]


def save_text(parent, title, name, content):
    path = QFileDialog.getSaveFileName(parent, title, name)[0]
    if path:
        with Path(path).open("x", encoding="utf-8-sig") as f:
            f.write(content)
        parent.note("已导出 · " + Path(path).name)


class Coaching:
    @property
    def creator(self):
        return self.s["creator"]

    def creator_page(self):
        self.clear_layout(self.special_layout)
        self.status.setText(
            f"  {self.projects.currentText()}   /   {len(self.photos)} 张素材   /   {len(self.creator['queue'])} 篇存稿"
        )
        (self.today_page, self.factory_page, self.insights_page)[self.page - 6](
            self.special_layout.addWidget
        )
        self.special_layout.addStretch()

    def creator_side(self, add):
        profile = self.creator["profile"]
        add(label(profile.get("direction", "建立你的摄影账号"), "heading"))
        if profile:
            pos = positioning(profile, self.s["theme"])
            add(label(pos["promise"]))
            add(label("目标读者 · " + pos["audience"], "muted"))
            add(label(f"{profile['goal']}  /  每周 {profile['frequency']} 篇", "chip"))
        add(btn("编辑账号定位", self.profile_form))
        add(btn("对标研究室", self.study))
        add(label("", "rule"))
        if self.page == 6:
            add(label("本次拍摄清单", "heading"))
            add(label("按已选作品估计。手工景别优先于 AI 复核，未判断时请手工核对。", "muted"))
            for title, total, count in shooting_list(self.s, self.photos):
                box = QCheckBox(f"{title}  ·  {count}/{total}")
                box.setChecked(self.creator["checklist"].get(title, count >= total))
                box.clicked.connect(lambda value, t=title: self.check_shot(t, value))
                add(box)
            add(btn("拍摄简报与导出", self.brief, "primary"))
            add(btn("重置手动勾选", self.clear_shots, "link"))
        elif self.page == 7:
            add(label("内容准备度", "heading"))
            for kind in FORMATS:
                _, reason = eligibility(self.s, kind)
                add(label(kind + "  ·  " + (reason or "可起草"), "muted" if reason else "chip"))
            add(btn("编辑品牌与拍摄故事", self.brand_form))
            add(btn("AI 批量润色", self.ai_series))
            add(btn("制作竖屏短片", self.video_form))
        else:
            add(label("数据工具", "heading"))
            add(btn("导入 CSV", self.import_metrics, "primary"))
            add(
                btn(
                    "下载空白模板",
                    lambda: save_text(self, "导出模板", "Vemo-指标.csv", ",".join(FIELDS) + "\n"),
                )
            )
            add(btn("AI 读取后台截图", self.read_dashboard))
            add(btn("AI 解读与选题", self.ai_review))
            add(btn("导出复盘报告", self.export_review))
            add(
                label(
                    "点击率 = 阅读 / 曝光\n收藏、分享、主页访问、咨询率按触达计算\n关注转化率 = 新增关注 / 主页访问\n预约率 = 预约 / 咨询",
                    "muted",
                )
            )
            add(label("缺失值不计入分母。仅对相同账号、平台与时段的记录比较。", "muted"))
            add(btn("查看商业与咨询", lambda: self.go(5)))

    def check_shot(self, title, value):
        self.creator["checklist"][title] = value
        self.save("手工核对拍摄清单", False)

    def clear_shots(self):
        self.creator["checklist"] = {}
        self.save("重置拍摄清单")

    def brief_text(self):
        p = self.creator["profile"]
        theme = self.s["theme"]
        tips = {
            "复古港风": "日落前后，寻找橱窗与霓虹。先保留招牌亮部，再补脸部曝光。",
            "小清新": "早晨柔光或靠窗位置。用浅色背景，减少杂物和强反差。",
            "自然人像": "阴天或背阴处，先对焦眼睛。背景与人物拉开距离。",
        }
        items = [
            f"# {theme} · 拍摄简报",
            p.get("location") or "地点待选",
            p.get("gear") or "用现有镜头，先试一个固定焦段。",
            tips.get(theme, "固定一个拍摄点，分别尝试远、中、近三种景别。"),
        ]
        if p:
            items.extend(
                [
                    f"本周可用 {p['hours']} 小时，预算 {p['budget']} 元。",
                    positioning(p, theme)["promise"],
                ]
            )
        if lesson := active(self.s):
            items.append("摄影练习 · " + lesson.title)
            items.extend("- [ ] " + text for text in lesson.shoot)
            items.append(lesson.question)
        if self.creator["studies"]:
            items.extend(self.creator["studies"][-1]["analysis"])
        if self.creator.get("next"):
            items.append("下次实验 · " + self.creator["next"])
            kind = self.creator.get("experiment", {}).get("kind")
            if kind in FORMATS:
                items.append(f"{kind} · " + FORMATS[kind][1])
                if gap := eligibility(self.s, kind)[1]:
                    items.append("待补材料 · " + gap)
        for title, total, n in shooting_list(self.s, self.photos):
            ok = self.creator["checklist"].get(title, n >= total)
            items.append(f"- [{'x' if ok else ' '}] {title} · 目标 {total}，已识别 {n}")
        return "\n".join(items)

    def brief(self):
        d = Form(self, "下次拍什么", 560, 590)
        d.note(self.brief_text(), "chip")
        if d.finish("导出拍摄简报"):
            save_text(self, "导出简报", "Vemo-拍摄清单.md", self.brief_text())

    def profile_form(self):
        d = Form(self, "账号定位与创作节奏", 610, 735)
        current = self.creator["profile"]
        brand = self.s["brand"]
        pos = d.field(
            "账号方向", combo(DIRECTIONS, current.get("direction", direction(self.s, self.photos)))
        )
        goal = d.field("首要目标", combo(GOALS, current.get("goal")))
        audience = d.field("目标读者", current.get("audience", brand.get("受众", "")))
        city = d.field("城市", current.get("city", brand.get("城市", "")))
        interest = d.field("兴趣与关键词", current.get("interest", self.s["theme"]))
        location = d.field("备选拍摄地", current.get("location", ""))
        gear = d.field("现有器材", current.get("gear", ""))
        hours = d.field("每周可用小时", num(current.get("hours", 4), 1, 100))
        budget = d.field("拍摄预算 / 元", num(current.get("budget", 0), 0, 1000000))
        frequency = d.field("每周目标篇数", num(current.get("frequency", 2), 1, 5))
        start = d.field("计划开始日", current.get("start", today()))
        advice = d.note("", "chip")

        def preview():
            info = positioning(
                dict(direction=pos.currentText(), audience=audience.text(), city=city.text()),
                self.s["theme"],
            )
            advice.setText(
                "定位建议  /  "
                + info["audience"]
                + "\n"
                + info["bio"]
                + "\n首个栏目 · "
                + info["pillar"]
                + (
                    "  ·  当前时间偏紧，可先减少发布频率"
                    if frequency.value() * 2 > hours.value()
                    else ""
                )
            )

        for signal in [
            pos.activated,
            audience.textChanged,
            city.textChanged,
            hours.valueChanged,
            frequency.valueChanged,
        ]:
            signal.connect(preview)
        preview()
        use = d.field("同步城市、受众和建议简介到作品集", QCheckBox())
        d.note("用于当前项目。更改起始日或频率将重新排期，不影响已生成的草稿。")
        if d.finish("生成 30 天计划"):
            data = dict(
                direction=pos.currentText(),
                goal=goal.currentText(),
                audience=audience.text().strip(),
                city=city.text().strip(),
                interest=interest.text().strip(),
                location=location.text().strip(),
                gear=gear.text().strip(),
                hours=hours.value(),
                budget=budget.value(),
                frequency=frequency.value(),
                start=date.fromisoformat(start.text()).isoformat(),
            )
            if any(data[k] != current.get(k) for k in ("direction", "frequency", "start")):
                self.creator["done"] = []
            if current.get("goal") != data["goal"]:
                self.creator.pop("metric", None)
            self.creator["profile"] = data
            if use.isChecked():
                info = positioning(data, self.s["theme"])
                brand.update(城市=data["city"], 受众=info["audience"], 简介=info["bio"])
            self.save("更新创作者定位")
            self.go(6)

    def study(self):
        d = Form(self, "对标账号研究室", 670, 780)
        d.note("基于自己提供的参考网格与手工观察记录，不抓取其他账号。分类只统计实际观察到的帖子。")
        who = d.field("账号或系列名")
        source = d.field("来源", self.s["url"])
        notes = d.field("高频选题 / 标题关键词", "", True)
        freq = d.field("更新节奏")
        counts = {
            kind: d.field(kind + " · 篇", num(0, 0, 999))
            for kind in ("作品展示", "教程", "幕后", "成长记录")
        }
        d.note("\n".join(compare_reference(self.s["refs"], self.photos)), "chip")
        d.form.addRow(btn("切换或上传参考网格", lambda: (d.reject(), self.style_form())))
        for entry in reversed(self.creator["studies"]):
            d.note(entry["who"] + " · " + entry["date"] + "  /  " + entry["source"], "accent")
            d.note("\n".join(entry["analysis"] + [entry["notes"], entry["freq"]]))

            def apply(e=entry):
                if not e["card"]["refs"]:
                    return self.inform("该记录未保存参考图")
                d.reject()
                self.s.update(deepcopy(e["card"]), ai={})
                self.use_theme()
                self.save("应用对标网格")
                self.go(1)

            def idea(e=entry):
                d.reject()
                self.new_idea(e["notes"])

            d.form.addRow(row(btn("应用风格并选片", apply), btn("转为原创选题", idea)))
        if d.finish("保存新研究"):
            if not who.text().strip():
                raise ValueError("请填写账号或系列名")
            analysis = compare_reference(self.s["refs"], self.photos)
            total = sum(w.value() for w in counts.values())
            if total:
                analysis.append(
                    f"手工样本 {total} 篇 · "
                    + " / ".join(f"{k} {v.value() / total:.0%}" for k, v in counts.items())
                )
            self.creator["studies"].append(
                dict(
                    who=who.text().strip(),
                    source=source.text().strip(),
                    notes=notes.toPlainText(),
                    freq=freq.text(),
                    analysis=analysis,
                    date=today(),
                    card={
                        k: deepcopy(self.s[k])
                        for k in ("theme", "url", "reference", "refs", "color", "composition", "rhythm")
                    },
                )
            )
            self.save("保存对标研究")

    def today_page(self, add):
        p = self.creator["profile"]
        tasks = plan(p["start"], p, self.s["theme"]) if p else []
        finished = set(self.creator["done"])
        focus = next((t for t in tasks if t["day"] not in finished), None)
        hero, body = panel("hero", 20)
        body.addWidget(label(f"创作者计划    /    {today()}   ·   {self.s['theme']}", "accent"))
        body.addWidget(
            label(
                (focus["title"] if focus else "已完成这一轮计划") if p else "你想让谁记住你的摄影？",
                "big",
            )
        )
        if not p:
            body.addWidget(
                label(
                    "选择账号方向，设定每周可以投入的时间。我们会把第一次拍摄、选片、发帖和复盘排进接下来的 30 天。"
                )
            )
            body.addWidget(
                row(
                    btn("设置定位与计划", self.profile_form, "primary"),
                    btn("研究参考账号", self.study),
                    None,
                )
            )
        else:
            bar = QProgressBar()
            bar.setMaximum(30)
            bar.setValue(len(finished))
            bar.setFormat(f"已完成 {len(finished)} / 30")
            body.addWidget(bar)
            if focus:
                body.addWidget(
                    row(
                        label(f"第 {focus['day']} 天   ·   {focus['date']}", "muted"),
                        None,
                        btn("去完成", lambda: self.jump(focus)),
                        btn("标为完成", lambda: self.toggle_task(focus), "primary"),
                    )
                )
            else:
                body.addWidget(btn("复盘这一个月", lambda: self.go(8), "primary"))
        add(hero)
        if lesson := active(self.s):
            add(
                row(
                    label("本期摄影练习 · " + lesson.title, "accent"),
                    None,
                    btn("继续研习", lambda: self.go(9)),
                )
            )
        ready = sum(bool(eligibility(self.s, k)[0]) for k in FORMATS)
        queue = self.creator["queue"]
        add(
            row(
                stat("入选照片", len(self.s["order"]), "作品集"),
                stat("可起草栏目", f"{ready} / 7", "按当前素材"),
                stat("内容库存", len(queue), "已保存的稿件"),
            )
        )
        if self.creator.get("next"):
            add(label("下一次实验   /   " + self.creator["next"], "chip"))
            test = self.creator.get("experiment")
            if test and test["kind"] in FORMATS:
                add(
                    row(
                        label(FORMATS[test["kind"]][1]),
                        None,
                        btn(
                            "按建议起草",
                            lambda: self.single_form(test["kind"], target=test["platform"]),
                            "primary",
                        ),
                    )
                )
        add(row(label("内容排期", "heading"), None, btn("打开内容工厂", lambda: self.go(7), "link")))
        upcoming = sorted(
            [d for d in queue.values() if not d.get("posted")], key=lambda d: d["reminder"]
        )
        if not upcoming:
            add(
                label("还没有待发布内容。完成选片后，可以从同一组照片生成多篇不同主题的草稿。", "muted")
            )
        for draft in upcoming[:3]:
            add(
                row(
                    label(draft["reminder"] + "   ·   " + draft["platform"], "muted"),
                    label(draft.get("kind", "自定义")),
                    None,
                    btn("核对", lambda v=draft: self.open_draft(v)),
                )
            )
        if tasks:
            add(
                row(
                    label("30 天任务", "heading"),
                    None,
                    btn(
                        "导出计划",
                        lambda: save_text(
                            self,
                            "保存创作计划",
                            "Vemo-30天.md",
                            "\n".join(
                                f"- [{'x' if t['day'] in finished else ' '}] {t['date']}  {t['title']}"
                                for t in tasks
                            ),
                        ),
                    ),
                )
            )
            box = table(
                ["日期", "内容", "进度"],
                [
                    [t["date"], t["title"], "已完成" if t["day"] in finished else "待完成"]
                    for t in tasks
                ],
                245,
            )
            box.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeToContents)
            box.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeToContents)
            if focus:
                box.selectRow(focus["day"] - 1)
            add(box)
            add(
                row(
                    btn("打开选中任务", lambda: self.jump(selected(box, tasks))),
                    btn("完成 / 恢复", lambda: self.toggle_task(selected(box, tasks))),
                    None,
                )
            )
        else:
            add(label("拍摄方向建议", "heading"))
            add(
                label(
                    direction(self.s, self.photos)
                    + "  ·  "
                    + DIRECTIONS[direction(self.s, self.photos)][1],
                    "chip",
                )
            )
            add(row(btn("导入照片", self.import_dir), btn("打开示例项目", self.demo), None))
        if self.creator["studies"]:
            last = self.creator["studies"][-1]
            add(label("参考研究  /  " + last["who"], "heading"))
            add(label("\n".join(last["analysis"]), "muted"))

    def jump(self, task):
        if "起草" in task["title"]:
            self.single_form(task["title"].split(" · ")[-1], day=task["date"])
        elif task["day"] == 1:
            self.profile_form()
        elif task["day"] == 2:
            self.study()
        elif task["page"] == 6:
            self.brief()
        else:
            self.go(task["page"])

    def toggle_task(self, task):
        done = self.creator["done"]
        i = task["day"]
        if i in done:
            done.remove(i)
        else:
            done.append(i)
        self.save("更新计划进度")

    def new_idea(self, seed=""):
        d = Form(self, "保存一个选题", 520, 460)
        title = d.field("想回答的问题", seed[:120])
        kind = d.field("栏目", combo(FORMATS))
        source = d.field("灵感来源或搜索词")
        d.note("可来自评论、自己的拍摄经历或手工记录的趋势。标题应符合实际素材。")
        if d.finish() and title.text().strip():
            self.creator["ideas"].append(
                dict(
                    title=title.text().strip(),
                    kind=kind.currentText(),
                    source=source.text(),
                    date=today(),
                )
            )
            self.save("保存选题")

    def ideas(self):
        d = Form(self, "选题库", 680, 580)
        ideas = self.creator["ideas"]
        d.note("当前素材关键词 · " + self.creator["profile"].get("interest", self.s["theme"]))
        if ideas:
            box = table(["选题", "栏目", "来源"], [[v["title"], v["kind"], v["source"]] for v in ideas])
            d.form.addRow(box)

            def convert():
                item = selected(box, ideas)
                d.accept()
                self.single_form(item["kind"], item["title"])

            d.form.addRow(btn("将选中主题写成草稿", convert, "primary"))
        d.form.addRow(
            row(
                btn("手工添加", lambda: (d.accept(), self.new_idea())),
                btn("AI 建议 3 个选题", lambda: (d.accept(), self.ai_ideas())),
            )
        )
        d.outer.addWidget(btn("关闭", d.accept))
        d.exec()

    def ai_series(self):
        drafts = sorted(self.creator["queue"].values(), key=lambda d: d["reminder"])
        choices = []
        d = Form(self, "选择要润色的草稿", 680, 700)
        d.note(
            self.setting("origin")
            + " · 最多选 7 篇，合计一次请求，可能产生费用。仅发送下列勾选内容的平台、栏目、语言、正文节选和可改写的字段。无照片，正文只供参考。"
        )
        for draft in drafts:
            if (
                draft.get("posted")
                or not set(draft["ids"]) <= set(self.s["order"])
                or draft["versions"] != [self.edit_signature(k) for k in draft["ids"]]
            ):
                continue
            red = draft["platform"] == RED
            names = ("标题", "开头", "结尾") if red else ("首句", "结尾")
            fields = {k: draft["fields"][k] for k in names if k not in draft["locks"]}
            if not fields:
                continue
            payload = dict(
                平台=draft["platform"],
                栏目=draft.get("kind", "作品"),
                语言="中文" if red else draft["angle"],
                正文节选=draft["fields"]["正文" if red else "故事"][:180],
                待润色=fields,
            )
            use = QCheckBox(draft["reminder"] + " · " + payload["平台"] + " · " + payload["栏目"])
            d.form.addRow(use)
            d.note(json.dumps(payload, ensure_ascii=False), "chip")
            choices.append((use, draft, payload))
        if not choices:
            return self.inform("没有可润色的待发布草稿，请先起草或核对素材版本和锁定的段落。")
        if not d.finish("授权发送选中内容"):
            return
        selected = [(draft, info) for box, draft, info in choices if box.isChecked()]
        if not 1 <= len(selected) <= 7:
            return self.inform("请勾选 1 到 7 篇草稿。")
        inputs = {str(i): info for i, (_, info) in enumerate(selected, 1)}
        keys = [i + "-" + field for i, info in inputs.items() for field in info["待润色"]]

        def done(values):
            review = Form(self, "核对 AI 润色结果", 670, 720)
            changes = []
            for i, (draft, info) in enumerate(selected, 1):
                review.note(f"{i} · {info['平台']} · {info['栏目']}", "accent")
                for field, old in info["待润色"].items():
                    new = values[str(i) + "-" + field].strip()
                    if new == old:
                        continue
                    use = QCheckBox("采用新" + field)
                    review.form.addRow(use)
                    review.note("原文 · " + old)
                    review.note("建议 · " + new, "chip")
                    changes.append((use, draft, field, new))
            if not changes:
                return self.inform("没有新增的修改建议。")
            if not review.finish("保存勾选的修改"):
                return
            count = 0
            for use, draft, field, new in changes:
                if use.isChecked():
                    draft["fields"][field] = new
                    current = self.s["drafts"].get(draft["platform"])
                    if current and current.get("id") == draft["id"]:
                        current["fields"][field] = new
                    count += 1
            if count:
                self.save(f"应用 AI 润色 · {count} 处")

        self.run("润色系列草稿", lambda p, c: self.ai().query("series", inputs, keys, cancel=c), done)

    def ai_ideas(self):
        profile = self.creator["profile"]
        kinds = [k for k in FORMATS if eligibility(self.s, k)[0]]
        if not kinds:
            return self.inform("先在作品集选入可以起草的素材")
        keys = (kinds * 3)[:3]
        info = {
            "主题": self.s["theme"],
            "栏目": keys,
            "受众": profile.get("audience", ""),
            "关键词": profile.get("interest", ""),
            "下次实验": self.creator.get("next", "").partition("\n")[2],
        }

        def done(values):
            for i, k in enumerate(keys):
                self.creator["ideas"].append(
                    dict(title=values[str(i + 1)], kind=k, source="AI 建议", date=today())
                )
            self.save("AI 生成选题")
            self.ideas()

        self.coach_request("topics", info, ["1", "2", "3"], done)

    def coach_request(self, method, info, keys, done):
        if ask(
            self,
            "授权这一次 AI 辅助？",
            self.setting("origin")
            + " · 一次请求，可能产生费用。仅发送下列文本，不含照片或客户记录。\n"
            + json.dumps(info, ensure_ascii=False, indent=2),
        ):
            self.run("生成建议", lambda p, c: self.ai().query(method, info, keys, cancel=c), done)

    def single_form(self, kind="作品展示", idea="", day=None, target=None):
        d = Form(self, "从作品集起草", 530, 480)
        cat = d.field("栏目", combo(FORMATS, kind))
        platform = d.field("平台", combo([RED, IG], target))
        when = d.field("提醒日期", day or today())
        title = d.field("自定义标题", idea)
        prompt = d.note("", "chip")

        def describe():
            key = cat.currentText()
            ids, gap = eligibility(self.s, key)
            prompt.setText(
                FORMATS[key][1] + "\n" + (gap or f"有 {len(ids)} 张候选。请在发布前检查成片和授权。")
            )

        cat.activated.connect(describe)
        describe()
        if d.finish("起草并编辑"):
            p = platform.currentText()
            draft = make_draft(
                self.s,
                self.photos,
                self.scores,
                p,
                cat.currentText(),
                date.fromisoformat(when.text()).isoformat(),
                self.edit_signature,
                self.setting("account") if p == IG else "",
                title.text().strip(),
            )
            self.open_draft(draft, edit=True)

    def bulk(self):
        profile = self.creator["profile"]
        d = Form(self, "一组素材，多篇内容", 545, 436)
        platform = d.field("平台", combo(["两个平台", RED, IG]))
        first = d.field("首个提醒", today())
        count = d.field("每平台每周篇数", num(profile.get("frequency", 2), 1, 5))
        d.note(
            "按素材条件生成新栏目。保留已有草稿，不自动发布。原片对比只输出合成 JPEG，导出前还需确认。"
        )
        if not d.finish("生成并排期"):
            return
        options = [RED, IG] if platform.currentIndex() == 0 else [platform.currentText()]
        batch = []
        for name in options:
            preferred = self.creator.get("priorities", {}).get(name)
            if not preferred and profile:
                preferred = positioning(profile, self.s["theme"])["pillar"]
            batch.extend(
                make_batch(
                    self.s,
                    self.photos,
                    self.scores,
                    name,
                    first.text().strip(),
                    count.value(),
                    self.edit_signature,
                    self.setting("account") if name == IG else "",
                    preferred,
                )
            )
        if not batch:
            return self.inform("没有新的可用栏目。请补足右侧清单，或单独起草同类型的新一期。")
        for item in batch:
            self.creator["queue"][item["id"]] = item
            if item["platform"] not in self.s["drafts"]:
                activate(self.s, item)
        self.save(f"生成 {len(batch)} 篇草稿")
        self.go(7)

    def open_draft(self, draft, edit=False):
        activate(self.s, draft)
        self.save("切换当前草稿", False)
        self.go(4)
        if edit:
            self.draft_form(draft["platform"])

    def queue_choice(self):
        return selected(self.queue_table, self.queue_rows)

    def factory_page(self, add):
        queue = self.creator["queue"]
        self.queue_rows = sorted(queue.values(), key=lambda d: d["reminder"])
        hero, body = panel("hero", 17)
        body.addWidget(label("从作品集开始   /   " + self.s["theme"], "accent"))
        body.addWidget(
            label(
                f"{len(self.s['order'])} 张作品，{sum(bool(eligibility(self.s, k)[0]) for k in FORMATS)} 个可写栏目",
                "big",
            )
        )
        body.addWidget(
            row(
                btn("批量起草与排期", self.bulk, "primary"),
                btn("单独起草", self.single_form),
                btn("选题库", self.ideas),
                None,
            )
        )
        add(hero)
        if self.creator.get("next"):
            add(label(self.creator["next"], "chip"))
        ids = self.s["order"]
        if ids:
            frames = []
            for k in ids[:5]:
                img = label("")
                show_image(img, read(self.photos[k]["thumb"], 160), 103, 111)
                frames.append(img)
            add(row(*frames))
            k = ids[0]
            values = potential(k, self.photos[k], self.s, self.scores[k])
            add(
                label(
                    "首图参考   /   "
                    + "     ".join(
                        name + "  " + ("待评估" if v is None else str(v)) for name, v in values.items()
                    ),
                    "accent",
                )
            )
            add(
                label(
                    "按细节、构图、标题留白、参考色彩和已复核的人像表现估计。分数不代表曝光或成交概率。",
                    "muted",
                )
            )
        else:
            add(btn("先到智能选片挑选作品", lambda: self.go(1)))
        add(row(label("草稿与排期", "heading"), None, btn("添加选题", self.new_idea, "link")))
        if not queue:
            add(
                label(
                    "在作品集中选入照片后即可起草。每篇保留独立的图片顺序、文案、封面版本与日历提醒。",
                    "muted",
                )
            )
            return
        self.queue_table = table(
            ["提醒", "平台", "栏目", "封面", "状态"],
            [
                [
                    d["reminder"],
                    d["platform"],
                    d.get("kind", "自定义"),
                    d.get("variant", "原版"),
                    "已登记"
                    if d.get("posted")
                    else "待核对"
                    if d.get("versions") == [self.edit_signature(k) for k in d["ids"]]
                    and set(d["ids"]) <= set(ids)
                    else "版本已变",
                ]
                for d in self.queue_rows
            ],
            225,
        )
        add(self.queue_table)
        detail = label("", "muted")

        def update():
            if self.queue_table.currentRow() >= 0:
                v = self.queue_choice()
                detail.setText(v["fields"].get("标题") or v["fields"].get("首句", ""))

        self.queue_table.itemSelectionChanged.connect(update)
        update()
        add(detail)
        add(
            row(
                btn("编辑", lambda: self.open_draft(self.queue_choice(), True)),
                btn("封面实验室", lambda: self.cover_lab(self.queue_choice())),
                btn("核对与发布", lambda: self.open_draft(self.queue_choice()), "primary"),
                None,
                btn("移出", self.drop_draft),
            )
        )
        self.queue_table.cellDoubleClicked.connect(
            lambda *_: self.open_draft(self.queue_choice(), True)
        )

    def drop_draft(self):
        draft = self.queue_choice()
        if ask(self, "移出草稿？", "可从历史恢复，不会删除任何已发布的帖子。"):
            p = draft["platform"]
            if self.s["drafts"].get(p, {}).get("id") == draft["id"]:
                self.s["drafts"].pop(p)
            self.creator["queue"].pop(draft["id"])
            self.save("移出草稿")

    def cover_lab(self, draft):
        if not draft:
            return self.inform("请先保存草稿")
        draft = editable(draft)
        keys = draft["ids"]
        if (
            not set(keys) <= set(self.s["order"])
            or [self.edit_signature(k) for k in keys] != draft["versions"]
        ):
            return self.inform("照片版本已变化，请先编辑草稿并重存")
        d = Form(self, "封面与标题实验室", 937, 776)
        platform = draft["platform"]
        headline = "标题" if platform == RED else "首句"
        locked = draft.get("locks", [])
        source = d.field(
            "选作首图",
            combo(
                [
                    str(self.s["order"].index(k) + 1) + " · " + Path(self.photos[k]["path"]).name
                    for k in keys
                ]
            ),
        )
        source.setEnabled(draft.get("kind") not in ("构图笔记", "调色拆解"))
        d.note(
            "A 使用纯画面，B 使用高对比标题，C 使用底部故事标题。缩略图只做本地预览，请在发布前检查实际裁切。"
        )
        displays = []
        card_row = []
        suggestions = title_options(
            self.s["theme"],
            draft.get("kind", "作品"),
            self.s["brand"].get("城市", "") if draft.get("kind") == "同城约拍" else "",
        )
        for i, caption in enumerate(["A   视觉", "B   教程", "C   故事"]):
            card, body = panel("tile", 10)
            body.addWidget(label(caption, "accent"))
            view = label("")
            displays.append(view)
            body.addWidget(view)
            body.addWidget(label(suggestions[i], "muted"))
            card_row.append(card)
        d.form.addRow(row(*card_row))
        which = d.field("采用方案", combo(["A", "B", "C"], draft.get("variant", "A")))
        title = d.field("发布标题", draft["fields"].get(headline, ""))
        title.setReadOnly(headline in locked)
        words = d.field(
            "封面短句",
            draft["fields"].get("封面文字")
            or draft.get("cover", {}).get("text")
            or draft.get("kind", self.s["theme"]),
        )
        words.setMaxLength(24)
        words.setReadOnly("封面文字" in locked)
        amount = d.field("裁切起点 %", num(draft["anchor"] * 100))
        size = d.field("标题字号", num(draft.get("cover", {}).get("size", 74), 30, 100))
        hint = d.note("")

        def variant(i):
            result = deepcopy(draft)
            result["variant"] = "ABC"[i]
            result["anchor"] = amount.value() / 100
            text = words.text().strip() if i else ""
            result["cover"] = dict(
                text=text,
                band=i == 1,
                bottom=i == 2,
                color="#ffdfae" if i == 2 else "#ffffff",
                size=size.value(),
            )
            if platform == RED:
                result["fields"]["封面文字"] = text
            return result

        cache = {}

        def render():
            k = keys[source.currentIndex()]
            if k not in cache:
                cache[k] = develop(self.photos[k], k, self.s, 900)
            before = read(self.photos[k]["thumb"]) if draft.get("layout") == "split" else None
            for i, v in enumerate(displays):
                show_image(v, compose(cache[k], variant(i), 0, before), 220, 240)
            f = self.photos[k]["f"]
            hint.setText(
                f"上方留白估计 {f['top']:.0%}，纹理重心高度 {f['center'][1]:.0%}。"
                + ("建议试 B 的上方标题。" if f["top"] > 0.3 else "建议先看纯画面，避免遮住主体。")
            )

        def pick(i):
            if not title.isReadOnly():
                title.setText(suggestions[i])

        which.activated.connect(pick)
        source.activated.connect(render)
        d.form.addRow(btn("刷新对比预览", render))
        render()
        if not d.finish("应用并进入核对"):
            return
        result = variant(which.currentIndex())
        if (
            platform == RED
            and "封面文字" in locked
            and result["fields"]["封面文字"] != draft["fields"]["封面文字"]
        ):
            return self.inform("封面文字已锁定，请先在草稿中解锁")
        result["fields"][headline] = title.text()
        if source.currentIndex() and is_lesson_draft(draft):
            field = "正文" if platform == RED else "故事"
            if not ask(
                self,
                "确认调整练习帖顺序？",
                "更换首图会改变原有顺序。请核对观察文字中的照片位置。\n" + result["fields"][field],
            ):
                return
        result["ids"].insert(0, result["ids"].pop(source.currentIndex()))
        result["versions"] = [self.edit_signature(k) for k in result["ids"]]
        self.open_draft(result)

    def read_dashboard(self):
        path = QFileDialog.getOpenFileName(
            self, "选择已遮挡个人资料的单篇帖子数据截图", filter="截图 (*.png *.jpg *.jpeg)"
        )[0]
        if not path:
            return
        if Path(path).stat().st_size > 15_000_000:
            raise ValueError("请使用 15 MB 以内的截图")
        image = read(path, 1500)
        d = Form(self, "授权识别单篇帖子指标", 620, 655)
        d.note(
            self.setting("origin")
            + " · 仅这一次。将发送下方截图的压缩版，可能产生费用。请先遮挡用户名、私信、客户和其他敏感资料。识别数字需要手工核对，未识别的值保留为空。"
        )
        shot = label("")
        show_image(shot, image, 526, 418)
        d.form.addRow(shot)
        if d.finish("授权并识别"):

            def done(values):
                if not any(values.values()):
                    return self.inform("没有识别到确定的整数指标，请手动录入。")
                self.observation(values, recognized=True)

            self.run(
                "识别截图",
                lambda p, c: self.ai().query(
                    "analytics", {}, list(COUNTS), {"单篇帖子": cloud_preview(image)}, cancel=c
                ),
                done,
            )

    def observation(self, seed=None, recognized=False):
        d = Form(self, "记录帖子表现", 610, 775)
        seed = seed or {}
        if recognized:
            d.note(
                "AI 识别草稿 · 请逐项核对原始截图，补齐平台、帖子、时段和发布日期后再保存。", "accent"
            )
        d.note(
            "记录同一帖子发布后指定时长的累计值。无数据请留空。平台、账号、帖子和小时相同会更新该条快照。"
        )
        d.field("平台", combo([RED, IG], seed.get("平台", self.report["platform"])))
        d.field("账号", seed.get("账号", self.report["account"]))
        d.field("帖子", seed.get("帖子", ""))
        d.field("发布日", seed.get("发布日", today()))
        d.field("小时", combo(WINDOWS, seed.get("小时", self.report["hours"])))
        d.field("类型", seed.get("类型", "作品展示"))
        d.field("封面", seed.get("封面", ""))
        for key in COUNTS:
            v = seed.get(key)
            d.field(key, "" if v is None else v)
        if d.finish("记录快照"):
            r = normalized(d.values())
            self.store_records([r])

    def store_records(self, records):
        storage = Insights(self.db)
        storage.ingest(records)
        first = records[0]
        self.config.setValue("analytics/platform", first["平台"])
        self.config.setValue("analytics/account", first["账号"])
        self.config.setValue("analytics/window", first["小时"])
        self.go(8)
        self.note(f"已记录 {len(records)} 条快照 · 独立于编辑历史")

    def import_metrics(self):
        path = QFileDialog.getOpenFileName(self, "选择数据文件", filter="统计表 (*.csv)")[0]
        if not path:
            return
        if Path(path).stat().st_size > 5_000_000:
            raise ValueError("请选择 5 MB 以内的 CSV")
        records = parse_csv(Path(path).read_bytes())
        if ask(
            self,
            "确认导入？",
            f"{len(records)} 条快照，涉及 {len(set((r['平台'], r['账号']) for r in records))} 个平台账号。按帖子和时段更新，空字段也将替换原值。请先备份重要记录。",
        ):
            self.store_records(records)

    def from_post(self):
        from datetime import datetime

        matches = {}
        for entry in self.ledger.records():
            if entry[3] not in ("已发布", "已发布（手工）"):
                continue
            val = json.loads(entry[6])
            if val.get("project") != self.pid:
                continue
            matches[f"{entry[1]} · {entry[2]} · {entry[4]}"] = dict(
                平台=entry[1],
                账号=entry[2],
                帖子=entry[4],
                发布日=datetime.fromtimestamp(entry[5]).date().isoformat(),
                类型=val.get("kind", "作品展示"),
                封面=val.get("variant", "原版"),
            )
        if not matches:
            return self.inform("本项目还没有发布回执或手动登记的帖子，可直接新增快照。")
        choice, ok = QInputDialog.getItem(
            self, "从本项目帖子记录填入", "请按实际发布日期核对", list(matches), 0, False
        )
        if ok:
            self.observation(matches[choice])

    def insights_page(self, add):
        records = Insights(self.db).records()
        p = self.creator["profile"]
        default_metric = GOALS.get(p.get("goal"), "收藏率")
        platform = combo([RED, IG], self.config.value("analytics/platform", RED))
        account = combo([])
        account.setEditable(True)

        def accounts():
            account.clear()
            account.addItems(
                sorted({r["账号"] for r in records if r["平台"] == platform.currentText()})
            )
            val = self.config.value("analytics/account", "")
            if account.findText(val) >= 0:
                account.setCurrentText(val)
            account.lineEdit().setPlaceholderText("账号")

        accounts()
        platform.activated.connect(accounts)
        window = combo(WINDOWS, self.config.value("analytics/window", "72"))
        period = combo(["7", "30", "90", "365"], self.config.value("analytics/days", "30"))
        metric = combo(RATIOS, self.creator.get("metric", default_metric))

        def refresh():
            for field, w in (
                ("platform", platform),
                ("account", account),
                ("window", window),
                ("days", period),
            ):
                self.config.setValue("analytics/" + field, w.currentText().strip())
            self.creator["metric"] = metric.currentText()
            self.save("复盘口径")

        add(
            row(
                platform,
                account,
                window,
                label("小时", "muted", False),
                period,
                label("天", "muted", False),
                metric,
                btn("查看", refresh, "primary"),
            )
        )
        report = self.report = breakdown(
            records,
            platform.currentText(),
            account.currentText(),
            window.currentText(),
            metric.currentText(),
            int(period.currentText()),
        )
        rows = report["rows"]
        stats = report["totals"]
        k = report["metric"]
        add(
            row(
                stat("有效帖子", len(rows), report["hours"] + " 小时快照"),
                stat("累计曝光", stats["曝光"] if stats["曝光"] is not None else "—", "按发布日筛选"),
                stat(k, pct(stats[k]), "按有效分母加权"),
            )
        )
        body, content = panel("hero", 16)
        content.addWidget(label("下一篇怎么试", "heading"))
        content.addWidget(label(report["tip"]))
        content.addWidget(
            row(
                btn("写入下次拍摄计划", self.apply_report, "primary"),
                btn("查看详细指标", lambda: self.inform(report_text(report), "当前复盘")),
                None,
            )
        )
        add(body)
        if self.creator.get("coach", {}).get("result"):
            ai = self.creator["coach"]
            add(label(f"已保存的 AI 建议 · {ai['scope']}\n" + "\n".join(ai["result"].values()), "chip"))
        if report["groups"]:
            add(label("分栏目比较   /   " + k + "中位数", "heading"))
            top = max(v for _, _, v in report["groups"]) or 1
            for name, n, value in report["groups"]:
                bar = QProgressBar()
                bar.setValue(round(value / top * 100))
                bar.setTextVisible(False)
                bar.setFixedHeight(8)
                caption = label(name + "  ·  " + str(n) + " 篇", "muted", False)
                caption.setFixedWidth(175)
                add(row(caption, bar, label(pct(value), "accent", False)))
        add(
            row(
                label("帖子快照", "heading"),
                None,
                btn("从回执填入", self.from_post),
                btn("新增快照", self.observation),
            )
        )
        if not rows:
            add(
                label(
                    "尚无这个口径的帖子。输入真实数据，或在右侧下载 CSV 模板后批量导入。不同时间窗口不会重复相加。",
                    "chip",
                )
            )
        else:
            box = table(
                ["发布日", "帖子", "类型", "封面", k],
                [[r["发布日"], r["帖子"], r["类型"], r["封面"] or "—", pct(rate(r, k))] for r in rows],
                202,
            )
            add(box)

            def remove():
                item = selected(box, rows)
                if ask(self, "删除这条快照？", item["帖子"] + " · 删除不可撤销，不会影响外部平台。"):
                    Insights(self.db).delete(item)
                    self.go(8)

            add(
                row(
                    btn("查看 / 修改", lambda: self.observation(selected(box, rows))),
                    btn("移除快照", remove),
                    None,
                )
            )
        add(
            label(
                "同一栏目至少 3 篇有有效分母的记录，才参与栏目推荐。仅为观察性对比，无法证明某种封面造成流量差异。",
                "muted",
            )
        )

    def apply_report(self):
        report = self.report
        scope = (
            f"{report['platform']} · {report['account']} · {report['hours']} 小时 · {report['metric']}"
        )
        self.creator["next"] = scope + "\n" + report["tip"]
        self.creator["experiment"] = dict(kind=report["winner"], platform=report["platform"])
        priorities = self.creator.setdefault("priorities", {})
        priorities[report["platform"]] = report["winner"]
        self.save("采用复盘建议", False)
        self.go(6)

    def export_review(self):
        save_text(self, "导出复盘", "Vemo-复盘-" + today() + ".md", report_text(self.report))

    def ai_review(self):
        r = self.report
        if not r["rows"]:
            return self.inform("请先录入对应时段的表现。")
        info = {k: r[k] for k in ("platform", "hours", "days", "metric", "groups", "totals", "tip")}
        scope = f"{r['platform']} · {r['account']} · {r['hours']}h · {today()}"

        def done(data):
            self.creator["coach"] = dict(scope=scope, result=data)
            self.creator["ideas"].append(
                dict(
                    title=data["下期选题"],
                    kind=r["winner"] if r["winner"] in FORMATS else "作品展示",
                    source="AI 复盘",
                    date=today(),
                )
            )
            self.save("AI 增长复盘")

        self.coach_request("review", info, ["观察", "下一次实验", "下期选题"], done)

    def video_form(self):
        import shutil

        from .reel import render_reel

        if len(self.s["order"]) < 2:
            return self.inform("请先在作品集至少选入 2 张照片")
        d = Form(self, "竖屏摄影短片", 580, 460)
        d.note(
            "生成 1080 × 1920 无声 H.264 照片短片。只会使用已获展示授权的作品。音乐与发布请在平台内完成。"
        )
        path = d.field("可信 FFmpeg", self.config.value("encoder", "") or shutil.which("ffmpeg") or "")

        def pick():
            p = QFileDialog.getOpenFileName(d, "选择本人安装的 ffmpeg.exe")[0]
            if p:
                path.setText(p)

        d.form.addRow(btn("选择编码器", pick))
        subset = d.field("作品编号", ",".join(str(i + 1) for i in range(min(len(self.s["order"]), 6))))
        caption = d.field("短片标题", self.s["theme"])
        seconds = d.field("每张停留秒数", num(2, 1, 5))
        if not d.finish("选择本地导出位置"):
            return
        nums = [int(v.strip()) for v in subset.text().replace("，", ",").split(",")]
        if not path.text() or not Path(path.text()).is_file():
            raise ValueError("请先安装含 libx264 的 FFmpeg 并选择可执行文件")
        if len(set(nums)) != len(nums) or min(nums) < 1 or max(nums) > len(self.s["order"]):
            raise ValueError("请填写不同的作品编号")
        ids = [self.s["order"][n - 1] for n in nums]
        folder = QFileDialog.getExistingDirectory(self, "短片保存目录")
        if not folder:
            return
        self.config.setValue("encoder", path.text())
        params = folder, self.photos, self.s, ids, caption.text(), seconds.value(), path.text()

        def done(file):
            self.db.export_log(self.pid, file)
            self.inform("已导出短片\n" + str(file))

        self.run("制作竖屏短片", lambda p, c: render_reel(*params, p, c), done)
