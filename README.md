# RIGOR-AI

RIGOR-AI audits a question and its retrieved passages before a RAG application answers. Phase 1 reports which parts of the question have extractable evidence, cites the exact source text, and withholds evidence release when the passages are insufficient or conflict. It works locally on CPU.

## Run on Windows

Use 64-bit Python 3.12 and Git. Open PowerShell in the directory where you want the project. The commands invoke the virtual environment directly.

```powershell
git clone --branch rigor-v2/phase-1-intelligence https://github.com/vanshikagoel02/rigor-ai.git
cd rigor-ai
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.lock -r requirements-parser.txt
.\.venv\Scripts\python.exe -m scripts.setup_models --reranker
.\.venv\Scripts\python.exe verify_backend.py
.\.venv\Scripts\python.exe -m streamlit run app.py
```

Open the local address printed by Streamlit, normally http://localhost:8501. If you already have a checkout, use a separate folder for the clone so that local edits are preserved.

The setup downloads revision-pinned ONNX graphs, tokenizers and configuration files. All four model directories total about 300 MiB. The reranker is optional in the application. Install it to run the full test suite. The setup validates graph SHA-256 hashes and can be rerun after an interrupted download.

### Offline use

Complete package and model setup online once on the demo PC. The audit, benchmark and Streamlit application read local models. By default the graphs live under the current user's `.cache/rigor-ai` directory. To move the cache between machines, copy that whole directory and set the variable before launching the app.

```powershell
$env:RIGOR_MODELS = "D:\models\rigor-ai"
.\.venv\Scripts\python.exe -m streamlit run app.py --browser.gatherUsageStats=false
```

For a fresh offline Windows PC, download wheels on an online **Windows x64 machine using the same Python minor version**, copy the wheelhouse, repository and model cache to the demo machine, and install from the wheelhouse.

```powershell
.\.venv\Scripts\python.exe -m pip download --only-binary=:all: -r requirements.lock -r requirements-parser.txt -d wheelhouse
# On the offline machine, from the project folder after creating .venv
.\.venv\Scripts\python.exe -m pip install --no-index --find-links wheelhouse -r requirements.lock en-core-web-sm==3.8.0
```

The semantic engine reports a setup error for missing models. Select **Lexical fallback** explicitly for token overlap and exact duplicate inspection. This mode cannot release an answer and reports unknown semantic metrics.

## Try the demo

1. Select **Example → Complete evidence** and run the audit. Inspect the fee and deadline rows, the source sentences, and the extracted character offsets.
2. Switch to **Missing detail**, run again, and inspect the missing deadline. Add an explicit date in the editable text field and rerun.
3. Select **Conflicting dates**. Inspect the two source sentences under **Diagnostics**. The contradiction gate can block evidence release even with a high composite score.
4. Switch to **Manual** to paste other questions and retrieved chunks, separated by blank lines. Use a vertical bar to separate manual aspects. **Upload** accepts text, Markdown and searchable PDFs. It treats paragraphs as supplied context in document order.
5. Download the PDF for a readable audit or the JSON for the complete evidence matrix, original chunks, rank, offsets, policy, models and decisions. Editing an input marks the displayed previous result until the next audit.

## Reproduce verification and evaluation

```powershell
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe -m pytest -q -m models
.\.venv\Scripts\python.exe -m evaluation.benchmark --output evaluation/results/local-run.json
```

The benchmark contains 40 authored English regression cases in disjoint source groups. The primary outcome is whether to release extractive evidence. Inspect the 24 held-out cases separately. The saved run includes the original algorithm, a semantic relevance-only policy and the full Phase 1 policy. See the [methods, limitations and poster results](docs/phase1.md) and [individual predictions](evaluation/results/benchmark.json).

## Project map

| Path | Responsibility |
| --- | --- |
| app.py | Streamlit inputs, persistent report, evidence inspector, exports |
| src/auditor.py, src/schemas.py | Shared audit entry point, result types and chunk identity |
| src/config.py, src/model_manifest.json, src/models.py | Decision settings, pinned assets, local batched model inference |
| src/intelligence/ | Relevance, aspect extraction, evidence coverage, scope checks, duplicates, contradictions, sufficiency and scoring |
| src/answer_generator.py, src/explainer.py, src/report_generator.py | Cited extracts, failure-specific recommendations, JSON/PDF reports |
| src/baseline/ | Original lexical implementation with a package-local import |
| evaluation/ | Fixed reference labels, benchmark runner and saved results |
| tests/, scripts/setup_models.py | Contract, UI, real-model tests and offline setup |

### Attribution

The original DataForge – IIT Roorkee 2026 hackathon prototype is preserved at [d3a2b9c](https://github.com/vanshikagoel02/rigor-ai/tree/d3a2b9cbffecad6016782583716b125b961f2d8a). Its README credits shreyagoel1801, and the repository history records Vanshika Goel. This branch extends the team prototype with a Phase 1 evidence audit and regression study. Model authors and related research are credited in the methods. Source indexing, corrective retrieval, generative answering and claim verification are future phases.
