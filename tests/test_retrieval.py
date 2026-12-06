from dataclasses import asdict
from io import BytesIO
from types import SimpleNamespace
import numpy as np
import pytest
from docx import Document
from pypdf import PdfReader, PdfWriter
from reportlab.pdfgen.canvas import Canvas
from tokenizers import Tokenizer
from tokenizers.models import WordLevel
from tokenizers.pre_tokenizers import Whitespace
from src.models import Models, ModelUnavailable
from src.retrieval.config import IndexConfig, SearchConfig
from src.retrieval.ingestion import parse, chunk, normalized, filename
from src.retrieval.search import BM25, Retriever, fusion, terms, source_evidence
from src.retrieval.storage import KnowledgeBase
from src.report_generator import generate_pdf_report
from evaluation.retrieval_benchmark import controlled, evaluate, measures, write
from scripts.verify_phase2 import DEMO


class Stub:
    """Deterministic vectors only for persistence and rollback contracts."""

    def __init__(self):
        tok = Tokenizer(WordLevel({"[UNK]": 0}, unk_token="[UNK]"))
        tok.pre_tokenizer = Whitespace()
        self.encoder = SimpleNamespace(tokenizer=tok)
        self.manifest = {"encoder": {"repo": "test", "revision": "a"}}
        self.calls = 0
        self.load_seconds = 0

    def graph(self, role):
        return self.encoder

    def encode(self, texts, batch_size=8):
        self.calls += len(texts)
        return np.tile(np.array([1.0, 0.0]), (len(texts), 1))


def test_text_and_headings():
    raw = "# Fares\r\n\r\n## Adult\r\nCafe\u0301   costs €3.50.\r\n- No refunds."
    parsed = parse("x.md", raw.encode(), 4096)
    assert parsed.source == raw and parsed.blocks[-1].heading == "Fares / Adult"
    text, mapping = normalized(raw, False)
    a, b = mapping[text.index("é")]
    assert raw[a:b] == "e\u0301" and "€3.50." in text and "- No refunds." in text
    assert parse("x.txt", b" fee \n", 100).source == " fee \n"
    assert filename(r"..\another\file.md") == "file.md"


def test_docx_list_heading_table():
    d = Document()
    d.add_heading("Rules", level=1)
    d.add_paragraph("Keep receipts.", style="List Bullet")
    tb = d.add_table(rows=1, cols=2)
    tb.cell(0, 0).text = "Fee"
    tb.cell(0, 1).text = "$12"
    out = BytesIO()
    d.save(out)
    p = parse("rules.docx", out.getvalue(), 100000)
    assert (
        p.pages is None and p.blocks[-1].heading == "Rules" and "Fee | $12" in p.source
    )
    assert "• Keep receipts." in p.source


def test_pdf_margins_pages():
    out = BytesIO()
    c = Canvas(out)
    for i in range(1, 4):
        for j, s in enumerate(
            ["Status bulletin", f"Notice {i}", "Opening times", "Running footer"]
        ):
            c.drawString(40, 700 - j * 18, s)
        c.showPage()
    c.save()
    p = parse("report.pdf", out.getvalue(), 100000)
    parts = chunk(p, "d", "report.pdf", IndexConfig(), Stub())
    assert (
        p.pages == 3
        and "Status bulletin" in p.source
        and {x.page for x in parts} == {1, 2, 3}
    )
    assert all(
        "Running footer" not in x.text and p.source[x.start : x.end] == x.original
        for x in parts
    )


@pytest.mark.parametrize(
    "name,data,limit",
    [
        ("x.pdf", b"no", 100),
        ("x.docx", b"bad", 100),
        ("x.csv", b"x,y", 100),
        ("empty.txt", b"", 100),
        ("raw.txt", b"\x00", 100),
        ("long.txt", b"1234", 3),
        ("blank.txt", b"   ", 10),
    ],
)
def test_rejected_inputs(name, data, limit):
    with pytest.raises(ValueError):
        parse(name, data, limit)


