# SPDX-License-Identifier: AGPL-3.0-or-later
"""Postanschrift auf einem Schreiben (Fachkonzept Kap. 9)."""

import re
from dataclasses import dataclass
from typing import Final

ZEILE: Final = 300
_STEUERZEICHEN: Final = re.compile(r"[\x00-\x1f\x7f]")
_ORTSZEILE: Final = re.compile(r"(\d{4,5})\s+(.+)")


class AngabeUngueltigError(ValueError):
    """Eine Angabe für ein Schreiben ist ungültig; die Meldung nennt nur, welche."""


@dataclass(frozen=True, slots=True)
class Postanschrift:
    """Anschrift auf einem Schreiben; ``plz`` und ``ort`` können beim Empfänger fehlen."""

    name: str
    zeilen: tuple[str, ...] = ()
    plz: str = ""
    ort: str = ""

    def mehrzeilig(self) -> str:
        ortszeile = f"{self.plz} {self.ort}".strip()
        return "\n".join([self.name, *self.zeilen, *([ortszeile] if ortszeile else [])])

    def ohne_name(self) -> str:
        ortszeile = f"{self.plz} {self.ort}".strip()
        return ", ".join([*self.zeilen, *([ortszeile] if ortszeile else [])])

    def einzeilig(self) -> str:
        return ", ".join(t for t in (self.name, self.ohne_name()) if t)


def pruefe_zeile(wert: str, was: str) -> str:
    """Eine Zeile ohne Steuerzeichen und ohne Leerzeichen am Rand, höchstens ``ZEILE`` lang.

    Raises:
        AngabeUngueltigError: sonst.
    """
    if _STEUERZEICHEN.search(wert):
        msg = f"{was}: Steuerzeichen und Zeilenumbrüche sind nicht erlaubt."
        raise AngabeUngueltigError(msg)
    if len(wert) > ZEILE:
        msg = f"{was}: höchstens {ZEILE} Zeichen."
        raise AngabeUngueltigError(msg)
    return wert.strip()


def pruefe_anschrift(anschrift: Postanschrift, was: str) -> Postanschrift:
    """Anschrift ohne Steuerzeichen und überlange Zeilen; ein Name ist Pflicht.

    Raises:
        AngabeUngueltigError: sonst.
    """
    geprueft = Postanschrift(
        name=pruefe_zeile(anschrift.name, was),
        zeilen=tuple(z for z in (pruefe_zeile(z, was) for z in anschrift.zeilen) if z),
        plz=pruefe_zeile(anschrift.plz, was),
        ort=pruefe_zeile(anschrift.ort, was),
    )
    if not geprueft.name:
        msg = f"{was}: Name fehlt."
        raise AngabeUngueltigError(msg)
    return geprueft


def aus_freitext(name: str, anschrift: str | None) -> Postanschrift:
    """Anschrift aus einem mehrzeiligen Text; die letzte Zeile wird, wenn sie wie ``PLZ Ort``
    aussieht, als solche gelesen."""
    zeilen = [z.strip() for z in (anschrift or "").splitlines() if z.strip()]
    if zeilen and (treffer := _ORTSZEILE.fullmatch(zeilen[-1])):
        return Postanschrift(name, tuple(zeilen[:-1]), treffer.group(1), treffer.group(2))
    return Postanschrift(name, tuple(zeilen))
