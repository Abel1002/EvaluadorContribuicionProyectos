"""Normalización y fusión de identidades asignadas (ISSUE-03)."""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Mapping, Sequence

from repo_contrib.ingest_models import AuthorIdentity
from repo_contrib.models import IdentityMapping

_WHITESPACE_RE = re.compile(r"\s+")


def normalize_name_key(value: str) -> str:
    """Clave de comparación sin tildes, sin mayúsculas y con espacios colapsados."""
    decomposed = unicodedata.normalize("NFKD", value)
    without_marks = "".join(
        character for character in decomposed if not unicodedata.combining(character)
    )
    return _WHITESPACE_RE.sub(" ", without_marks.strip().casefold())


def _identity_key(value: str | None) -> str | None:
    if value is None:
        return None
    stripped = value.strip()
    if not stripped:
        return None
    return normalize_name_key(stripped)


def build_identity_mappings(
    assignments: Mapping[str, str] | Sequence[IdentityMapping],
) -> list[IdentityMapping]:
    """Construye contratos ``IdentityMapping`` desde un dict o una secuencia.

    Los alias vacíos se ignoran y un nombre asignado vacío se representa con el
    placeholder ``"anonymous"`` de ISSUE-01.
    """
    mappings: list[IdentityMapping] = []
    if isinstance(assignments, Mapping):
        for alias, assigned_name in assignments.items():
            alias_text = str(alias).strip()
            if not alias_text:
                continue
            name_text = str(assigned_name).strip() if assigned_name is not None else ""
            mappings.append(
                IdentityMapping(
                    username=alias_text,
                    assigned_name=name_text or "anonymous",
                )
            )
        return mappings

    for item in assignments:
        if isinstance(item, IdentityMapping):
            if item.username.strip():
                mappings.append(item)
    return mappings


class IdentityResolver:
    """Resuelve autores crudos al nombre real asignado, fusionando alias."""

    def __init__(self, mappings: Sequence[IdentityMapping] = ()) -> None:
        self._alias_to_key: dict[str, str] = {}
        self._key_to_display: dict[str, str] = {}

        for mapping in mappings:
            assigned_name = mapping.assigned_name.strip()
            if not assigned_name or assigned_name == "anonymous":
                continue
            assigned_key = normalize_name_key(assigned_name)
            if not assigned_key:
                continue
            display = self._key_to_display.setdefault(assigned_key, assigned_name)
            self._key_to_display[assigned_key] = display

            for alias in (mapping.username, mapping.email, mapping.assigned_name):
                alias_key = _identity_key(alias)
                if alias_key and alias_key not in self._alias_to_key:
                    self._alias_to_key[alias_key] = assigned_key

    def assigned_name_for(self, author: AuthorIdentity) -> str | None:
        """Devuelve el nombre asignado canónico del autor o ``None`` si no está mapeado."""
        candidates: list[str | None] = [author.username, author.email, author.name]
        if author.email and "@" in author.email:
            candidates.append(author.email.split("@", 1)[0])

        for candidate in candidates:
            key = _identity_key(candidate)
            if key and key in self._alias_to_key:
                return self._key_to_display[self._alias_to_key[key]]
        return None

    def fuse_name(self, assigned_name: str) -> str:
        """Devuelve el display canónico del primer nombre con la misma clave."""
        key = _identity_key(assigned_name)
        if key and key in self._key_to_display:
            return self._key_to_display[key]
        return assigned_name.strip()
