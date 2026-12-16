"""Fetching files over the internet, with progress and without leaving half-finished files."""

import re
from collections.abc import Callable
from pathlib import Path

import httpx2

TIMEOUT = httpx2.Timeout(60, connect=30)


class DownloadError(Exception):
    """A file couldn't be fetched. The message is safe to show to the user."""


def download(url: str, target: Path, on_bytes: Callable[[int], None]) -> None:
    """Save a file. `on_bytes` gets the size of each new piece, and may raise to stop early."""
    target.parent.mkdir(parents=True, exist_ok=True)
    partial = target.with_name(target.name + ".part")
    try:
        with (
            httpx2.stream(
                "GET",
                url,
                timeout=TIMEOUT,
                follow_redirects=True,
                headers={"Accept-Encoding": "identity"},  # save exactly the file that is offered
            ) as response,
            partial.open("wb") as file,
        ):
            response.raise_for_status()
            for piece in response.iter_raw():
                file.write(piece)
                on_bytes(len(piece))
        expected = response.headers.get("content-length")
        if expected and partial.stat().st_size != int(expected):
            raise DownloadError(f"The download from {httpx2.URL(url).host} was cut short.")
        partial.replace(target)
    except httpx2.HTTPError as error:
        raise DownloadError(
            f"Couldn't download from {httpx2.URL(url).host}. Check your connection and try again."
        ) from error
    finally:
        partial.unlink(missing_ok=True)


def fetch_abstract(doi: str, crossref_url: str) -> str | None:
    """A paper's summary from Crossref, or None if it has none or can't be reached."""
    try:
        response = httpx2.get(f"{crossref_url}{doi}", timeout=TIMEOUT, follow_redirects=True)
        response.raise_for_status()
        raw = response.json()["message"].get("abstract") or ""
    except (httpx2.HTTPError, ValueError, KeyError):
        return None
    text = re.sub(r"<jats:title>.*?</jats:title>", " ", raw, flags=re.DOTALL)
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", text)).strip() or None
