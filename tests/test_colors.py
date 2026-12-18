"""Tests de la asignación determinista de colores por contribuidor (ISSUE-07)."""

from __future__ import annotations

from repo_contrib.colors import BOT_GREYS, PALETTE, ContributorColorAssigner


def _is_rgb(color: tuple[int, int, int]) -> bool:
    return len(color) == 3 and all(isinstance(c, int) and 0 <= c <= 255 for c in color)


def test_palette_has_at_least_ten_distinct_rgb_colors():
    assert len(PALETTE) >= 10
    assert len(set(PALETTE)) == len(PALETTE)
    assert all(_is_rgb(color) for color in PALETTE)


def test_same_name_gets_same_color_within_assigner():
    assigner = ContributorColorAssigner(["Ana Pérez", "Luis Gómez"])

    first = assigner.color_for("Ana Pérez")
    second = assigner.color_for("Ana Pérez")

    assert first == second
    assert first in PALETTE
    assert assigner.color_for("Luis Gómez") != first


def test_order_of_input_does_not_change_colors():
    forward = ContributorColorAssigner(["Ana Pérez", "Luis Gómez", "Marta Ruiz"])
    backward = ContributorColorAssigner(["Marta Ruiz", "Luis Gómez", "Ana Pérez"])

    assert forward.as_mapping() == backward.as_mapping()


def test_duplicate_names_do_not_consume_extra_colors():
    assigner = ContributorColorAssigner(["Ana Pérez", "Ana Pérez", " Ana Pérez "])

    assert len(assigner.as_mapping()) == 1


def test_bots_get_neutral_grey_not_in_human_palette():
    assigner = ContributorColorAssigner(
        ["Ana Pérez"],
        bot_names=["dependabot[bot] [IA/Bot]", "claude [IA/Bot]"],
    )

    bot_colors = [
        assigner.color_for("dependabot[bot] [IA/Bot]"),
        assigner.color_for("claude [IA/Bot]"),
    ]

    assert all(color in BOT_GREYS for color in bot_colors)
    assert bot_colors[0] != bot_colors[1]
    assert all(color not in PALETTE for color in bot_colors)
    assert assigner.color_for("Ana Pérez") in PALETTE
    assert BOT_GREYS[0] == (156, 163, 175)  # #9CA3AF
    assert BOT_GREYS[1] == (107, 114, 128)  # #6B7280


def test_more_than_ten_humans_are_distinct_and_never_error():
    names = [f"Alumno {index:02d}" for index in range(15)]

    assigner = ContributorColorAssigner(names)
    colors = [assigner.color_for(name) for name in names]

    assert len(set(colors)) == 15
    assert all(_is_rgb(color) for color in colors)
    assert all(color not in BOT_GREYS for color in colors)
