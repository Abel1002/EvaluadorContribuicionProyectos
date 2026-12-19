"""Asignación determinista de colores RGB por contribuidor para el PDF (ISSUE-07).

Cada nombre asignado humano recibe un color de la paleta en orden estable; los bots
e IA reciben grises neutros que nunca forman parte de la paleta humana.
"""

from __future__ import annotations

import colorsys
from collections.abc import Iterable

RGB = tuple[int, int, int]

PALETTE: tuple[RGB, ...] = (
    (37, 99, 235),  # azul      #2563EB
    (5, 150, 105),  # esmeralda #059669
    (217, 119, 6),  # ámbar     #D97706
    (239, 107, 90),  # coral     #EF6B5A
    (124, 58, 237),  # violeta   #7C3AED
    (20, 184, 166),  # turquesa  #14B8A6
    (219, 39, 119),  # rosa      #DB2777
    (55, 48, 163),  # índigo    #3730A3
    (101, 124, 38),  # oliva     #657C26
    (176, 84, 52),  # terracota #B05434
)

BOT_GREYS: tuple[RGB, ...] = (
    (156, 163, 175),  # #9CA3AF
    (107, 114, 128),  # #6B7280
    (75, 85, 99),  # #4B5563
    (184, 190, 200),  # #B8BEC8
)

GOLDEN_ANGLE_DEGREES = 137.508


def _generated_color(index: int) -> RGB:
    """Color determinista para humanos que exceden la paleta (tono áureo, HSL)."""
    hue = (index * GOLDEN_ANGLE_DEGREES) % 360.0 / 360.0
    red, green, blue = colorsys.hls_to_rgb(hue, 0.45, 0.55)
    return (round(red * 255), round(green * 255), round(blue * 255))


def _human_color(index: int) -> RGB:
    if index < len(PALETTE):
        return PALETTE[index]
    return _generated_color(index)


def _sort_key(name: str) -> tuple[str, str]:
    return (name.casefold(), name)


class ContributorColorAssigner:
    """Reparte colores de forma estable: mismo conjunto de nombres, mismos colores."""

    def __init__(
        self,
        human_names: Iterable[str],
        bot_names: Iterable[str] = (),
    ) -> None:
        humans = sorted(
            {name.strip() for name in human_names if name.strip()},
            key=_sort_key,
        )
        bots = sorted(
            {name.strip() for name in bot_names if name.strip()},
            key=_sort_key,
        )
        self._colors: dict[str, RGB] = {}
        for index, name in enumerate(humans):
            self._colors[name] = _human_color(index)
        for index, name in enumerate(bots):
            self._colors[name] = BOT_GREYS[index % len(BOT_GREYS)]

    def color_for(self, name: str) -> RGB:
        """Devuelve el color asignado a ``name``; lanza ``KeyError`` si no existe."""
        return self._colors[name.strip()]

    def as_mapping(self) -> dict[str, RGB]:
        """Copia del mapa nombre → color (humanos y bots)."""
        return dict(self._colors)
