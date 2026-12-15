"""Build a self-contained set of original study materials using only the illustration fixture."""

import json
import sys
from html import escape
from pathlib import Path
from tempfile import TemporaryDirectory

from vemo.develop import export_preset, import_preset, settings
from vemo.example import sample
from vemo.output import export
from vemo.store import Library
from vemo.studies import LESSONS, role, study_recipe
from vemo.study_tools import SCOPES, adopt, apply_tone, cut, worksheet

STYLE = """
:root{color-scheme:dark;background:#161719;color:#f6f2ed;font:16px/1.65 "Microsoft YaHei UI",sans-serif}
body{margin:0 auto;padding:3vw 6vw 9vh;max-width:1130px}
nav{display:flex;flex-wrap:wrap;gap:1em;padding-bottom:1.1em;border-bottom:1px solid #545457}
nav a{color:#e6ded0} a{color:#ffcf8f;text-underline-offset:5px}
h1{font-size:clamp(32px,4vw,55px);line-height:1.2;margin:.5em 0}
h2{font-size:clamp(25px,3.1vw,42px);margin:.15em 0}
small,span{color:#ffcf8f} p,li{max-width:50em;color:#c9c9c8}
section{margin:3em 0;border-bottom:1px solid #545457;padding-bottom:3em}
main{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:12px;margin:1.5em 0}
figure{margin:0;background:#212326;padding:11px}
img{display:block;width:100%;height:clamp(140px,21vw,295px);object-fit:contain;background:#141517}
figcaption{padding-top:.55em} aside{padding:.8em 1.2em;border-left:3px solid #ffcf8f;background:#252c2a}
@media(max-width:650px){main{grid-template-columns:repeat(2,minmax(0,1fr))}figure{padding:6px}}
"""
HEADER = (
    """<!doctype html><html lang="zh-CN"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Vemo Studio · 摄影研习室</title><style>"""
    + STYLE
    + """</style>
<header id="home"><small>VEMO STUDIO　/　摄影研习室　 01 — 08</small>
<h1>同一批素材，八次选片</h1>
<p>每组选自同一批 30 张程序插画，试排 6 张，练习评分占 35%，试色强度 100%。点图可看成片。图注里的景别是拍摄目标，需要摄影师核对。插画只用来观察排序和调色效果。</p>
<p>以下内容为 Vemo 的教学解读与原创练习。包内没有摄影师原作、授权签名或私人预设。参考书目可用作查阅线索，当前环境无法在线核验原作网页。XMP 待在实际 Lightroom Classic 中试用。</p></header>"""
)


def build(dest):
    dest = Path(dest)
    dest.mkdir(parents=True)
    presets = dest / "XMP"
    presets.mkdir()
    page = [HEADER, "<nav>"]
    for i, key in enumerate(LESSONS, 1):
        page.append(f'<a href="#{key}">{i:02} {LESSONS[key].title}</a>')
    page.append("</nav>")
    with TemporaryDirectory() as tmp:
        db = Library(Path(tmp) / "demo")
        pid = next(iter(db.projects()))
        db.scan(pid, sample(Path(tmp) / "illustrations"))
        photos = db.photos(pid)
        for i, (key, lesson) in enumerate(LESSONS.items(), 1):
            state = db.state(pid)
            trial = cut(photos, state, key, 35, 6, SCOPES[0])
            adopt(state, trial)
            ids = state["order"]
            state["edits"] = {
                k: dict(rights=True, alt=f"程序生成的示例插画 · {n:02}") for n, k in enumerate(ids, 1)
            }
            apply_tone(state, ids, key, 100)
            state["brand"].update(
                系列="示例插画 · " + lesson.title, 简介="Vemo 原创教学练习，用于演示组图和配方。"
            )
            portfolio, _ = export(dest, photos, state, ids)
            folder = dest / f"{i:02}-{lesson.title}"
            portfolio.rename(folder)
            instruction = worksheet(photos, state, key, ids)
            (folder / "拍摄清单.md").write_text(instruction, encoding="utf-8-sig")
            # Neutral input does not introduce the adaptive per-photo exposure correction.
            params = settings(study_recipe(key), dict(brightness=125))
            xmp = export_preset(tmp, "Vemo · " + lesson.tone, params)
            target = presets / f"{i:02}-{lesson.tone}.xmp"
            target.write_bytes((xmp / "Vemo.xmp").read_bytes())
            if import_preset(target) != (params, []):
                raise RuntimeError("XMP 参数与本地配方不一致")
            (folder / "基础参数.json").write_text(json.dumps(params, indent=2), encoding="utf-8")
            page.append(
                f'<section id="{key}"><small>{i:02}　/　{lesson.group}  ·  {lesson.author}</small><h2>{lesson.title}</h2><span>{escape(lesson.work)}</span><p>{lesson.observation}</p><main>'
            )
            for index, _ in enumerate(ids):
                name, goal = role(lesson, index, len(ids))
                path = f"{folder.name}/{index + 1:02}.jpg"
                page.append(
                    f'<figure><a href="{path}"><img loading="lazy" src="{path}" alt="示例插画 {index + 1}"></a><figcaption>{index + 1:02}　{name}　<span>目标{goal}</span></figcaption></figure>'
                )
            page.append("</main><ol>" + "".join(f"<li>{t}</li>" for t in lesson.shoot) + "</ol>")
            page.append(f"<aside>{lesson.question}</aside><p>练习选题　{lesson.topic}</p>")
            page.append(
                f'<nav><a href="{folder.name}/拍摄清单.md">拍摄清单</a><a href="{folder.name}/contact.jpg">联系表</a><a href="XMP/{target.name}" download>练习预设 · {lesson.tone}</a><a href="#home">回目录 ↑</a></nav></section>'
            )
    (dest / "index.html").write_text("".join(page) + "</html>", encoding="utf-8")
    (dest / "使用说明.txt").write_text(
        "请完整解压后打开根目录 index.html。示例为程序插画。\nXMP 文件夹提供 8 种 Vemo 原创基础配方，可尝试在 Lightroom Classic 修改照片模块的预设面板中导入，建议先对虚拟副本试用。尚未经实际 Adobe 宿主验证。\n基础配方按中性亮度导出。应用中会结合单张亮度调整曝光，实际成片可能不同。\n",
        encoding="utf-8-sig",
    )


if __name__ == "__main__":
    build(sys.argv[1] if len(sys.argv) == 2 else "Vemo-Study-Kit")
