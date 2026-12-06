# Adaptive corrective retrieval

Development branch `rigor-v2/phase-3-corrective-retrieval` starts at Phase 2 commit `cfbe676cc5ebcb681bc6ad8a9547a34e3d0899cb`. The existing 62 tests and real-model retrieval verifier passed before integration. That checkout already supported persistent document collections, four search methods, source spans, semantic auditing and exports. Its auditor recommended corrective actions in text. It had no executor, candidate acceptance policy, rollback history or independent correction benchmark. Previous experiments remain in their original directories.

## How a session runs

1. Run the Phase 2 search against a revision-checked snapshot, or accept supplied text with stable IDs. The demonstration gallery instead supplies documented initial passages. Check initial context capacity using the encoder tokenizer.
2. Run the shared Phase 1 auditor. Use its aspect matrix, relevance, sufficiency, duplicates, NLI pairs and source distribution to construct typed failure records. Stop on sufficiency, ambiguity or disabled correction. Evidence absence is a statement about the bounded search.
3. Generate unique subqueries from unsupported and conflicting aspects, retaining named entities, identifiers, dates, negations and qualifier phrases. The policy records the strategy and the reason for selecting it. A provider may retrieve candidates from a knowledge base. External-only sessions can reorganize the supplied pool and suggest searches.
4. Audit the candidate pool on the original question. Preserve aspect support and material conflicting statements. Filter new passages with no accepted aspect span. Rank duplicates by support, relevance and completeness. The shared duplicate detector uses exact matches and cosine screening followed by bidirectional NLI. Source evidence remains inspectable for discarded copies. Named files alone do not establish independent provenance.
5. Select complementary passages under both token and chunk budgets. Prefer uncovered aspects, then use optional MMR with λ = 0.7. Re-audit the proposed context with the original models, thresholds and weights. The hierarchy protects existing supported aspects, critical conflicts and known assessments before considering sufficiency, redundancy, relevance and RIS. A repeated selection, a failed improvement, unavailable evidence, a conflict, an error, or a budget can terminate the run.
6. Preserve the prior context on rejection. Keep the attempted score and conflicting source pairs even when they appeared only in a rejected proposal. The session gate can withhold release when the retained context in isolation looks sufficient.

Defaults allow three attempts, five subqueries per attempt, eight extra retrieval calls per session, twelve new passages per attempt, five retained passages and 1,200 retained wordpieces. The initial search defaults to two passages. Phase 1 separately caps the pool audit at 32 chunks, 100 sentences and bounded NLI pairs. The encoder, parser, vector snapshot, repeated subqueries and session audits are reused. Shortcomings in parsing, QA or contradiction classification can still produce a wrong decision. A failed required model yields an explicit error. When contradiction risk is unknown in a nonempty candidate pool, the controller records an uncertain assessment, retains the prior context and withholds release.

The centralized RIS weights remain 0.25 relevance, 0.30 coverage, 0.30 sufficiency, 0.10 non-redundancy and 0.05 consistency. These provisional weights produce a diagnostic score from 0 to 100. Independent evidence gates control release. During the development demonstrations, NLI flagged different attributes of the same named entity as contradictory and QA extracted an eligibility number for a travel allowance. The shared scope checks now compare explicit subject heads for such structured records. This is an English-language heuristic with a fixed cosine threshold of 0.55. The independent test split was reserved until after those development checks.

### Conflict review

Distinct explicit policy periods can explain otherwise similar statements. The system leaves disagreement unresolved by default. Revision-based resolution requires an operator-designated document ID in `CorrectionConfig.trusted_revisions`, an explicit affirmative source replacement naming the superseded filename, and supporting evidence for the surviving claim. The default trust list is empty. Date order and retrieval score alone confer no authority. Ambiguous wording, unclear chronology, pronoun resolution, OCR, conflicting provenance and multi-hop claims can require human review.

## Reproduce the experiment

Use 64-bit Python 3.12. After switching to the Phase 3 branch and running the Windows setup in the README, execute these commands from the repository root.

```powershell
.\.venv\Scripts\python.exe -m pip check
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe -m pytest -q -m models
.\.venv\Scripts\python.exe -m scripts.verify_phase3
.\.venv\Scripts\python.exe -m evaluation.correction_benchmark --output evaluation/results/my-phase3
.\.venv\Scripts\python.exe -m evaluation.correction_figures --input evaluation/results/my-phase3
```

The benchmark writes predictions, iteration traces, configuration, summaries, baseline and ablation tables, and figures. Figure regeneration reads saved results and does not execute the models. PNG files use 300 DPI. SVG and PDF versions are included. The new output path preserves the published measurements.

### Experimental design and metrics

