# Research workspace

The overview shows counts from your local collections and sessions. Benchmark Lab reads the checked-in evaluation outputs. Recorded symposium traces carry their own label in Correction Studio. Running a live correction executes the controller on your machine.

## Demonstrate the evidence workflow

1. Open Knowledge Bases, create a collection and add a searchable PDF, DOCX, TXT or Markdown file. Inspect an indexed document to see its passages and source locations.
2. Open Retrieval Playground and ask a question about the collection. Compare BM25, dense retrieval, hybrid retrieval and hybrid retrieval with reranking. Send the ranked passages to Evidence Audit. Repeating retrieval is required if the collection revision changes before the audit.
3. Run the audit and click a coverage matrix cell. The inspector shows the passage and evidence behind that aspect. The reader displays extracted text. PDF page layout and scanned-page OCR are outside this release.
4. In Correction Studio, select a symposium example to inspect the recorded timeline, then run it live. Inspect retained and rejected evidence and the release decision. A correction can end without finding sufficient evidence.
5. Reopen a completed session in Audit History and download its report. Review local model availability in Model Status.

## Screens from the application

| Overview | Knowledge bases |
| --- | --- |
| ![Overview](screenshots/overview.png) | ![Library](screenshots/library.png) |
| Evidence inspector | Correction timeline |
| ![Evidence reader](screenshots/evidence-reader.png) | ![Timeline](screenshots/timeline.png) |

## Running and verifying

Use the Windows setup and launch scripts in the [README](../README.md). For separate server terminals, run these from the repository root:

```powershell
.\.venv\Scripts\python.exe -m uvicorn backend.main:app --host 127.0.0.1 --port 8000
```

```powershell
cd frontend
npm run dev
```

The Vite server forwards requests under /api to FastAPI. Interactive API documentation is at http://127.0.0.1:8000/docs. The backend uses the existing Python engine and local SQLite storage. Set RIGOR_DATA before launch to select a different storage directory. Keep both servers bound to loopback. This version supports one local operator and one backend worker.

With the servers stopped, run the regression checks from the repository root:

```powershell
.\.venv\Scripts\python.exe -m pytest -q
cd frontend
npm run build
npm test
```

Browser tests launch isolated servers and use installed Microsoft Edge on Windows. They write the four screenshots above. For Phase 5, evaluate release decisions on a larger held-out corpus and measure end-to-end CPU latency on the demonstration laptop.
