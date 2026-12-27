# SPDX-License-Identifier: AGPL-3.0-or-later
"""Mögliche Dubletten beim Einlesen eines Kontoauszugs finden (Fachkonzept Kap. 8, E-68).

Reine Rechnung ohne Datenbank. Eine Zeile der Datei gleicht einem Umsatz des Kontos

- genau, mit gleichem Tag, Betrag, Gegen-IBAN und Verwendungszweck, etwa bei Auszügen, deren
  Zeiträume sich überschneiden, oder
- ungefähr, wenn sie denselben Betrag hat wie ein von Hand erfasster Umsatz und höchstens fünf
  Tage daneben liegt. Von Hand steht selten derselbe Text da wie im Auszug.

Zwei gleiche Zeilen können zwei Vorgänge sein. Jeder Umsatz steht deshalb je Datei höchstens
einer Zeile gegenüber; eine weitere gleiche Zeile gleicht dann der ersten in der Datei selbst.
"""

import uuid
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from typing import Final

from app.kern.import_ import iban_normiert
from app.module.konten.db import Umsatzstand

HOECHSTENS_TAGE: Final = 5
"""Abstand eines von Hand erfassten Umsatzes zur Zeile des Auszugs."""

type Schluessel = tuple[date, Decimal, str, str]


def dublettenschluessel(
    tag: date, betrag: Decimal, gegen_iban: str | None, zweck: str | None
) -> Schluessel:
    """Woran eine genaue Dublette zu erkennen ist. Er wird nie gespeichert (Kap. 4.5)."""
    return (tag, betrag, iban_normiert(gegen_iban) or "", " ".join((zweck or "").split()))


@dataclass(frozen=True, slots=True)
class Glied:
    """Was von einem Umsatz nötig ist, um zu sagen, ob ein gleicher schon zählt."""

    stand: Umsatzstand
    gleicht_id: uuid.UUID | None
    import_id: uuid.UUID | None


def ursprung(umsatz_id: uuid.UUID, glieder: Mapping[uuid.UUID, Glied]) -> uuid.UUID | None:
    """Umsatz, für den dieser steht: er selbst, oder bei einer Dublette der, dem sie gleicht.

    ``None``, wenn es den nicht mehr gibt: Er ist storniert, oder er ist unbekannt, weil über die
    Dublette entschieden wurde, bevor das Programm ihn festhielt.
    """
    while True:
        glied = glieder[umsatz_id]
        if glied.stand is Umsatzstand.STORNIERT:
            return None
        if glied.stand is Umsatzstand.GEBUCHT:
            return umsatz_id
        if glied.gleicht_id is None:
            return umsatz_id if glied.stand is Umsatzstand.MOEGLICHE_DUBLETTE else None
        umsatz_id = glied.gleicht_id


def steht_in_frueherem_import(umsatz_id: uuid.UUID, glieder: Mapping[uuid.UUID, Glied]) -> bool:
    """Ob eine offene Zeile einem Umsatz aus einem anderen Import gleicht, der schon zählt.

    Nur dann lässt sie sich zusammen mit anderen bestätigen. Gleiche Zeilen derselben Datei und
    ein ungefähr passender Umsatz von Hand bleiben einzelne Entscheidungen.
    """
    glied = glieder[umsatz_id]
    if glied.stand is not Umsatzstand.MOEGLICHE_DUBLETTE or glied.gleicht_id is None:
        return False
    anderer = glieder[glied.gleicht_id].import_id
    if anderer is None or anderer == glied.import_id:
        return False
    zaehlt = ursprung(glied.gleicht_id, glieder)
    return zaehlt is not None and glieder[zaehlt].stand is Umsatzstand.GEBUCHT


@dataclass(frozen=True, slots=True)
class Bekannt:
    """Ein Umsatz, der schon am Konto steht."""

    id: uuid.UUID
    ursprung: uuid.UUID
    schluessel: Schluessel = field(repr=False)
    gebucht: bool
    importiert: bool
    gegenueber: bool = False
    """Einem von Hand erfassten steht schon eine Zeile aus einem Auszug gegenüber."""

    @property
    def tag(self) -> date:
        return self.schluessel[0]

    @property
    def betrag(self) -> Decimal:
        return self.schluessel[1]

    @property
    def rang(self) -> int:
        """Reihenfolge der Kandidaten: gebucht aus einem Import, sonst aus einem, von Hand."""
        if not self.importiert:
            return 2
        return 0 if self.gebucht else 1


def finde_gleiche(
    zeilen: Sequence[Schluessel], bekannte: Sequence[Bekannt], *, in_datei: bool = True
) -> list[uuid.UUID | int | None]:
    """Je Zeile der Umsatz, dem sie gleicht, oder der Platz einer früheren Zeile der Datei.

    ``in_datei`` ist falsch, wenn die Vorlage gleiche Zeilen selbst unterscheidet (E-78).
    """
    genau: dict[Schluessel, list[Bekannt]] = {}
    for b in sorted(bekannte, key=lambda b: b.rang):
        genau.setdefault(b.schluessel, []).append(b)
    vergeben: set[uuid.UUID] = set()
    frueher: dict[Schluessel, int] = {}
    ergebnis: list[uuid.UUID | int | None] = []
    for platz, zeile in enumerate(zeilen):
        frei = next((b for b in genau.get(zeile, ()) if b.ursprung not in vergeben), None)
        if frei is not None:
            vergeben.add(frei.ursprung)
        ergebnis.append(frueher.get(zeile) if frei is None else frei.id)
        if in_datei:
            frueher.setdefault(zeile, platz)

    von_hand: dict[Decimal, list[Bekannt]] = {}
    for b in bekannte:
        if not b.importiert and b.gebucht and not b.gegenueber and b.id not in vergeben:
            von_hand.setdefault(b.betrag, []).append(b)
    paare = sorted(
        (abstand, platz, b.tag, b.id)
        for platz, zeile in enumerate(zeilen)
        if ergebnis[platz] is None
        for b in von_hand.get(zeile[1], ())
        if (abstand := abs((zeile[0] - b.tag).days)) <= HOECHSTENS_TAGE
    )
    for _, platz, _, umsatz_id in paare:
        if ergebnis[platz] is None and umsatz_id not in vergeben:
            ergebnis[platz] = umsatz_id
            vergeben.add(umsatz_id)
    return ergebnis