@pytest.mark.parametrize("encrypted", [True, False])
def test_unreadable_pdf(encrypted):
    w = PdfWriter()
    w.add_blank_page(width=200, height=200)
    if encrypted:
        w.encrypt("sample")
    b = BytesIO()
    w.write(b)
    with pytest.raises(ValueError, match="Password|OCR"):
        parse("x.pdf", b.getvalue(), 10000)


def test_chunk_overlap_ids_and_source():
    raw = " ".join(f"word{i}" for i in range(45))
    p = parse("x.txt", raw.encode(), 2000)
    cfg = IndexConfig("fixed", 16, 4)
    m = Stub()
    parts = chunk(p, "doc", "x.txt", cfg, m)
    assert [c.tokens for c in parts] == [16, 16, 16, 9]
    assert parts[0].text.split()[-4:] == parts[1].text.split()[:4]
    assert [x.id for x in parts] == [x.id for x in chunk(p, "doc", "x.txt", cfg, m)]
    for x in parts:
        assert raw[x.start : x.end] == x.original and x.source_span(0, len(x.text)) == (
            x.start,
            x.end,
        )


@pytest.mark.parametrize(
    "args",
    [
        {"top_k": 0},
        {"strategy": "unknown"},
        {"b": 1.1},
        {"context_tokens": 0},
        {"fusion_k": 0},
        {"k1": float("nan")},
    ],
)
def test_invalid_settings(args):
    with pytest.raises(ValueError):
        SearchConfig(**args)


def test_bm25_and_rrf():
    ps = [
        SimpleNamespace(id="a", text="Rotate AUTH-417 keys."),
        SimpleNamespace(id="b", text="Open today."),
    ]
    matches = BM25(ps).search(terms("AUTH-417"), SearchConfig())
    assert len(matches) == 1 and matches[0][0] == "a" and "auth-417" in matches[0][2]
    scores = dict(fusion([["a", "b"], ["b", "c"]], 60))
    assert (
        list(scores)[0] == "b"
        and scores["b"] == pytest.approx(1 / 62 + 1 / 61)
        and scores["a"] == pytest.approx(1 / 61)
    )


def test_storage_cache_rebuild_and_deletion(tmp_path):
    path = tmp_path / "kb.db"
    db = KnowledgeBase(path)
    m = Stub()
    k = db.create("Research")
    doc, status, _ = db.add(k, "a.txt", b"Sample facts.", m)
    assert status == "indexed" and m.calls == 1
    assert db.add(k, "alias.txt", b"Sample facts.", m)[1] == "duplicate"
    k2 = db.create("Other")
    db.add(k2, "b.txt", b"Sample facts.", m)
    assert m.calls == 1
    snap = KnowledgeBase(path).snapshot(k, m)
    ident = snap.passages[0].id
    db.rebuild(k, IndexConfig(), m)
    assert m.calls == 1 and db.snapshot(k, m).passages[0].id == ident
    m.manifest["encoder"]["revision"] = "b"
    with pytest.raises(ValueError, match="Rebuild"):
        db.snapshot(k, m)
    db.rebuild(k, IndexConfig(), m)
    assert m.calls == 2 and db.snapshot(k, m).passages[0].id != ident
    with db.connect(True) as conn:
        conn.execute("UPDATE vectors SET checksum='damaged'")
    with pytest.raises(ValueError, match="Damaged"):
        KnowledgeBase(path).snapshot(k, m)
    db.rebuild(k, IndexConfig(), m)
    assert db.snapshot(k, m).passages and m.calls == 3
    db.remove(k, doc)
    assert not db.snapshot(k, m).passages
    db.remove(k2, doc)
    with db.connect() as conn:
        assert conn.execute("SELECT count(*) FROM vectors").fetchone()[0] == 0


