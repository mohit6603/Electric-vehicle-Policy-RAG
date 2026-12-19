# ⚡ EV Policy Assistant

[![CI](https://github.com/mohit6603/Electric-vehicle-Policy-RAG/actions/workflows/ci.yml/badge.svg)](https://github.com/mohit6603/Electric-vehicle-Policy-RAG/actions/workflows/ci.yml)
[![Publish image](https://github.com/mohit6603/Electric-vehicle-Policy-RAG/actions/workflows/publish-image.yml/badge.svg)](https://github.com/mohit6603/Electric-vehicle-Policy-RAG/actions/workflows/publish-image.yml)

**[Try the live app](https://ev-policy-assistant.salmonriver-c47c310c.centralindia.azurecontainerapps.io/)**, hosted on Azure Container Apps.

**Ask a question about an Indian electric-vehicle policy and get an answer where every sentence links to the
exact government PDF page it came from.**

Indian EV benefits are spread across dozens of state policies, amendments, tax notifications and operational
guidelines, many of them scanned or partly in Hindi or Marathi. This project reads 34 of those documents and
answers questions like *"What purchase incentive does Delhi give for electric two-wheelers?"* in plain English.
Each answer shows its sources, highlights the figures it quotes, and says "the documents don't establish this"
instead of guessing.

![The Workbench app: question panel on the left; the cited answer and highlighted source pages on the right](docs/screenshot.png)

## At a glance

| | |
|---|---|
| **Coverage** | 8 states and the Central PM E-DRIVE scheme: Maharashtra, Tamil Nadu, Uttar Pradesh, Delhi, Gujarat, Telangana, Karnataka, Madhya Pradesh |
| **Documents** | 34 government PDFs → 308 pages read → 804 searchable chunks (49 scanned or Hindi/Marathi pages read with AI-assisted OCR) |
| **Search quality** | Right page ranked first in **83.7%** of test questions, up from 75.5% with the original pipeline |
| **Evidence coverage** | **98.0%** of the pages an answer needs reach the model within Groq's 8,000-token limit, up from 71.4% |
| **Request size** | **98.0%** of questions fit Groq's limit, up from 73.5%; the largest prompt fell from 10,908 to 6,798 tokens |
| **Safety** | Every citation checked by code; 13 test questions it should refuse, from off-topic to prompt injection |
| **Tests** | 93 automated tests, run on every push by GitHub Actions, about 20 seconds, no API key needed |
| **Live app** | [Running on Azure Container Apps](https://ev-policy-assistant.salmonriver-c47c310c.centralindia.azurecontainerapps.io/) from a 1.1 GB image that GitHub Actions builds and publishes. It sleeps when idle to stay within Azure's free allowance, so the first visit after a quiet spell takes about 75 seconds |
| **Cost** | Free local search; answers use Groq `gpt-oss-120b` at $0.15 / $0.60 per million input / output tokens |

**Guides:** [How it works](docs/ARCHITECTURE.md) · [How quality is measured](docs/EVALUATION.md) ·
[The 34 source documents](docs/DATA.md) · [Latest results](evaluation/RESULTS.md) ·
[Notebook walkthrough](EV%20Policy%20Assistant.ipynb)

## What it does

- **Finds the right page.** It searches two ways at once, by meaning and by exact words, then a second model
  re-checks the best candidates. Exact terms like "L5N" or "1,00,000" are found even when the wording differs.
- **Reads pages the way a lawyer would.** If a table continues on the next page, or a later amendment replaced
  a clause, those pages come along. Text that an amendment replaced is removed before the AI sees it.
- **Checks every citation.** The AI must label each point with the evidence it used. Code rejects made-up
  labels, links or cut-off answers and builds every PDF link itself. If the check fails, no answer is shown.
- **Knows when to say no.** It refuses off-topic questions, states it doesn't cover, "can I claim it today?"
  questions it can't verify, and topics where the sources contradict each other.
- **A clean app.** Live progress while it works, a **Compare** mode for 2–3 states side by side, follow-up
  questions ("what about three-wheelers?"), source cards with highlighted figures, light and dark themes, and a
  layout that works on phones.
- **Catches tampering.** Every PDF, text file, chunk, rule and the search index is fingerprinted. If anything
  changes unexpectedly, the app stops instead of quietly giving different answers.

## How it works

```mermaid
flowchart TD
    subgraph Prepare["① Prepare once"]
        P["34 government PDFs"] --> L["Read each page<br/>(PDF text, or AI-OCR for scans)"]
        L --> K["Link related pages<br/>(split tables, amendments, conditions)"]
        K --> C["Cut into 804 chunks<br/>(1,000 characters, 200 overlap)"]
        C --> E["Turn chunks into vectors<br/>(nomic-embed-text, 768 numbers each)"]
        E --> DB[("Chroma index")]
    end
    subgraph Answer["② Answer each question"]
        Q["Question + chosen state"] --> R{"Can it be answered?<br/>state covered, in scope,<br/>specific enough"}
        R -- no --> X["Ask to clarify or refuse"]
        R -- yes --> S["Search: meaning + exact words<br/>→ merge → re-rank"]
        DB --> S
        S --> CX["Collect evidence: best pages<br/>+ neighbours + amendments<br/>− replaced text"]
        CX --> G["Groq gpt-oss-120b writes points,<br/>each labelled with its evidence"]
        G --> V{"Code checks every label"}
        V -- fails --> W["Show nothing; explain why"]
        V -- passes --> A["Answer with PDF page links<br/>and highlighted figures"]
    end
```

In simple steps:

1. **Read the documents.** Each PDF page becomes one text record with its title, date, page number and
   official link. Scanned pages use an AI-assisted OCR reading, stored as a separate file and marked as pending team review.
2. **Link pages that belong together.** For example, Maharashtra's incentive table on page 18 has its conditions
   on page 19, and an August 2025 corrigendum replaces section 4.2(1). These links are written once per state.
3. **Split into chunks and index them.** Pages are cut into overlapping 1,000-character pieces, and each piece
   becomes a vector of 768 numbers that captures its meaning.
4. **Check the question.** Is the state covered? Does the question name a different state? Is it asking about
   personal eligibility "today", which no document can confirm?
5. **Search.** Meaning-based search and keyword search each pick 20 candidates; the lists are merged and a
   cross-encoder re-ranks them. The top 2 chunks are the starting points.
6. **Collect the evidence.** Each starting page brings its neighbours and every page it must be read with.
   Evidence is capped at 5,800 tokens so the request fits Groq's 8,000-token limit; the best match and the
   pages it requires are never cut. On average the model sees 8.2 pages (about 15,400 characters).
7. **Write and check the answer.** Groq's `gpt-oss-120b` returns 1–6 short points, each citing evidence
   labels such as S3. Code verifies every label, attaches the exact excerpt and builds the PDF page link.

More detail, with a diagram for each stage: [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

## Results

Measured on a 62-question test set: 49 questions across all 9 jurisdictions with known answer pages and 138
expected facts, plus 13 questions it should refuse. Full method and tables: [docs/EVALUATION.md](docs/EVALUATION.md).

| Search setup | Right page 1st | Right page in top 3 | Evidence coverage | Fits Groq's limit | Evidence size | Search time |
|---|---|---|---|---|---|---|
| Original: meaning search only, 1 result | 75.5% | 95.9% | 98.0% | 73.5% | 17.5k chars | 0.06 s |
| Meaning + keyword search, 4 results | 77.5% | 98.0% | 100% | 57.1% | 22.5k chars | 0.04 s |
| + re-ranking, 2 results | 83.7% | 95.9% | 100% | 63.3% | 18.4k chars | 0.97 s |
| **+ 5,800-token evidence budget (default)** | **83.7%** | 95.9% | 98.0% | **98.0%** | 15.4k chars | 0.97 s |

- **Fitting Groq's limit:** without a budget, 27–43% of the questions were too large for Groq's 8,000-token
  request limit. The 5,800-token evidence budget fits 98.0%; the one exception (Delhi N2 trucks)
  needs more pages than the budget allows, so the app asks for a narrower question instead of cutting them.
- **Biggest gains:** Maharashtra 5/7 → 7/7 and Tamil Nadu 6/7 → 7/7 questions with the right page first.
- **Bigger isn't better:** two larger re-rankers (Jina turbo, BGE base 1 GB) scored 81.6%; BGE also took 9–12 s
  per question on a CPU, against about 1 s for the 80 MB model kept as default.
- **Fewer results, same quality:** 2 starting chunks matched 4 on both measures with 17% less text. That
  matters because Groq allows 8,000 tokens per minute for this model.
- **Answer quality** (facts found, citation accuracy, correct refusals, an AI grader's faithfulness check,
  speed and cost per answer) is measured with `ev-rag eval --judge`, which needs a Groq key.
  [evaluation/RESULTS.md](evaluation/RESULTS.md) is updated when it runs.

## Technology

| Tool | Version | What it does here | Why this one |
|---|---|---|---|
| Python | 3.12 | Everything | Type hints, dataclasses, wide library support |
| [uv](https://docs.astral.sh/uv/) | 0.12 | Installs exact, locked versions | Fast and reproducible (`uv.lock`) |
| [pypdf](https://pypdf.readthedocs.io/) | 6.1.1 | Reads text from each PDF page | Pure Python, deterministic output |
| [LangChain](https://python.langchain.com/) | 0.3 | Documents, text splitting, prompts, model calls | Standard building blocks for RAG |
| [FastEmbed](https://qdrant.github.io/fastembed/) | 0.9.1 | Runs the embedding and re-ranking models | No GPU, no PyTorch, no separate server |
| `nomic-embed-text-v1.5` | 0.5 GB | Turns text into 768-number vectors | Strong open model; used with its search prefixes |
| `ms-marco-MiniLM-L-6-v2` | 80 MB | Re-ranks search candidates | Best accuracy and speed in our comparison |
| [rank-bm25](https://github.com/dorianbrown/rank_bm25) | 0.2.2 | Keyword search (BM25) | Simple and exact for numbers and codes |
| [Chroma](https://www.trychroma.com/) | 1.0 | Stores vectors on disk, filters by state | Local, no server needed |
| [Groq](https://groq.com/) `openai/gpt-oss-120b` | — | Writes the answer as JSON | Fast, low cost, follows JSON format |
| [Pydantic](https://docs.pydantic.dev/) | 2 | Validates the model's JSON | Rejects malformed answers |
| [Gradio](https://www.gradio.app/) | 5.31 | The web app | Quick to build, easy to host |
| pytest · Ruff | 9.2 · 0.17 | Tests and code style | Fast, standard |
| GitHub Actions · Docker | — | Runs tests on every push; builds and publishes the app image | Free CI; runs anywhere |
| [Azure Container Apps](https://learn.microsoft.com/azure/container-apps/) | — | Hosts the live app | HTTPS, secrets and restarts handled; no server to manage |

## Run it yourself

You need [uv](https://docs.astral.sh/uv/) and a free [Groq API key](https://console.groq.com/keys).

```sh
git clone https://github.com/mohit6603/Electric-vehicle-Policy-RAG.git
cd Electric-vehicle-Policy-RAG
uv sync                        # installs the exact locked versions
cp .env.example .env           # then put your key in .env: GROQ_API_KEY=...
uv run ev-rag build-index      # first time only: downloads models (~0.6 GB), indexes 804 chunks (~5 min on a laptop CPU)
uv run ev-rag serve            # open http://127.0.0.1:7860
```

No GPU or Ollama is needed. Search runs on your computer; only your question and the relevant excerpts are sent
to Groq. Keep `.env` private: it is listed in `.gitignore`.

| Command | What it does |
|---|---|
| `uv run ev-rag ask "What road tax exemption applies to e-cars?" -j Delhi` | Ask from the terminal |
| `uv run ev-rag ask "..." -j Delhi --baseline` | Same, with the original search, for comparison |
| `uv run ev-rag check` | Check the index and models load, without calling Groq |
| `uv run ev-rag eval --retrieval-only` | Search quality on the test set; no key needed (~2 min) |
| `uv run ev-rag eval --judge` | Full evaluation with answer quality (needs a key; ~2 h because of Groq's rate limit) |
| `uv run ev-rag ingest` | Rebuild the processed pages and chunks from the PDFs |
| `uv run ev-rag team-eval --freeze` | Formal evaluation with team-written questions, after source review |

## Project structure

```text
Electric-vehicle-Policy-RAG/
├── src/ev_policy_rag/          The application (3,882 lines)
│   ├── ingest/                 PDF pages → linked pages → chunks, with fact checks per state
│   ├── corpus.py               Loads chunks, pages and rules; refuses anything that changed
│   ├── embeddings.py           FastEmbed wrapper with nomic's search prefixes
│   ├── index.py                Builds and reopens the Chroma index
│   ├── routing.py              Which state? In scope? Specific enough?
│   ├── retrieval.py            Meaning + keyword search, merging, re-ranking, evidence collection
│   ├── answer.py               Prompt, Groq call, citation checks, answer formatting
│   ├── guards.py               Refusals for topics whose sources need human review
│   ├── followup.py             Rewrites follow-up questions into full questions
│   ├── assistant.py            Main entry point; turns every failure into a clear message
│   ├── ui.py, highlight.py     The Workbench web app
│   ├── telemetry.py            Timing, tokens and cost for each request
│   ├── evaluation/             Test-set metrics, AI grader, formal team evaluation
│   └── cli.py                  The `ev-rag` command
├── tests/                      93 tests (841 lines), offline
├── data/
│   ├── policies/               The 34 original PDFs
│   ├── ocr/                    AI-assisted OCR text for 49 scanned or Hindi/Marathi pages
│   ├── processed/              pages.jsonl, chunks.jsonl and a check report per state
│   ├── source_manifest.json    Title, date, official URL, page list and fingerprint of every PDF
│   └── retrieval_rules.json    Amendment notes, replaced text, required pages, review guards
├── evaluation/                 dev_cases.json (62 questions), RESULTS.md, raw results
├── docs/                       Architecture, evaluation and data guides; screenshot
├── EV Policy Assistant.ipynb   Step-by-step walkthrough of the pipeline
├── deploy/                     Hosting guides: azure/ (the live app) and huggingface/
├── Dockerfile                  Container with models and index built in
└── .github/workflows/          ci.yml: lint and tests on every push; publish-image.yml: image on version tags
```

## Testing

```sh
uv run pytest            # 93 tests in about 20 seconds
uv run ruff check src tests
```

The tests replace the real models with simple stand-ins, so they need no downloads or keys and give the same
result every time. They check that:

- ingestion reproduces the committed pages and chunks **byte for byte**
- a changed chunk, a broken rule or a stale index is refused
- state names and abbreviations route correctly ("UP", "Tamilnadu", "NCT of Delhi"), and the word "up" doesn't
- search stays inside the chosen state and replaced text never reaches the model
- made-up citations, links and cut-off answers are withheld
- Groq errors (bad key, rate limit, timeout, outage) become clear messages
- follow-ups, compare mode, the web app's HTTP endpoint and the evaluation metrics all work

## Put it online

The `Dockerfile` downloads the models and builds the index while the image is built, so the app starts in
seconds.

**Azure Container Apps ([the live app](https://ev-policy-assistant.salmonriver-c47c310c.centralindia.azurecontainerapps.io/)).** Pushing a version tag such as `v0.2.0` makes GitHub Actions
build the image and publish it to `ghcr.io/mohit6603/electric-vehicle-policy-rag`. Azure runs it on 2 vCPU and
4 GiB with the Groq key stored as a secret. Commands, sizing and cost: [deploy/azure/README.md](deploy/azure/README.md).

**Hugging Face Spaces (free).**

1. Create a new Space with the **Docker** SDK and add `GROQ_API_KEY` under *Settings → Secrets*.
2. Push this repository to the Space, using [deploy/huggingface/README.md](deploy/huggingface/README.md) as the
   Space's `README.md`.

Or run the container anywhere:

```sh
docker build -t ev-policy-assistant .
docker run -p 7860:7860 -e GROQ_API_KEY=your_key ev-policy-assistant
```

## Monitoring

Every request adds one line to `logs/requests.jsonl` with the time spent on each step, tokens used and estimated
cost. Question text is not stored unless you set `EV_RAG_LOG_QUESTIONS=1`. For full traces, set
`LANGSMITH_TRACING=true` and `LANGSMITH_API_KEY`; LangChain sends them automatically.

## Words used here

| Term | Meaning |
|---|---|
| **RAG** | Retrieval-augmented generation: find relevant text first, then have an AI answer only from it |
| **Chunk** | A 1,000-character piece of a page, the unit that search works on |
| **Embedding** | A list of numbers that represents what a piece of text means; similar meanings get similar numbers |
| **BM25** | A classic keyword-search formula that rewards rare words that match exactly |
| **RRF** | Reciprocal rank fusion: merges two ranked lists by rewarding items both lists rank highly |
| **Re-ranker** | A model that reads the question and each candidate together and scores how well they match |
| **Hit@1** | How often the page that prints the answer is the very first search result |
| **OCR** | Reading text from a scanned image; here the readings are AI-assisted and marked for team review |

## Limits

- **Not legal or financial advice.** The app describes what the supplied documents say. It does not confirm
  whether a benefit is still open, whether funds remain, or whether a particular person qualifies.
- **Sources still need team review.** The documents are dated up to 23 September 2026. Review status for every
  PDF is in [data/source_manifest.json](data/source_manifest.json), and OCR readings are marked as AI-assisted.
- **The test set is AI-drafted.** A test confirms every expected fact is printed on its labelled page, but no
  person has independently reviewed the 62 questions yet. Treat the numbers as development measurements.
- **Adding a state takes some manual work.** You add its PDFs to the manifest, a page-linking function in
  `ingest/rules.py` and notes in `retrieval_rules.json`. Search itself needs no per-state tuning.

The original course notebook pipeline and its stage-by-stage checks remain in the Git history.
