# Phase 2 · Document retrieval and evidence provenance

The starting point is the Phase 1 commit `697c125467bd367e448cfa6df27a20c114dba599`. It has a working CPU encoder, optional cross-encoder, extractive QA, NLI, a shared release policy and a 40-case audit regression suite. Its original 33 tests and real-model verifier passed before integration. Phase 2 adds a second entry point that selects evidence from a collection before calling the same auditor.

## Data flow

| Stage | Implementation |
| --- | --- |
| Ingestion | Accept multiple searchable PDFs, DOCX, UTF-8 TXT and Markdown. Check size, format and parseability. Record content hash, safe filename, byte count, timestamp, pages where applicable, heading hierarchy, extracted text and status. Failed files display an error and have no searchable chunks. DOCX extraction follows body paragraphs and tables. OCR, encrypted PDFs, text in images and advanced layout reconstruction are outside the parser. |
| Preprocessing | Preserve original extracted text. Normalize whitespace and common decomposed Unicode characters, repair single PDF line wraps and suppress recurring page-edge lines when at least three pages and 80% recurrence support that decision. PDF page numbers are physical one-based indices. TXT/Markdown offsets refer to decoded text, and DOCX offsets refer to extracted paragraphs and tables. |
| Chunking | Use the encoder's actual tokenizer. Default windows carry 224 content wordpieces with 40 overlap. Fixed windows respect source boundaries. Structure-aware windows additionally prefer sentence, paragraph and list breaks within the second half of a window. Small adjacent paragraphs from the same section and page can share a window. Re-tokenize slices to respect the 254-content-token maximum; the encoder adds special tokens. The pair models validate actual encoded pair lengths and return an input error on overflow. |
| Source identity | Stable IDs derive from the document hash, chunking/model signature and original character range. Store original and normalized passage, content hash, token count and a character map. This lets a normalized answer span cite its exact original text, even when whitespace or Unicode normalization changed the offsets. |
| Persistence | SQLite stores collections, sources, chunks and normalized float32 vectors. Separate content-addressed vector records include the encoder ID/revision/graph hash and preprocessing version. Snapshots are cached per collection revision, reads are consistent within a transaction, and indexing, rebuilding and deletion commit atomically. Rebuilding retains compatible vectors, replaces damaged ones and removes unreferenced vectors. Index settings and model compatibility are checked on reload. |
| Search | BM25 uses a positive IDF, document-length normalization and postings for full and component identifiers. Dense search uses the shared MiniLM query encoder and NumPy dot products against normalized vectors. RRF sums 1/(60+rank) for present candidates. Defaults are 20 lexical, 20 dense and up to 20 reranker inputs, followed by up to five complete passages within 1,200 content tokens. Stable IDs break ranking ties. |
| Reranking | The optional MS MARCO MiniLM cross-encoder returns raw logits for bounded question–passage pairs. The trace retains pre-rerank ranks. A missing reranker raises an actionable error unless the user selects the explicit fused-ranking fallback. |
| Audit and export | The Phase 1 auditor accepts structured passages with source IDs and metadata as well as the existing external text input. Only selected passages are audited. JSON includes all candidate ranks and scores, source metadata, timings, configuration, selected passages, original evidence spans and the audit. PDF summarizes the ranking, provenance, evidence and decision. User-supplied passages are rendered as text and PDF markup is escaped. |

The default is CPU inference with the same models and weights used in Phase 1. `RIGOR_MANIFEST` selects compatible model snapshots. `RIGOR_PROVIDER` can select an ONNX provider already installed in the runtime; accelerated configurations have not been benchmarked. The shipped installation and measured results use CPU. The raw document file is discarded after extraction. The extracted source and structure are retained for reindexing.

## Reproduce the comparison

From the Phase 2 repository root after Windows setup:

```powershell
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe -m scripts.verify_phase2
.\.venv\Scripts\python.exe -m evaluation.retrieval_benchmark --output evaluation/results/my-controlled-run
```

For the public-data supplement, download the pinned validation file once and rerun the same benchmark. The runner checks its SHA-256. The published source documents stay in the upstream dataset.

```powershell
$hotpot = Join-Path $env:TEMP "rigor-hotpot-validation.parquet"
Invoke-WebRequest -Uri "https://huggingface.co/datasets/hotpotqa/hotpot_qa/resolve/1908d6afbbead072334abe2965f91bd2709910ab/distractor/validation-00000-of-00001.parquet" -OutFile $hotpot
.\.venv\Scripts\python.exe -m evaluation.retrieval_benchmark --hotpot $hotpot --public-count 8 --output evaluation/results/my-full-run
```

### Protocol

