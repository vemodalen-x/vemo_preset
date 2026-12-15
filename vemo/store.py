import json
import shutil
import sqlite3
import time
from contextlib import contextmanager
from datetime import datetime
from io import BytesIO
from pathlib import Path

from .creator import initial_creator, stash
from .images import RAW, RAW_PREVIEW_VERSION, SUPPORTED, distance, features, metadata, read, similar
from .ranking import WEIGHTS
from .util import atomic, check_cancel, encoded, fingerprint, uid


def initial():
    return dict(
        study={},
        creator=initial_creator(),
        purpose="个人作品集",
        theme="复古港风",
        refs=[],
        reference="",
        url="",
        color=80,
        composition=40,
        rhythm=60,
        personal=0,
        weights={k: w[:] for k, w in WEIGHTS.items()},
        edits={},
        openers={},
        critique={},
        order=[],
        locks=[],
        why={},
        ai={},
        published=[],
        recipe={"name": "复古港风", "amount": 80, "protect": True},
        brand={},
        drafts={},
        leads=[],
        tasks={},
        custom={},
        cards={},
        pins=[],
    )


SCHEMA = """
CREATE TABLE IF NOT EXISTS assets(id TEXT PRIMARY KEY,path TEXT,meta TEXT,features TEXT,scene TEXT,near TEXT);
CREATE TABLE IF NOT EXISTS projects(id TEXT PRIMARY KEY,title TEXT,head INTEGER);
CREATE TABLE IF NOT EXISTS membership(project TEXT,photo TEXT,PRIMARY KEY(project,photo));
CREATE TABLE IF NOT EXISTS history(id INTEGER PRIMARY KEY,project TEXT,parent INTEGER,label TEXT,state TEXT,stamp TEXT);
CREATE TABLE IF NOT EXISTS cache(key TEXT PRIMARY KEY,data TEXT);
CREATE TABLE IF NOT EXISTS exports(id TEXT PRIMARY KEY,project TEXT,version INTEGER,path TEXT,stamp TEXT);
PRAGMA user_version=1;
"""


