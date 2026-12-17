"""Turning downloaded files into a vocabulary."""

import gzip
import json
from pathlib import Path

import pytest

from coach.languages.importers import Word, build_vocabulary, tokenize
from coach.languages.pack import Meaning
from tests.fakes.language import form_of


def test_choosing_what_a_spelling_means(tmp_path: Path):
    def entry(word: str, pos: str, *glosses: str, forms: tuple[str, ...] = ()) -> dict:
        return {
            "word": word,
            "pos": pos,
            "senses": [{"glosses": [gloss]} for gloss in glosses],
            "forms": [{"form": form} for form in forms],
        }

    rude = entry("fi", "noun", "rude", "a kind of person")
    rude["senses"][0]["tags"] = ["vulgar"]
    entries = [
        # A verb whose forms are everywhere, and a noun with more meanings but rare forms
        entry("poder", "noun", "power", "proxy", "authority", forms=("poderes",)),
        entry("poder", "verb", "can (be able (to))", forms=("puede",)),
        form_of("puede", "verb", "poder"),
        # A grammar word that is also the name of a letter
        entry("te", "noun", "The name of the Latin script letter T"),
        entry("te", "pron", "you"),
        # A noun that looks like a form of a far more common verb
        entry("son", "noun", "sound"),
        form_of("son", "verb", "ser"),
        entry("ser", "verb", "to be"),
        # Left out, because its main meaning is vulgar
        rude,
        # German nouns have a capital, but "Padre" is only a name for God
        entry("Haus", "noun", "house", forms=("Häuser",)),
        entry("Padre", "noun", "God"),
        entry("padre", "noun", "father"),
        entry("SMS", "noun", "text message"),
        # The helper verb is listed with the forms, but isn't one
        entry("gehen", "verb", "to go") | {"forms": [{"form": "sein", "tags": ["auxiliary"]}]},
        entry("im", "contraction", "in the"),
        # Listed as a form of "lehren", but it is a word of its own
        entry("lehren", "verb", "to teach"),
        {
            "word": "Lehrer",
            "pos": "noun",
            "senses": [
                {
                    "glosses": ["agent noun of lehren: teacher; tutor"],
                    "tags": ["agent", "form-of"],
                    "form_of": [{"word": "lehren"}],
                }
            ],
        },
        # Corrected by the language's own settings
        entry("pas", "noun", "step", "pace"),
        entry("pas", "adv", "negation"),
        entry("stunden", "verb", "to defer", forms=("stunde",)),
        form_of("stunden", "noun", "Stunde"),
        entry("Stunde", "noun", "hour", forms=("Stunden",)),
    ]
    path = tmp_path / "dictionary"
    path.write_bytes(gzip.compress("\n".join(map(json.dumps, entries)).encode()))
    counts = {"poder": 50, "puede": 500, "poderes": 5, "te": 400, "son": 900, "ser": 300, "fi": 800}
    counts |= {"haus": 90, "häuser": 9, "padre": 80, "sms": 70, "im": 60, "pas": 50, "stunden": 40}
    counts |= {"stunde": 30, "gehen": 20, "lehren": 8, "lehrer": 12}
    meanings = {"pas": Meaning(pos="adverb", gloss="not")}
    vocabulary = build_vocabulary(path, counts, 20, meanings, leave_out=["stunden"])
    words = {word.lemma: word for word in vocabulary}

    assert (words["poder"].pos, words["poder"].glosses) == ("verb", ["can"])
    assert (words["te"].pos, words["te"].glosses) == ("pronoun", ["you"])
    assert words["ser"].rank == 1 and "son" in words["ser"].forms
    assert "fi" not in words
    assert words["Haus"].forms == {"haus", "häuser"}
    assert words["padre"].glosses == ["father"]
    assert words["im"].pos == "contraction"
    assert words["gehen"].forms == {"gehen"}
    assert words["Lehrer"].glosses == ["teacher"] and words["lehren"].forms == {"lehren"}
    assert (words["pas"].pos, words["pas"].glosses) == ("adverb", ["not"])
    assert "stunden" in words["Stunde"].forms
    assert not {"Padre", "SMS", "stunden"} & words.keys()


def test_joined_words_are_split_unless_they_are_known_as_one():
    known = {"l'", "école", "aujourd'hui", "peut-être"}
    assert tokenize("J’ai l'école aujourd’hui !", known) == [
        "j'",
        "ai",
        "l'",
        "école",
        "aujourd'hui",
    ]
    assert tokenize("jusqu'aujourd'hui", known) == ["jusqu'", "aujourd'hui"]
    assert tokenize("Viens-tu ? Peut-être.", known) == ["viens", "tu", "peut-être"]


@pytest.mark.parametrize(
    ("rank", "level"), [(1, "A1"), (500, "A1"), (501, "A2"), (4000, "B2"), (4001, "C1")]
)
def test_common_words_are_for_beginners(rank: int, level: str):
    assert Word("kato", "noun", ["cat"], rank=rank).level == level
