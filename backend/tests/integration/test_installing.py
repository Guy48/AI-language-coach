"""Installing a language: downloading, choosing words and indexing notes."""

import pytest
from sqlalchemy import select

from coach.config import Settings
from coach.context import AppContext, open_context
from coach.db.models import Document, Lexeme
from coach.languages.download import DownloadError, fetch_abstract
from coach.languages.install import InstallState, InstallStatus
from coach.rag.search import search
from coach.services import knowledge
from coach.services.errors import NotReadyError
from tests.fakes.language import FakeEmbedder, write_pack
from tests.fakes.server import FakeServer
from tests.waiting import wait_for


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


def test_only_the_chosen_language_is_downloaded(settings: Settings, server: FakeServer):
    write_pack(settings.languages_dir, server, "io", "Ido")
    with open_context(settings, FakeEmbedder()) as context:
        assert context.packs.keys() == {"eo", "io"}
        assert server.requests == [], "nothing is downloaded before a language is chosen"
        context.installer.install(context.packs["eo"])
        assert not [path for path in server.requests if path.startswith("/io/")]
        with context.sessions() as session:
            assert knowledge.installed_languages(session) == {"eo"}
            assert knowledge.list_grammar(session, "io") == []


def test_a_failed_download_leaves_the_language_uninstalled(
    empty_context: AppContext, server: FakeServer
):
    del server.files["/eo/translations"]
    with pytest.raises(DownloadError, match="Couldn't download"):
        empty_context.installer.install(empty_context.packs["eo"])
    with empty_context.sessions() as session:
        assert knowledge.installed_languages(session) == set()


def wait_for_installation(context: AppContext) -> InstallStatus:
    return wait_for(
        lambda: context.installer.statuses["eo"],
        lambda status: status.state != InstallState.RUNNING,
    )


def test_a_failed_installation_says_why_and_can_be_tried_again(
    empty_context: AppContext, server: FakeServer
):
    file = server.files.pop("/eo/translations")
    empty_context.installer.start(empty_context.packs["eo"])
    status = wait_for_installation(empty_context)
    assert status.state == InstallState.FAILED
    assert "Couldn't download" in status.step

    server.files["/eo/translations"] = file
    empty_context.installer.start(empty_context.packs["eo"])
    assert wait_for_installation(empty_context).state == InstallState.DONE


def test_a_broken_file_is_reported_without_details(empty_context: AppContext, server: FakeServer):
    server.files["/eo/dictionary"] = b"not a compressed file"
    empty_context.installer.start(empty_context.packs["eo"])
    status = wait_for_installation(empty_context)
    assert status == InstallStatus(InstallState.FAILED, "Something went wrong. Try again.")
    with empty_context.sessions() as session:
        assert knowledge.installed_languages(session) == set()


def test_only_one_language_is_installed_at_a_time(empty_context: AppContext, server: FakeServer):
    empty_context.installer.statuses["io"] = InstallStatus(InstallState.RUNNING, "Starting")
    with pytest.raises(NotReadyError, match="still being installed"):
        empty_context.installer.start(empty_context.packs["eo"])
    assert server.requests == []


def test_the_search_model_is_also_asked_for(settings: Settings):
    with open_context(settings) as context, context.sessions() as session:
        titles = [item.title for item in context.installer.needed_downloads(context.packs["eo"])]
        assert "Search model" in titles
        with pytest.raises(NotReadyError, match="Install a language first"):
            search(session, context.embedder, "cats")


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
