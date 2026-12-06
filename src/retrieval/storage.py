from contextlib import contextmanager
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import sqlite3
from uuid import uuid4

import numpy as np
from .config import IndexConfig, digest
from .ingestion import Block, DocumentText, Passage, chunk, filename, parse

SCHEMA = """
CREATE TABLE IF NOT EXISTS kb(id TEXT PRIMARY KEY,name TEXT UNIQUE NOT NULL,version INT NOT NULL DEFAULT 0,config TEXT NOT NULL,signature TEXT NOT NULL DEFAULT '');
CREATE TABLE IF NOT EXISTS docs(kb TEXT NOT NULL REFERENCES kb(id),id TEXT NOT NULL,name TEXT NOT NULL,format TEXT NOT NULL,bytes INT NOT NULL,uploaded TEXT NOT NULL,pages INT,status TEXT NOT NULL,error TEXT,source TEXT NOT NULL,blocks TEXT NOT NULL,PRIMARY KEY(kb,id));
CREATE TABLE IF NOT EXISTS vectors(key TEXT PRIMARY KEY,dim INT NOT NULL,checksum TEXT NOT NULL,data BLOB NOT NULL);
CREATE TABLE IF NOT EXISTS chunks(kb TEXT NOT NULL,doc TEXT NOT NULL,id TEXT NOT NULL,payload TEXT NOT NULL,vector_key TEXT NOT NULL REFERENCES vectors(key),PRIMARY KEY(kb,id),FOREIGN KEY(kb,doc) REFERENCES docs(kb,id) ON DELETE CASCADE);
CREATE INDEX IF NOT EXISTS doc_chunks ON chunks(kb,doc);
CREATE INDEX IF NOT EXISTS vector_refs ON chunks(vector_key);
"""


@dataclass
class Snapshot:
    kb: str
    name: str
    version: int
    signature: str
    config: dict
    passages: list
    vectors: np.ndarray


def vector(row):
    if (
        row is None
        or row["data"] is None
        or len(row["data"]) != 4 * row["dim"]
        or digest(row["data"]) != row["checksum"]
    ):
        raise ValueError("Missing or damaged embedding. Rebuild the index.")
    value = np.frombuffer(row["data"], dtype="<f4")
    if not np.isfinite(value).all() or abs(np.linalg.norm(value) - 1) > 0.001:
        raise ValueError("Invalid embedding. Rebuild the index.")
    return value


