"""Project-based editorial plans, shoot lists and fact-grounded local drafts."""

from collections import Counter
from copy import deepcopy
from datetime import date, timedelta
from statistics import mean

from .develop import recipe_for, settings
from .output import IG, RED, captions
from .studies import shot
from .util import uid

DIRECTIONS = {
    "新手成长日记": ("刚拿起相机的人", "每次只练一个技巧，记录原片和结果", "成长记录"),
    "城市人像摄影师": ("想留下自然写真的人", "用真实的城市光线拍出有故事的人像", "同城约拍"),
    "调色与后期": ("想学会处理 RAW 的摄影爱好者", "从同一张照片的两个版本讲清调色取舍", "调色拆解"),
    "城市漫游": ("喜欢街头和旅行摄影的人", "从光线与构图发现熟悉街道的新角度", "构图笔记"),
    "生活美学": ("关注日常质感和色彩搭配的人", "从日常细节提炼一组配色", "色彩灵感"),
}
# number of distinct photos, intended format and material gaps
FORMATS = {
    "作品展示": (4, "用远景交代环境，近景和细节收尾。", "补一张能交代场景的横幅"),
    "原片对比": (1, "把同一张的原片和成片排成对照图。", "选一张已调色、有明显变化的作品"),
    "调色拆解": (1, "用当前照片的实际配方解释曝光和明暗取舍。", "选择本地配方，避开外部回传片"),
    "构图笔记": (2, "对比两种留白和主体位置。", "为同一主题拍一张有留白的竖图"),
    "色彩灵感": (2, "将成片颜色提取到图下，形成可收藏的色卡。", "试试拍摄同一场景的两种光线"),
    "成长记录": (2, "以个人经历为线索，分享一次尝试和反思。", "在品牌资料中填写真实拍摄故事"),
    "同城约拍": (3, "展示服务风格与拍摄体验，引导合适的客户询问。", "填写城市、服务和已获许可的作品"),
}


def initial_creator():
    return dict(profile={}, studies=[], ideas=[], queue={}, done=[], checklist={}, coach={})


def direction(state, photos):
    flags = state["creator"]["profile"]
    if flags.get("goal") == "吸引约拍" or state["purpose"] == "人像约拍获客":
        return "城市人像摄影师"
    if "调色" in flags.get("interest", "") or state["purpose"] == "Instagram 轮播" and state["refs"]:
        return "调色与后期"
    if state["purpose"] == "旅行记录":
        return "城市漫游"
    if photos and mean(p["f"]["brightness"] for p in photos.values()) > 165:
        return "生活美学"
    return "新手成长日记"


def positioning(profile, theme):
    audience, promise, pillar = DIRECTIONS[profile["direction"]]
    audience = profile.get("audience") or audience
    city = profile.get("city", "")
    bio = f"{city} · {profile['direction']}｜{theme}\n{promise}。".lstrip(" ·")
    return dict(audience=audience, bio=bio, promise=promise, pillar=pillar)


def compare_reference(refs, photos):
    if not refs:
        return ["先上传有权使用的参考网格，或记录公开帖子的内容分类。"]
    brightness = round(mean(c["brightness"] for c in refs))
    sat = round(mean(c["sat"] for c in refs))
    lines = [f"{len(refs)} 格，平均亮度 {brightness}、饱和度 {sat}（0–255）。"]
    shots = Counter(c.get("ai", {}).get("shot") for c in refs)
    shots.pop(None, None)
    if shots:
        lines.append("AI 估计 · " + " / ".join(f"{k} {v} 格" for k, v in shots.items()))
    space = sum(c["top"] >= 0.3 for c in refs)
    lines.append(f"{space} 格有较多上方留白，适合测试标题位置。")
    if photos:
        delta = brightness - round(mean(p["f"]["brightness"] for p in photos.values()))
        lines.append(
            f"对比当前项目，参考图平均亮度差 {delta:+d}。"
            + (
                "先试拍高调窗边照片。"
                if delta > 20
                else "可以补拍阴影层次更丰富的环境照。"
                if delta < -20
                else "亮度接近，优先对照景别与颜色。"
            )
        )
        if space and not any(p["f"]["top"] >= 0.3 for p in photos.values()):
            lines.append("素材缺口 · 补一张上方干净的竖图。")
    return lines


def shooting_list(state, photos):
    order = state["order"]
    result = []
    for title, total, test in [
        (
            "环境远景",
            2,
            lambda k: shot(state, k)[0] == "远景",
        ),
        (
            "近景或局部特写",
            2,
            lambda k: shot(state, k)[0] == "近景",
        ),
        ("竖幅留白封面", 1, lambda k: photos[k]["f"]["top"] >= 0.3 and photos[k]["f"]["ratio"] < 1),
        ("已调色的对照样片", 1, lambda k: edited(state, k)),
        ("现场花絮（手工核对）", 3, lambda k: False),
        ("录屏（手工核对）", 1, lambda k: False),
    ]:
        result.append((title, total, sum(bool(test(k)) for k in order if k in photos)))
    return result


