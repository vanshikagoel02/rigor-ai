import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from uuid import uuid4


def now():
    return datetime.now(timezone.utc).isoformat()


class Archive:
    """Separate additive database. Completed results and PDF bytes commit together."""

    def __init__(self, path):
        self.path = path
        with self.db() as db:
            db.execute("PRAGMA journal_mode=WAL")
            db.executescript("""
                CREATE TABLE IF NOT EXISTS jobs(id TEXT PRIMARY KEY, status TEXT NOT NULL, result TEXT, error TEXT);
                CREATE TABLE IF NOT EXISTS runs(id TEXT PRIMARY KEY, kind TEXT, query TEXT, created TEXT,
                    kb TEXT, revision INTEGER, decision TEXT, score REAL, seconds REAL, data TEXT, pdf BLOB);
            """)
            db.execute(
                "UPDATE jobs SET status='failed',error='Server restarted. Submit the operation again.' WHERE status IN ('queued','running')"
            )

    @contextmanager
    def db(self):
        db = sqlite3.connect(self.path, timeout=30)
        db.row_factory = sqlite3.Row
        try:
            with db:
                yield db
        finally:
            db.close()

    def save(self, kind, data, pdf, kb=None, revision=None):
        final = data["final"] if kind == "Correction" else data
        key = uuid4().hex
        with self.db() as db:
            db.execute(
                "INSERT INTO runs VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                (
                    key,
                    kind,
                    data["query"],
                    now(),
                    kb,
                    revision,
                    data["decision"],
                    final["score"],
                    data["times"]["Total"] if kind == "Correction" else data["seconds"],
                    json.dumps(data, allow_nan=False),
                    pdf,
                ),
            )
        return {"run_id": key}

    def runs(self):
        with self.db() as db:
            return [
                dict(r)
                for r in db.execute(
                    "SELECT id,kind,query,created,kb,revision,decision,score,seconds FROM runs ORDER BY created DESC"
                )
            ]

    def run(self, key):
        with self.db() as db:
            row = db.execute("SELECT * FROM runs WHERE id=?", (key,)).fetchone()
        if row is None:
            raise KeyError(key)
        return row
