"""Build an edit on a copy first. Only the explicit acceptance steps change a project."""

from copy import deepcopy
from datetime import date

from .images import similar
from .output import IG, RED, captions
from .ranking import choose, eligible, ranked, validate_locks
from .specs import limits
from .studies import LESSONS, SHOTS, active, role, shot, study_recipe
from .util import uid

SCOPES = ("全部候选", "仅作品集重排", "保留当前顺序")


def cut(photos, state, key, weight, count, scope):
    if key not in LESSONS or scope not in SCOPES or not (0 <= weight <= 60 and 1 <= count <= 12):
        raise ValueError("练习或试排选项无效")
    trial = dict(state, study={"key": key, "weight": weight})
    candidates = photos if scope == SCOPES[0] else {k: photos[k] for k in state["order"] if k in photos}
    if scope == SCOPES[2]:
        validate_locks(candidates, state)
        ids = list(candidates)
        if len(ids) > 12:
            raise ValueError("当前作品集大于 12 张，请用“仅作品集重排”试排一个短系列。")
        why = {k: "沿用当前作品位置" for k in ids}
    else:
        ids, why = choose(candidates, trial, count)
    return dict(ids=ids, why=why, rule=trial["study"], scores=ranked(candidates, trial))


def validate_lineup(state, trial, ids):
    if not ids:
        raise ValueError("请先选入照片")
    if len(set(ids)) != len(ids) or any(k not in trial["scores"] for k in ids):
        raise ValueError("试排有重复或已移出范围的照片，请重新试排")
    validate_locks(trial["scores"], state)
    for k in state["locks"]:
        if k not in ids or ids.index(k) != state["order"].index(k):
            raise ValueError("锁定的位置不一致，请重新试排")
    if any(not eligible(state, k) for k in ids):
        raise ValueError("试排包含暂缓或排除的照片，请先调整标记")


def restore_lineup(state, trial, ids):
    """Restore one complete snapshot. No intermediate duplicate positions."""
    validate_lineup(state, trial, ids)
    auto = trial["ids"]
    changed = {i for i, k in enumerate(ids) if i >= len(auto) or auto[i] != k}
    why = {
        k: f"手工对照选入 · {trial['scores'][k]['total']} 分" if i in changed else trial["why"][k]
        for i, k in enumerate(ids)
    }
    trial.update(ids=list(ids), why=why)
    return changed


def adopt(state, trial):
    ids = trial["ids"]
    validate_lineup(state, trial, ids)
    state.update(study=dict(trial["rule"]), order=list(ids), why=dict(trial["why"]))


def apply_tone(state, ids, key, amount, overwrite=False):
    recipe = study_recipe(key, amount)
    changed = 0
    for k in ids:
        if k not in state["order"]:
            continue
        e = state["edits"].get(k, {})
        if e.get("return") or (e.get("recipe") and not overwrite):
            continue
        state["edits"].setdefault(k, {})["recipe"] = deepcopy(recipe)
        changed += 1
    return changed


def review(photos, state, key, ids):
    lesson = LESSONS[key]
    notes = []
    if not ids:
        return ["导入一组照片开始练习。"]
    unknown = 0
    seen = set()
    for i, k in enumerate(ids):
        f = photos[k]["f"]
        actual, _ = shot(state, k)
        name, goal = role(lesson, i, len(ids))
        if actual == "待核对":
            unknown += 1
        elif actual != goal:
            notes.append(f"{i + 1:02} · {name}建议{goal}，目前为{actual}。可调换位置或保留有意的反差。")
        near = photos[k].get("near") or k
        if near in seen or any(similar(f, photos[prev]["f"]) for prev in ids[:i]):
            notes.append(f"{i + 1:02} · 与前面照片相似，比较动作或姿态差异再决定。")
        seen.add(near)
        if f["clip"] > 0.08:
            notes.append(f"{i + 1:02} · 原图预览有 {f['clip']:.0%} 接近纯黑或纯白，请检查关键细节。")
    if unknown:
        notes.insert(0, f"{unknown} 张未判定景别。点击照片手工标注，或在智能选片中授权 AI 复核。")
    if len(ids) < 3:
        notes.append("建议补拍一张环境和一张细节，试着组成短系列。")
    if not unknown:
        available = {shot(state, k)[0] for k in ids}
        for size in SHOTS:
            if size not in available and size[0] in lesson.sequence:
                notes.append("当前没有" + size + "，可按拍摄任务补足。")
    if not notes:
        notes.append("景别与计划一致。试着拿掉一张，检查故事是否仍然成立。")
    return notes


