# Phase 1 implementation and evaluation

## Starting point

The original branch was clean at `d3a2b9cbffecad6016782583716b125b961f2d8a`. Its verification script ran successfully on Python 3.12.16 with NumPy installed. On its bundled pricing/rate-limit scenario it returned **Risky, 56.2823/100**, 0.8 coverage and “what” as the missing concept. Streamlit was initially absent. After dependency installation the original app opened and completed the demo under AppTest.

| Verified in the prototype | Consequence |
| --- | --- |
| Relevance counts distinct query tokens present. Concept generation uses capitalization and word length. Coverage checks case-folded substrings and gives 1.0 for zero concepts. | Question words affect results, paraphrases can be missed and empty extraction can look complete. |
| Redundancy averages Jaccard across all pairs. The UI separately flags pairs above 0.6. | Many unrelated chunks can hide a duplicate pair, and the UI describes a different test. |
| RIS combines arbitrary weights, an extra coverage penalty and a 125 multiplier. The “Safe” boundary is 80. Release starts at 60 for chunks above 0.4 relevance. | A “Risky” audit can release two concatenated passages labelled grounded. |
| Upload splits paragraphs. The README describes spaCy, embeddings and automatic model downloads. The active path uses none of these. NumPy is undeclared; remaining dependency versions are unpinned. | The README overstates the retrieval and modelling actually performed. |
| The verifier prints whether a score/status exists. Its failure branch does not raise. | Incorrect predictions can pass or even return a successful process exit. |
| Results live inside the audit button callback, example inputs are disabled, and a sleep adds 0.5 s. Normalization can stringify malformed data. | Reruns lose the result, examples cannot be edited and some invalid inputs look like text. |
| Chunk content is interpolated into an unsafe HTML card. ReportLab parses unescaped input as markup. | Untrusted input can change rendering or break a report. The new UI uses text/dataframe primitives, and the PDF escapes text. |

The original auditing modules live in `src/baseline`; the auditor import is relative so the original explainer and metrics stay together. To reproduce the entire original app, use a second worktree at the baseline SHA, install its listed dependencies plus NumPy, then run its verification script or Streamlit app.

## Models and evidence decisions

| Component | Implementation and rationale |
| --- | --- |
| Chunk identity and relevance | A SHA-256 content prefix plus occurrence number identifies a chunk. Original position remains a separate field. MiniLM mean-pools masked last-layer token embeddings and L2-normalizes them. The JSON retains signed cosine; relevance clips negative values to zero. The optional reranker adds the raw MS MARCO logit and averages its sigmoid with clipped cosine. These transforms provide bounded ranking scores. Probability calibration is outside this experiment. |
| Query aspects | spaCy protects noun chunks and named entities while conjunction, list and comparison rules identify requested fields. Manual aspects override automatic decomposition. Single questions preserve their interrogative form for QA. |
| Coverage | For every aspect and chunk, the matrix records its best sentence similarity. Up to six topic-matched sentences per aspect enter extractive QA. The model compares the best valid context span of at most 30 tokens to the CLS null span using the sum of start/end logits. A margin of 1.5, new information beyond question tokens, and a check for unspecified values admit an answer. Character offsets are zero-based, half-open, relative to the original chunk. Topic mentions without an accepted span receive partial coverage. |
| Sufficiency | The supported-aspect fraction drives the sufficiency component. Complete support, some support and no support give the three corresponding outcomes. Empty aspects, lexical fallback and recognized analytical or dimensionless comparison questions yield uncertainty. The final decision also accounts for conflict, missing metrics and RIS. |
| Redundancy | Exact matches use normalized case and whitespace. High-cosine chunk pairs must have matching numerical tokens and bidirectional NLI entailment for semantic duplication. Pairwise-compatible groups avoid transitive chaining. The first input rank is representative; the penalty is the extra members divided by all chunks. |
| Contradictions | Relevant claims are compared at sentence level, including sentences within one passage. Similarity selects candidates. Explicit year qualifiers, selected scope modifiers and named subjects exclude some incomparable pairs. Softmax uses the snapshot's actual label map. A top contradiction class at or above 0.72 raises a review flag with both original spans. Neutral and entailment do not trigger the gate. The default budget is 32 NLI candidates per relation task, with two directions for duplicate checks. |
| Output | All consumers receive one typed Audit and one decision. Only “Sufficient” releases cited extracts. Every other outcome withholds them. Diagnostic evidence remains inspectable even when release is withheld. |

