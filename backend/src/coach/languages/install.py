"""Downloading a language the user agreed to, and adding it to the database."""

import threading
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from enum import StrEnum

from pydantic import HttpUrl
from sqlalchemy import delete, insert, select
from sqlalchemy.orm import Session

from coach.config import Settings
from coach.db.models import (
    Document,
    GrammarPoint,
    InstalledLanguage,
    Lexeme,
    Sentence,
    SentenceWord,
    Source,
    Technique,
    WordForm,
)
from coach.db.session import SessionFactory
from coach.languages.download import DownloadError, download, fetch_abstract
from coach.languages.importers import (
    ExampleSentence,
    Word,
    build_vocabulary,
    choose_sentences,
    read_frequencies,
)
from coach.languages.pack import Download, GrammarNote, LanguagePack
from coach.rag.embed import Embedder, LocalEmbedder
from coach.rag.index import Collection, NewDocument, PreparedDocument, prepare, replace_documents
from coach.rag.techniques import ParsedTechnique, load_sources, parse_techniques

SEARCH_MODEL = Download(
    title="Search model",
    purpose="Finds relevant material by meaning, on this computer",
    url=HttpUrl("https://huggingface.co/Qdrant/paraphrase-multilingual-MiniLM-L12-v2-onnx-Q"),
    size_mb=250,
    source="Sentence Transformers, hosted by Hugging Face",
    licence="Apache 2.0",
    licence_url=HttpUrl("https://www.apache.org/licenses/LICENSE-2.0"),
)
RESEARCH_SUMMARIES = Download(
    title="Research summaries",
    purpose="Abstracts of the papers behind each exercise type",
    url=HttpUrl("https://api.crossref.org"),
    size_mb=0.1,
    source="Crossref",
    licence="Copyright of each publisher, for your own use",
    licence_url=HttpUrl("https://www.crossref.org/documentation/retrieve-metadata/"),
)

type Report = Callable[[str, float], None]


class Cancelled(Exception):
    """The app is closing."""


@dataclass(frozen=True)
class InstallContext:
    settings: Settings
    sessions: SessionFactory
    embedder: Embedder


def needed_downloads(context: InstallContext, pack: LanguagePack) -> list[Download]:
    """Everything installing this language would fetch right now."""
    downloads = list(pack.manifest.downloads.by_name().values())
    if _must_fetch_model(context):
        downloads.append(SEARCH_MODEL)
    if not _has_core_knowledge(context):
        downloads.append(RESEARCH_SUMMARIES)
    return downloads


def install(context: InstallContext, pack: LanguagePack, report: Report) -> None:
    """Download and import a language, or refresh one that is already installed.

    Nothing reaches the database until everything is ready, and it all arrives in one
    transaction. A refresh keeps word IDs, so nobody loses progress. `report` may raise to stop.
    """
    folder = context.settings.data_dir / "downloads" / pack.code
    files = {}
    wanted = pack.manifest.downloads.by_name()
    total = sum(item.size_mb for item in wanted.values()) * 1e6
    done = 0

    for name, item in wanted.items():
        files[name] = folder / name

        def on_bytes(count: int, title: str = item.title) -> None:
            nonlocal done
            done += count
            report(f"Downloading: {title}", 0.6 * min(done / total, 1))

        if not files[name].exists():
            report(f"Downloading: {item.title}", 0.6 * min(done / total, 1))
            download(str(item.url), files[name], on_bytes)

    if _must_fetch_model(context):
        report(f"Downloading: {SEARCH_MODEL.title}", 0.6)
        assert isinstance(context.embedder, LocalEmbedder)
        context.embedder.download()

    core = None
    if not _has_core_knowledge(context):
        report(f"Downloading: {RESEARCH_SUMMARIES.title}", 0.7)
        core = _load_core(context, lambda: report(f"Downloading: {RESEARCH_SUMMARIES.title}", 0.7))

    def importing(fraction: float) -> None:
        report("Choosing words and example sentences", fraction)

    importing(0.75)
    vocabulary = build_vocabulary(
        files["dictionary"],
        read_frequencies(files["frequency"]),
        pack.manifest.vocabulary_size,
        lambda: importing(0.75),
    )
    sentences = choose_sentences(
        files["sentences"],
        files["translation_links"],
        files["translations"],
        vocabulary,
        lambda: importing(0.85),
    )

    report("Building the search index", 0.9)
    grammar = prepare(context.embedder, [_grammar_document(note) for note in pack.grammar])
    words = prepare(context.embedder, [_word_document(word) for word in vocabulary])

    report("Saving", 0.98)
    with context.sessions.begin() as session:
        if core:
            _save_core(session, context.embedder, core)
        _save_grammar(session, pack.code, pack.grammar)
        _save_vocabulary(session, pack.code, vocabulary, sentences)
        replace_documents(session, context.embedder, Collection.GRAMMAR, pack.code, grammar)
        replace_documents(session, context.embedder, Collection.VOCABULARY, pack.code, words)
        session.merge(InstalledLanguage(language=pack.code))

    if not context.settings.keep_downloads:
        for file in files.values():
            file.unlink(missing_ok=True)
        folder.rmdir()


