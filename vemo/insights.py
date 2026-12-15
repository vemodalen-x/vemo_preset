"""Account-scoped post snapshots. Empty inputs are unknown, never zero."""

import csv
import io
import json
from collections import defaultdict
from datetime import date, timedelta
from statistics import median

from .output import IG, RED

WINDOWS = ("24", "72", "168")
DIMS = ("平台", "账号", "帖子", "发布日", "小时", "类型", "封面")
COUNTS = ("曝光", "阅读", "触达", "收藏", "分享", "主页访问", "新增关注", "咨询", "预约")
FIELDS = DIMS + COUNTS
RATIOS = {
    "点击率": ("阅读", "曝光"),
    "收藏率": ("收藏", "触达"),
    "分享率": ("分享", "触达"),
    "主页访问率": ("主页访问", "触达"),
    "关注转化率": ("新增关注", "主页访问"),
    "咨询率": ("咨询", "触达"),
    "预约率": ("预约", "咨询"),
}
GOALS = {"积累关注": "关注转化率", "吸引约拍": "咨询率", "提升收藏": "收藏率", "扩大传播": "分享率"}


def normalized(raw):
    row = {k: str(raw.get(k) or "").strip() if raw.get(k) != 0 else "0" for k in FIELDS}
    if not all(row[k] for k in DIMS[:-1]):
        raise ValueError("请填写平台、账号、帖子、发布日、小时与类型")
    if row["平台"] not in (IG, RED) or row["小时"] not in WINDOWS:
        raise ValueError("仅支持 Instagram、小红书与 24 / 72 / 168 小时")
    if any(len(row[k]) > 260 or "\n" in row[k] for k in DIMS):
        raise ValueError("维度字段过长或包含换行")
    published = date.fromisoformat(row["发布日"])
    if published > date.today():
        raise ValueError("发布日期不能在未来")
    row["发布日"] = published.isoformat()
    for k in COUNTS:
        if not row[k]:
            row[k] = None
        elif not row[k].isdecimal() or len(row[k]) > 12:
            raise ValueError(f"{k}应为非负整数或留空")
        else:
            row[k] = int(row[k])
    if all(row[k] is None for k in COUNTS):
        raise ValueError("至少填入一个实际指标")
    if row["咨询"] is not None and row["预约"] is not None and row["预约"] > row["咨询"]:
        raise ValueError("预约人数不能超过有效咨询人数")
    return row


def parse_csv(data):
    reader = csv.DictReader(io.StringIO(data.decode("utf-8-sig"), newline=""), strict=True)
    names = reader.fieldnames or []
    if not set(DIMS[:-1]).issubset(names) or len(names) != len(set(names)) or set(names) - set(FIELDS):
        raise ValueError("列名与模板不符，请使用工作台导出的 UTF-8 CSV 模板")
    records = {}
    for raw in reader:
        try:
            if None in raw:
                raise ValueError("数据列多于表头")
            r = normalized(raw)
            key = identity(r)
            if key in records and records[key] != r:
                raise ValueError("同一帖子同一时段存在冲突")
            records[key] = r
        except ValueError as exc:
            raise ValueError(f"第 {reader.line_num} 行 · {exc}") from exc
    if not records:
        raise ValueError("没有数据行")
    return list(records.values())


def identity(r):
    return r["平台"], r["账号"], r["帖子"], r["小时"]


class Insights:
    """Independent from project undo, included in SQLite backups."""

    def __init__(self, library):
        self.db = library
        with library.connection() as con:
            con.execute("""CREATE TABLE IF NOT EXISTS insights(
                platform TEXT, account TEXT, post TEXT, window TEXT, payload TEXT NOT NULL,
                PRIMARY KEY(platform,account,post,window))""")

    def ingest(self, rows):
        prepared = [normalized(r) for r in rows]
        with self.db.connection() as con:
            for r in prepared:
                key = identity(r)
                for (stored,) in con.execute(
                    "SELECT payload FROM insights WHERE platform=? AND account=? AND post=? AND window<>?",
                    key,
                ):
                    old = json.loads(stored)
                    if any(old[k] != r[k] for k in ("发布日", "类型", "封面")):
                        raise ValueError(f"{r['帖子']} 的发布日、类型或封面与其他时段不一致")
                con.execute(
                    "INSERT OR REPLACE INTO insights VALUES (?,?,?,?,?)",
                    (*key, json.dumps(r, ensure_ascii=False)),
                )

    def records(self):
        with self.db.connection() as con:
            return [
                json.loads(r[0])
                for r in con.execute("SELECT payload FROM insights ORDER BY rowid DESC")
            ]

    def delete(self, row):
        with self.db.connection() as con:
            con.execute(
                "DELETE FROM insights WHERE platform=? AND account=? AND post=? AND window=?",
                identity(row),
            )


