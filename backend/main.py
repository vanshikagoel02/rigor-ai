import csv
import importlib.util
import json
import logging
import os
from concurrent.futures import ThreadPoolExecutor
from contextlib import asynccontextmanager
from dataclasses import asdict
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Literal
from uuid import uuid4

from fastapi import FastAPI, File, HTTPException, Request, UploadFile
from fastapi.responses import JSONResponse, Response
from pydantic import BaseModel, ConfigDict, Field
from starlette.middleware.trustedhost import TrustedHostMiddleware

from src.auditor import IntegrityAuditor
from src.config import load_policy
from src.correction.controller import correct, external_passages
from src.correction.demos import DEMOS, cases, load_case
from src.correction.provider import KnowledgeProvider
from src.correction.report import report_pdf
from src.correction.schemas import CorrectionConfig
from src.models import Models, ModelUnavailable
from src.report_generator import generate_pdf_report, report_json
from src.retrieval.config import METHODS, SearchConfig, IndexConfig
from src.retrieval.search import Retriever, source_evidence
from src.retrieval.storage import KnowledgeBase
from .store import Archive

ROOT = Path(__file__).resolve().parents[1]
RESULTS = ROOT / "evaluation/results"


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class Name(Input):
    name: str = Field(min_length=1, max_length=100)


class Experiment(Input):
    query: str = Field(min_length=1, max_length=1500)
    kb: str | None = None
    passages: list[str] = Field(default_factory=list, max_length=32)
    passage_ids: list[str] = Field(default_factory=list, max_length=16)
    revision: int | None = None
    method: Literal["BM25", "Dense", "Hybrid", "Hybrid + reranker"] = (
        "Hybrid + reranker"
    )
    top_k: int = Field(default=3, ge=1, le=16)
    tokens: int = Field(default=1200, ge=1, le=8192)
    iterations: int = Field(default=3, ge=1, le=8)
    calls: int = Field(default=8, ge=1, le=32)
    enabled: bool = True
    lexical: bool = False
    aspects: list[str] | None = Field(default=None, max_length=10)

    def search(self):
        return SearchConfig(
            strategy=self.method, top_k=self.top_k, context_tokens=self.tokens
        )

    def correction(self):
        return CorrectionConfig(
            iterations=self.iterations,
            calls=self.calls,
            enabled=self.enabled,
            tokens=self.tokens,
            chunks=max(5, self.top_k),
        )


class AuditPayload(BaseModel):
    model_config = ConfigDict(extra="allow")
    query: str
    mode: str
    decision: str
    score: float | None
    metrics: dict[str, float | None]
    chunks: list[dict]
    aspects: list[dict]
    conflicts: list[dict]


class CorrectionPayload(BaseModel):
    model_config = ConfigDict(extra="allow")
    session_id: str
    query: str
    decision: str
    stop: str
    initial: AuditPayload
    final: AuditPayload
    attempts: list[dict]
    conflicts: list[dict]


class Ticket(BaseModel):
    id: str


class Job(Ticket):
    status: Literal["queued", "running", "completed", "failed"]
    result: dict | None = None
    error: str | None = None


@asynccontextmanager
async def lifetime(app):
    global kb, archive, models, retriever, worker
    kb = KnowledgeBase()
    archive = Archive(kb.path.with_name("workspace.sqlite3"))
    models = Models()
    retriever = Retriever(kb, models)
    worker = ThreadPoolExecutor(max_workers=1, thread_name_prefix="rigor-engine")
    yield
    worker.shutdown(wait=True)


app = FastAPI(title="RIGOR-AI Research Workspace", version="4.0", lifespan=lifetime)
app.add_middleware(
    TrustedHostMiddleware, allowed_hosts=["localhost", "127.0.0.1", "testserver"]
)


@app.middleware("http")
async def local_requests(req: Request, next_call):
    if req.method not in ("GET", "HEAD", "OPTIONS") and req.headers.get(
        "origin"
    ) not in (
        None,
        "http://localhost:5173",
        "http://127.0.0.1:5173",
        "http://localhost:8000",
        "http://127.0.0.1:8000",
    ):
        return JSONResponse(
            {"detail": "Use the local research workspace."}, status_code=403
        )
    return await next_call(req)


