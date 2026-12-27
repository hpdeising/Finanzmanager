# SPDX-License-Identifier: AGPL-3.0-or-later
"""Texte zurückwandeln, die Excel mit falschem Zeichensatz gelesen hat (Fachkonzept Kap. 8, E-79).

Excel liest eine CSV in UTF-8 oft als Windows-1252, auf einem Mac als Mac Roman, und speichert
„GebÃ¼hr“ statt „Gebühr“.
"""

from collections.abc import Collection, Mapping
from enum import IntEnum
from typing import Final

_ERSATZ: Final = "\ufffd"
_IM_DEUTSCHEN: Final = frozenset("ÄÖÜßäé–—…„“”‘’«»")
"""Zeichen, die am Anfang eines falsch gelesenen stehen können, aber auch in richtigem Text."""


def _tabelle(kodierung: str) -> dict[int, int]:
    """Byte je Zeichen; ein Byte ohne Zeichen liest Excel als Steuerzeichen mit seiner Nummer."""
    return {
        ord(bytes([byte]).decode(kodierung, "ignore") or chr(byte)): byte
        for byte in range(0x80, 0x100)
    }


_KODIERUNGEN: Final = tuple(_tabelle(k) for k in ("cp1252", "mac_roman"))


def _wandle(text: str, tabelle: Mapping[int, int]) -> str | None:
    try:
        return bytes(ord(z) if z < "\x80" else tabelle[ord(z)] for z in text).decode()
    except (KeyError, UnicodeDecodeError):
        return None


class _Beleg(IntEnum):
    KEINER = 0
    SCHWACH = 1
    STARK = 2


def _beleg(text: str, gewandelt: str) -> _Beleg:
    """Wie sicher der Text falsch gelesen ist.

    „Spaß…“ ist zufällig auch gültiges UTF-8. Aus Ö, Ü oder ß mit einem Satzzeichen danach
    entstünde aber immer ein Zeichen von U+0580 bis U+07FF, etwa Hebräisch oder Arabisch; das
    allein ist kein Beleg. „Ä…“ kann ein „ą“ gewesen sein oder so dagestanden haben.
    """
    beleg, stelle = _Beleg.KEINER, 0
    for zeichen in gewandelt:
        if zeichen >= "\x80" and not "\u0580" <= zeichen <= "\u07ff":
            if text[stelle] not in _IM_DEUTSCHEN:
                return _Beleg.STARK
            beleg = _Beleg.SCHWACH
        stelle += len(zeichen.encode())
    return beleg


def wandle_zurueck(texte: Collection[str]) -> tuple[Mapping[str, str], bool]:
    """Zu ersetzende Texte eines Blatts und ob das Ergebnis eindeutig ist.

    Eindeutig ist es, wenn sicher ist, ob die Texte falsch gelesen sind, das für alle oder keinen
    gilt und keine Zeichen fehlen.
    """
    fremde = [t for t in texte if not t.isascii()]
    vollstaendig = not any(_ERSATZ in t for t in fremde)
    staerkster = _Beleg.KEINER
    for tabelle in _KODIERUNGEN:
        neu = {t: n for t in fremde if (n := _wandle(t, tabelle)) is not None}
        beleg = max((_beleg(t, n) for t, n in neu.items()), default=_Beleg.KEINER)
        if beleg is _Beleg.STARK:
            return neu, vollstaendig and len(neu) == len(fremde)
        staerkster = max(staerkster, beleg)
    return {}, vollstaendig and staerkster is _Beleg.KEINER