class Library:
    def __init__(self, root):
        self.root = Path(root).resolve()
        self.db = self.root / "studio.sqlite"
        self.thumbs = self.root / "thumbs"
        self.thumbs.mkdir(parents=True, exist_ok=True)
        (self.root / "versions").mkdir(exist_ok=True)
        with self.connection() as c:
            version = c.execute("PRAGMA user_version").fetchone()[0]
            if version > 1:
                raise ValueError("数据库需要新版工作台")
            if not version:
                c.executescript(SCHEMA)
        if not self.projects():
            self.new("我的第一组作品")

    @contextmanager
    def connection(self):
        con = sqlite3.connect(self.db, timeout=10)
        try:
            with con:
                yield con
        finally:
            con.close()

    def projects(self):
        with self.connection() as c:
            return dict(c.execute("SELECT id,title FROM projects ORDER BY rowid"))

    def new(self, title):
        pid = uid()
        with self.connection() as c:
            c.execute("INSERT INTO projects VALUES(?,?,0)", (pid, title))
        self.save(pid, initial(), "创建项目")
        return pid

    def save(self, pid, state, label):
        with self.connection() as c:
            head = c.execute("SELECT head FROM projects WHERE id=?", (pid,)).fetchone()[0]
            row = c.execute(
                "INSERT INTO history(project,parent,label,state,stamp) VALUES(?,?,?,?,datetime('now','localtime'))",
                (pid, head, label, json.dumps(state, ensure_ascii=False, allow_nan=False)),
            ).lastrowid
            c.execute("UPDATE projects SET head=? WHERE id=?", (row, pid))
        return row

    def history(self, pid):
        with self.connection() as c:
            return c.execute(
                "SELECT id,stamp,label FROM history WHERE project=? ORDER BY id DESC", (pid,)
            ).fetchall()

    def restore(self, pid, revision=None):
        with self.connection() as c:
            head = c.execute("SELECT head FROM projects WHERE id=?", (pid,)).fetchone()[0]
            if not revision:
                revision = c.execute("SELECT parent FROM history WHERE id=?", (head,)).fetchone()[0]
            if not revision:
                return False
            if not c.execute(
                "UPDATE projects SET head=? WHERE id=? AND EXISTS(SELECT 1 FROM history WHERE id=? AND project=?)",
                (revision, pid, revision, pid),
            ).rowcount:
                raise ValueError("找不到版本")
        return True

    def state(self, pid):
        with self.connection() as c:
            result = {
                **initial(),
                **json.loads(
                    c.execute(
                        "SELECT state FROM history JOIN projects ON projects.head=history.id WHERE projects.id=?",
                        (pid,),
                    ).fetchone()[0]
                ),
            }

        result["creator"] = {**initial_creator(), **result["creator"]}
        for platform, draft in result["drafts"].items():
            if not draft.get("id"):
                draft.update(platform=platform, id="legacy-" + platform)
                stash(result, platform)
        # A library can be moved or restored without its original absolute root.
        for edit in result["edits"].values():
            old = edit.get("return")
            if old:
                edit["return"] = str(self.root / "versions" / Path(old).name)
        studies = (study["card"] for study in result["creator"]["studies"])
        for source in [result, *result["cards"].values(), *studies]:
            ref = Path(source.get("reference", ""))
            if ref.parent.name == "versions" and (self.root / "versions" / ref.name).is_file():
                source["reference"] = str(self.root / "versions" / ref.name)
        return result

    def attach(self, pid, ids):
        with self.connection() as c:
            c.executemany("INSERT OR IGNORE INTO membership VALUES(?,?)", [(pid, k) for k in ids])

    def photos(self, pid):
        with self.connection() as c:
            result = {}
            for k, path, m, f, scene, near in c.execute(
                "SELECT a.* FROM assets a JOIN membership m ON m.photo=a.id WHERE m.project=? ORDER BY m.rowid",
                (pid,),
            ):
                result[k] = dict(
                    path=path,
                    meta=json.loads(m),
                    f=json.loads(f),
                    scene=scene,
                    near=near,
                    thumb=str(self.thumbs / (k + ".jpg")),
                )
            return result

    def scan(self, pid, folder, progress=lambda *a: None, cancel=None):
        folder = Path(folder).resolve(strict=True)
        if folder.is_relative_to(self.root):
            raise ValueError("不能扫描工作台缓存，请选择原片目录")
        paths = []
        for path in folder.rglob("*"):
            check_cancel(cancel)
            if (
                path.suffix.lower() in SUPPORTED
                and not path.is_symlink()
                and path.is_file()
                and not path.resolve().is_relative_to(self.root)
            ):
                paths.append(path)
        paths.sort(key=lambda p: (str(p.with_suffix("")).casefold(), p.suffix.lower() not in RAW))
        matched = {
            p.with_suffix("").as_posix().casefold(): p
            for p in paths
            if p.suffix.lower() in {".jpeg", ".jpg"}
        }
        paired = set()
        added = duplicates = 0
        errors = []
        photos = self.photos(pid)
        last = None
        for i, path in enumerate(paths):
            check_cancel(cancel)
            progress(i, len(paths), path.name)
            if path in paired:
                continue
            try:
                k = fingerprint(path)
                is_raw = path.suffix.lower() in RAW
                pair = matched.get(path.with_suffix("").as_posix().casefold()) if is_raw else None
                thumb = self.thumbs / (k + ".jpg")
                with self.connection() as c:
                    old = c.execute("SELECT path,meta,features FROM assets WHERE id=?", (k,)).fetchone()
                if old:
                    m = json.loads(old[1])
                    stale = is_raw and json.loads(old[2]).get("raw_preview") != RAW_PREVIEW_VERSION
                    # Keep IDs, project decisions and burst links when upgrading old previews.
                    refreshed = self._preview(path, thumb) if stale or not thumb.is_file() else None
                    source = old[0] if Path(old[0]).exists() else str(path)
                    new_pair = pair and m.get("配对") != str(pair)
                    if new_pair:
                        m["配对"] = str(pair)
                    if refreshed or source != old[0] or new_pair:
                        with self.connection() as c:
                            c.execute(
                                "UPDATE assets SET path=?,meta=?,features=COALESCE(?,features) WHERE id=?",
                                (
                                    source,
                                    json.dumps(m),
                                    json.dumps(refreshed) if refreshed else None,
                                    k,
                                ),
                            )
                        if refreshed and k in photos:
                            photos[k]["f"] = refreshed
                    if k in photos:
                        duplicates += 1
                    else:
                        self.attach(pid, [k])
                        added += 1
                    if pair:
                        paired.add(pair)
                    continue
                m = metadata(path)
                f = self._preview(path, thumb)
                if pair:
                    m["配对"] = str(pair)
                near = ""
                dt = m.get("时间", "")
                if dt:
                    try:
                        dt = datetime.strptime(dt, "%Y:%m:%d %H:%M:%S").timestamp()
                    except ValueError:
                        dt = None
                scene = (
                    path.parent.name
                    + " · "
                    + ("低光" if f["brightness"] < 90 else "明亮" if f["brightness"] > 165 else "柔光")
                )
                if last:
                    prev, stamp, last_id = last
                    if dt and stamp and abs(dt - stamp) <= 3 and distance(prev["f"], f) < 65:
                        near = prev["near"] or last_id
                        m["连拍"] = "是"
                    if (
                        distance(prev["f"], f) < 32
                        and (not dt or not stamp or abs(dt - stamp) < 600)
                        and Path(prev["path"]).parent == path.parent
                    ):
                        scene = prev["scene"]
                if not near:
                    near = next(
                        (p["near"] or j for j, p in reversed(photos.items()) if similar(p["f"], f)), ""
                    )
                with self.connection() as c:
                    c.execute(
                        "INSERT OR REPLACE INTO assets VALUES(?,?,?,?,?,?)",
                        (k, str(path), json.dumps(m), json.dumps(f), scene, near),
                    )
                    c.execute("INSERT OR IGNORE INTO membership VALUES(?,?)", (pid, k))
                photos[k] = dict(path=str(path), f=f, scene=scene, near=near)
                last = photos[k], dt, k
                if pair:
                    paired.add(pair)
                added += 1
            except Exception as e:
                errors.append(f"{path.name} · {type(e).__name__} {str(e)[:120]}")
        progress(len(paths), len(paths), "导入完成")
        return added, duplicates, len(paired), errors

    @staticmethod
    def _preview(path, thumb):
        im = read(path, 960)
        values = features(im)
        if path.suffix.lower() in RAW:
            values["raw_preview"] = RAW_PREVIEW_VERSION
        buffer = BytesIO()
        im.save(buffer, "JPEG", quality=92)
        atomic(thumb, buffer.getvalue())
        return values

    def measure_visuals(self, pid, progress=lambda *a: None, cancel=None):
        # Older libraries can gain the new metrics using only the local preview cache.
        todo = [(k, p) for k, p in self.photos(pid).items() if "visual" not in p["f"]]
        missing = 0
        for i, (k, p) in enumerate(todo):
            check_cancel(cancel)
            progress(i, len(todo), "测量照片结构")
            try:
                values = features(read(p["thumb"], 960))["visual"]
            except (OSError, ValueError):
                missing += 1
                continue
            with self.connection() as con:
                con.execute(
                    "UPDATE assets SET features=? WHERE id=?",
                    (json.dumps({**p["f"], "visual": values}), k),
                )
        return len(todo) - missing, missing

    def backup(self, destination):
        dest = Path(destination) / ("Vemo-backup-" + uid()[:8])
        if dest.resolve().is_relative_to(self.root):
            raise ValueError("请选择资料库以外的目录")
        dest.mkdir()
        with self.connection() as src:
            target = sqlite3.connect(dest / self.db.name)
            try:
                src.backup(target)
            finally:
                target.close()
        for d in ("thumbs", "versions"):
            shutil.copytree(
                self.root / d, dest / d, ignore=shutil.ignore_patterns("*.tmp", "*.partial")
            )
        (dest / "VemoBackup.txt").write_text("1", encoding="utf8")
        return dest

    def cache(self, key, value=None):
        with self.connection() as c:
            if value is not None:
                c.execute("INSERT OR REPLACE INTO cache VALUES(?,?)", (key, encoded(value)))
            row = c.execute("SELECT data FROM cache WHERE key=?", (key,)).fetchone()
            return json.loads(row[0]) if row else None

    def export_log(self, pid, folder):
        with self.connection() as c:
            c.execute(
                "INSERT INTO exports SELECT ?,id,head,?,? FROM projects WHERE id=?",
                (uid(), str(folder), time.time(), pid),
            )
