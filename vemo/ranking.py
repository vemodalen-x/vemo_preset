import math

from .images import distance, similar
from .studies import active, shot, study_fit
from .studies import role as study_role

WEIGHTS = {
    "个人作品集": [20, 25, 25, 20, 10],
    "人像约拍获客": [25, 20, 20, 15, 20],
    "旅行记录": [10, 20, 40, 15, 15],
    "Instagram 轮播": [15, 20, 25, 20, 20],
    "小红书封面": [15, 25, 10, 15, 35],
}
DIMS = ["技术质量", "构图与主体", "情绪与叙事", "风格匹配", "用途适配"]
TARGETS = {
    "复古港风": ([116, 95, 91], 94),
    "小清新": ([180, 192, 182], 55),
    "自然人像": ([161, 139, 128], 66),
}


def default_style(theme):
    name = next((k for k in TARGETS if k in theme), None)
    if not name:
        return []
    rgb, sat = TARGETS[name]
    return [dict(rgb=rgb, sat=sat, center=[0.5, 0.5], empty=0.3)]


def clip(v):
    return max(0, min(100, round(v)))


def score(f, purpose, refs=(), ai=None, weights=None, color=80, composition=40):
    ai = ai or {}
    style = None
    if refs and color + composition:
        style = max(
            clip(
                100
                - (
                    color * (distance(f, r) * 0.38 + abs(f["sat"] - r["sat"]) * 0.24)
                    + composition
                    * (150 * math.dist(f["center"], r["center"]) + 62 * abs(f["empty"] - r["empty"]))
                )
                / (color + composition)
            )
            for r in refs
        )
    fit = {
        "个人作品集": f["comp"] * 0.35 + f["tech"] * 0.65,
        "小红书封面": f["top"] * 52 + 48 * min(1, 0.8 / f["ratio"]),
        "人像约拍获客": ai.get("portrait"),
        "Instagram 轮播": 100 - 55 * abs(0.8 - f["ratio"]),
        "旅行记录": ai.get("story"),
    }[purpose]
    if ai.get("fit") is not None:
        fit = ai["fit"]
    vals = [f["tech"], f["comp"], ai.get("story"), style, None if fit is None else clip(fit)]
    weights = weights or WEIGHTS[purpose]
    if sum(weights) <= 0 or any(w < 0 for w in weights):
        raise ValueError("请至少为一项分配权重")
    available = sum(w for v, w in zip(vals, weights) if v is not None)
    total = sum(v * w for v, w in zip(vals, weights) if v is not None) / (available or 1)
    coverage = round(100 * available / sum(weights))
    reasons = [
        f"轮廓细节指数 {f['focus']:.1f}，技术分 {f['tech']}",
        f"上方留白约 {f['top']:.0%}"
        if purpose == "小红书封面"
        else f"画面纹理重心在横向 {f['center'][0]:.0%}，留白 {f['empty']:.0%}",
    ]
    if style is not None:
        reasons.append(f"参考相似度 {style} / 100")
    risk, tip = (
        ("亮部或暗部有剪切", "检查直方图与曝光")
        if f["clip"] > 0.08
        else (
            ("细节偏少，可能是刻意虚化", "放大确认主体")
            if f["focus"] < 4
            else ("自动构图只依据纹理", "查看大图确认主体与情绪")
        )
    )
    if ai.get("reason"):
        reasons.append("AI · " + ai["reason"])
    return dict(
        total=round(total, 1),
        coverage=coverage,
        review=coverage < 65,
        parts=vals,
        reasons=reasons,
        risk=risk,
        tip=tip,
    )


def ranked(photos, s, purpose=None):
    purpose = purpose or s["purpose"]
    refs = s["refs"] or default_style(s["theme"])
    fav = [
        p["f"]
        for k, p in photos.items()
        if s["edits"].get(k, {}).get("stars", 0) >= 4 or k in s.get("published", [])
    ]
    data = {}
    lesson = active(s)
    for k, p in photos.items():
        r = score(
            p["f"],
            purpose,
            refs,
            s["ai"].get(k, {}).get(purpose),
            s["weights"][purpose],
            s["color"],
            s["composition"],
        )
        if len(fav) >= 3 and s["personal"]:
            fit = sum(clip(100 - distance(p["f"], f) * 0.45) for f in fav) / len(fav)
            r["total"] = round((r["total"] * (100 - s["personal"]) + fit * s["personal"]) / 100, 1)
            r["reasons"].append(f"与 {len(fav)} 张偏好样片的色彩接近度 {fit:.0f}")
        if lesson:
            value, ratio, points = study_fit(lesson, p["f"])
            weight = min(60, max(0, s["study"].get("weight", 35))) * ratio
            if value is not None and weight:
                r["study"] = dict(score=value, base=r["total"], weight=weight, points=points)
                r["total"] = round(((100 - weight) * r["total"] + weight * value) / 100, 1)
                r["reasons"].append(f"练习 · {lesson.title} {value} 分，占 {weight:g}%")
                r["reasons"].append(
                    "观测值 / 练习目标  " + "  ".join(f"{name} {v}/{t}" for name, v, t, _ in points)
                )
                if ratio < 1:
                    r["review"] = True
                    r["reasons"].append("旧照片的结构数据不全，可在摄影研习室补测。")
        data[k] = r
    return dict(sorted(data.items(), key=lambda pair: -pair[1]["total"]))