def edited(s, k):
    return bool(s["edits"].get(k, {}).get("return") or recipe_for(s, k)["amount"] > 0)


def eligibility(s, kind):
    candidates = [k for k in s["order"] if s["edits"].get(k, {}).get("flag") not in ("排除", "暂缓")]
    n, _, gap = FORMATS[kind]
    if kind == "调色拆解":
        candidates = [k for k in candidates if edited(s, k) and not s["edits"].get(k, {}).get("return")]
    if kind == "原片对比":
        candidates = [k for k in candidates if edited(s, k)]
    if len(candidates) < n:
        return [], f"还差 {n - len(candidates)} 张 · " + gap
    if kind == "同城约拍" and (not s["brand"].get("城市") or not s["brand"].get("服务")):
        return [], gap
    if kind == "成长记录" and not s["brand"].get("故事"):
        return [], gap
    return candidates, ""


def potential(key, photo, s, sc):
    """Separate descriptive proxies, not a probability of platform reach."""
    f = photo["f"]
    style = sc["parts"][3]
    fit = s["ai"].get(key, {}).get("人像约拍获客", {}).get("portrait")
    return {
        "摄影": round(0.6 * f["tech"] + 0.4 * f["comp"]),
        "传播": round(
            0.4 * f["comp"] + 0.25 * f["tech"] + 20 * f["top"] + 15 * min(1, 0.8 / f["ratio"])
        ),
        "品牌": style,
        "约拍": fit,
    }


def title_options(theme, kind, city=""):
    options = {
        "作品展示": ("一组照片的开场与收尾", "封面怎么选才有连贯感？", "你会把哪一张放在第一张？"),
        "原片对比": ("同一张照片，调色前后", "先看明暗，再看颜色", "哪一处变化最打动你？"),
        "调色拆解": ("一张图的调色配方", "高光和阴影怎么调？", "这一张，你会保留多少暗部？"),
        "构图笔记": ("同一主题，两种留白", "把照片缩小，找画面重心", "哪一张的主体更醒目？"),
        "色彩灵感": ("从照片里提取的配色", "两张色卡，怎么搭成一组？", "哪种颜色让你想多看一眼？"),
        "成长记录": ("一次拍摄的小记", "回看这一组，有什么收获？", "如果再拍一次，你想改哪里？"),
        "同城约拍": ("约拍作品选", "约拍前，先看看画面风格", "你想在哪里留下这样的照片？"),
    }
    name, how, question = options.get(kind, (kind, "怎么选片？", "你喜欢哪一张？"))
    return [f"{city}{theme} · {name}", f"{theme}｜{how}", question]


def plan(start, profile, theme):
    origin = date.fromisoformat(start)
    frequency = profile.get("frequency", 3)
    if frequency not in range(1, 6):
        raise ValueError("每周发布建议为 1 至 5 篇")
    pillar = positioning(profile, theme)["pillar"]
    rotation = list(
        dict.fromkeys([pillar, "作品展示", "原片对比", "构图笔记", "色彩灵感", "成长记录", "调色拆解"])
    )
    days = []
    for i in range(30):
        slot = (i - 3) % 7
        week = (i - 3) // 7
        if i < 3:
            page, title = [
                (6, "确定想吸引的读者和一个主方向"),
                (6, "拆解一个参考账号的主页与选题"),
                (3, "选出代表作，检查主页节奏"),
            ][i]
        elif i == 29:
            page, title = 8, "导出月度复盘，调整下个月的栏目"
        elif slot == 0:
            page, title = 6, f"安排第 {week + 1} 次拍摄 · {theme}，按清单补素材"
        elif slot == 6:
            page, title = 8, "记录已发布内容，核对同一时段的表现"
        elif slot in [1, 4, 2, 5, 3][:frequency]:
            page, title = (
                7,
                "起草并核对 · "
                + rotation[
                    (week * frequency + sorted([1, 4, 2, 5, 3][:frequency]).index(slot)) % len(rotation)
                ],
            )
        else:
            page, title = (
                (1, "对比候选，锁定本周封面") if slot <= 3 else (7, "收集读者问题，存入下次选题")
            )
        days.append(
            dict(day=i + 1, date=(origin + timedelta(days=i)).isoformat(), page=page, title=title)
        )
    return days