The 42 authored cases span scholarship, academic regulations, API limits, product specifications, organizational policies and archive records. Development uses the first two domains (14 cases). The other four domains supply 28 held-out cases. Case families recur across domains. The initial context is deliberately controlled. Each independently specified reference aspect maps to a source filename and quoted passage. These labels are independent of model predictions, authored by the implementation team and lack external human adjudication. The engine receives only the question, passages and provider. All four methods share the same corpus, initial seed and final five-passage/1,200-token budget. This is a preliminary diagnostic dataset.

* **Initial** retains the supplied Phase 2-compatible passage set and audits it. This isolates correction from the quality of a first-stage retriever. The application also supports naturally retrieved initial results.
* **Naive expansion** searches the complete original query and keeps its highest-ranked passages under the same final limit.
* **Targeted** keeps the seed and fills remaining space in ranked subquery order. It skips expansion when the initial audit passes. It uses no candidate acceptance or rollback step.
* **Full** applies the complete failure-specific controller. Six single-component ablations cover subqueries, deduplication, MMR, conflict investigation, rollback and all correction.

Complete recovery requires all essential source annotations for an answerable case. Aspect recall is the fraction of reference aspects present. Correction success uses initially inadequate, independently repairable cases as the denominator. A false acceptance means an accepted changed context still fails independent adequacy. Preservation counts previously recovered reference aspects retained. Degradation counts proposals that lose an essential aspect or introduce both sides of a known conflict. Rollback effectiveness counts the fraction of those degraded proposals prevented from replacing the current context. Appropriate abstention uses impossible or unresolved cases. Unnecessary attempts are measured on independently sufficient seeds. Blank rates have zero denominators. P@5, R@5, MRR@5 and binary nDCG@5 use source labels on answerable cases. Costs include calls, reranker batches at the search-call level, distinct additions assessed per attempt, iterations, warm CPU latency and retained tokens. Additional audit time includes pool assessment and re-auditing. The controlled seed has no first-stage search cost. Methods share a model instance and run in fixed order; cache warmth affects timing. RIS changes have no role in the independent reference labels.

[Measured comparison](../evaluation/results/phase3/benchmark_summary.md) · [Ablations](../evaluation/results/phase3/ablation_results.csv) · [Per-case predictions](../evaluation/results/phase3/correction_predictions.jsonl) · [Figures](../evaluation/results/phase3/figures)

### Observed results

In the 28 held-out cases, the controlled seeds covered all required evidence for 6 of 18 answerable questions. The full controller reached 11/18. Naive expansion and targeted retrieval each reached 18/18. The full controller preserved all previously covered reference aspects and rejected both independently degraded proposals. Its false acceptance rate was 1/6 accepted changes. Removing rollback increased complete evidence to 17/18 and false acceptances to 8/19. Removing deduplication, MMR, conflict investigation or targeted queries individually left the 11/18 complete-evidence count unchanged. The full controller withheld release in all 10 held-out cases requiring abstention and in 3/5 such development cases. The controlled held-out median full-run time was 137 ms on this Linux CPU run. These short corpora often fit almost entirely into the allowed context, favoring simple expansion. Conservative QA and NLI gates can reject useful evidence.

The second experiment begins with **real Phase 2 hybrid retrieval and reranking** on every query. Each method receives the same two naturally selected passages and the independent labels are recomputed for that seed. On the held-out answerable cases, initial search reached 14/18, full correction reached 15/18 and both expansion baselines reached 18/18. Full correction repaired 1 of the 4 natural gaps and withheld release on all 10 cases needing abstention. Median end-to-end times including initial search were 73 ms for initial-only and 74 ms for full correction. Fixed execution order and cache reuse limit latency comparisons. [Natural-seed comparison](../evaluation/results/phase3/natural_comparison.csv)

## Files and next phase

| Files | Purpose |
| --- | --- |
| `src/correction/schemas.py`, `diagnosis.py` | Validated settings, structured findings, strategies, subqueries, history and results |
| `src/correction/provider.py`, `selection.py`, `controller.py` | Internal provider contract, conflict investigation, filtering, duplicate handling, MMR, rollback and termination |
| `src/correction/studio.py`, `report.py`, `demos.py`, `app.py` | Correction Studio, actual timelines, aspect matrices, evidence deltas, PDF/JSON and demo data |
| `src/intelligence/{coverage,scope,relations}.py`, `src/models.py`, `src/retrieval/search.py` | Shared scope checks, parser cache and mixed-source citation mapping |
| `evaluation/correction_benchmark.py`, `correction_figures.py`, `datasets/correction_benchmark.jsonl`, `results/phase3/` | Known initial evidence, independent labels, experiments, figures and research outputs |
| `scripts/verify_phase3.py`, `tests/test_correction.py`, Windows setup, requirements and CI | Unit, model, UI, installation and reproducibility checks |

Phase 4 can expose this session schema through FastAPI and carry stable source IDs, proposed states and the final release gate into React. Preserve the recorded traces as UI fixtures. Prioritize reviewing false refusals and unsupported releases on a fresh, independently annotated dataset before using RIS for stronger research claims.