def refresh_grammar(context: InstallContext, packs: Iterable[LanguagePack]) -> None:
    """Re-index the notes of installed languages that changed with an app update."""
    for pack in packs:
        with context.sessions() as session:
            if session.get(InstalledLanguage, pack.code) is None:
                continue
            stored = {
                (row.key, row.title, row.text, row.cefr_level)
                for row in session.scalars(
                    select(Document).where(
                        Document.collection == Collection.GRAMMAR, Document.language == pack.code
                    )
                )
            }
        if stored == {(note.key, note.title, note.text, note.level) for note in pack.grammar}:
            continue
        prepared = prepare(context.embedder, [_grammar_document(note) for note in pack.grammar])
        with context.sessions.begin() as session:
            _save_grammar(session, pack.code, pack.grammar)
            replace_documents(session, context.embedder, Collection.GRAMMAR, pack.code, prepared)


# --- Knowledge shared by every language --------------------------------------------------


@dataclass(frozen=True)
class CoreKnowledge:
    techniques: list[ParsedTechnique]
    sources: list[Source]
    technique_documents: list[PreparedDocument]
    research_documents: list[PreparedDocument]


def _must_fetch_model(context: InstallContext) -> bool:
    return isinstance(context.embedder, LocalEmbedder) and not context.embedder.is_downloaded


def _has_core_knowledge(context: InstallContext) -> bool:
    with context.sessions() as session:
        return session.scalar(select(Technique.number).limit(1)) is not None


def _load_core(context: InstallContext, check: Callable[[], None]) -> CoreKnowledge:
    records = load_sources(context.settings.content_dir / "sources.yaml")
    markdown = context.settings.techniques_file.read_text(encoding="utf-8")
    techniques = parse_techniques(markdown, records)
    notes = {ref.source.id: ref.note for t in techniques for ref in t.references if ref.note}

    sources = []
    for record in records:
        check()
        sources.append(
            Source(
                **record.model_dump(include={"id", "authors", "year", "title", "journal"}),
                url=record.url,
                note=notes.get(record.id, ""),
                # A missing abstract is fine. The title and note are still searchable.
                abstract=fetch_abstract(record.doi, context.settings.crossref_url),
            )
        )
    return CoreKnowledge(
        techniques,
        sources,
        prepare(
            context.embedder,
            [
                NewDocument(t.key, t.name, f"What it is: {t.what}\nWhy it works: {t.why}")
                for t in techniques
            ],
        ),
        prepare(
            context.embedder,
            [
                NewDocument(
                    source.id,
                    source.title,
                    "\n".join(
                        filter(
                            None,
                            [
                                f"{source.authors} ({source.year}), {source.journal}.",
                                source.note,
                                source.abstract,
                            ],
                        )
                    ),
                )
                for source in sources
            ],
        ),
    )


def _save_core(session: Session, embedder: Embedder, core: CoreKnowledge) -> None:
    by_id = {source.id: source for source in core.sources}
    session.add_all(core.sources)
    session.add_all(
        Technique(
            number=t.number,
            key=t.key,
            name=t.name,
            what=t.what,
            why=t.why,
            sources=[by_id[reference.source.id] for reference in t.references],
        )
        for t in core.techniques
    )
    replace_documents(session, embedder, Collection.TECHNIQUES, "", core.technique_documents)
    replace_documents(session, embedder, Collection.RESEARCH, "", core.research_documents)


# --- One language --------------------------------------------------------------------------


def _grammar_document(note: GrammarNote) -> NewDocument:
    return NewDocument(note.key, note.title, note.text, note.level)


def _word_document(word: Word) -> NewDocument:
    return NewDocument(
        f"{word.lemma}-{word.pos}",
        word.lemma,
        f"{word.pos}, {'; '.join(word.glosses)}",
        word.cefr_level,
    )


