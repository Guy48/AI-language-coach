import gzip
import json
import time
from pathlib import Path

import pytest
from sqlalchemy import select

from coach.config import Settings
from coach.context import AppContext, open_context
from coach.db.models import Document, Lexeme
from coach.exercises.catalog import CATALOG
from coach.exercises.ready_made import lesson_from_note
from coach.languages.download import DownloadError, fetch_abstract
from coach.languages.importers import build_vocabulary
from coach.languages.install import InstallState, InstallStatus
from coach.languages.pack import LanguagePack, load_packs
from coach.rag.techniques import load_research
from coach.services import knowledge
from tests.fake_language import FakeEmbedder, form_of
from tests.fake_server import FakeServer

PACKS = load_packs(Settings().languages_dir)


# --- The real content ----------------------------------------------------------------------


@pytest.mark.parametrize("pack", PACKS.values(), ids=PACKS)
def test_every_note_has_enough_examples_to_practise_with(pack: LanguagePack):
    for note in pack.grammar:
        assert len(lesson_from_note(note.text)[1]) >= 3, f"{note.key} needs more examples"


@pytest.mark.parametrize("pack", PACKS.values(), ids=PACKS)
def test_every_language_can_greet(pack: LanguagePack):
    assert "{name}" in pack.greeting


def test_every_technique_cites_papers_that_exist():
    research = load_research(Settings().content_dir / "techniques.yaml")
    assert len(research.techniques) == 10
    assert all(technique.sources for technique in research.techniques)
    cited = {id for technique in research.techniques for id in technique.sources}
    assert cited == {source.id for source in research.sources}
    assert {exercise.source_id for exercise in CATALOG.values()} <= cited


# --- Installing -----------------------------------------------------------------------


def test_a_new_language_needs_no_code(empty_context: AppContext, server: FakeServer):
    abstract = {"abstract": "<jats:title>Abstract</jats:title><jats:p>About  spacing.</jats:p>"}
    server.add_json("/crossref/10.1111/lang.12479", {"message": abstract})
    pack = empty_context.packs["eo"]
    titles = {item.title for item in empty_context.installer.needed_downloads(pack)}
    empty_context.installer.install(pack)
    after = {item.title for item in empty_context.installer.needed_downloads(pack)}
    assert titles - after == {"Research summaries"}, "shared material is only fetched once"

    with empty_context.sessions() as session:
        assert knowledge.installed_languages(session) == {"eo"}
        words = session.scalars(select(Lexeme).order_by(Lexeme.frequency_rank)).all()
        # "kato" and "esti" also get the counts of their other forms. The vulgar meaning is gone.
        assert [(word.lemma, word.pos, word.gloss) for word in words] == [
            ("esti", "verb", "to be"),
            ("kato", "noun", "cat"),
            ("granda", "adjective", "big"),
            ("domo", "noun", "house; home"),
        ]
        [sentence] = knowledge.find_sentences(session, words[1].id, limit=5)
        assert (sentence.text, sentence.translation) == ("Kato estas granda.", "A cat is big.")
        [note] = knowledge.list_grammar(session, "eo")
        assert (note.key, note.level) == ("plural", "A1")
        paper = session.scalars(select(Document).where(Document.key == "kim-webb-2022")).one()
        assert paper.text.endswith("About spacing.")


def test_a_failed_download_leaves_the_language_uninstalled(
    empty_context: AppContext, server: FakeServer
):
    del server.files["/translations"]
    with pytest.raises(DownloadError, match="Couldn't download"):
        empty_context.installer.install(empty_context.packs["eo"])
    with empty_context.sessions() as session:
        assert knowledge.installed_languages(session) == set()


def wait_for_installation(context: AppContext) -> InstallStatus:
    for _ in range(200):
        status = context.installer.statuses["eo"]
        if status.state != InstallState.RUNNING:
            return status
        time.sleep(0.05)
    raise AssertionError("The installation never finished.")


def test_a_failed_installation_says_why_and_can_be_tried_again(
    empty_context: AppContext, server: FakeServer
):
    file = server.files.pop("/translations")
    empty_context.installer.start(empty_context.packs["eo"])
    status = wait_for_installation(empty_context)
    assert status.state == InstallState.FAILED
    assert "Couldn't download" in status.step

    server.files["/translations"] = file
    empty_context.installer.start(empty_context.packs["eo"])
    assert wait_for_installation(empty_context).state == InstallState.DONE


def test_edited_notes_are_picked_up_at_the_next_start(
    context: AppContext, settings: Settings, server: FakeServer
):
    requests = len(server.requests)
    note = settings.languages_dir / "eo" / "grammar" / "plural.md"
    note.write_text("---\ntitle: Plurals\nlevel: A2\n---\nNouns take -j.\n", encoding="utf-8")
    with open_context(settings, FakeEmbedder()) as restarted, restarted.sessions() as session:
        changed = knowledge.get_grammar_note(session, "eo", "plural")
        assert (changed.title, changed.level, changed.text) == ("Plurals", "A2", "Nouns take -j.")
    assert len(server.requests) == requests, "nothing is downloaded again"


def test_a_missing_abstract_is_fine(server: FakeServer):
    assert fetch_abstract("10.1/missing", f"{server.url}/") == ""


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
    ]
    path = tmp_path / "dictionary"
    path.write_bytes(gzip.compress("\n".join(map(json.dumps, entries)).encode()))
    counts = {"poder": 50, "puede": 500, "poderes": 5, "te": 400, "son": 900, "ser": 300, "fi": 800}
    words = {word.lemma: word for word in build_vocabulary(path, counts, 10)}

    assert (words["poder"].pos, words["poder"].glosses) == ("verb", ["can"])
    assert (words["te"].pos, words["te"].glosses) == ("pronoun", ["you"])
    assert words["ser"].rank == 1 and "son" in words["ser"].forms
    assert "fi" not in words