### Score and policies

All five components range from 0 to 1. **R** combines 75% of the best chunk score with 25% of the mean of the best available three. **C** averages aspect grades of 1, 0.5 and 0. **S** is the supported-aspect fraction when sufficiency can be assessed. **D** is the redundant chunk proportion. **X** is 1 if a material candidate conflict was found and 0 if the available candidate checks completed without one.

`RIS = 100 × (0.25R + 0.30C + 0.30S + 0.10(1−D) + 0.05(1−X))`

The weights and thresholds are provisional heuristics. A score is unavailable if any required component is unknown. Exhausting a semantic pair budget marks the affected component unknown unless an observed conflict already establishes X = 1. A material conflict always requests correction. No supported aspects in an assessable query means insufficient context. Partial or uncertain sufficiency, incomplete assessments and RIS below 62 prevent release. A score alone cannot authorize extraction.

Use `RIGOR_POLICY` to select a JSON file with overrides corresponding to `src/config.py`. The complete policy is serialized for every audit and benchmark. Use `RIGOR_MANIFEST` to point to an alternative model manifest with compatible graph inputs, output names, tokenizer, class semantics and content hashes. Re-evaluate all thresholds when substituting models.

### Model provenance

The manifest pins complete upstream revisions and ONNX file hashes. Graphs run with ONNX Runtime's CPU provider, two intra-op threads and batches up to eight. The bounded embedding cache belongs to a user session. Model files are downloaded separately.

