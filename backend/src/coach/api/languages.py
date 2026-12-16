"""Choosing languages and downloading their materials with the user's permission."""

from typing import Literal

from fastapi import APIRouter
from pydantic import BaseModel

from coach.api.dependencies import Context
from coach.context import AppContext
from coach.languages.install import InstallState
from coach.languages.pack import LanguagePack, get_pack
from coach.services import knowledge

router = APIRouter(tags=["languages"])


class DownloadOut(BaseModel):
    title: str
    purpose: str
    url: str
    size_mb: float
    source: str
    licence: str
    licence_url: str


class InstallOut(BaseModel):
    state: InstallState
    # What is happening now, or what went wrong.
    step: str
    fraction: float


class LanguageOut(BaseModel):
    code: str
    name: str
    native_name: str
    installed: bool
    # What installing it now would fetch. Shared files are listed until they are here.
    downloads: list[DownloadOut]
    # Set once an installation has started since the server did.
    installation: InstallOut | None


class ConsentIn(BaseModel):
    # Must be sent as true. The app never downloads anything without the user's agreement.
    agreed: Literal[True]


@router.get("/languages")
def list_languages(context: Context) -> list[LanguageOut]:
    with context.sessions() as session:
        installed = knowledge.installed_languages(session)
    return [_describe(context, pack, pack.code in installed) for pack in context.packs.values()]


@router.post("/languages/{code}/install", status_code=202)
def install_language(code: str, consent: ConsentIn, context: Context) -> LanguageOut:
    """Start downloading. Ask for the language list again to follow the progress."""
    pack = get_pack(context.packs, code)
    context.installer.start(pack)
    with context.sessions() as session:
        return _describe(context, pack, code in knowledge.installed_languages(session))


def _describe(context: AppContext, pack: LanguagePack, installed: bool) -> LanguageOut:
    status = context.installer.status(pack.code)
    return LanguageOut(
        code=pack.code,
        name=pack.manifest.name,
        native_name=pack.manifest.native_name,
        installed=installed,
        downloads=[
            DownloadOut(**item.model_dump(mode="json"))
            for item in context.installer.needed_downloads(pack)
        ],
        installation=InstallOut(**vars(status)) if status else None,
    )
