"""Token counts for request budgets.

Groq's free plan rejects a request whose prompt plus expected answer is over 8,000 tokens, so the evidence
is budgeted in tokens before anything is sent. The answer model's own tokenizer gives exact counts; it is a
28 MB download, cached with the other models. Without it (offline, or in tests) an estimate is used that
was never below the real count on this corpus's prompts, so it errs on the side of sending less.
"""
from __future__ import annotations

import logging
import math
import threading
from pathlib import Path

log = logging.getLogger(__name__)

# Hugging Face repositories whose tokenizer.json is the tokenizer of the Groq model with the same name.
TOKENIZER_REPOS = {'openai/gpt-oss-120b': 'openai/gpt-oss-120b', 'openai/gpt-oss-20b': 'openai/gpt-oss-20b'}

# Tokens the chat template adds around the messages (Groq counted 74 more than the message text).
TEMPLATE_TOKENS = 80


def estimate_tokens(text: str) -> int:
    """Upper-bound estimate. English, numbers and tables run about 4.4 characters per gpt-oss token and
    Marathi (Devanagari) about 3; these divisors were never below the real count on the test prompts."""
    ascii_chars = sum(char < '\x80' for char in text)
    return math.ceil(ascii_chars / 3.8 + (len(text) - ascii_chars) / 2.5)


class TokenCounter:
    """Counts tokens with the answer model's tokenizer, loaded on first use; falls back to the estimate."""

    def __init__(self, repo: str | None = None, cache_dir: Path | None = None):
        self.repo = repo
        self.cache_dir = cache_dir
        self._tokenizer = None
        self._tried = False
        self._lock = threading.Lock()

    def load(self) -> bool:
        """True when the exact tokenizer is available."""
        with self._lock:
            if not self._tried:
                self._tried = True
                if self.repo:
                    try:
                        from huggingface_hub import hf_hub_download
                        from tokenizers import Tokenizer
                        path = hf_hub_download(self.repo, 'tokenizer.json',
                                               cache_dir=str(self.cache_dir) if self.cache_dir else None)
                        self._tokenizer = Tokenizer.from_file(path)
                    except Exception as error:  # offline or blocked: budgets use the estimate instead
                        log.warning('Tokenizer %s unavailable (%s); estimating token counts.',
                                    self.repo, type(error).__name__)
        return self._tokenizer is not None

    @property
    def exact(self) -> bool:
        return self.load()

    @property
    def method(self) -> str:
        return f'{self.repo} tokenizer' if self.load() else 'character estimate'

    def __call__(self, text: str) -> int:
        if not self.load():
            return estimate_tokens(text)
        return len(self._tokenizer.encode(text, add_special_tokens=False).ids)
