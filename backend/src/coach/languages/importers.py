"""Turns downloaded files into a vocabulary and example sentences, for any language."""

import bz2
import gzip
import json
import re
from collections import Counter, defaultdict
from collections.abc import Collection, Container, Iterator, Mapping
from dataclasses import dataclass, field
from pathlib import Path

from coach.languages.pack import Meaning

# Kaikki's names for word types, and ours. Names, letters and prefixes aren't vocabulary.
CONTENT_POS = {"noun": "noun", "verb": "verb", "adj": "adjective"}
FUNCTION_POS = {
    "adv": "adverb",
    "prep": "preposition",
    "conj": "conjunction",
    "pron": "pronoun",
    "det": "determiner",
    "article": "article",
    "num": "number",
    "intj": "interjection",
    "particle": "particle",
    "contraction": "contraction",
}
POS = CONTENT_POS | FUNCTION_POS
# The small, closed groups of words that hold sentences together.
GRAMMAR_POS = {
    "preposition", "conjunction", "pronoun", "determiner", "article", "contraction",
}  # fmt: skip

# Meanings that don't belong in a beginner's word list.
SKIPPED_SENSES = {
    "alt-of", "archaic", "dated", "derogatory", "ethnic", "form-of", "historical", "literary",
    "obsolete", "offensive", "rare", "slur", "vulgar",
}  # fmt: skip
# A word whose main meaning is one of these is left out altogether.
UNSUITABLE = {"offensive", "slur", "vulgar"}
AGENT_NOUN = re.compile(r"^agent noun of \w+\W*")
LETTER_NAME = re.compile(r"^(the )?name of the .*letter", re.IGNORECASE)
# Rows in Kaikki's form lists that describe the table, or name the helper verb ("haben").
NOT_FORMS = {"table-tags", "inflection-template", "class", "romanization", "auxiliary"}

GLOSSES_PER_WORD = 3
SENTENCE_LENGTH = range(3, 13)
SENTENCES_PER_WORD = 6

# The most common 500 words are roughly A1, and so on. This is an estimate, not an official list.
LEVELS = ((500, "A1"), (1000, "A2"), (2000, "B1"), (4000, "B2"))


@dataclass
class Word:
    lemma: str
    pos: str
    glosses: list[str]
    forms: set[str] = field(default_factory=set)
    rank: int = 0

    @property
    def level(self) -> str:
        return next((level for limit, level in LEVELS if self.rank <= limit), "C1")


@dataclass(frozen=True)
class ExampleSentence:
    tatoeba_id: int
    text: str
    translation: str
    # Positions in the vocabulary list.
    words: frozenset[int]


def tokenize(text: str, known: Container[str] = ()) -> list[str]:
    """The words of a text, in lower case.

    "L'école" and "viens-tu" are two words: "l'" and "école", "viens" and "tu". "Aujourd'hui" and
    "peut-être" are one, if they are in `known`.
    """
    words = []
    for word in re.findall(r"[^\W\d_]+(?:['-][^\W\d_]+)*", straighten(text.lower())):
        while word not in known and (mark := re.search("['-]", word)):
            words.append(word[: mark.end()].rstrip("-"))
            word = word[mark.end() :]
        words.append(word)
    return words


def straighten(text: str) -> str:
    """Write every apostrophe the same way."""
    return text.replace("’", "'")


def read_frequencies(path: Path) -> dict[str, int]:
    frequencies = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        word, _, count = line.rpartition(" ")
        if word and count.isdigit():
            frequencies[word.lower()] = int(count)
    return frequencies


def build_vocabulary(
    dictionary: Path,
    frequencies: dict[str, int],
    size: int,
    meanings: Mapping[str, Meaning],
    leave_out: Collection[str],
) -> list[Word]:
    """Choose the most common dictionary words, counting every form of a word together.

    `meanings` and `leave_out` correct what the rules here get wrong for a language.
    """
    entries, form_of = _read_dictionary(dictionary, frequencies)
    best = {spelling: _usual_word(words, frequencies) for spelling, words in entries.items()}
    for spelling, meaning in meanings.items():
        if words := [word for word in entries.get(spelling, ()) if word.pos == meaning.pos]:
            best[spelling] = _usual_word(words, frequencies)
            best[spelling].glosses = [meaning.gloss]
    for spelling in leave_out:
        best.pop(spelling, None)

    scores: Counter[str] = Counter()
    for form, count in frequencies.items():
        parents = {parent for parent in form_of.get(form, ()) if parent in best and parent != form}
        own = best.get(form)
        is_own_word = own and (own.pos in GRAMMAR_POS | {"adverb"} or form in meanings)
        if own and (is_own_word or not parents):
            scores[form] += count
            continue
        # "Son" is both a Spanish noun (a sound) and a form of "ser" (they are). Share the count
        # by how common each word is in its other forms.
        shares = {parent: frequencies.get(parent, 0) + 1 for parent in parents}
        if own:
            shares[form] = max((frequencies.get(f, 0) for f in own.forms if f != form), default=0)
        total = sum(shares.values())
        for lemma, share in shares.items():
            scores[lemma] += round(count * share / total) if total else 0
        for parent in parents:
            best[parent].forms.add(form)

    words = [best[lemma] for lemma, _ in scores.most_common(size)]
    for rank, word in enumerate(words, start=1):
        word.rank = rank
        word.forms.add(word.lemma.lower())
        word.glosses = word.glosses[:GLOSSES_PER_WORD]
    return words