The controlled fixture contains 40 authored queries. The 16 development and 24 held-out queries have separate source collections and question families. Source excerpts and required aspects are specified independently of model predictions. The corpus includes product identifiers, numerical limits, paraphrases, multi-source questions, distractors and unanswerable cases. The authors of the implementation also constructed the fixtures. There was no separate human adjudicator.

The public supplement uses the first eight questions in the pinned HotpotQA distractor validation file and the published sentence annotations. Each public query searches its supplied paragraphs. Supporting sentences are mapped to indexed passage IDs through original character ranges. This is a small candidate-ranking study, distinct from full-Wikipedia retrieval. [HotpotQA, Yang et al.](https://hotpotqa.github.io/) · [Dataset revision](https://huggingface.co/datasets/hotpotqa/hotpot_qa/tree/1908d6afbbead072334abe2965f91bd2709910ab)

All methods run with K = 3 under the same context budget and candidate caps. P@3 divides relevant hits by three, including empty slots. R@3 divides hits by all annotated relevant chunks. MRR@3 uses the reciprocal rank of the first hit. nDCG@3 uses binary gain with logarithmic discount. Aspect recall measures the fraction of independently annotated spans with at least one supporting passage in the results. Complete evidence retrieval requires a hit for every annotated aspect. Ranking metrics are undefined for unanswerable cases, stored as null and excluded from averages. The controlled study separately records whether the auditor calls each unanswerable query insufficient and whether it withholds extracts.

### Findings

| Method | Complete evidence, controlled test (20 answerable) | Complete evidence, public sample (8) | Controlled nDCG@3 | Public nDCG@3 |
| --- | ---: | ---: | ---: | ---: |
| BM25 | 16/20 | 5/8 | 0.827 | 0.702 |
| Dense | 20/20 | 4/8 | 0.996 | 0.758 |
| Hybrid RRF | 18/20 | 4/8 | 0.927 | 0.712 |
| Hybrid + reranker | 20/20 | 6/8 | 1.000 | 0.845 |

All four strategies led the auditor to mark the four unanswerable controlled test questions insufficient. This is a small denominator. The experiment measures evidence retrieval and auditing decisions. It does not evaluate generated-answer correctness.

The bulky-rucksack question illustrates a fusion failure. The cloakroom passage ranked first in dense search, received no BM25 contribution and fell to sixth in RRF. The cross-encoder moved it back to first. For the chilled-parcel question, fusion retrieved only one of the two required sources in its top three. The reranker recovered the second. On the public sample the reranked system still missed at least one supporting fact for two of eight questions.

The saved Linux CPU run measured median warm search times of 0.7, 3.3, 3.6 and 51.5 ms on the controlled test for BM25, dense, hybrid and reranked hybrid respectively. Reranked hybrid took 203.5 ms on the longer public passages. Controlled auditing took about 64 ms median after reranked search. Loading all four local models and the parser took about 3.04 s; indexing the 22-document controlled test corpus and constructing its search structures took about 0.08 s. Those controlled documents are deliberately short. Timings depend on hardware, passage lengths and corpus size. The benchmark uses warm model sessions, clears the query embedding per method, and times retrieval and auditing separately. Confirm exact timings in each saved run.

[Aggregate table](../evaluation/results/retrieval/benchmark_summary.md) · [Per-query predictions](../evaluation/results/retrieval/retrieval_predictions.jsonl) · [Per-category results](../evaluation/results/retrieval/retrieval_comparison.json) · [Configuration and model revisions](../evaluation/results/retrieval/benchmark_config.json) · [Chart](../evaluation/results/retrieval/aspect_recall.svg)

## Files and limits

New code lives in `src/retrieval/{config,ingestion,storage,search,workspace}.py`. The modified Phase 1 files are `app.py`, `src/{auditor,schemas,models,report_generator}.py` and the dependency files. Sample documents, the verifier, Windows installer, CI workflow, retrieval fixtures, tests and benchmark outputs accompany the branch. The original contributors and baseline remain credited in the README and Phase 1 methods.

This local-first implementation reads a collection's vectors into RAM and scans them exactly. The app is designed for one trusted laptop. The parser keeps common section information; PDF reading order, running margins and complex tables can still require manual inspection. Very long or sentence-dense evidence can reach the Phase 1 token or 100-sentence audit limit. Use a smaller window, lower top K or shorter query in that case. Multi-hop sufficiency remains a limitation of the extractive auditor. A relevant search result can still lead to abstention.

For Phase 3, test a bounded second retrieval pass only when the first audit identifies a specific missing aspect. Track which new source spans cover that aspect, whether conflicts persist, and the extra latency. Compare against the frozen Phase 2 branch on a fresh held-out set. BM25, dense retrieval, rank fusion and cross-encoding are established methods. [RRF, Cormack et al.](https://cormack.uwaterloo.ca/cormacksigir09-rrf.pdf)
