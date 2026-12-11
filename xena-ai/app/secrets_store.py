"""Penyimpanan API key di Windows Credential Manager (lewat `keyring`), bukan plaintext."""
from __future__ import annotations

from typing import Protocol

SERVICE = "WindowsIsland-Xena"


class SecretStoreError(Exception):
    """Penyimpanan kunci aman tidak bisa dipakai."""


class SecretStore(Protocol):
    def get(self, key_id: str) -> str | None: ...

    def set(self, key_id: str, value: str) -> None: ...

    def delete(self, key_id: str) -> None: ...


class KeyringSecretStore:
    def __init__(self, service: str = SERVICE) -> None:
        self._service = service

    def get(self, key_id: str) -> str | None:
        import keyring

        try:
            return keyring.get_password(self._service, key_id)
        except Exception as exc:  # noqa: BLE001 - backend keyring beragam
            raise SecretStoreError("Penyimpanan kunci aman tidak tersedia.") from exc

    def set(self, key_id: str, value: str) -> None:
        import keyring

        try:
            keyring.set_password(self._service, key_id, value)
        except Exception as exc:  # noqa: BLE001
            raise SecretStoreError("Kunci tidak bisa disimpan di penyimpanan aman Windows.") from exc

    def delete(self, key_id: str) -> None:
        import keyring
        from keyring.errors import PasswordDeleteError

        try:
            keyring.delete_password(self._service, key_id)
        except PasswordDeleteError:
            pass  # sudah tidak ada
        except Exception as exc:  # noqa: BLE001
            raise SecretStoreError("Kunci tidak bisa dihapus dari penyimpanan aman Windows.") from exc


class MemorySecretStore:
    """Untuk tes."""

    def __init__(self) -> None:
        self._data: dict[str, str] = {}

    def get(self, key_id: str) -> str | None:
        return self._data.get(key_id)

    def set(self, key_id: str, value: str) -> None:
        self._data[key_id] = value

    def delete(self, key_id: str) -> None:
        self._data.pop(key_id, None)


def provider_key_id(provider_id: str) -> str:
    return f"provider:{provider_id}"
