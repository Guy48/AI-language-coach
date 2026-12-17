"""Downloading the materials for a language, after the user has agreed."""

import logging
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread

from pydantic import HttpUrl
from sqlalchemy import insert, select

from coach.config import Settings
from coach.db.models import Document, Lexeme, Sentence, SentenceWord, Source, Technique, WordForm
from coach.db.session import SessionFactory
from coach.languages.download import DownloadError, download, fetch_abstract
from coach.languages.importers import (
    ExampleSentence,
    Word,
    build_vocabulary,
    choose_sentences,
    read_frequencies,
)
from coach.languages.pack import Download, LanguagePack
from coach.rag.embed import Embedder, LocalEmbedder
from coach.rag.index import Collection, NewDocument, replace_documents
from coach.rag.techniques import load_research
from coach.services.errors import NotReadyError

logger = logging.getLogger(__name__)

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
    purpose="Abstracts of the papers behind each exercise",
    url=HttpUrl("https://api.crossref.org"),
    size_mb=0.1,
    source="Crossref",
    licence="Copyright of each publisher, for your own use",
    licence_url=HttpUrl("https://www.crossref.org/documentation/retrieve-metadata/"),
)


class InstallState(StrEnum):
    RUNNING = "running"
    DONE = "done"
    FAILED = "failed"


@dataclass(frozen=True)
class InstallStatus:
    state: InstallState
    # What is happening now, or what went wrong.
    step: str


class Installer:
    """Installs one language at a time, in the background."""

    def __init__(self, settings: Settings, sessions: SessionFactory, embedder: Embedder):
        self._settings = settings
        self._sessions = sessions
        self._embedder = embedder
        self.statuses: dict[str, InstallStatus] = {}

    def needed_downloads(self, pack: LanguagePack) -> list[Download]:
        downloads = list(pack.downloads.values())
        if self._needs_model():
            downloads.append(SEARCH_MODEL)
        if self._needs_research():
            downloads.append(RESEARCH_SUMMARIES)
        return downloads

    def start(self, pack: LanguagePack) -> None:
        if any(status.state == InstallState.RUNNING for status in self.statuses.values()):
            raise NotReadyError("Another language is still being installed.")
        self.statuses[pack.code] = InstallStatus(InstallState.RUNNING, "Starting")
        Thread(target=self._run, args=(pack,), daemon=True).start()

    def _run(self, pack: LanguagePack) -> None:
        try:
            self.install(pack)
            status = InstallStatus(InstallState.DONE, "Ready")
        except DownloadError as error:
            status = InstallStatus(InstallState.FAILED, str(error))
        except Exception:
            logger.exception("Installing %s failed", pack.name)
            status = InstallStatus(InstallState.FAILED, "Something went wrong. Try again.")
        self.statuses[pack.code] = status

    def install(self, pack: LanguagePack) -> None:
        """Words are saved last, because a language with words counts as installed."""
        with TemporaryDirectory() as folder:
            files = {}
            for name, item in pack.downloads.items():
                self._report(pack, f"Downloading: {item.title}")
                files[name] = Path(folder) / name
                download(str(item.url), files[name])
            if self._needs_model():
                self._report(pack, f"Downloading: {SEARCH_MODEL.title}")
                assert isinstance(self._embedder, LocalEmbedder)
                self._embedder.download()
            if self._needs_research():
                self._report(pack, f"Downloading: {RESEARCH_SUMMARIES.title}")
                self._add_research()

            self._report(pack, "Building the search index")
            self.index_grammar(pack)
            self._report(pack, "Choosing words and example sentences")
            words = build_vocabulary(
                files["dictionary"],
                read_frequencies(files["frequency"]),
                pack.vocabulary_size,
                pack.meanings,
                pack.leave_out,
            )
            sentences = choose_sentences(
                files["sentences"], files["translation_links"], files["translations"], words
            )
            self._save_words(pack.code, words, sentences)

    def index_grammar(self, pack: LanguagePack) -> None:
        """Index the grammar notes, unless they're already up to date."""
        notes = [NewDocument(**note.model_dump()) for note in pack.grammar]
        with self._sessions() as session:
            stored = session.scalars(
                select(Document).where(
                    Document.collection == Collection.GRAMMAR, Document.language == pack.code
                )
            )
            current = {NewDocument(d.key, d.title, d.text, d.level) for d in stored}
        if current != set(notes):
            replace_documents(self._sessions, self._embedder, Collection.GRAMMAR, pack.code, notes)

    def _report(self, pack: LanguagePack, step: str) -> None:
        self.statuses[pack.code] = InstallStatus(InstallState.RUNNING, step)

    def _needs_model(self) -> bool:
        return isinstance(self._embedder, LocalEmbedder) and not self._embedder.is_downloaded

    def _needs_research(self) -> bool:
        with self._sessions() as session:
            return session.scalar(select(Technique.key).limit(1)) is None

    def _add_research(self) -> None:
        research = load_research(self._settings.content_dir / "techniques.yaml")
        papers = []
        for source in research.sources:
            abstract = fetch_abstract(source.doi, self._settings.crossref_url)
            about = f"{source.authors} ({source.year}), {source.journal}."
            papers.append(
                NewDocument(source.id, source.title, f"{about}\n{source.note}\n{abstract}")
            )
        techniques = [
            NewDocument(t.key, t.name, f"What it is: {t.what}\nWhy it works: {t.why}")
            for t in research.techniques
        ]
        replace_documents(self._sessions, self._embedder, Collection.RESEARCH, "", papers)
        replace_documents(self._sessions, self._embedder, Collection.TECHNIQUES, "", techniques)

        with self._sessions.begin() as session:
            sources = {
                source.id: Source(
                    **source.model_dump(exclude={"doi", "note"}),
                    url=f"https://doi.org/{source.doi}",
                )
                for source in research.sources
            }
            session.add_all(
                Technique(
                    **technique.model_dump(exclude={"sources"}),
                    sources=[sources[id] for id in technique.sources],
                )
                for technique in research.techniques
            )

    def _save_words(
        self, language: str, words: list[Word], sentences: list[ExampleSentence]
    ) -> None:
        with self._sessions.begin() as session:
            lexemes = [
                Lexeme(
                    language=language,
                    lemma=word.lemma,
                    pos=word.pos,
                    gloss="; ".join(word.glosses),
                    frequency_rank=word.rank,
                    level=word.level,
                )
                for word in words
            ]
            rows = [
                Sentence(text=s.text, translation=s.translation, tatoeba_id=s.tatoeba_id)
                for s in sentences
            ]
            session.add_all([*lexemes, *rows])
            session.flush()
            session.execute(
                insert(WordForm),
                [
                    {"lexeme_id": lexeme.id, "form": form}
                    for lexeme, word in zip(lexemes, words, strict=True)
                    for form in word.forms
                ],
            )
            session.execute(
                insert(SentenceWord),
                [
                    {"sentence_id": row.id, "lexeme_id": lexemes[index].id}
                    for row, sentence in zip(rows, sentences, strict=True)
                    for index in sentence.words
                ],
            )
