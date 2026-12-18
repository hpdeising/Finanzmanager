# SPDX-License-Identifier: AGPL-3.0-or-later
"""Platzhalter eines Schreibens aus Akte, Absender, Empfänger und Feldern (Fachkonzept Kap. 9).

Der Absender wird je Schreiben eingegeben und nicht gespeichert (Entscheidung vom 06.12.2026).
Datumsangaben erscheinen als ``TT.MM.JJJJ``, Beträge in deutscher Schreibweise ohne Rundung.
"""

import re
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date
from decimal import InvalidOperation
from typing import Final

from app.kern.geld import als_euro_text, betrag
from app.kern.zeit import datum_text
from app.module.verbindlichkeiten.domain import TEXT_LAENGE, EingabeUngueltigError
from app.module.verbindlichkeiten.schreiben.katalog import Feld, Feldtyp, Schreibenart

_STEUERZEICHEN: Final = re.compile(r"[\x00-\x1f\x7f]")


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


@dataclass(frozen=True, slots=True)
class Aktenangaben:
    """Was ein Schreiben aus der Akte übernimmt.

    ``zeichen`` ist das Aktenzeichen des Empfängers („Ihr Zeichen“, E-59); der Nutzer kann es
    ändern. ``behaupteter_titel``: Die Akte hat einen Titel, den der Gläubiger nur behauptet
    (Kap. 5.5, E-59); dann bittet V-01 um eine Kopie des Titels (Entscheidung vom 18.12.2026).
    """

    glaeubiger: str
    zeichen: str | None
    behaupteter_titel: bool = False


def _pruefe_text(wert: str, was: str) -> str:
    if _STEUERZEICHEN.search(wert):
        msg = f"{was}: Steuerzeichen und Zeilenumbrüche sind nicht erlaubt."
        raise EingabeUngueltigError(msg)
    if len(wert) > TEXT_LAENGE:
        msg = f"{was}: höchstens {TEXT_LAENGE} Zeichen."
        raise EingabeUngueltigError(msg)
    return wert.strip()


def pruefe_anschrift(anschrift: Postanschrift, was: str) -> Postanschrift:
    """Anschrift ohne Steuerzeichen und überlange Zeilen; ein Name ist Pflicht."""
    geprueft = Postanschrift(
        name=_pruefe_text(anschrift.name, was),
        zeilen=tuple(z for z in (_pruefe_text(z, was) for z in anschrift.zeilen) if z),
        plz=_pruefe_text(anschrift.plz, was),
        ort=_pruefe_text(anschrift.ort, was),
    )
    if not geprueft.name:
        msg = f"{was}: Name fehlt."
        raise EingabeUngueltigError(msg)
    return geprueft


def _feldwert(feld: Feld, wert: str | bool | None) -> object:
    if feld.typ is Feldtyp.JA_NEIN:
        if wert is None:
            return False
        if not isinstance(wert, bool):
            msg = f"{feld.beschriftung}: erwartet wird ja oder nein."
            raise EingabeUngueltigError(msg)
        return wert
    if isinstance(wert, bool):
        msg = f"{feld.beschriftung}: erwartet wird Text."
        raise EingabeUngueltigError(msg)
    text = _pruefe_text(wert or "", feld.beschriftung)
    if not text:
        if feld.pflicht:
            msg = f"{feld.beschriftung} fehlt."
            raise EingabeUngueltigError(msg)
        return ""
    if feld.typ is Feldtyp.DATUM:
        try:
            return datum_text(date.fromisoformat(text))
        except ValueError:
            msg = f"{feld.beschriftung}: kein Datum (JJJJ-MM-TT)."
            raise EingabeUngueltigError(msg) from None
    if feld.typ is Feldtyp.BETRAG:
        try:
            wert_dezimal = betrag(text)
            if wert_dezimal <= 0:
                raise ValueError
            return als_euro_text(wert_dezimal)
        except (TypeError, ValueError, InvalidOperation):
            msg = f"{feld.beschriftung}: Betrag größer null mit höchstens zwei Nachkommastellen."
            raise EingabeUngueltigError(msg) from None
    return text


def kontext(
    art: Schreibenart,
    *,
    akte: Aktenangaben,
    absender: Postanschrift,
    empfaenger: Postanschrift,
    felder: Mapping[str, str | bool],
    heute: date,
    bestaetigt: bool = False,
) -> dict[str, object]:
    """Werte aller Platzhalter des Schreibens ``art``.

    Verlangt das Schreiben eine Bestätigung (V-06, Kap. 9), entsteht ohne sie kein Kontext.

    Raises:
        EingabeUngueltigError: ohne nötige Bestätigung und bei unbekannten, fehlenden oder
            ungültigen Angaben.
    """
    if art.bestaetigung is not None and not bestaetigt:
        msg = f"{art.nummer} wird nur nach ausdrücklicher Bestätigung des Hinweises erzeugt."
        raise EingabeUngueltigError(msg)
    unbekannt = sorted(set(felder) - {f.name for f in art.felder})
    if unbekannt:
        msg = f"Unbekannte Felder für {art.nummer}: {', '.join(unbekannt)}."
        raise EingabeUngueltigError(msg)
    absender = pruefe_anschrift(absender, "Absender")
    empfaenger = pruefe_anschrift(empfaenger, "Empfänger")
    if not absender.ort:
        msg = "Absender: Ort fehlt; er steht vor dem Datum."
        raise EingabeUngueltigError(msg)
    werte: dict[str, object] = {
        "absender": absender.mehrzeilig(),
        "absender_name": absender.name,
        "absender_einzeilig": absender.einzeilig(),
        "absender_anschrift_einzeilig": absender.ohne_name(),
        "empfaenger": empfaenger.mehrzeilig(),
        "ort": absender.ort,
        "datum": datum_text(heute),
        "glaeubiger": akte.glaeubiger,
        "zeichen": _pruefe_text(akte.zeichen or "", "Ihr Zeichen"),
        "behaupteter_titel": akte.behaupteter_titel,
    }
    for feld in art.felder:
        werte[feld.name] = _feldwert(feld, felder.get(feld.name))
    if art.mindestens_eins and not any(werte[name] for name in art.mindestens_eins):
        namen = [f.beschriftung for f in art.felder if f.name in art.mindestens_eins]
        msg = f"Mindestens eine Angabe nötig: {' oder '.join(namen)}."
        raise EingabeUngueltigError(msg)
    if art.bestaetigung is not None:
        werte["hinweis"] = art.bestaetigung
    return werte