def test_atomic_failure_and_missing_models(tmp_path):
    store = KnowledgeBase(tmp_path / "db")
    kb = store.create("Main")
    m = Models(root=tmp_path)
    with pytest.raises(ModelUnavailable):
        store.add(kb, "good.txt", b"Some content", m)
    assert store.documents(kb) == []
    assert store.add(kb, "bad.pdf", b"not pdf", m)[1] == "failed"
    run, parts = Retriever(store, m).search(kb, "fee", SearchConfig("BM25"))
    assert not parts and not run.hits
    with pytest.raises(ValueError):
        Retriever(store, m).search(kb, " ")


def test_metrics():
    s = measures(["x", "a", "b"], [{"a"}, {"c"}], 3)
    assert (
        s["precision"] == pytest.approx(1 / 3)
        and s["mrr"] == 0.5
        and s["complete"] == 0
    )
    assert s["aspect_recall"] == 0.5 and measures([], [], 3)["recall"] is None


@pytest.fixture(scope="module")
def real_service(tmp_path_factory):
    p = tmp_path_factory.mktemp("demo") / "data.db"
    m = Models()
    db = KnowledgeBase(p)
    kb = db.create("Demo")
    for d in sorted(DEMO.glob("*.md")):
        assert db.add(kb, d.name, d.read_bytes(), m)[1] == "indexed"
    return Retriever(KnowledgeBase(p), m), kb


@pytest.mark.models
def test_reranking_and_citations(real_service):
    svc, kb = real_service
    run, parts, audit = svc.audit(
        kb,
        "What are the application fee and submission deadline?",
        SearchConfig(top_k=2),
    )
    assert {p.name for p in parts} == {"01-fees.md", "02-calendar.md"}
    assert audit.decision == "Sufficient" and run.selected == [
        c.id for c in audit.chunks
    ]
    assert all(
        run.hits[k].logit is not None and run.hits[k].fusion_rank for k in run.selected
    )
    citations = source_evidence(audit, parts)
    for e in citations:
        raw = (DEMO / e["filename"]).read_bytes().decode("utf-8")
        assert raw[e["start"] : e["end"]] == e["original"] and e["page"] is None
    retrieval = {
        **asdict(run),
        "candidates": svc.trace(run),
        "source_evidence": citations,
    }
    pdf = PdfReader(generate_pdf_report(audit, retrieval))
    assert "02-calendar.md" in "".join(p.extract_text() for p in pdf.pages)


@pytest.mark.models
def test_dense_and_budget(real_service):
    svc, kb = real_service
    run, parts = svc.search(
        kb, "Where can I park my bike?", SearchConfig("Dense", top_k=2)
    )
    assert parts[0].name == "03-travel.md" and run.hits[parts[0].id].cosine > 0
    assert not svc.search(kb, "application fee", SearchConfig(context_tokens=1))[1]


@pytest.mark.models
def test_reranker_unavailable_is_explicit(real_service, monkeypatch):
    svc, kb = real_service

    def unavailable(pairs):
        raise ModelUnavailable("Missing reranker")

    monkeypatch.setattr(svc.models, "rank", unavailable)
    with pytest.raises(ModelUnavailable):
        svc.search(kb, "Reader fees")
    run, _ = svc.search(kb, "Reader fees", SearchConfig(allow_fallback=True))
    assert (
        "fallback" in run.effective_strategy
        and run.warnings
        and not any(h.logit for h in run.hits.values())
    )


@pytest.mark.models
def test_real_benchmark_smoke(real_service, tmp_path):
    svc, _ = real_service
    db = KnowledgeBase(tmp_path / "bench.db")
    cfg = SearchConfig(top_k=3)
    split, docs, qs = next(controlled())
    rows, build = evaluate([(split, docs, qs[:1])], Retriever(db, svc.models), cfg)
    assert len(rows) == 4 and build[0]["chunks"] == len(docs)
    write(tmp_path / "out", rows, {"search": asdict(cfg)})
    assert (tmp_path / "out" / "retrieval_predictions.jsonl").read_text().count(
        "\n"
    ) == 4