def _usual_word(words: list[Word], frequencies: dict[str, int]) -> Word:
    """Which word a spelling usually stands for, such as "poder": can, or power."""

    def use_of_other_forms(word: Word) -> int:
        return sum(frequencies.get(form, 0) for form in word.forms if form != word.lemma.lower())

    # German writes nouns with a capital. Elsewhere it is mostly names, like "Padre" for God.
    words = [word for word in words if word.lemma.islower()] or words
    if any(word.pos in GRAMMAR_POS for word in words):
        # These rarely have other forms. Many meanings are a better sign of the main word.
        grammar = [word for word in words if word.pos in GRAMMAR_POS | {"adverb"}]
        return max(grammar, key=lambda word: len(word.glosses))
    return max(words, key=lambda word: (use_of_other_forms(word), len(word.glosses)))


def _read_dictionary(
    path: Path, frequencies: dict[str, int]
) -> tuple[dict[str, list[Word]], dict[str, set[str]]]:
    """Keep only what matters for common words, since the whole file wouldn't fit in memory.

    The keys are in lower case, like the word frequencies.
    """
    entries: defaultdict[str, list[Word]] = defaultdict(list)
    form_of: defaultdict[str, set[str]] = defaultdict(set)
    seen, unsuitable = set(), set()
    with gzip.open(path, "rt", encoding="utf-8") as lines:
        for line in lines:
            entry = json.loads(line)
            lemma = entry.get("word", "")
            word = lemma.lower()
            if word not in frequencies or entry.get("pos") not in POS:
                continue
            if lemma.isupper():
                continue  # abbreviations and letters
            # The first meaning listed is the main one. "Huevo" (egg) stays, despite its slang.
            if word not in seen:
                seen.add(word)
                first = next(iter(entry.get("senses", ())), {})
                if UNSUITABLE & set(first.get("tags", ())):
                    unsuitable.add(word)
            glosses = []
            # "Mi" is listed as a form of "mío", but it is worth learning as its own word.
            own_word = POS[entry["pos"]] in GRAMMAR_POS
            skipped = SKIPPED_SENSES - {"form-of", "alt-of"} if own_word else SKIPPED_SENSES
            for sense in entry.get("senses", ()):
                tags = set(sense.get("tags", ()))
                if "agent" in tags:
                    tags.discard("form-of")  # "Lehrer" (teacher) isn't a form of "lehren" (teach)
                elif not own_word:
                    form_of[word].update(
                        target["word"].lower() for target in sense.get("form_of", ())
                    )
                if sense.get("glosses") and not skipped & tags:
                    glosses.append(_shorten(AGENT_NOUN.sub("", sense["glosses"][-1])))
            glosses = [gloss for gloss in dict.fromkeys(glosses) if gloss]
            if glosses:
                forms = {
                    form["form"].lower()
                    for form in entry.get("forms", ())
                    if not NOT_FORMS & set(form.get("tags", ()))
                    and tokenize(form["form"]) == [form["form"].lower()]
                }
                entries[word].append(Word(lemma, POS[entry["pos"]], glosses, forms))
    for word in unsuitable:
        entries.pop(word, None)
        form_of.pop(word, None)
    return entries, form_of


def _shorten(gloss: str) -> str:
    while (simpler := re.sub(r"\s*\([^()]*\)", "", gloss)) != gloss:
        gloss = simpler  # one layer of brackets at a time
    gloss = gloss.split(";")[0].strip(" .:,")
    return "" if len(gloss) > 80 or LETTER_NAME.match(gloss) else gloss


def choose_sentences(
    sentences: Path, links: Path, translations: Path, vocabulary: list[Word]
) -> list[ExampleSentence]:
    """Pick short sentences made only of vocabulary words, easiest first.

    Requiring known words also keeps out sentences with words the vocabulary leaves out, such
    as vulgar ones.
    """
    by_form: defaultdict[str, set[int]] = defaultdict(set)
    for index, word in enumerate(vocabulary):
        for form in word.forms:
            by_form[form].add(index)

    candidates = []
    for id, _, text in _rows(sentences, 3):
        tokens = tokenize(text, by_form)
        if len(tokens) in SENTENCE_LENGTH and all(token in by_form for token in tokens):
            hardest = max(min(by_form[token]) for token in tokens)
            words = frozenset(index for token in tokens for index in by_form[token])
            candidates.append((hardest, int(id), straighten(text), words))
    candidates.sort(key=lambda row: row[:2])

    wanted = {row[1] for row in candidates}
    link_of: dict[int, int] = {}
    for id, translation_id in _rows(links, 2):
        if int(id) in wanted:
            link_of.setdefault(int(id), int(translation_id))
    needed, english = set(link_of.values()), {}
    for id, _, text in _rows(translations, 3):
        if int(id) in needed:
            english[int(id)] = text

    uses: Counter[int] = Counter()
    chosen = []
    for _, id, text, words in candidates:
        translation = english.get(link_of.get(id, 0))
        if translation and any(uses[word] < SENTENCES_PER_WORD for word in words):
            uses.update(words)
            chosen.append(ExampleSentence(id, text, translation, words))
    return chosen


def _rows(path: Path, columns: int) -> Iterator[list[str]]:
    with bz2.open(path, "rt", encoding="utf-8") as lines:
        for line in lines:
            row = line.rstrip("\n").split("\t")
            if len(row) == columns:
                yield row
