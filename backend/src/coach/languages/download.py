"""Fetching files and paper summaries over the internet."""

import re
from pathlib import Path

import httpx2

TIMEOUT = httpx2.Timeout(60)


class DownloadError(Exception):
    """A file couldn't be fetched. The message can be shown to the user."""


def download(url: str, target: Path) -> None:
    # Some of these files are archives. "identity" keeps them from being unpacked on the way.
    headers = {"Accept-Encoding": "identity"}
    try:
        with httpx2.stream(
            "GET", url, headers=headers, timeout=TIMEOUT, follow_redirects=True
        ) as response:
            response.raise_for_status()
            with target.open("wb") as file:
                for piece in response.iter_raw():
                    file.write(piece)
    except httpx2.HTTPError as error:
        raise DownloadError(f"Couldn't download {url}. Check your connection.") from error


def fetch_abstract(doi: str, crossref_url: str) -> str:
    """A paper's summary, or nothing if Crossref doesn't have it."""
    try:
        response = httpx2.get(f"{crossref_url}{doi}", timeout=TIMEOUT, follow_redirects=True)
        response.raise_for_status()
        abstract = response.json()["message"].get("abstract", "")
    except (httpx2.HTTPError, ValueError, KeyError):
        return ""
    without_title = re.sub(r"<jats:title>.*?</jats:title>", " ", abstract, flags=re.DOTALL)
    return " ".join(re.sub(r"<[^>]+>", " ", without_title).split())