def rate(row, metric):
    a, b = RATIOS[metric]
    return row[a] / row[b] if row[b] and row[a] is not None else None


def pct(value):
    return "—" if value is None else f"{value:.2%}"


def available(values):
    return [v for v in values if v is not None]


def aggregate(rows):
    result = {}
    for k in COUNTS:
        vals = available(r[k] for r in rows)
        result[k] = sum(vals) if vals else None
    for k, (a, b) in RATIOS.items():
        pairs = [r for r in rows if r[a] is not None and r[b]]
        result[k] = sum(r[a] for r in pairs) / sum(r[b] for r in pairs) if pairs else None
    return result


def groups(rows, metric, dimension="类型"):
    buckets = defaultdict(list)
    for r in rows:
        value = rate(r, metric)
        if value is not None and r[dimension]:
            buckets[r[dimension]].append(value)
    return sorted(
        [(name, len(values), median(values)) for name, values in buckets.items()], key=lambda a: -a[2]
    )


def breakdown(records, platform, account, hours, metric, days=30, today=None):
    today = today or date.today()
    start = today - timedelta(days=days - 1)
    rows = sorted(
        [
            r
            for r in records
            if (r["平台"], r["账号"], r["小时"]) == (platform, account, str(hours))
            and start <= date.fromisoformat(r["发布日"]) <= today
        ],
        key=lambda r: r["发布日"],
        reverse=True,
    )
    stats = aggregate(rows)
    summary = groups(rows, metric)
    trusted = [v for v in summary if v[1] >= 3]
    latest = next((r for r in rows if rate(r, metric) is not None), None)
    baseline = None
    if latest:
        prior = available(
            rate(r, metric)
            for r in rows
            if r["类型"] == latest["类型"] and r["发布日"] < latest["发布日"]
        )
        if len(prior) >= 3:
            baseline = median(prior[:10])
    text = "样本不足。先用同一主题分别做一次作品展示与一次教程，保持发布时间相近，记录同一时段的数据。"
    winner = None
    if len(trusted) >= 2 and trusted[0][2] > trusted[1][2]:
        winner, n, v = trusted[0]
        text = f"优先再试「{winner}」。{n} 篇的{metric}中位数为 {pct(v)}，高于「{trusted[1][0]}」的 {pct(trusted[1][2])}。下一篇仅改变封面，其他条件尽量保持一致。"
    elif len(trusted) >= 2:
        text = "两类内容的中位数相同。保持拍摄主题和发布时段相近，继续记录，暂不偏向任何栏目。"
    elif len(trusted):
        text = "暂无明确领先类型。继续积累另一类型至少 3 篇有效记录，再对比中位数。"
    if baseline is not None:
        text += f"\n最近「{latest['类型']}」{metric}为 {pct(rate(latest, metric))}，同类较早帖子的中位数为 {pct(baseline)}。"
    return dict(
        rows=rows,
        totals=stats,
        groups=summary,
        baseline=baseline,
        tip=text,
        winner=winner,
        metric=metric,
        platform=platform,
        account=account,
        hours=str(hours),
        days=days,
    )


def report_text(report):
    lines = [
        f"# {report['platform']} · {report['account']} · 近 {report['days']} 天",
        f"发布 {report['hours']} 小时后的累计快照，共 {len(report['rows'])} 篇。缺少的数据用 — 表示。",
        report["tip"],
        "## 指标",
    ]
    for k, v in report["totals"].items():
        lines.append(f"- {k}　" + (pct(v) if k in RATIOS else "—" if v is None else str(v)))
    lines.append("## 按内容类型比较 " + report["metric"])
    for name, n, v in report["groups"]:
        lines.append(f"- {name} · {n} 篇 · 中位数 {pct(v)}")
        by_cover = groups([r for r in report["rows"] if r["类型"] == name], report["metric"], "封面")
        for cover, n, v in by_cover:
            lines.append(f"  - 封面 {cover} · {n} 篇 · {pct(v)}")
    lines.append(
        "\n统计只描述已记录样本，不能推断平台推荐机制或因果关系。比率仅用分子、分母都已记录且分母大于零的帖子。"
    )
    return "\n\n".join(lines)
