import gzip
import json
from collections.abc import Sequence
from pathlib import Path

import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from coach.config import Settings, get_settings
from coach.db.models import InstalledLanguage, Lexeme, Source, WordForm
from coach.db.session import SessionFactory
from coach.exercises.build import lesson_from_note
from coach.languages.download import DownloadError, fetch_abstract
from coach.languages.importers import build_vocabulary
from coach.languages.install import (
    InstallContext,
    install,
    needed_downloads,
    refresh_grammar,
)
from coach.languages.pack import LanguagePack, load_packs
from coach.rag.index import Collection
from coach.rag.search import search
from coach.services import knowledge, learners, vocabulary
from tests.fake_language import FakeEmbedder, form_of, write_pack
from tests.fake_server import FakeServer, Reply

PACKS = load_packs(get_settings().languages_dir)


def ignore(_step: str, _fraction: float) -> None:
    pass


@pytest.fixture
def context(tmp_path: Path, session_factory: SessionFactory, server: FakeServer) -> InstallContext:
    server.on("/crossref/10.1111/lang.12479", Reply({"message": {"abstract": "About spacing."}}))
    settings = Settings(data_dir=tmp_path, crossref_url=f"{server.url}/crossref/")
    return InstallContext(settings, session_factory, FakeEmbedder())


@pytest.fixture
def pack(tmp_path: Path, server: FakeServer) -> LanguagePack:
    write_pack(tmp_path / "languages", server)
    return load_packs(tmp_path / "languages")["eo"]


# --- Every real language folder --------------------------------------------------------


@pytest.mark.parametrize("pack", PACKS.values(), ids=PACKS)
def test_language_folder_is_complete(pack: LanguagePack):
    assert pack.manifest.name and pack.manifest.native_name
    for download in pack.manifest.downloads.by_name().values():
        assert download.url.scheme == "https"
    assert pack.grammar, "write at least one grammar note"
    assert len({note.title for note in pack.grammar}) == len(pack.grammar)
    for note in pack.grammar:
        assert len(lesson_from_note(note.text)[1]) >= 3, f"{note.key} needs more examples"


# --- Installing -----------------------------------------------------------------------


def test_a_new_language_needs_no_code(context: InstallContext, pack: LanguagePack):
    steps = []
    install(context, pack, lambda step, fraction: steps.append((step, fraction)))

    with context.sessions() as session:
        words = session.scalars(select(Lexeme).order_by(Lexeme.frequency_rank)).all()
        # "kato" and "esti" also get the counts of their other forms. The vulgar meaning is gone.
        assert [(w.lemma, w.pos, w.gloss) for w in words] == [
            ("esti", "verb", "to be"),
            ("kato", "noun", "cat"),
            ("granda", "adjective", "big"),
            ("domo", "noun", "house; home"),
        ]
        assert {w.cefr_level for w in words} == {"A1"}

        [found] = knowledge.find_words(session, "eo", "katoj")
        assert found.lemma == "kato"
        [sentence] = knowledge.find_sentences(session, found.id)
        assert (sentence.text, sentence.translation) == ("Kato estas granda.", "A cat is big.")

        [note] = knowledge.list_grammar(session, "eo")
        assert (note.key, note.cefr_level) == ("plural", "A1")
        assert len(knowledge.list_techniques(session)) == 10
        assert session.get_one(Source, "kim-webb-2022").abstract == "About spacing."
        assert session.get_one(Source, "li-2010").abstract is None
        [top, *_] = search(
            session,
            context.embedder,
            "cat",
            languages=["eo"],
            collections=[Collection.VOCABULARY],
        )
        assert top.document.key == "kato-noun"

    fractions = [fraction for _, fraction in steps]
    assert fractions == sorted(fractions) and fractions[-1] < 1
    assert not (context.settings.data_dir / "downloads" / "eo").exists()


def test_choosing_what_a_spelling_means(tmp_path: Path):
    def entry(word: str, pos: str, *glosses: str, forms: Sequence[str] = ()) -> dict:
        senses = [{"glosses": [gloss]} for gloss in glosses]
        return {
            "word": word,
            "pos": pos,
            "senses": senses,
            "forms": [{"form": form} for form in forms],
        }

    entries = [
        # A verb whose forms are everywhere, and a noun with more meanings but rare forms
        entry("poder", "noun", "power", "proxy", "authority", forms=["poderes"]),
        entry("poder", "verb", "can (be able (to))", forms=["puede"]),
        form_of("puede", "verb", "poder"),
        # A grammar word that is also the name of a letter
        entry("te", "noun", "The name of the Latin script letter T"),
        entry("te", "pron", "you"),
        # A noun that looks like a form of a far more common verb
        entry("son", "noun", "sound"),
        form_of("son", "verb", "ser"),
        entry("ser", "verb", "to be"),
    ]
    # Left out when the main meaning is vulgar, even if a later one isn't
    rude, egg = entry("fi", "noun", "rude", "a kind of person"), entry("ovo", "noun", "egg", "rude")
    rude["senses"][0]["tags"] = egg["senses"][1]["tags"] = ["vulgar"]
    entries += [rude, entry("fi", "adj", "stingy"), egg]
    path = tmp_path / "dictionary"
    path.write_bytes(gzip.compress("\n".join(map(json.dumps, entries)).encode()))
    counts = {"poder": 50, "puede": 500, "poderes": 5, "te": 400, "son": 900, "ser": 300}
    counts |= {"fi": 800, "ovo": 40}
    words = {word.lemma: word for word in build_vocabulary(path, counts, 10)}

    assert (words["poder"].pos, words["poder"].glosses) == ("verb", ["can"])
    assert (words["te"].pos, words["te"].glosses) == ("pronoun", ["you"])
    assert words["ser"].rank == 1
    assert "son" in words["ser"].forms
    assert "fi" not in words
    assert words["ovo"].glosses == ["egg"]
    assert words["son"].rank == len(words)


