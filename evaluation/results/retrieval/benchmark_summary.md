# Retrieval benchmark

K = 3. Ranking metrics average over answerable questions.

| Split | Method | Answerable | P@K | R@K | MRR@K | nDCG@K | Aspect recall | Complete | Median search (ms) |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| dev | BM25 | 14/16 | 0.310 | 0.857 | 0.857 | 0.857 | 0.857 | 0.857 | 0.672 |
| dev | Dense | 14/16 | 0.357 | 1.000 | 1.000 | 1.000 | 1.000 | 1.000 | 2.900 |
| dev | Hybrid | 14/16 | 0.357 | 1.000 | 0.964 | 0.974 | 1.000 | 1.000 | 3.008 |
| dev | Hybrid + reranker | 14/16 | 0.357 | 1.000 | 0.964 | 0.974 | 1.000 | 1.000 | 36.106 |
| test | BM25 | 20/24 | 0.333 | 0.875 | 0.858 | 0.827 | 0.875 | 0.800 | 0.705 |
| test | Dense | 20/24 | 0.400 | 1.000 | 1.000 | 0.996 | 1.000 | 1.000 | 3.259 |
| test | Hybrid | 20/24 | 0.367 | 0.925 | 0.950 | 0.927 | 0.925 | 0.900 | 3.564 |
| test | Hybrid + reranker | 20/24 | 0.400 | 1.000 | 1.000 | 1.000 | 1.000 | 1.000 | 51.468 |
| public | BM25 | 8/8 | 0.500 | 0.750 | 0.729 | 0.702 | 0.729 | 0.625 | 0.503 |
| public | Dense | 8/8 | 0.500 | 0.750 | 0.938 | 0.758 | 0.729 | 0.500 | 3.159 |
| public | Hybrid | 8/8 | 0.500 | 0.750 | 0.812 | 0.712 | 0.729 | 0.500 | 3.304 |
| public | Hybrid + reranker | 8/8 | 0.583 | 0.875 | 0.938 | 0.845 | 0.854 | 0.750 | 203.500 |

Dev and test use authored synthetic passages. Public uses a deterministic prefix of HotpotQA distractor validation; each question searches its supplied candidate documents. See docs/phase2.md for definitions, failures and scope.
