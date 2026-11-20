# EV Policy Assistant: works as a Hugging Face Docker Space or any container host.
# Models and the index are built into the image, so the container starts in seconds.
FROM python:3.12-slim

COPY --from=ghcr.io/astral-sh/uv:0.12.10 /uv /bin/uv

# Hugging Face Spaces run containers as user 1000.
RUN useradd -m -u 1000 user
USER user
ENV HOME=/home/user \
    PATH=/home/user/app/.venv/bin:$PATH \
    PYTHONUNBUFFERED=1 \
    UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    HF_HUB_DISABLE_XET=1 \
    TOKENIZERS_PARALLELISM=false \
    EV_RAG_LOG_PATH=/tmp/ev-rag/requests.jsonl
WORKDIR /home/user/app

COPY --chown=user pyproject.toml uv.lock README.md ./
RUN uv sync --frozen --no-dev --no-install-project

COPY --chown=user src ./src
COPY --chown=user data ./data
RUN uv sync --frozen --no-dev

# Download the embedding and reranker models and embed the corpus once, at build time.
RUN ev-rag build-index && ev-rag check

EXPOSE 7860
CMD ["ev-rag", "serve", "--host", "0.0.0.0", "--port", "7860", "--build-index-if-missing"]