class KnowledgeBase:
    def __init__(self, path=None):
        self.path = (
            Path(path)
            if path
            else Path(os.environ.get("RIGOR_DATA", Path.home() / ".rigor-ai"))
            / "knowledge.sqlite3"
        )
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.cached = None
        with self.connect(init=True) as db:
            db.execute("PRAGMA journal_mode=WAL")
            db.executescript(SCHEMA)

    @contextmanager
    def connect(self, write=False, init=False):
        db = sqlite3.connect(self.path, timeout=30)
        db.row_factory = sqlite3.Row
        try:
            db.execute("PRAGMA foreign_keys=ON")
            if not init:
                db.execute("BEGIN IMMEDIATE" if write else "BEGIN")
            yield db
            db.commit()
        except sqlite3.DatabaseError as exc:
            raise ValueError(
                f"Knowledge-base storage error: {exc}. Check disk access or restore a backup."
            ) from exc
        finally:
            db.close()

    def create(self, name, cfg=None):
        name = name.strip()
        if not 1 <= len(name) <= 100:
            raise ValueError("Use a knowledge-base name of 1–100 characters.")
        with self.connect(True) as db:
            if db.execute("SELECT 1 FROM kb WHERE name=?", (name,)).fetchone():
                raise ValueError("This name already exists.")
            kb = uuid4().hex
            db.execute(
                "INSERT INTO kb(id,name,config) VALUES(?,?,?)",
                (kb, name, json.dumps(asdict(cfg or IndexConfig()))),
            )
        return kb

    def bases(self):
        with self.connect() as db:
            return [dict(r) for r in db.execute("SELECT * FROM kb ORDER BY name")]

    def documents(self, kb):
        with self.connect() as db:
            return [
                dict(r)
                for r in db.execute(
                    """SELECT d.id,d.name,d.format,d.bytes,d.uploaded,d.pages,d.status,d.error,count(c.id) chunks FROM docs d LEFT JOIN chunks c ON c.kb=d.kb AND c.doc=d.id WHERE d.kb=? GROUP BY d.id ORDER BY d.uploaded,d.name""",
                    (kb,),
                )
            ]

    @staticmethod
    def _base(db, kb):
        row = db.execute("SELECT * FROM kb WHERE id=?", (kb,)).fetchone()
        if row is None:
            raise ValueError("Select an existing knowledge base.")
        return row

    @staticmethod
    def _collect(db):
        db.execute(
            "DELETE FROM vectors WHERE NOT EXISTS(SELECT 1 FROM chunks WHERE vector_key=vectors.key)"
        )

    def remove(self, kb, doc):
        with self.connect(True) as db:
            if db.execute("DELETE FROM docs WHERE kb=? AND id=?", (kb, doc)).rowcount:
                self._collect(db)
                db.execute("UPDATE kb SET version=version+1 WHERE id=?", (kb,))

    def _index(self, db, kb, parts, models, cfg, progress):
        pending = {}
        for p in parts:
            if p.embedding_key not in pending:
                try:
                    vector(
                        db.execute(
                            "SELECT * FROM vectors WHERE key=?", (p.embedding_key,)
                        ).fetchone()
                    )
                except ValueError:
                    pending[p.embedding_key] = p.text
        keys = list(pending)
        for i in range(0, len(keys), cfg.batch):
            batch = keys[i : i + cfg.batch]
            vals = models.encode([pending[k] for k in batch], batch_size=cfg.batch)
            for key, v in zip(batch, vals, strict=True):
                data = np.asarray(v, dtype="<f4").tobytes()
                db.execute(
                    """INSERT INTO vectors VALUES(?,?,?,?) ON CONFLICT(key) DO UPDATE SET dim=excluded.dim,checksum=excluded.checksum,data=excluded.data""",
                    (key, len(v), digest(data), data),
                )
            if progress:
                progress(min(i + cfg.batch, len(keys)), len(keys))
        db.executemany(
            "INSERT INTO chunks VALUES(?,?,?,?,?)",
            [
                (
                    kb,
                    p.doc_id,
                    p.id,
                    json.dumps(asdict(p), separators=(",", ":")),
                    p.embedding_key,
                )
                for p in parts
            ],
        )

    def add(self, kb, name, data, models, progress=None):
        name = filename(name)
        doc = digest(data)
        with self.connect(True) as db:
            base = self._base(db, kb)
            cfg = IndexConfig(**json.loads(base["config"]))
            sig = cfg.signature(models)
            if base["signature"] and sig != base["signature"]:
                raise ValueError("Incompatible index. Rebuild before adding documents.")
            existing = db.execute(
                "SELECT status,error FROM docs WHERE kb=? AND id=?", (kb, doc)
            ).fetchone()
            if existing:
                return (
                    doc,
                    "duplicate" if existing["status"] == "indexed" else "failed",
                    existing["error"],
                )
            error = None
            parsed = DocumentText("", [], None)
            parts = []
            try:
                parsed = parse(name, data, cfg.max_mb * 1024**2)
                parts = chunk(parsed, doc, name, cfg, models)
            except ValueError as exc:
                error = str(exc)
            status = "failed" if error else "indexed"
            db.execute(
                "INSERT INTO docs VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                (
                    kb,
                    doc,
                    name,
                    Path(name).suffix.lower(),
                    len(data),
                    datetime.now(timezone.utc).isoformat(),
                    parsed.pages,
                    status,
                    error,
                    parsed.source,
                    json.dumps([asdict(b) for b in parsed.blocks]),
                ),
            )
            self._index(db, kb, parts, models, cfg, progress)
            db.execute(
                "UPDATE kb SET version=version+1,signature=? WHERE id=?",
                (sig if parts else base["signature"], kb),
            )
        return doc, status, error

    def rebuild(self, kb, cfg, models, progress=None):
        with self.connect(True) as db:
            self._base(db, kb)
            db.execute("DELETE FROM chunks WHERE kb=?", (kb,))
            for row in db.execute(
                "SELECT * FROM docs WHERE kb=? AND status='indexed' ORDER BY id", (kb,)
            ):
                parsed = DocumentText(
                    row["source"],
                    [Block(**b) for b in json.loads(row["blocks"])],
                    row["pages"],
                )
                self._index(
                    db,
                    kb,
                    chunk(parsed, row["id"], row["name"], cfg, models),
                    models,
                    cfg,
                    progress,
                )
            self._collect(db)
            db.execute(
                "UPDATE kb SET config=?,signature=?,version=version+1 WHERE id=?",
                (json.dumps(asdict(cfg)), cfg.signature(models), kb),
            )
        self.cached = None

    def snapshot(self, kb, models):
        with self.connect() as db:
            base = self._base(db, kb)
            cfg = IndexConfig(**json.loads(base["config"]))
            sig = cfg.signature(models)
            if base["signature"] and base["signature"] != sig:
                raise ValueError("Index and active model differ. Rebuild the index.")
            if self.cached and (
                self.cached.kb,
                self.cached.version,
                self.cached.signature,
            ) == (kb, base["version"], sig):
                return self.cached
            parts = []
            vectors = []
            for row in db.execute(
                """SELECT c.*,v.dim,v.data,v.checksum FROM chunks c LEFT JOIN vectors v ON c.vector_key=v.key WHERE c.kb=? ORDER BY c.id""",
                (kb,),
            ):
                try:
                    p = Passage(**json.loads(row["payload"]))
                    if (
                        p.id != row["id"]
                        or p.doc_id != row["doc"]
                        or digest(p.text) != p.content_hash
                        or p.embedding_key != row["vector_key"]
                    ):
                        raise ValueError("Damaged passage.")
                    vectors.append(vector(row))
                    parts.append(p)
                except (ValueError, TypeError, KeyError) as exc:
                    raise ValueError(
                        "Damaged index. Rebuild from stored documents."
                    ) from exc
            self.cached = Snapshot(
                kb,
                base["name"],
                base["version"],
                sig,
                asdict(cfg),
                parts,
                np.stack(vectors) if vectors else np.empty((0, 0)),
            )
            return self.cached
