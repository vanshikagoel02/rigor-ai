# Symposium demonstrations

Open Correction Studio in the left sidebar, keep Symposium demo selected, choose a scenario and click Run targeted correction. The gallery indexes the source texts in a temporary database and supplies a labelled initial selection. Subsequent searches and audits execute against the real local models. Each run begins from the same source texts. The question and correction settings are editable.

| Scenario | What the recorded run shows | What to inspect |
| --- | --- | --- |
| Scholarship gaps | The initial passage gives a CGPA threshold. Corrective search adds the 30 June deadline and the 900 euro benefit. | Read the initial aspects, both generated searches, final citations and the accepted RIS point. |
| Repeated evidence | Two versions of the eligibility requirement occupy the initial context. One is removed while the deadline is recovered. | Compare the candidate rejection reason, duplicate passages and final context. |
| Conflicting deadlines | Current scholarship notices state 30 June and 15 July. The session withholds release. | Examine both source statements and the conflict entry after re-auditing. |
| Unavailable fact | The collection specifies academic eligibility, deadline and financial benefit. It contains no travel allowance. | Check the remaining gap, attempted search and termination reason. |
| Already sufficient | Both requested scholarship passages are present initially. | The initial audit passes with zero corrective calls and no attempted iterations. |
| Rollback | A fee passage initially supports one aspect. Expanded results contain two different registration deadlines. | Inspect the rejected proposal and the retained fee passage. The conflict stays visible after rollback. |

All six are fictional controlled demonstrations. Their editable source bundles, questions and initial filenames are in [the JSONL dataset](../../evaluation/datasets/correction_benchmark.jsonl). The six session exports are under [demo_traces](../../evaluation/results/phase3/demo_traces). In the live application the Knowledge base option uses natural Phase 2 retrieval for the initial context. To compare, index your files in Knowledge base retrieval, switch to Correction Studio, select Knowledge base and run the same question. Supplied passages supports local filtering and suggested searches without a connected retriever.

To repeat the six checks from the repository root in PowerShell, run `.\.venv\Scripts\python.exe -m scripts.verify_phase3`.