@app.exception_handler(KeyError)
async def missing(req, exc):
    return JSONResponse({"detail": "Record not found."}, status_code=404)


@app.exception_handler(ValueError)
async def invalid(req, exc):
    return JSONResponse({"detail": str(exc)}, status_code=422)


def submit(fn):
    key = uuid4().hex
    with archive.db() as db:
        db.execute("BEGIN IMMEDIATE")
        if (
            db.execute(
                "SELECT COUNT(*) FROM jobs WHERE status IN ('queued','running')"
            ).fetchone()[0]
            >= 8
        ):
            raise HTTPException(429, "Engine queue is full.")
        db.execute("INSERT INTO jobs(id,status) VALUES(?,'queued')", (key,))

    def run():
        with archive.db() as db:
            db.execute("UPDATE jobs SET status='running' WHERE id=?", (key,))
        try:
            result = json.dumps(fn(), allow_nan=False)
            error = None
        except (ValueError, ModelUnavailable, KeyError) as exc:
            result = None
            error = str(exc)
        except Exception:
            logging.exception("Workspace operation failed")
            result = None
            error = "Operation failed. See the local server log."
        with archive.db() as db:
            db.execute(
                "UPDATE jobs SET status=?,result=?,error=? WHERE id=?",
                ("failed" if error else "completed", result, error, key),
            )

    worker.submit(run)
    return Ticket(id=key)


@app.get("/api/jobs/{key}", response_model=Job)
def job(key: str):
    with archive.db() as db:
        r = db.execute("SELECT * FROM jobs WHERE id=?", (key,)).fetchone()
    if not r:
        raise KeyError(key)
    return dict(r) | {"result": json.loads(r["result"]) if r["result"] else None}


@app.get("/api/health")
def health():
    return {
        "status": "Online",
        "version": app.version,
        "storage": "SQLite",
        "provider": os.getenv("RIGOR_PROVIDER", "CPUExecutionProvider"),
    }


@app.get("/api/config")
def config():
    return dict(
        policy=asdict(load_policy()),
        retrieval=asdict(SearchConfig()),
        correction=asdict(CorrectionConfig()),
        methods=METHODS,
    )


@app.get("/api/models/status")
def status():
    rows = []
    for role, s in models.manifest.items():
        folder = models.root / s["repo"] / s["revision"]
        rows.append(
            dict(
                role=role,
                name=s["repo"],
                revision=s["revision"],
                available=all(
                    (folder / f).is_file()
                    for f in ("model.onnx", "tokenizer.json", "config.json")
                ),
                loaded=role in models.graphs,
            )
        )
    return dict(
        models=rows, parser=importlib.util.find_spec("en_core_web_sm") is not None
    )


@app.get("/api/knowledge-bases")
def bases():
    with kb.connect() as db:
        return [
            dict(r)
            for r in db.execute(
                "SELECT kb.*,COUNT(d.id) documents,COUNT(CASE WHEN d.status='indexed' THEN 1 END) AS indexed_count FROM kb LEFT JOIN docs d ON d.kb=kb.id GROUP BY kb.id ORDER BY kb.name"
            )
        ]


def base(key):
    row = next((r for r in kb.bases() if r["id"] == key), None)
    if not row:
        raise KeyError(key)
    return row


@app.post("/api/knowledge-bases", status_code=201)
def create(body: Name):
    return {"id": kb.create(body.name)}


@app.get("/api/knowledge-bases/{key}")
def inspect_kb(key: str):
    return base(key)


@app.get("/api/knowledge-bases/{key}/documents")
def documents(key: str):
    base(key)
    return kb.documents(key)


@app.get("/api/knowledge-bases/{key}/documents/{doc}")
def document(key: str, doc: str):
    with kb.connect() as db:
        r = db.execute(
            "SELECT name,source,status,error FROM docs WHERE kb=? AND id=?", (key, doc)
        ).fetchone()
        if not r:
            raise KeyError(doc)
        parts = [
            json.loads(p[0])
            for p in db.execute(
                "SELECT payload FROM chunks WHERE kb=? AND doc=?", (key, doc)
            )
        ]
    return dict(r) | {"chunks": sorted(parts, key=lambda p: p["position"])}


