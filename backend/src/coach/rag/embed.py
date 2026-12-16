"""Turning text into vectors, always on this computer."""

from collections.abc import Sequence
from functools import cached_property
from pathlib import Path
from typing import Protocol

import numpy as np

from coach.services.errors import NotReadyError


class Embedder(Protocol):
    dimensions: int
    max_tokens: int

    def count_tokens(self, text: str) -> int: ...

    def embed(self, texts: Sequence[str]) -> list[np.ndarray]: ...


class LocalEmbedder:
    """A small model that works in many languages."""

    name = "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"
    dimensions = 384
    max_tokens = 128

    def __init__(self, folder: Path):
        self._folder = folder

    @property
    def is_downloaded(self) -> bool:
        return any(self._folder.rglob("*.onnx"))

    def download(self) -> None:
        self._open(local_files_only=False)

    def count_tokens(self, text: str) -> int:
        return len(self._tokenizer.encode(text).ids)

    def embed(self, texts: Sequence[str]) -> list[np.ndarray]:
        return list(self._model.embed(texts, batch_size=32))

    @cached_property
    def _model(self):
        if not self.is_downloaded:
            raise NotReadyError("There is nothing to search yet. Install a language first.")
        return self._open(local_files_only=True)

    @cached_property
    def _tokenizer(self):
        from tokenizers import Tokenizer

        # A copy that doesn't cut long text, so the real length can be counted.
        tokenizer = Tokenizer.from_str(self._model.model.tokenizer.to_str())  # pyright: ignore[reportAttributeAccessIssue]
        tokenizer.no_truncation()
        tokenizer.no_padding()
        return tokenizer

    def _open(self, *, local_files_only: bool):
        from fastembed import TextEmbedding  # slow to import, so only when it's needed

        return TextEmbedding(
            self.name, cache_dir=str(self._folder), threads=2, local_files_only=local_files_only
        )
