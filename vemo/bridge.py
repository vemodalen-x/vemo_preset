"""Lightroom queue. Never accept output paths from a receipt."""

import json
import re
import time
from pathlib import Path

from PIL import Image

from .util import atomic, check_cancel, digest, encoded, fingerprint, uid, version_copy

LIMITS = {
    "Exposure2012": (-5, 5),
    "Contrast2012": (-100, 100),
    "Highlights2012": (-100, 100),
    "Shadows2012": (-100, 100),
    "Saturation": (-100, 100),
    "Vibrance": (-100, 100),
    "GrainAmount": (0, 100),
    "PostCropVignetteAmount": (-100, 100),
    "SplitToningShadowHue": (0, 360),
    "SplitToningShadowSaturation": (0, 100),
    "SplitToningHighlightHue": (0, 360),
    "SplitToningHighlightSaturation": (0, 100),
}


class Bridge:
    def __init__(self, root):
        if not str(root).strip():
            raise ValueError("请选择有效的 Lightroom 任务目录")
        self.root = Path(root).resolve()
        for d in ["inbox", "work", "done", "out", "cancel", "archive"]:
            (self.root / d).mkdir(parents=True, exist_ok=True)

    def connection(self):
        p = self.root / "connection.json"
        if not p.exists():
            raise ValueError("请在 Lightroom 的增效工具菜单运行「检测连接」，并选择同一任务目录")
        info = json.loads(p.read_bytes())
        if info["protocol"] != 1 or not info["catalog"]:
            raise ValueError("插件协议不兼容")
        return info

    def enqueue(self, path, photo, params, recipe, operation="trial", rating=0, pick=0, trial_id=None):
        path = Path(path).resolve(strict=True)
        if operation not in {"trial", "apply"} or any(
            k not in LIMITS or not LIMITS[k][0] <= v <= LIMITS[k][1] for k, v in params.items()
        ):
            raise ValueError("不支持的操作或参数")
        if fingerprint(path) != photo:
            raise ValueError("源文件已改变，请重新导入")
        catalog = self.connection()["catalog"]
        if operation == "apply":
            trial = self.details(trial_id)
            if (
                self.status(trial_id)["status"] != "ok"
                or trial["operation"] != "trial"
                or trial["catalog"] != catalog
                or trial["recipe"] != recipe
            ):
                raise ValueError("同一配方的试片尚未回传")
        task = dict(
            protocol=1,
            catalog=catalog,
            operation=operation,
            photo=photo,
            path=str(path),
            settings=params,
            recipe=recipe,
            rating=rating,
            pick=pick,
        )
        key = digest(task)
        # Reuse in-flight and completed tasks, allow retry only on known failure.
        for f in self.root.joinpath("archive").glob("*.json"):
            old = json.loads(f.read_bytes())
            if old["key"] == key and self.summary(old["id"]) not in ("failed", "cancelled"):
                return old["id"]
        job = uid()
        task.update(
            id=job,
            key=key,
            created=int(time.time()),
            expires=int(time.time()) + 86400,
            output=job + ".jpg",
            sourceBytes=path.stat().st_size,
        )
        data = encoded(task)
        atomic(self.root / "archive" / (job + ".json"), data)
        atomic(self.root / "inbox" / (job + ".json"), data)
        return job

    def details(self, job):
        if not job or not re.fullmatch("[0-9a-f]{32}", job):
            raise ValueError("任务编号无效")
        return json.loads((self.root / "archive" / (job + ".json")).read_bytes())

    def _receipt(self, job, task):
        path = self.root / "done" / (job + ".json")
        if path.exists():
            result = json.loads(path.read_bytes())
            if any(result.get(k) != task[k] for k in ("protocol", "id", "photo", "recipe", "catalog")):
                raise ValueError("回执与任务不符")
            result.pop("file", None)
            return result
        if (self.root / "work" / path.name).exists():
            return {"status": "processing" if time.time() < task["expires"] else "unknown"}
        if (self.root / "cancel" / job).exists() or time.time() > task["expires"]:
            return {"status": "cancelled"}
        return {"status": "queued"}

    def summary(self, job):
        """Queue list only. Never expose a file until the full check passes."""
        return self._receipt(job, self.details(job))["status"]

    def status(self, job):
        task = self.details(job)
        result = self._receipt(job, task)
        if result["status"] != "ok":
            return result
        original = Path(task["path"])
        if not original.is_file() or fingerprint(original) != task["photo"]:
            raise ValueError("原片已移动或改变，不能采用旧回传。请重新扫描并试片。")
        output = self.root / "out" / (job + ".jpg")
        if output.resolve() != output:
            raise ValueError("输出位置无效")
        with Image.open(output) as im:
            if im.format != "JPEG":
                raise ValueError("回传格式错误")
            im.verify()
        result.update(file=str(output), sha256=fingerprint(output))
        return result

    def copy_return(self, job, photo, recipe, preview_hash, versions, cancel=None):
        """Re-check after user approval. Store only the exact bytes reviewed."""
        result = self.status(job)
        if result["status"] != "ok" or result["photo"] != photo or result["recipe"] != recipe:
            raise ValueError("原片或配方与回传任务不符，请重新试片")
        if result["sha256"] != preview_hash:
            raise ValueError("预览后回传文件已变化，请重新核对")
        with version_copy(result["file"], versions, ".jpg") as dest:
            if fingerprint(dest) != preview_hash:
                raise ValueError("回传复制期间文件已变化，请重新核对")
            check_cancel(cancel)
            return str(dest), dict(task=job, photo=photo, recipe=recipe, sha256=preview_hash)

    def cancel(self, job):
        if self.summary(job) != "queued":
            raise ValueError("任务已领取，请在 Lightroom 中核实")
        atomic(self.root / "cancel" / job, b"cancel")
