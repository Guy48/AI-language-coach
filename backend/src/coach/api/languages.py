"""Choosing languages, and downloading their materials with the user's permission."""

from typing import Literal

from fastapi import APIRouter
from pydantic import BaseModel, ConfigDict

from coach.api.context import Context
from coach.languages.install import InstallState
from coach.languages.pack import Download, get_pack
from coach.services import knowledge
from coach.services.errors import NotReadyError

router = APIRouter(tags=["languages"])


class InstallOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    state: InstallState
    step: str


class LanguageOut(BaseModel):
    code: str
    name: str
    native_name: str
    # With {name} where the learner's name goes.
    greeting: str
    installed: bool
    # What installing it now would fetch.
    downloads: list[Download]
    # Set once an installation has started.
    installation: InstallOut | None


class ConsentIn(BaseModel):
    # The app never downloads anything without the user's agreement.
    agreed: Literal[True]


@router.get("/languages")
def list_languages(context: Context) -> list[LanguageOut]:
    with context.sessions() as session:
        installed = knowledge.installed_languages(session)
    return [
        LanguageOut(
            code=pack.code,
            name=pack.name,
            native_name=pack.native_name,
            greeting=pack.greeting,
            installed=pack.code in installed,
            downloads=context.installer.needed_downloads(pack),
            installation=context.installer.statuses.get(pack.code),  # pyright: ignore[reportArgumentType]
        )
        for pack in context.packs.values()
    ]


@router.post("/languages/{code}/install", status_code=202)
def install_language(code: str, consent: ConsentIn, context: Context) -> None:
    """Start downloading. The language list shows the progress."""
    pack = get_pack(context.packs, code)
    with context.sessions() as session:
        if code in knowledge.installed_languages(session):
            raise NotReadyError(f"{pack.name} is already installed.")
    context.installer.start(pack)