@app.post(
    "/api/knowledge-bases/{key}/documents", response_model=Ticket, status_code=202
)
async def upload(key: str, files: list[UploadFile] = File(...)):
    b = base(key)
    limit = json.loads(b["config"])["max_mb"] * 1024**2
    if not 1 <= len(files) <= 10:
        raise HTTPException(422, "Select 1–10 documents.")
    items = []
    for f in files:
        name = f.filename or ""
        if Path(name).suffix.lower() not in {
            ".pdf",
            ".txt",
            ".md",
            ".markdown",
            ".docx",
        }:
            raise HTTPException(422, "Use PDF, DOCX, Markdown or TXT.")
        raw = await f.read(limit + 1)
        if not raw or len(raw) > limit:
            raise HTTPException(422, "Empty or oversized document.")
        items.append((name, raw))
    return submit(
        lambda: {
            "documents": [
                dict(
                    name=n,
                    **dict(zip(("id", "status", "error"), kb.add(key, n, r, models))),
                )
                for n, r in items
            ]
        }
    )


@app.post("/api/knowledge-bases/{key}/rebuild", response_model=Ticket, status_code=202)
def rebuild(key: str):
    cfg = IndexConfig(**json.loads(base(key)["config"]))

    def run():
        kb.rebuild(key, cfg, models)
        return {"rebuilt": True}

    return submit(run)


@app.delete(
    "/api/knowledge-bases/{key}/documents/{doc}", response_model=Ticket, status_code=202
)
def remove(key: str, doc: str):
    def run():
        kb.remove(key, doc)
        return {"deleted": True}

    return submit(run)


def search_data(e, method):
    from dataclasses import replace

    run, _ = retriever.search(e.kb, e.query, replace(e.search(), strategy=method))
    return asdict(run) | {"candidates": retriever.trace(run)}


@app.post("/api/retrieval/{action}", response_model=Ticket, status_code=202)
def retrieval(action: Literal["search", "compare"], e: Experiment):
    base(e.kb)
    return submit(
        lambda: {
            "runs": [
                search_data(e, m)
                for m in (METHODS if action == "compare" else [e.method])
            ]
        }
    )


def selected(provider, e):
    if not e.passage_ids:
        return None
    if not provider or provider.revision != e.revision:
        raise ValueError("The source collection changed. Run retrieval again.")
    if len(set(e.passage_ids)) != len(e.passage_ids) or any(
        i not in provider.parts for i in e.passage_ids
    ):
        raise ValueError("Invalid passage selection.")
    return [provider.source(provider.parts[i]) for i in e.passage_ids]


@app.post("/api/context")
async def context(file: UploadFile = File(...)):
    from src.retrieval.ingestion import parse

    raw = await file.read(8 * 1024**2 + 1)
    doc = parse(file.filename or "", raw, 8 * 1024**2)
    passages = [doc.source[b.start : b.end] for b in doc.blocks if not b.skip]
    if len(passages) > 32 or any(len(p) > 5000 for p in passages):
        raise ValueError(
            "Use a knowledge base to index documents exceeding the external passage limits."
        )
    return {"passages": passages}


def validate_source(e):
    if e.passage_ids and not e.kb:
        raise ValueError("Selected passages require a knowledge base.")
    if e.kb:
        base(e.kb)
    if bool(e.kb) == bool(e.passages):
        raise ValueError("Choose one knowledge base or supply nonempty passages.")
    if any(not x.strip() or len(x) > 5000 for x in e.passages):
        raise ValueError("Each passage must contain 1–5,000 characters.")


@app.post("/api/audits", response_model=Ticket, status_code=202)
def audit(e: Experiment):
    validate_source(e)

    def run():
        trace = None
        if e.passage_ids:
            pv = KnowledgeProvider(retriever, e.kb, e.search())
            parts = selected(pv, e)
            a = IntegrityAuditor(models=models).audit(e.query, parts, e.aspects)
            selected_trace = {
                "kb": e.kb,
                "version": pv.revision,
                "selected": e.passage_ids,
                "source_evidence": pv.citations(a),
            }
        elif e.kb:
            run, parts, a = retriever.audit(e.kb, e.query, e.search())
            trace = asdict(run) | {
                "candidates": retriever.trace(run),
                "source_evidence": source_evidence(a, parts),
            }
        else:
            a = IntegrityAuditor(
                mode="lexical" if e.lexical else "semantic", models=models
            ).audit(e.query, external_passages(e.passages), e.aspects)
        data = json.loads(report_json(a))
        data["retrieval"] = selected_trace if e.passage_ids else trace
        return archive.save(
            "Audit",
            data,
            generate_pdf_report(a, trace).getvalue(),
            e.kb,
            data["retrieval"]["version"] if data["retrieval"] else None,
        )

    return submit(run)


