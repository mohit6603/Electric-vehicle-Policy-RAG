# EV Policy Assistant

A retrieval-augmented assistant for Indian electric-vehicle policy. Ask about an incentive, tax exemption or
charging subsidy and every point in the answer links to the government PDF page it came from, with the quoted
figures highlighted in the source excerpt. It covers 8 states and the Central PM E-DRIVE scheme: 34 PDFs,
308 pages and 804 chunks.

![Workbench UI: question panel on the left, cited answer and highlighted source excerpts on the right](docs/screenshot.png)

**Stack:** Python 3.12 · LangChain · Chroma · FastEmbed (`nomic-embed-text-v1.5`, BM25 via `rank-bm25`, MiniLM
cross-encoder) · Groq (`openai/gpt-oss-120b`) · Gradio · pytest · GitHub Actions · Docker

## What it does

- **Hybrid retrieval.** Dense embeddings and BM25 keyword scores are fused with reciprocal rank fusion, then
  reordered by a cross-encoder. Keyword search catches exact terms such as "L5N" or "1,00,000" that embeddings
  blur.
- **Legal context, not just similar text.** Each hit brings the pages it must be read with: the next page of a
  split table, later amendments, conditions and the policy period. Text replaced by a later amendment is cut
  out before the model sees it.
- **Citations are checked, not trusted.** The model returns JSON points that cite evidence labels. Code rejects
  unknown labels, links, invented citation marks and truncated output, then builds each PDF link from stored
  metadata. A draft that fails validation is withheld, not shown.
