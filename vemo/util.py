import hashlib
import json
import os
import shutil
import uuid
from contextlib import contextmanager
from pathlib import Path


def encoded(data):
    return json.dumps(
        data, ensure_ascii=False, sort_keys=True, allow_nan=False, separators=(",", ":")
    ).encode()


def digest(data):
    return hashlib.sha256(encoded(data)).hexdigest()


def fingerprint(path):
    with open(path, "rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def uid():
    return uuid.uuid4().hex


@contextmanager
def version_copy(source, versions, suffix):
    """Validate the private copy, leaving the external editor's file untouched."""
    dest = Path(versions) / (uid() + suffix)
    stream = dest.open("xb")
    try:
        with stream, open(source, "rb") as src:
            shutil.copyfileobj(src, stream)
        yield dest
    except BaseException:
        dest.unlink(missing_ok=True)
        raise


def atomic(path, data):
    path = Path(path)
    temp = path.with_name(uid() + ".tmp")
    try:
        with temp.open("xb") as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        temp.replace(path)
    finally:
        temp.unlink(missing_ok=True)


def check_cancel(cancel):
    if cancel and cancel():
        raise InterruptedError("已停止，已完成的结果仍保留")
