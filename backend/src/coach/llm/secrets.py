"""Where API keys are kept: the operating system's credential store, never the database."""

from contextlib import suppress
from typing import Protocol

import keyring
from keyring.errors import PasswordDeleteError

SERVICE = "language-coach"


class SecretStore(Protocol):
    def get(self, name: str) -> str | None: ...
    def set(self, name: str, value: str) -> None: ...
    def delete(self, name: str) -> None: ...


class KeyringSecrets:
    def get(self, name: str) -> str | None:
        return keyring.get_password(SERVICE, name)

    def set(self, name: str, value: str) -> None:
        keyring.set_password(SERVICE, name, value)

    def delete(self, name: str) -> None:
        with suppress(PasswordDeleteError):  # there was no key to delete
            keyring.delete_password(SERVICE, name)


class MemorySecrets:
    """For tests."""

    def __init__(self, **values: str):
        self._values = values

    def get(self, name: str) -> str | None:
        return self._values.get(name)

    def set(self, name: str, value: str) -> None:
        self._values[name] = value

    def delete(self, name: str) -> None:
        self._values.pop(name, None)