def _save_grammar(session: Session, language: str, notes: Sequence[GrammarNote]) -> None:
    existing = {
        point.key: point
        for point in session.scalars(select(GrammarPoint).where(GrammarPoint.language == language))
    }
    for note in notes:
        point = existing.get(note.key) or GrammarPoint(language=language, key=note.key)
        point.title, point.cefr_level = note.title, note.level
        session.add(point)


def _save_vocabulary(
    session: Session, language: str, words: Sequence[Word], sentences: Sequence[ExampleSentence]
) -> None:
    ours = select(Lexeme.id).where(Lexeme.language == language)
    session.execute(delete(SentenceWord).where(SentenceWord.lexeme_id.in_(ours)))
    session.execute(delete(Sentence).where(Sentence.language == language))
    session.execute(delete(WordForm).where(WordForm.lexeme_id.in_(ours)))

    existing = {
        (lexeme.lemma, lexeme.pos): lexeme
        for lexeme in session.scalars(select(Lexeme).where(Lexeme.language == language))
    }
    for lexeme in existing.values():
        lexeme.frequency_rank = None  # set again below for words that are still in the list
    lexemes = []
    for word in words:
        lexeme = existing.get((word.lemma, word.pos)) or Lexeme(
            language=language, lemma=word.lemma, pos=word.pos
        )
        lexeme.gloss = "; ".join(word.glosses)
        lexeme.frequency_rank = word.rank
        lexeme.cefr_level = word.cefr_level
        lexemes.append(lexeme)
    session.add_all(lexemes)
    session.flush()

    forms = [
        {"lexeme_id": lexeme.id, "form": form}
        for lexeme, word in zip(lexemes, words, strict=True)
        for form in word.forms
    ]
    if forms:
        session.execute(insert(WordForm), forms)
    if not sentences:
        return
    ids = session.scalars(
        insert(Sentence).returning(Sentence.id, sort_by_parameter_order=True),
        [
            {
                "language": language,
                "text": sentence.text,
                "translation": sentence.translation,
                "tatoeba_id": sentence.tatoeba_id,
            }
            for sentence in sentences
        ],
    ).all()
    session.execute(
        insert(SentenceWord),
        [
            {"sentence_id": id, "lexeme_id": lexemes[index].id}
            for id, sentence in zip(ids, sentences, strict=True)
            for index in sentence.words
        ],
    )


# --- Running in the background ------------------------------------------------------------


class InstallState(StrEnum):
    RUNNING = "running"
    DONE = "done"
    FAILED = "failed"


@dataclass(frozen=True)
class InstallStatus:
    state: InstallState
    step: str
    fraction: float


class AlreadyInstallingError(Exception):
    """Only one language is installed at a time. The message is safe to show."""


class Installer:
    """Installs languages one at a time on a background thread."""

    def __init__(self, context: InstallContext):
        self._context = context
        self._lock = threading.Lock()
        self._closing = threading.Event()
        self._thread: threading.Thread | None = None
        self._statuses: dict[str, InstallStatus] = {}

    def needed_downloads(self, pack: LanguagePack) -> list[Download]:
        return needed_downloads(self._context, pack)

    def status(self, code: str) -> InstallStatus | None:
        """How the latest installation since the app started is going."""
        return self._statuses.get(code)

    def start(self, pack: LanguagePack) -> None:
        with self._lock:
            if self._thread and self._thread.is_alive():
                raise AlreadyInstallingError("Another language is still being installed.")
            self._statuses[pack.code] = InstallStatus(InstallState.RUNNING, "Starting", 0)
            self._thread = threading.Thread(target=self._run, args=(pack,), daemon=True)
            self._thread.start()

    def close(self) -> None:
        self._closing.set()
        if self._thread:
            self._thread.join(timeout=10)

    def _run(self, pack: LanguagePack) -> None:
        def report(step: str, fraction: float) -> None:
            if self._closing.is_set():
                raise Cancelled
            self._statuses[pack.code] = InstallStatus(InstallState.RUNNING, step, fraction)

        try:
            install(self._context, pack, report)
        except Cancelled:
            return
        except DownloadError as error:
            self._fail(pack, str(error))
        except Exception:
            self._fail(pack, "Something went wrong while installing. Check the server log.")
            raise
        else:
            self._statuses[pack.code] = InstallStatus(InstallState.DONE, "Ready", 1)

    def _fail(self, pack: LanguagePack, message: str) -> None:
        self._statuses[pack.code] = InstallStatus(InstallState.FAILED, message, 0)