def worksheet(photos, state, key, ids):
    lesson = LESSONS[key]
    text = [f"# {lesson.title} · 拍摄练习", lesson.work, lesson.observation, "## 现场任务"]
    text.extend("- [ ] " + line for line in lesson.shoot)
    text.append("## 试排与复盘")
    for i, k in enumerate(ids):
        title, goal = role(lesson, i, len(ids))
        actual, source = shot(state, k)
        text.append(f"- {i + 1:02} {title} · 目标{goal} · {source}{actual}")
    text.extend(review(photos, state, key, ids))
    text.extend(
        [lesson.question, "## 下一篇选题", lesson.topic, "本表为 Vemo 教学解读，数值与顺序由软件设计。"]
    )
    return "\n\n".join(text)


def is_lesson_draft(draft):
    # Exercise drafts from 2.1 only have the localized kind.
    return bool(draft.get("study_key")) or draft.get("kind", "").startswith("练习 · ")


def lesson_limit(platform):
    return min(10, limits()["instagram_images"]) if platform == IG else 10


def validate_lesson_photos(state, platform, ids):
    maximum = lesson_limit(platform)
    if platform not in (IG, RED) or not 1 <= len(ids) <= maximum:
        raise ValueError(f"请选取 1 至 {maximum} 张作品")
    if len(ids) != len(set(ids)) or not set(ids) <= set(state["order"]):
        raise ValueError("请从当前作品集中选择不重复的照片")
    if any(not eligible(state, k) for k in ids):
        raise ValueError("请先移除排除或暂缓的作品")


def lesson_draft(state, platform, body, signature, account="", *, ids=None):
    lesson = active(state)
    if not lesson:
        raise ValueError("请先启用练习")
    ids = list(state["order"] if ids is None else ids)
    validate_lesson_photos(state, platform, ids)
    if not body.strip():
        raise ValueError("请写下你亲自观察到的变化")
    fields = captions(platform, state["theme"], state["brand"], len(ids))
    if platform == IG:
        fields.update(首句=state["theme"] + " · " + lesson.title, 故事=body.strip(), 结尾=lesson.topic)
    else:
        fields.update(
            标题=lesson.topic,
            封面文字=lesson.title,
            开头="本次摄影练习 · " + lesson.title,
            正文=body.strip(),
            结尾="你会怎样选片？",
        )
    return dict(
        id=uid(),
        platform=platform,
        account=account,
        kind="练习 · " + lesson.title,
        study_key=state["study"]["key"],
        fields=fields,
        locks=["故事" if platform == IG else "正文"],
        ids=ids,
        ratio=0.8,
        anchor=0.5,
        reminder=date.today().isoformat(),
        versions=[signature(k) for k in ids],
        variant="原版",
        cover={},
        layout="photo",
        angle="中文" if platform == IG else "拍摄经验",
    )


def alternatives(photos, state, trial, index, limit=2):
    """Prefer the same burst, then the same scene. Never silently reuse another slot."""
    ids = trial["ids"]
    key = ids[index]
    if key in state["locks"]:
        return []

    def cluster(k):
        return photos[k].get("near") or k

    def group(k):
        return state["edits"].get(k, {}).get("group") or photos[k]["scene"]

    lesson = LESSONS[trial["rule"]["key"]]
    expected = role(lesson, index, len(ids))[1]
    pool = []
    for k in trial["scores"]:
        if k in ids or not eligible(state, k):
            continue
        matched = cluster(k) == cluster(key)
        if not matched and group(k) != group(key):
            continue
        priority = (matched, shot(state, k)[0] == expected, trial["scores"][k]["total"])
        pool.append((priority, k, "相似或连拍" if matched else "同场景"))
    pool.sort(reverse=True, key=lambda item: item[0])
    return [(k, label) for _, k, label in pool[:limit]]


def substitute(state, trial, index, k):
    ids = trial["ids"]
    old = ids[index]
    if old in state["locks"] or k in ids or k not in trial["scores"] or not eligible(state, k):
        raise ValueError("该候补不在可用范围或原位置已锁定")
    trial["ids"][index] = k
    trial["why"].pop(old, None)
    trial["why"][k] = "手工对照选入 · " + str(trial["scores"][k]["total"]) + " 分"
