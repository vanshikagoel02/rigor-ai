# RIGOR-AI

RIGOR-AI retrieves passages from a local document collection and checks whether they contain the evidence needed to answer a question. Each result carries its document, page or heading, and character offsets. You can also audit passages supplied by an external RAG system.

## Run the Phase 4 research workspace on Windows

Install Git, Node.js 24 LTS and 64-bit Python 3.12. From PowerShell:

```powershell
git clone --branch rigor-v2/phase-4-platform https://github.com/vanshikagoel02/rigor-ai.git
cd rigor-ai
.\setup_platform.cmd
.\run_platform.cmd
```

Open http://127.0.0.1:5173. The first setup installs dependencies and downloads the local model files. Subsequent launches need only the run command. Close both server windows to stop. See [Phase 4 workflows and screenshots](docs/phase4.md).

## Run the Phase 3 Streamlit interface on Windows

The **Correction Studio** searches for missing evidence, compares the new context against the previous audit, and records the reason for accepting or rejecting it. It uses the same local CPU models as the document retrieval workspace.

From your working Phase 2 checkout in PowerShell, fetch the new branch explicitly. This also works if the original clone used `--single-branch`.

```powershell
git remote set-branches --add origin rigor-v2/phase-3-corrective-retrieval
git fetch origin
git switch rigor-v2/phase-3-corrective-retrieval
.\setup_windows.cmd
.\.venv\Scripts\python.exe -m streamlit run app.py
```

For a fresh checkout use `git clone --branch rigor-v2/phase-3-corrective-retrieval --single-branch https://github.com/vanshikagoel02/rigor-ai.git rigor-ai-phase3`, then `cd rigor-ai-phase3` and run the last two commands. Install Git and 64-bit Python 3.12 first. Setup reuses a compatible environment and cached models, installs plotting dependencies, checks the installation, and exercises both verification scripts. Wait for the Phase 3 **PASS** line before launching. On subsequent launches run the final command in the project folder.

Open the local address printed by Streamlit, usually http://localhost:8501. Choose **Correction Studio → Symposium demo → Scholarship gaps → Run targeted correction**. Expand **Action timeline** to inspect both targeted searches and **Evidence** for source citations. The other pathways accept indexed personal documents or supplied passages. [Methods and limits](docs/phase3.md) · [Six symposium demonstrations](demo/correction/README.md) · [Benchmark results](evaluation/results/phase3/benchmark_summary.md)

## Earlier Phase 2 checkout


Install Git and **64-bit Python 3.12**. From PowerShell in a parent directory, run these commands. The new folder keeps any previous checkout and virtual environment separate.

```powershell
git clone --branch rigor-v2/phase-2-retrieval --single-branch https://github.com/vanshikagoel02/rigor-ai.git rigor-ai-phase2
cd rigor-ai-phase2
.\setup_windows.cmd
.\.venv\Scripts\python.exe -m streamlit run app.py
```

Wait for the real-model smoke check to print **PASS** before launching. Open the address printed by Streamlit, normally http://localhost:8501. For subsequent launches, run just the last command from this folder. If this branch is already checked out, start with `setup_windows.cmd` in its repository root. The installer locates its dependency files, reuses a compatible existing environment, creates one when needed, checks installed dependencies, downloads the four pinned ONNX models (about 300 MiB), and exercises indexing, retrieval, reranking, citations and the conflict gate. Allow internet access during initial setup.

For the retrieval demo select **Knowledge base retrieval** in the sidebar. Create a knowledge base, choose **Load sample documents**, set **Passages to audit** to **2**, and ask **What are the application fee and submission deadline?** Inspect the two cited sources. The [demo guide](demo/queries.md) includes a paraphrase and a conflicting-price example.

The local database defaults to `~/.rigor-ai/knowledge.sqlite3`. Set `RIGOR_DATA` to select another directory before launching. Sources and embeddings persist across restarts. Uploads support searchable PDF, DOCX, TXT and Markdown. The external audit workspace continues to accept manual chunks and its original inputs.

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

## Try the external audit demo

1. Select **Example → Complete evidence** and run the audit. Inspect the fee and deadline rows, the source sentences, and the extracted character offsets.
2. Switch to **Missing detail**, run again, and inspect the missing deadline. Add an explicit date in the editable text field and rerun.
3. Select **Conflicting dates**. Inspect the two source sentences under **Diagnostics**. The contradiction gate can block evidence release even with a high composite score.
4. Switch to **Manual** to paste other questions and retrieved chunks, separated by blank lines. Use a vertical bar to separate manual aspects. **Upload** accepts text, Markdown and searchable PDFs. It treats paragraphs as supplied context in document order.
5. Download the PDF for a readable audit or the JSON for the complete evidence matrix, original chunks, rank, offsets, policy, models and decisions. Editing an input marks the displayed previous result until the next audit.

## Reproduce verification and evaluation

Run `.\.venv\Scripts\python.exe -m evaluation.retrieval_benchmark --output evaluation/results/local-retrieval` for the controlled retrieval comparison. The [Phase 2 methods](docs/phase2.md) cover the public experiment, interpretation and limitations. [Saved retrieval benchmark](evaluation/results/retrieval/benchmark_summary.md).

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
| src/retrieval/ | Ingestion, token-aware chunking, SQLite storage, four search methods, source maps and the Streamlit retrieval workspace |
| src/baseline/ | Original lexical implementation with a package-local import |
| evaluation/ | Fixed reference labels, benchmark runner and saved results |
| tests/, scripts/setup_models.py | Contract, UI, real-model tests and offline setup |

### Attribution

The original DataForge – IIT Roorkee 2026 hackathon prototype is preserved at [d3a2b9c](https://github.com/vanshikagoel02/rigor-ai/tree/d3a2b9cbffecad6016782583716b125b961f2d8a). Its README credits shreyagoel1801, and the repository history records Vanshika Goel. Phase 1 added evidence auditing and a regression study. Phase 2 adds document retrieval, provenance and retrieval benchmarking. Model authors and related research are credited in the methods. Corrective retrieval, generative answering and claim verification remain future phases.