- **It refuses when it should.** Off-topic questions, unindexed states, current-eligibility questions ("can I
  claim it today?") and topics whose sources need human review get a clear refusal instead of a guess.
- **Workbench UI.** Streaming progress, a compare mode that answers the same question for two or three
  jurisdictions, follow-up questions that are rewritten into standalone queries, and source cards that highlight
  the figures the answer quotes. Light and dark themes, usable on a phone.
- **Integrity checks end to end.** PDFs, OCR text, chunks, rules and the vector index are hash-checked, so a
  changed file stops the app instead of silently changing answers.

## Results

From [`evaluation/RESULTS.md`](evaluation/RESULTS.md), on a 62-case development set (49 answerable questions
across all 9 jurisdictions and 13 that should be refused). The labels are AI-drafted; a test checks that every
expected fact is printed on its labelled pages, but the set has not had independent human review.

| Retrieval setup | Hit@1 | Hit@3 | MRR@10 | Context recall | Mean context |
|---|---|---|---|---|---|
| Original: dense search, 1 hit | 75.5% | 95.9% | 0.855 | 98.0% | 17.5k chars |
| Hybrid (dense + BM25), 4 hits | 77.5% | 98.0% | 0.867 | 100% | 22.5k chars |
| **Hybrid + rerank, 2 hits (default)** | **83.7%** | 95.9% | **0.900** | **100%** | 18.4k chars |

Hit@1 is how often the page that prints the answer is the top search result. Context recall is the share of
labelled answer and supporting pages included in the evidence sent to the model. Two hits match four on both
measures with 17% less context, which matters under Groq's 8,000 tokens-per-minute limit.

Larger rerankers did not help: `jina-reranker-v1-turbo-en` and the 1 GB `bge-reranker-base` both reached 81.6%
Hit@1, and BGE took 9–12 s per query on CPU against about 1 s for the 80 MB MiniLM default.

Answer quality (fact recall, citation precision, correct refusals, an LLM-judge faithfulness score, latency and
cost per answer) is measured by `ev-rag eval` with a Groq key; results are added to `RESULTS.md` when run.

## How it works

```mermaid
flowchart LR
    Q[Question and jurisdiction] --> R{Route and screen}
    R -- vague, unindexed, current eligibility --> X[Clarify or refuse]
    R --> S[Hybrid search: embeddings + BM25, RRF, cross-encoder]
    S --> C[Context: neighbours, amendments, conditions; superseded text removed]
    C --> G[Groq gpt-oss-120b returns JSON points with evidence labels]
    G --> V{Validate citations and review guards}
    V -- invalid --> W[Withhold the draft]
    V --> A[Answer with PDF page links and highlighted excerpts]
```

| Module | Role |
|---|---|
| `ingest/` | PDF and reviewed-OCR pages → linked pages → chunks, with key-phrase checks per jurisdiction |
| `corpus.py`, `index.py` | Hash-checked loading; Chroma index with a receipt that detects a changed corpus or model |
| `routing.py`, `guards.py` | Jurisdiction aliases, scope checks, and review guards defined in `data/retrieval_rules.json` |
| `retrieval.py` | Hybrid search, RRF, reranking and evidence assembly |
| `answer.py`, `followup.py` | Prompting, citation validation, rendering, follow-up rewriting |
| `assistant.py` | Entry point: every outcome, including failures, is a reply with the same fields |
| `ui.py`, `highlight.py` | Workbench Gradio app |
| `telemetry.py` | Per-request timings, tokens and cost in `logs/requests.jsonl` |
| `evaluation/` | Development metrics, LLM judge and the formal team evaluation |

## Quick start

Install [uv](https://docs.astral.sh/uv/), then:

```sh
git clone https://github.com/mohit6603/Electric-vehicle-Policy-RAG.git
cd Electric-vehicle-Policy-RAG
uv sync
cp .env.example .env          # then add your Groq key: GROQ_API_KEY=...
uv run ev-rag build-index     # downloads the models (~0.6 GB) and embeds the corpus once
uv run ev-rag serve           # http://127.0.0.1:7860
```

No Ollama or GPU is needed: embeddings and reranking run in-process on the CPU. Keep `.env` private. Questions and
the relevant excerpts are sent to Groq; everything else runs locally.

| Command | What it does |
|---|---|
| `ev-rag ask "question" -j Delhi` | Answer in the terminal (`--json` for the full reply, `--baseline` for the original retrieval) |
| `ev-rag check` | Open the index and models without calling Groq |
| `ev-rag eval --retrieval-only` | Retrieval metrics; no API key needed |
| `ev-rag eval --judge` | Full evaluation including answer quality and the LLM judge |
| `ev-rag ingest` | Rebuild `data/processed` from the PDFs and OCR files |
| `ev-rag team-eval --freeze` / `--batch 1` | Formal evaluation with team-written cases, after source review |

## Testing

```sh
uv run pytest        # 84 tests, about 20 seconds, offline
uv run ruff check src tests
```

The tests use deterministic hashed embeddings and a scripted chat model, so they need no downloads or keys. They
cover byte-for-byte ingestion reproducibility, tamper detection, routing, retrieval and context assembly,
citation validation, Groq error handling, guards, follow-ups, compare mode, the HTTP API of the UI and the
evaluation metrics. GitHub Actions runs them on every push.

## Deploy

The `Dockerfile` downloads the models and builds the index at image build time, so the container starts in
seconds. To host it as a free Hugging Face Space:

1. Create a Space with the **Docker** SDK and add `GROQ_API_KEY` as a secret in its settings.
2. Push this repository to the Space, using `deploy/huggingface/README.md` as the Space's `README.md`.

```sh
docker build -t ev-policy-assistant .
docker run -p 7860:7860 -e GROQ_API_KEY=... ev-policy-assistant
```

## Observability

Each request appends timings per step (routing, retrieval, generation), token usage and estimated cost to
`logs/requests.jsonl`. Question text is not stored unless `EV_RAG_LOG_QUESTIONS=1`. For full traces, set
`LANGSMITH_TRACING=true` and `LANGSMITH_API_KEY`; LangChain sends them without code changes.

## Sources and limits

The assistant describes the supplied documents. Current benefit availability and personal eligibility are not
verified, and all sources, including AI-assisted OCR readings of scanned pages, still need team review. Source
dates, URLs, hashes and review status are in [`data/source_manifest.json`](data/source_manifest.json); the
verification target is 23 September 2026, which is not a claim that benefits were verified through that date.

Jurisdiction-specific knowledge lives in data, not code: page links in `ingest/rules.py`, and amendment notes,
superseded spans and review guards in [`data/retrieval_rules.json`](data/retrieval_rules.json). Adding a
jurisdiction means adding its PDFs to the manifest and its links and notes to those two files.

If the first model download fails with a Hugging Face "xet" error, retry with `HF_HUB_DISABLE_XET=1`.

The original course notebook pipeline and its stage checks are in the Git history; `EV Policy Assistant.ipynb` is
now a walkthrough of the package.
