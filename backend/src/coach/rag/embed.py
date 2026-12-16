"""Turning text into vectors, always on this machine."""

import os
from collections.abc import Sequence
from functools import cached_property
from pathlib import Path
from typing import Protocol

import numpy as np

from coach.services.errors import NotReadyError


class Embedder(Protocol):
    name: str
    dimensions: int
    max_tokens: int

    def count_tokens(self, text: str) -> int: ...

    def embed(self, texts: Sequence[str]) -> list[np.ndarray]: ...


class LocalEmbedder:
    """A small model that places English and other languages in the same space."""

    name = "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"
    dimensions = 384
    max_tokens = 128

    def __init__(self, folder: Path):
        self._folder = folder

    def download(self) -> None:
        """Fetch the model. Only call this once the user has agreed."""
        self._open(allow_download=True)

    @property
    def is_downloaded(self) -> bool:
        return any(self._folder.rglob("*.onnx"))

    def count_tokens(self, text: str) -> int:
        return len(self._tokenizer.encode(text).ids)

    def embed(self, texts: Sequence[str]) -> list[np.ndarray]:
        return list(self._model.embed(texts, batch_size=32))

    @cached_property
    def _model(self):
        try:
            return self._open(allow_download=False)
        except Exception as error:  # the library raises different types for a missing file
            raise NotReadyError(
                "The search model isn't installed yet. Choose a language to set it up."
            ) from error

    @cached_property
    def _tokenizer(self):
        from tokenizers import Tokenizer

        # A copy without the cut-off, so that text which is too long can be noticed.
        model = self._model.model
        tokenizer = Tokenizer.from_str(model.tokenizer.to_str())  # pyright: ignore[reportAttributeAccessIssue]
        tokenizer.no_truncation()
        tokenizer.no_padding()
        return tokenizer

    def _open(self, allow_download: bool):
        os.environ.setdefault("HF_HUB_DISABLE_TELEMETRY", "1")
        os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")
        from fastembed import TextEmbedding  # slow to import, so only when needed
        from loguru import logger

        logger.disable("fastembed")  # it prints errors that we already handle
        return TextEmbedding(
            self.name,
            cache_dir=str(self._folder),
            threads=2,  # leaves an older laptop usable while it indexes
            local_files_only=not allow_download,
        )
