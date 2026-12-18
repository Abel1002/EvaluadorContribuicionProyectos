"""Tests de normalización y fusión de identidades (ISSUE-03)."""

from __future__ import annotations

from repo_contrib.identity import (
    IdentityResolver,
    build_identity_mappings,
    normalize_name_key,
)
from repo_contrib.ingest_models import AuthorIdentity
from repo_contrib.models import IdentityMapping


def test_normalize_name_key_ignores_accents_and_case():
    assert normalize_name_key("  José   ÁNGEL  ") == "jose angel"
    assert normalize_name_key("Juan Pérez") == normalize_name_key("juan perez")
    assert normalize_name_key("MARÍA-LUISA") == "maria-luisa"


def test_build_identity_mappings_from_dict_marks_empty_as_anonymous():
    mappings = build_identity_mappings(
        {
            "ana-dev": "Ana Pérez",
            "ana@example.com": "",
            "   ": "Ignorado",
        }
    )

    by_alias = {mapping.username: mapping for mapping in mappings}
    assert "   " not in by_alias
    assert by_alias["ana-dev"].assigned_name == "Ana Pérez"
    assert by_alias["ana@example.com"].assigned_name == "anonymous"
    assert by_alias["ana@example.com"].is_normalized is False


def test_same_assigned_name_fuses_multiple_aliases():
    mappings = [
        IdentityMapping(username="ana-dev", assigned_name="Ana Pérez"),
        IdentityMapping(
            username="ana-old",
            email="ana@example.com",
            assigned_name="ana perez",
        ),
    ]
    resolver = IdentityResolver(mappings)

    assert resolver.assigned_name_for(AuthorIdentity(name="x", username="ana-dev")) == (
        "Ana Pérez"
    )
    assert resolver.assigned_name_for(AuthorIdentity(name="x", username="ana-old")) == (
        "Ana Pérez"
    )
    assert resolver.assigned_name_for(
        AuthorIdentity(name="Otra", email="ana@example.com")
    ) == "Ana Pérez"
    assert resolver.assigned_name_for(AuthorIdentity(name="ana-dev")) == "Ana Pérez"


def test_resolver_matches_username_email_or_name():
    resolver = IdentityResolver(
        [
            IdentityMapping(
                username="maria-dev",
                email="maria@example.com",
                assigned_name="María López",
            )
        ]
    )

    assert resolver.assigned_name_for(AuthorIdentity(name="x", username="maria-dev")) == (
        "María López"
    )
    assert resolver.assigned_name_for(
        AuthorIdentity(name="x", email="MARIA@EXAMPLE.COM")
    ) == "María López"
    assert resolver.assigned_name_for(AuthorIdentity(name="María López")) == "María López"
    assert resolver.assigned_name_for(AuthorIdentity(name="desconocido")) is None
