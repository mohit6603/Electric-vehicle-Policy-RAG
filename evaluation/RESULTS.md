# Evaluation results

Run 2026-11-20 05:37 UTC on 62 cases (49 answerable, 13 that should be refused). Cases are AI-drafted from the policy PDFs and the earlier development checks. Every expected fact pattern is checked automatically against the labelled pages' text, but the set has not been independently reviewed by the team, so treat the numbers as development measurements.

Embeddings: `nomic-ai/nomic-embed-text-v1.5`. Reranker: `Xenova/ms-marco-MiniLM-L-6-v2`. Answer model: `openai/gpt-oss-120b`.

## Retrieval

Search metrics use the top 10 chunks; "answer page" is the page that prints the fact asked about. Context recall counts the labelled answer and supporting pages included in the evidence sent to the model.

| Setup | Hit@1 | Hit@3 | Hit@5 | MRR@10 | Context recall | Mean context chars | Search time |
|---|---|---|---|---|---|---|---|
| baseline (`dense k=1`) | 75.5% | 95.9% | 98.0% | 0.855 | 98.0% | 17,466 | 0.07 s |
| dense-k4 (`dense k=4`) | 75.5% | 95.9% | 98.0% | 0.855 | 98.0% | 23,398 | 0.07 s |
| hybrid-k4 (`hybrid k=4 no-rerank`) | 77.5% | 98.0% | 98.0% | 0.867 | 100.0% | 22,547 | 0.07 s |
| hybrid-rerank-k4 (`hybrid k=4 rerank`) | 83.7% | 95.9% | 98.0% | 0.900 | 100.0% | 22,188 | 1.02 s |
| hybrid-rerank-k4-no-required (`hybrid k=4 rerank no-required-pages`) | 83.7% | 95.9% | 98.0% | 0.900 | 100.0% | 19,337 | 1.05 s |
| hybrid-rerank-k2 (`hybrid k=2 rerank`) | 83.7% | 95.9% | 98.0% | 0.900 | 100.0% | 18,385 | 1.07 s |

Raw per-case results are in `evaluation/results/`.
