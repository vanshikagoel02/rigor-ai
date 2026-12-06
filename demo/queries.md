# Retrieval demo

Choose **Knowledge base retrieval** in the sidebar. Create a new knowledge base, open **Manage documents and index**, and select **Load sample documents**. The six documents describe a fictional institution. Set **Passages to audit** to **2**.

| Question | What to inspect |
| --- | --- |
| What are the application fee and submission deadline? | Use hybrid retrieval with reranking. The fee comes from 01-fees.md and the deadline from 02-calendar.md. Inspect the original passages and their character offsets. |
| Where can I park my bike? | Choose **Compare all four methods**. The travel guide uses “cyclists”, “bicycles” and “racks”. Compare its ranks. The extractive auditor may still abstain after successful retrieval. |
| What is the annual reader pass price? | Use hybrid retrieval with reranking. Inspect the price in 05-access.md and the conflicting price in 06-notice.md. The auditor should request correction. |

Change the query or upload another document. The previous report is hidden until you search the new inputs. Download the JSON to see the full candidate trace or the PDF for a readable citation summary. Restart the app in the same user account to reopen the indexed corpus.
