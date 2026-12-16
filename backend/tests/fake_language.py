"""A tiny made-up language, to prove that a new one needs a folder and no code."""

import bz2
import gzip
import hashlib
import json
import re
from collections.abc import Sequence
from pathlib import Path

import numpy as np
import yaml

from tests.fake_server import FakeServer, Reply

FREQUENCIES = {
    "kato": 900,
    "estas": 800,
    "katoj": 300,
    "granda": 250,
    "domo": 200,
    "son": 150,
    "soni": 5,
}


def form_of(word: str, pos: str, parent: str) -> dict:
    sense = {"glosses": [f"a form of {parent}"], "tags": ["form-of"], "form_of": [{"word": parent}]}
    return {"word": word, "pos": pos, "senses": [sense]}


DICTIONARY = [
    {
        "word": "kato",
        "pos": "noun",
        "senses": [{"glosses": ["cat (animal)"]}, {"glosses": ["rude thing"], "tags": ["vulgar"]}],
        "forms": [{"form": "katoj", "tags": ["plural"]}, {"form": "x", "tags": ["table-tags"]}],
    },
    form_of("katoj", "noun", "kato"),
    {"word": "esti", "pos": "verb", "senses": [{"glosses": ["to be"]}]},
    form_of("estas", "verb", "esti"),
    {"word": "granda", "pos": "adj", "senses": [{"glosses": ["big; large"]}]},
    {"word": "domo", "pos": "noun", "senses": [{"glosses": ["house"]}, {"glosses": ["home"]}]},
    {"word": "Zamenhof", "pos": "name", "senses": [{"glosses": ["a surname"]}]},
]

# The second sentence has a word outside the vocabulary. The third has no translation.
SENTENCES = [(1, "La kato estas granda."), (2, "Kato estas granda."), (3, "Domo estas granda.")]
FREQUENCIES |= {"esti": 700}


PLURAL_NOTE = """\
Add -j to make a noun plural.

"Kato estas granda" is "A cat is big". "Katoj" is "Cats".

Common mistake: forgetting the "j", as in "du kato". The right form is "du katoj"."""


class FakeEmbedder:
    """Puts texts that share words close together. Counts one token for each word."""

    name = "fake"
    dimensions = 64
    max_tokens = 12

    def count_tokens(self, text: str) -> int:
        return len(text.split())

    def embed(self, texts: Sequence[str]) -> list[np.ndarray]:
        return [self._embed(text) for text in texts]

    def _embed(self, text: str) -> np.ndarray:
        vector = np.full(self.dimensions, 0.01)
        for word in re.findall(r"\w+", text.lower()):
            vector[hashlib.md5(word.encode()).digest()[0] % self.dimensions] += 1
        return vector


def write_pack(folder: Path, server: FakeServer, code: str = "eo") -> None:
    """Make the language folder, and serve its downloads from the fake server."""
    files = {
        "frequency": "\n".join(f"{word} {count}" for word, count in FREQUENCIES.items()).encode(),
        "dictionary": gzip.compress("\n".join(map(json.dumps, DICTIONARY)).encode()),
        "sentences": bz2.compress("\n".join(f"{id}\tepo\t{t}" for id, t in SENTENCES).encode()),
        "translation_links": bz2.compress(b"1\t11\n2\t12\n"),
        "translations": bz2.compress(b"11\teng\tThe cat is big.\n12\teng\tA cat is big.\n"),
    }
    for name, content in files.items():
        server.on(f"/{name}", Reply(content, content_type="application/octet-stream"))
    manifest = {
        "code": code,
        "name": "Esperanto",
        "native_name": "Esperanto",
        "vocabulary_size": 4,
        "downloads": {
            name: {
                "title": name,
                "purpose": "Testing",
                "url": f"{server.url}/{name}",
                "size_mb": 0.001,
                "source": "Nobody",
                "licence": "CC0",
                "licence_url": "https://creativecommons.org/publicdomain/zero/1.0/",
            }
            for name in files
        },
    }
    (folder / code / "grammar").mkdir(parents=True)
    (folder / code / "language.yaml").write_text(yaml.safe_dump(manifest), encoding="utf-8")
    (folder / code / "grammar" / "plural.md").write_text(
        f"---\ntitle: Plural nouns\nlevel: A1\n---\n{PLURAL_NOTE}\n", encoding="utf-8"
    )
