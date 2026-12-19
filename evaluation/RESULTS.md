# Evaluation results

Run 2026-12-17 14:43 UTC on 62 cases (49 answerable, 13 that should be refused). Cases are AI-drafted from the policy PDFs and the earlier development checks. Every expected fact pattern is checked automatically against the labelled pages' text, but the set has not been independently reviewed by the team, so treat the numbers as development measurements.

Embeddings: `nomic-ai/nomic-embed-text-v1.5`. Reranker: `Xenova/ms-marco-MiniLM-L-6-v2`. Answer model: `openai/gpt-oss-120b`.

## Retrieval

Search metrics use the top 10 chunks; "answer page" is the page that prints the fact asked about. Context recall counts the labelled answer and supporting pages included in the evidence sent to the model.

| Setup | Hit@1 | Hit@3 | Hit@5 | MRR@10 | Context recall | Mean context chars | Search time |
|---|---|---|---|---|---|---|---|
| baseline (`dense k=1`) | 75.5% | 95.9% | 98.0% | 0.855 | 98.0% | 17,466 | 0.06 s |
| dense-k4 (`dense k=4`) | 75.5% | 95.9% | 98.0% | 0.855 | 98.0% | 23,398 | 0.06 s |
| hybrid-k4 (`hybrid k=4 no-rerank`) | 77.5% | 98.0% | 98.0% | 0.867 | 100.0% | 22,547 | 0.04 s |
| hybrid-rerank-k4 (`hybrid k=4 rerank`) | 83.7% | 95.9% | 98.0% | 0.900 | 100.0% | 22,188 | 0.97 s |
| hybrid-rerank-k4-no-required (`hybrid k=4 rerank no-required-pages`) | 83.7% | 95.9% | 98.0% | 0.900 | 100.0% | 19,337 | 0.97 s |
| hybrid-rerank-k2 (`hybrid k=2 rerank`) | 83.7% | 95.9% | 98.0% | 0.900 | 100.0% | 18,385 | 0.97 s |
| budget-5000 (`hybrid k=2 rerank budget=5000`) | 83.7% | 95.9% | 98.0% | 0.900 | 85.7% | 13,927 | 0.97 s |
| budget-5300 (`hybrid k=2 rerank budget=5300`) | 83.7% | 95.9% | 98.0% | 0.900 | 95.9% | 14,839 | 0.97 s |
| budget-5600 (`hybrid k=2 rerank budget=5600`) | 83.7% | 95.9% | 98.0% | 0.900 | 95.9% | 15,186 | 0.97 s |
| default (`hybrid k=2 rerank budget=5800`) | 83.7% | 95.9% | 98.0% | 0.900 | 98.0% | 15,430 | 0.97 s |
| budget-6200 (`hybrid k=2 rerank budget=6200`) | 83.7% | 95.9% | 98.0% | 0.900 | 98.0% | 15,855 | 0.97 s |

## Request size

Prompt tokens are counted with the openai/gpt-oss-120b tokenizer. A request fits when the prompt plus a 1,000-token answer allowance is at most 8,000 (Groq free plan). "Refused" means the best match and the pages it requires exceed the budget, so the app asks for a narrower question instead of cutting them. "Evidence reaching the model" counts labelled pages only in requests that fit.

| Setup | Requests that fit | Refused | Evidence reaching the model | Mean prompt tokens | Max prompt tokens | Pages left out |
|---|---|---|---|---|---|---|
| baseline | 73.5% | 0 | 71.4% | 5,650 | 10,908 | 0.0 |
| dense-k4 | 53.1% | 0 | 53.1% | 7,059 | 11,099 | 0.0 |
| hybrid-k4 | 57.1% | 0 | 57.1% | 6,876 | 11,099 | 0.0 |
| hybrid-rerank-k4 | 55.1% | 0 | 55.1% | 6,776 | 11,758 | 0.0 |
| hybrid-rerank-k4-no-required | 71.4% | 0 | 71.4% | 5,888 | 11,571 | 0.0 |
| hybrid-rerank-k2 | 63.3% | 0 | 63.3% | 5,872 | 11,099 | 0.0 |
| budget-5000 | 87.8% | 6 | 85.7% | 4,771 | 5,863 | 1.6 |
| budget-5300 | 95.9% | 2 | 95.9% | 4,980 | 6,486 | 1.5 |
| budget-5600 | 98.0% | 1 | 95.9% | 5,078 | 6,701 | 1.3 |
| default | 98.0% | 1 | 98.0% | 5,143 | 6,798 | 1.2 |
| budget-6200 | 89.8% | 1 | 89.8% | 5,273 | 7,012 | 1.0 |

Raw per-case results are in `evaluation/results/`.