def make_draft(s, photos, scores, platform, kind, when, signature, account="", idea=""):
    pool, reason = eligibility(s, kind)
    if reason:
        raise ValueError(reason)
    theme = s["theme"]
    brand = s["brand"]
    if kind == "构图笔记":
        pool.sort(key=lambda k: photos[k]["f"]["empty"])
    if kind in ("作品展示", "同城约拍"):
        ids = pool[:6]
    elif kind == "构图笔记":
        ids = [pool[-1], pool[0]]
    elif kind in ("调色拆解", "原片对比"):
        ids = [max(pool, key=lambda k: recipe_for(s, k)["amount"])]
    else:
        ids = pool[: FORMATS[kind][0]]
    if platform == RED and kind in ("作品展示", "同城约拍"):
        ids.sort(key=lambda k: -potential(k, photos[k], s, scores[k])["传播"])
    fields = captions(platform, theme, brand, len(ids))
    name, how, question = title_options(
        theme, kind, brand.get("城市", "") if kind == "同城约拍" else ""
    )
    body = body_for(s, photos, kind, ids)
    cta = brand.get("行动") or question
    if platform == IG:
        fields.update(首句=idea or name, 故事=body, 结尾=cta)
    else:
        opening = {
            "作品展示": "先看第一张，再快速翻到最后一张。两张放在一起，像同一个故事吗？",
            "原片对比": "遮住右半边，想一想自己会从哪里开始调。",
            "调色拆解": "把下面的数值当作起点。试在自己的照片上时，先把强度拉低。",
            "构图笔记": "用手遮住画面边缘，看看主体和背景的关系有什么变化。",
            "色彩灵感": "色卡在照片下方，色值可以直接用来搭配下一组照片。",
            "成长记录": "从这次拍摄里，留下一件值得记住的小事。",
            "同城约拍": "想拍类似的照片，可以先选出喜欢的光线和色调。",
        }[kind]
        fields.update(
            标题=idea or (name if kind == "同城约拍" else how),
            封面文字=kind,
            开头=opening,
            正文=body,
            结尾=cta,
        )
    return dict(
        id=uid(),
        kind=kind,
        platform=platform,
        account=account,
        ids=ids,
        fields=fields,
        locks=[],
        angle="中文" if platform == IG else "作品展示",
        ratio=0.8,
        anchor=0.5,
        reminder=when,
        versions=[signature(k) for k in ids],
        variant="原版",
        cover={},
        layout={"原片对比": "split", "色彩灵感": "palette"}.get(kind, "photo"),
    )


def body_for(s, photos, kind, ids):
    key = ids[0]
    brand = s["brand"]
    facts = photos[key]["f"]
    if kind == "构图笔记" and len(ids) != 2:
        raise ValueError("构图笔记需要两张照片")
    if kind in ("调色拆解", "原片对比") and (len(ids) != 1 or not edited(s, key)):
        raise ValueError("请选一张已调色的作品")
    if kind == "调色拆解" and s["edits"].get(key, {}).get("return"):
        raise ValueError("外部修图版本无法获取准确配方，请选择本地调色版本")
    body = {
        "作品展示": f"用 {len(ids)} 个画面串起一次拍摄。连着看时，不妨留意相邻两张里光线的变化。",
        "原片对比": "左边是原片，右边是成片。先比较明暗，再观察颜色的变化。",
        "构图笔记": f"两张图的留白估计分别为 {facts['empty']:.0%} 与 {photos[ids[-1]]['f']['empty']:.0%}。缩小看，能更快判断视线落点。",
        "色彩灵感": "把每张成片里的主色提取成色卡，看看哪些颜色可以把这一组串起来。",
        "成长记录": brand.get("故事", ""),
        "同城约拍": f"{brand.get('城市', '')} · {brand.get('服务', '')}。这组照片展示了我喜欢的画面氛围。",
    }.get(kind)
    if kind == "调色拆解":
        rec = recipe_for(s, key)
        p = settings(rec, facts)
        body = (
            f"这张照片在 Vemo 里使用「{rec['name']}」，强度 {rec['amount']}%。"
            + "，".join(
                f"{text} {p[k]:+}"
                for text, k in [
                    ("曝光", "Exposure2012"),
                    ("高光", "Highlights2012"),
                    ("阴影", "Shadows2012"),
                    ("对比度", "Contrast2012"),
                ]
                if k in p
            )
            + "。换一张照片时先重新检查曝光。"
        )
    return body


def editable(draft):
    """Keep already posted material in the queue when drafting a revision."""
    result = deepcopy(draft)
    if result.pop("posted", None):
        result.update(id=uid(), reminder=date.today().isoformat())
    return result


def stash(state, platform):
    draft = state["drafts"].get(platform)
    if draft:
        draft.setdefault("id", uid())
        state["creator"]["queue"][draft["id"]] = {**deepcopy(draft), "platform": platform}


def activate(state, draft):
    draft = deepcopy(draft)
    platform = draft["platform"]
    stash(state, platform)
    state["drafts"][platform] = draft
    stash(state, platform)


def make_batch(state, photos, scores, platform, when, frequency, signature, account="", preferred=None):
    if frequency not in range(1, 6):
        raise ValueError("每周篇数范围为 1 到 5")
    existing = {
        (d["platform"], d.get("kind"))
        for d in state["creator"]["queue"].values()
        if not d.get("posted")
    }
    ideas = []
    first = date.fromisoformat(when)
    for kind in dict.fromkeys([preferred, *FORMATS]):
        if (
            not kind
            or kind not in FORMATS
            or (platform, kind) in existing
            or eligibility(state, kind)[1]
        ):
            continue
        day = first + timedelta(days=len(ideas) * 7 // frequency)
        ideas.append(
            make_draft(state, photos, scores, platform, kind, day.isoformat(), signature, account)
        )
    return ideas