def eligible(s, k):
    return s["edits"].get(k, {}).get("flag") not in ("排除", "暂缓")


def preferred_opener(s, candidates, purpose):
    """A preference is scoped to one use. It never overrides exclusions or locks."""
    key = s.get("openers", {}).get(purpose)
    if key in candidates and eligible(s, key):
        return key
    return None


def validate_locks(photos, s):
    for k in s["locks"]:
        if k not in photos or k not in s["order"]:
            raise ValueError("锁定照片不在候选范围，请先核对作品集。")
        if not eligible(s, k):
            raise ValueError("有锁位作品被标为排除或暂缓，请先在作品集中解锁或修改标记。")


def choose(photos, s, count=9):
    validate_locks(photos, s)
    rank = ranked(photos, s)
    locked = {i: k for i, k in enumerate(s["order"]) if k in photos and k in s["locks"]}
    if locked and max(locked) >= count:
        raise ValueError("数量太少，请先解锁末尾照片")
    order = [locked.get(i) for i in range(count)]
    reasons = {k: "保留你锁定的位置" for k in locked.values()}
    pool = [k for k in rank if k not in reasons and eligible(s, k)]

    lesson = active(s)
    size = min(count, len(pool) + len(locked))
    # The workshop has its own shot sequence. Regular portfolios use the
    # active purpose, including the opener, not a second platform's scores.
    if size and not order[0] and not lesson:
        opener = preferred_opener(s, pool, s["purpose"])
        if opener:
            order[0] = opener
            pool.remove(opener)
            reasons[opener] = f"手选首图 · {s['purpose']}"

    def scene(k):
        return s["edits"].get(k, {}).get("group") or photos[k]["scene"]

    for i in range(count):
        if order[i] or not pool:
            continue
        used = [k for k in order if k]
        seen = {scene(k) for k in used}
        prev = photos[order[i - 1]]["f"] if i and order[i - 1] else None
        role = ("封面", "环境", "主体", "细节", "过渡", "收尾")[min(5, round(i * 5 / max(size - 1, 1)))]

        if lesson:
            role, desired = study_role(lesson, i, size)

        def value(k):
            f = photos[k]["f"]
            edit = s["edits"].get(k, {})
            val = rank[k]["total"] + edit.get("stars", 0) * 2 + 10 * (edit.get("flag") == "保留")
            if lesson:
                seen_shot, _ = shot(s, k)
                if seen_shot != "待核对":
                    val += 18 if desired == seen_shot else -8
                # Prefer a complement to the previous shot in this exercise.
                if prev:
                    val += min(8, 32 * abs(prev["empty"] - f["empty"]))
            # Rotate scenes before returning to the same setup. For bursts, prefer a representative.
            if scene(k) not in seen:
                val += 24
            val -= 6 * sum(scene(u) == scene(k) for u in used)
            if i and order[i - 1] and scene(order[i - 1]) == scene(k):
                val -= 13
            if any((photos[k].get("near") or k) == (photos[u].get("near") or u) for u in used):
                val -= 60
            if any(similar(f, photos[j]["f"]) for j in used):
                val -= 65
            if prev:
                val += 12 * abs(prev["empty"] - f["empty"]) - 0.05 * distance(prev, f)
            if s["refs"]:
                ref = s["refs"][i % len(s["refs"])]
                expected = ref.get("ai", {}).get("shot")
                observed = shot(s, k)[0]
                if expected and expected != "不确定" and expected == observed:
                    val += s["rhythm"] * 0.16
                val -= (
                    s["rhythm"] * 0.01 * (0.12 * distance(f, ref) + 28 * abs(f["empty"] - ref["empty"]))
                )
            elif not lesson and role == "环境":
                val += 10 * (1 - f["empty"])
            elif not lesson and role == "细节":
                val += f["focus"]
            return val

        k = max(pool, key=value)
        pool.remove(k)
        order[i] = k
        reasons[k] = (
            role
            + " · "
            + ("补充新场景" if scene(k) not in seen else "延续场景与色调")
            + f" · {rank[k]['total']:.0f} 分"
        )
        if lesson:
            observed, origin = shot(s, k)
            details = origin + observed if origin else "景别待核对"
            reasons[k] += f" · 目标{desired}，{details}"
    if any(not k for k in order[: max(locked, default=0)]):
        raise ValueError("候选太少，无法保留锁位")
    return [k for k in order if k], reasons