def test_word_lookup_by_meaning(context: InstallContext, pack: LanguagePack):
    install(context, pack, ignore)
    with context.sessions() as session:
        lemmas = {
            query: [word.lemma for word in knowledge.find_words(session, "eo", query)]
            for query in ("home", "be", "HOUSE ", "ous", "%")
        }
    assert lemmas == {"home": ["domo"], "be": ["esti"], "HOUSE ": ["domo"], "ous": [], "%": []}


def test_installing_again_keeps_progress(context: InstallContext, pack: LanguagePack):
    install(context, pack, ignore)
    with context.sessions.begin() as session:
        learner = learners.create_learner(session, "Ana", ["eo"])
        [kato] = knowledge.find_words(session, "eo", "kato")
        vocabulary.start_learning(session, learner.id, [kato.id])
        learner_id, lexeme_id = learner.id, kato.id

    install(context, pack, ignore)
    with context.sessions() as session:
        [word] = vocabulary.due_words(session, learner_id, "eo")
        assert (word.lexeme_id, word.lexeme.lemma) == (lexeme_id, "kato")
        assert session.scalar(select(func.count()).select_from(Lexeme)) == 4
        forms = session.scalars(select(WordForm.form).where(WordForm.lexeme_id == lexeme_id))
        assert set(forms) == {"kato", "katoj"}


def test_changed_notes_are_reindexed_without_downloading(
    context: InstallContext, pack: LanguagePack, tmp_path: Path, server: FakeServer
):
    install(context, pack, ignore)
    requests = len(server.requests)
    note = tmp_path / "languages" / "eo" / "grammar" / "plural.md"
    note.write_text("---\ntitle: Plurals\nlevel: A2\n---\nNouns take -j.\n", encoding="utf-8")

    refresh_grammar(context, load_packs(tmp_path / "languages").values())
    with context.sessions() as session:
        assert knowledge.get_grammar_note(session, "eo", "plural").text == "Nouns take -j."
        [point] = knowledge.list_grammar(session, "eo")
        assert (point.title, point.cefr_level) == ("Plurals", "A2")
    assert len(server.requests) == requests


def test_two_languages_live_side_by_side(
    context: InstallContext, pack: LanguagePack, tmp_path: Path, server: FakeServer
):
    write_pack(tmp_path / "second", server, code="ido")
    install(context, pack, ignore)
    install(context, load_packs(tmp_path / "second")["ido"], ignore)
    with context.sessions() as session:
        assert knowledge.installed_languages(session) == {"eo", "ido"}
        for code in ("eo", "ido"):
            [word] = knowledge.find_words(session, code, "kato")
            assert word.language == code
            found = search(
                session,
                context.embedder,
                "plural nouns",
                languages=[code],
                collections=[Collection.GRAMMAR],
            )
            assert [p.document.language for p in found] == [code]


def test_a_failed_download_changes_nothing(
    context: InstallContext, pack: LanguagePack, server: FakeServer
):
    server.on("/translations", Reply("gone", 404))
    with pytest.raises(DownloadError, match="Couldn't download"):
        install(context, pack, ignore)
    with context.sessions() as session:
        for table in (InstalledLanguage, Lexeme, Source):
            assert session.scalar(select(func.count()).select_from(table)) == 0
    assert not list((context.settings.data_dir / "downloads").rglob("*.part"))


def test_the_download_list_shrinks_once_shared_parts_are_there(
    context: InstallContext, pack: LanguagePack
):
    before = [item.title for item in needed_downloads(context, pack)]
    install(context, pack, ignore)
    after = [item.title for item in needed_downloads(context, pack)]
    assert set(before) - set(after) == {"Research summaries"}


def test_abstracts_are_cleaned_and_optional(server: FakeServer):
    raw = "<jats:title>Abstract</jats:title><jats:p>Spacing  <jats:b>helps</jats:b> a lot.</jats:p>"
    server.on("/10.1/a", Reply({"message": {"abstract": raw}}))
    server.on("/10.1/b", Reply({"message": {}}))
    assert fetch_abstract("10.1/a", f"{server.url}/") == "Spacing helps a lot."
    assert fetch_abstract("10.1/b", f"{server.url}/") is None
    assert fetch_abstract("10.1/missing", f"{server.url}/") is None


def test_a_folder_must_match_its_code(tmp_path: Path, server: FakeServer, session: Session):
    write_pack(tmp_path, server)
    (tmp_path / "eo").rename(tmp_path / "xx")
    with pytest.raises(ValueError, match="must match its folder"):
        load_packs(tmp_path)