@app.post("/api/corrections", response_model=Ticket, status_code=202)
def correction(e: Experiment):
    validate_source(e)

    def run():
        provider = KnowledgeProvider(retriever, e.kb, e.search()) if e.kb else None
        r = correct(
            e.query,
            models,
            provider=provider,
            initial=selected(provider, e)
            if provider
            else external_passages(e.passages),
            initial_k=e.top_k,
            cfg=e.correction(),
        ).data()
        return archive.save(
            "Correction",
            r,
            report_pdf(r),
            e.kb,
            provider.revision if provider else None,
        )

    return submit(run)


@app.get("/api/corrections/demos")
def demos():
    return [dict(name=name, id=k) for name, k in DEMOS.items()]


def demo_case(key):
    if key not in DEMOS.values():
        raise KeyError(key)
    return next(c for c in cases() if c["id"] == key)


@app.get("/api/corrections/demos/{key}", response_model=CorrectionPayload)
def recorded(key: str):
    demo_case(key)
    return json.loads(
        (RESULTS / "phase3/demo_traces" / f"{key}.json").read_text(encoding="utf8")
    )


@app.post("/api/corrections/demos/{key}/run", response_model=Ticket, status_code=202)
def demo_live(key: str):
    case = demo_case(key)

    def run():
        with TemporaryDirectory() as tmp:
            p, seed = load_case(KnowledgeBase(Path(tmp) / "demo.db"), models, case)
            data = correct(case["query"], models, initial=seed, provider=p).data()
        return archive.save("Correction", data, report_pdf(data))

    return submit(run)


@app.get("/api/audits")
@app.get("/api/reports")
def history():
    return archive.runs()


@app.get("/api/audits/{key}", response_model=CorrectionPayload | AuditPayload)
@app.get("/api/corrections/{key}", response_model=CorrectionPayload | AuditPayload)
def get_run(key: str):
    return json.loads(archive.run(key)["data"])


@app.get("/api/reports/{key}/{fmt}")
def report(key: str, fmt: Literal["json", "pdf"]):
    row = archive.run(key)
    return Response(
        row["data" if fmt == "json" else "pdf"],
        media_type="application/" + fmt,
        headers={
            "Content-Disposition": f'attachment; filename="rigor-{row["id"]}.{fmt}"'
        },
    )


@app.get("/api/benchmarks")
def phases():
    return ["release", "retrieval", "correction"]


@app.get("/api/benchmarks/{phase}")
def bench(
    phase: Literal["release", "retrieval", "correction"],
) -> dict[str, list[dict[str, str | int | float | None]]]:
    if phase == "release":
        data = json.loads((RESULTS / "benchmark.json").read_text(encoding="utf8"))
        return {
            "Release": [
                dict(
                    method=m,
                    split=s,
                    **{
                        k: v
                        for k, v in row.items()
                        if isinstance(v, (int, float)) or v is None
                    },
                )
                for s, block in data["summary"].items()
                for m, row in block.items()
            ]
        }
    files = (
        {"Retrieval": "retrieval/retrieval_metrics.csv"}
        if phase == "retrieval"
        else {
            "Controlled": "phase3/baseline_comparison.csv",
            "Natural": "phase3/natural_comparison.csv",
            "Ablation": "phase3/ablation_results.csv",
        }
    )
    out = {}
    for name, path in files.items():
        with (RESULTS / path).open(encoding="utf8") as f:
            out[name] = [
                {
                    k: (v if k in ("method", "split") else float(v) if v else None)
                    for k, v in row.items()
                }
                for row in csv.DictReader(f)
            ]
    return out