| Role | Model, license and reason |
| --- | --- |
| Encoder | Six-layer English MiniLM encoder, Apache-2.0. Its 384-dimensional vectors support efficient cosine ranking. [Sentence Transformers model card](https://huggingface.co/sentence-transformers/all-MiniLM-L6-v2) |
| Optional reranker | Six-layer MS MARCO passage ranker, Apache-2.0. It scores the question and passage jointly and exposes its single relevance logit. [Model card](https://huggingface.co/cross-encoder/ms-marco-MiniLM-L6-v2) |
| NLI | DeBERTa-v3-small trained on SNLI/MultiNLI, Apache-2.0. Its three-way classifier is used for contradiction and equivalence screening. [Model card](https://huggingface.co/cross-encoder/nli-deberta-v3-small) |
| Answerability | deepset's distilled tinyroberta SQuAD 2.0 model, distributed as an ONNX Community quantized export, CC BY 4.0. Training includes unanswerable questions. Start/end logits support evidence extraction and a null comparison. [Original](https://huggingface.co/deepset/tinyroberta-squad2) · [ONNX conversion](https://huggingface.co/onnx-community/tinyroberta-squad2-ONNX) |
| English parser | Explosion en_core_web_sm 3.8.0, MIT. Used for sentence boundaries, entities, noun chunks and dependency roles. [Pipeline and credits](https://spacy.io/models/en#en_core_web_sm) |

## Regression study

Cases were authored with expected three-way labels, selected supporting text offsets and duplicate/conflict rank pairs before running predictions. Labels were assigned from the written scenarios. There was no separate human adjudicator. Cases sharing a source topic stay together. The development set has 16 cases, and the held-out set has 24. Thresholds were not tuned on held-out predictions.

The primary task is binary evidence release. For the original auditor, “Safe” authorizes release. This comparison uses the auditor's documented boundary of 80; its separate answer-concatenation function used 60. The semantic-only comparator applies a fixed 0.50 threshold to the same relevance aggregation used by Phase 1. The full approach uses the five components and gates, with the optional reranker off. Malformed input is rejected by a shared adapter for comparators that lack input validation.

| Held-out method | Correct / 24 | Precision | Recall | Macro F1 | False acceptance / 14 | False abstention / 10 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Original lexical auditor | 11 | 0.000 | 0.000 | 0.314 | 3 | 10 |
| Semantic relevance only | 13 | 0.474 | 0.900 | 0.521 | 10 | 1 |
| Phase 1 | 22 | 1.000 | 0.800 | 0.911 | 0 | 2 |

Precision and recall use sufficient as positive. Macro F1 averages F1 for both classes with a defined denominator. False acceptance uses the 14 reference negatives, and false abstention uses the 10 reference positives. The JSON includes counts, rates, per-category breakdowns, timings, per-case outputs and all settings. Small single-class category slices can have undefined statistics, recorded as null.

Phase 1 got **21 of 24 three-way decisions** correct. It missed two answerable paraphrases about bicycle parking and the purchase return window. It called a partially answered rental-deposit/minimum-age case insufficient. Phase 1 found two of three duplicate pairs and all three labelled conflict pairs on the held-out split, with zero additional pair flags. The missed pair was the wireless-internet paraphrase. Development binary accuracy was 8/16, 9/16 and 15/16 respectively. The saved held-out median warm-model latencies were approximately 0.04 ms, 3 ms and 21 ms on this runner. Phase 1 model initialization took approximately 1.85 s with assets already on disk. These timings cover small inputs, including empty cases, and exclude Streamlit rendering.

### What the poster can claim

On these 24 controlled cases, adding aspect-level QA and conflict gates reduced unsupported **evidence releases** compared with relevance-only scoring while withholding two answerable cases. This experiment measures auditing decisions. Generating answers, measuring hallucination rates and measuring improvement from corrective retrieval require later experiments.

The test set is small, English-only and authored alongside the system. A shared writing style and related question patterns can make the benchmark easier than real retrieval logs. No external validity, calibrated probability, exhaustive conflict coverage or verification of real-world truth follows from these results.

## Verification and limitations

The full suite passed 33 tests on Linux x86-64, Python 3.12.16, with real local ONNX graphs. It exercises paraphrases, repeated terms, keyword stuffing, aspect overrides, sentence offsets, time scope, duplicates, NLI, policy boundaries, missing models, malformed inputs, PDF parsing, rendering untrusted text as text, state across reruns, downloads and semantic-mode UI integration. A Streamlit server probe returned HTTP 200 and a healthy status; the original app was also exercised through AppTest. One upstream Click deprecation warning appeared from spaCy. Windows x64 Python 3.12 wheel dependencies were resolved separately. Native Windows execution was not available in this environment.

The encoder accepts up to 256 wordpieces including special tokens. Split longer chunks before auditing. Pair inputs have a 512-token ceiling. The audit accepts up to 32 chunks, 100 sentences and 10 aspects by default. Model scores and hand-built rules can fail on implicit subjects, time qualifiers, long-distance dependencies, arithmetic, negation and multi-hop questions. Similarity and NLI candidate budgets trade recall for CPU cost. The PDF is a summary; the JSON retains the complete matrix.

## Research context and Phase 2

RAGAS motivates separate evaluation dimensions for context and generation. ARES motivates evaluating automated judges against reference labels. Sufficient Context motivates testing whether the information needed to answer is present. Corrective RAG provides prior work on using retrieval evaluation to trigger a corrective step. Phase 1 contributes an implementation and small controlled comparison within this project. [RAGAS](https://aclanthology.org/2024.eacl-demo.16/) · [ARES](https://aclanthology.org/2024.naacl-long.20/) · [Sufficient Context](https://arxiv.org/abs/2411.06037) · [Corrective RAG](https://arxiv.org/abs/2401.15884)

Phase 2 should carry document/page offsets through ingestion, compare BM25, dense and hybrid search on identical source-disjoint questions, and pass ranked results directly to this auditor. Measure retrieval Recall@k and evidence-span recall before and after reranking. Keep later corrective retrieval and answer verification as separate interventions with their own experiments.
