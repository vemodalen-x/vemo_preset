"""Explicit one-to-one comparisons. A benchmark never adds another direction vote."""

from statistics import median

from .blind import BENCHMARK
from .taste import SIDES

PAIRS = "linked-comparisons-v1"


def _rows(ballot):
    return [(r["scene"], r["series"]) for r in ballot.frames]


def link_reviews(db, primary, benchmark, matches):
    """Attach measured common-area signatures using verified frame correspondences.

    Each match supplies the two zero-based indices and the three control signatures
    measured on the same area as the primary's stored signatures. Never zip decks.
    """
    if primary.benchmark or not benchmark.benchmark or primary.key == benchmark.key:
        raise ValueError("请选择互不相同的风格包和手修对照包")
    primary.report()
    reports = benchmark.report()
    a, b = _rows(primary), _rows(benchmark)
    used_a, used_b = set(), set()
    entries = []
    for i, j, tones in matches:
        if (
            type(i) is not int
            or type(j) is not int
            or not 0 <= i < len(a)
            or not 0 <= j < len(b)
            or a[i] != b[j]
        ):
            raise ValueError("两轮照片的序号、系列或场景不匹配")
        if i in used_a or j in used_b:
            raise ValueError("同一张照片不能重复配对")
        if not valid_tones(tones, BENCHMARK):
            raise ValueError("手修对照的色调数据无效")
        used_a.add(i)
        used_b.add(j)
        entries.append(dict(first=i, second=j, tones=tones, choice=reports[j]["style"]))
    if not entries:
        raise ValueError("没有可核对的同图记录")
    table = db.cache(PAIRS) or {}
    if any(x != primary.key and row["key"] == benchmark.key for x, row in table.items()):
        raise ValueError("该手修对照已经关联其他风格包")
    current = table.get(primary.key)
    if current and current["key"] != benchmark.key:
        raise ValueError("该风格包已有其他手修对照")
    table[primary.key] = dict(key=benchmark.key, entries=entries, frames=b)
    db.cache(PAIRS, table)


def valid_tones(tones, labels):
    return (
        isinstance(tones, dict)
        and set(tones) == set(labels)
        and all(_valid_vector(v) for v in tones.values())
    )


def _valid_vector(values):
    return (
        isinstance(values, list)
        and len(values) in (3, 6)
        and all(type(x) in (int, float) and -128 <= x <= 255 for x in values)
        and 0 <= values[0] <= values[1] <= values[2]
        and (len(values) == 3 or (values[3] >= 0 and max(values[4:]) <= 127))
    )


def is_linked(db, key):
    return bool(db and any(row["key"] == key for row in (db.cache(PAIRS) or {}).values()))


def update_benchmark(db, key, reports):
    """Revealing an explicitly linked deck again refreshes only its measured choices."""
    table = db.cache(PAIRS) or {}
    for link in table.values():
        if link["key"] == key:
            frames = [(r["scene"], r["series"]) for r in reports]
            if frames != [tuple(pair) for pair in link["frames"]]:
                raise ValueError("对照包的照片顺序或场景已变更，未更新偏好")
            for item in link["entries"]:
                item["choice"] = reports[item["second"]]["style"]
            db.cache(PAIRS, table)
            return


def combine(groups, links):
    """Skip passes, keep unmatched first-round votes and leave both stores unchanged."""
    votes = []
    for key, rows in groups.items():
        entries = {item["first"]: item for item in links.get(key, {}).get("entries", [])}
        for i, row in enumerate(rows):
            vote = dict(row)
            item = entries.get(i)
            if item and item["choice"] in BENCHMARK and row["style"] in SIDES:
                vote["control"] = item["choice"]
                picked = item["tones"][item["choice"]]
                vote["selected"] = list(picked)
                b, c = [item["tones"][s] for s in BENCHMARK if s != item["choice"]]
                vote["contrast"] = [x - (y + z) / 2 for x, y, z in zip(picked, b, c)]
                reference = row.get("tones", {}).get(row["style"])
                if reference:
                    vote["change"] = [x - y for x, y in zip(picked, reference)]
            votes.append(vote)
    return votes


def paired_targets(votes):
    """Ambient median and highlight, plus a face reference only with enough evidence."""
    measured = [v["selected"] for v in votes if v.get("selected")]
    if len(measured) < 3:
        return []
    targets = [median(v[i] for v in measured) for i in (1, 2)]
    faces = [v for v in measured if len(v) == 6]
    if len(faces) >= 3:
        targets.extend(median(v[i] for v in faces) for i in (3, 4, 5))
    return targets


def paired_shifts(votes, baseline):
    """Use a separate estimate for skin so brighter scenery need not brighten a face."""
    result = list(baseline)
    for i, bound in enumerate((6, 12, 8, 14, 4, 4)):
        # Common-crop light relative to the two alternatives. For face color and
        # brightness, correct the first-round preference using the same face.
        field = "contrast" if i < 3 else "change"
        values = [r[field][i] for r in votes if r.get("style") in SIDES and len(r.get(field, ())) > i]
        n = len(values)
        if n < 3:
            continue
        delta = max(-bound, min(bound, median(values)))
        weight = n / (n + 4)
        result[i] = round(baseline[i] * (1 - weight) + delta * weight, 2)
    return result
