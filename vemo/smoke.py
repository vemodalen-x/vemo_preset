"""Run the packaged runtime without opening an account or the user's library."""

import os
import tempfile
from pathlib import Path

from PySide6.QtCore import QSettings
from PySide6.QtWidgets import QApplication

from .ballot_ui import BlindReview
from .blind import Ballot, make_deck
from .creator import activate, make_batch
from .example import sample
from .images import read
from .output import RED, export
from .store import Library
from .taste import SIDES, detector
from .ui import STYLE, Main


def run():
    app = QApplication([])
    app.setStyleSheet(STYLE)
    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder)
        db = Library(root / "test")
        pid = next(iter(db.projects()))
        if db.scan(pid, sample(root / "素材"))[0] != 30:
            raise RuntimeError("import")
        window = Main(root / "test", QSettings(str(root / "options.ini"), QSettings.IniFormat))
        window.show()
        window.pick(9)
        window.pool.waitForDone()
        app.processEvents()
        if window.grab().isNull() or window.wall.count() != 9:
            raise RuntimeError("render")
        ids = window.s["order"]
        window.s["edits"] = {k: {"rights": True} for k in ids}
        dest, files = export(root, window.photos, window.s, ids)
        if not (dest / "index.html").exists() or len(files) != 9:
            raise RuntimeError("export")
        detector()
        trial = dict(series="测试", scene="日常", images=dict(zip(SIDES, files[:3])))
        deck = make_deck(root, [trial])
        review = BlindReview(None, Ballot(deck))
        review.show()
        app.processEvents()
        review.vote("B")
        if not Ballot(deck).complete or not review.results.isEnabled():
            raise RuntimeError("blind review")
        review.close()
        drafts = make_batch(
            window.s, window.photos, window.scores, RED, "2026-01-01", 2, window.edit_signature
        )
        if len(drafts) < 5:
            raise RuntimeError("creator")
        for draft in drafts:
            activate(window.s, draft)
        window.go(9)
        if not window.trial or len(window.trial["ids"]) != 6:
            raise RuntimeError("study preview")
        for page in (6, 7, 8, 4, 5):
            window.go(page)
            app.processEvents()
            if window.grab().isNull():
                raise RuntimeError("creator page")
        if os.getenv("VEMO_RAW_DIR"):
            for raw in ("RAW_CANON_40D_SRAW_V103.CR2", "iss030e122639.NEF"):
                if read(Path(os.environ["VEMO_RAW_DIR"]) / raw).width < 1900:
                    raise RuntimeError(raw)
        window.close()
