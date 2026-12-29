# SPDX-License-Identifier: AGPL-3.0-or-later
"""Konten anlegen, buchen, stornieren (Fachkonzept 4.1 bis 4.4).

Die Funktionen prüfen vorab und liefern verständliche Fehler. Maßgeblich bleibt die
Datenbank: Sie erzwingt dieselben Regeln, spätestens am Ende der Transaktion. Keine Funktion
committet; das entscheidet der Aufrufer.

Welches Buchungsdatum eine Buchung bekommt, entscheidet ein Modul (E-26, E-27). Ohne Angabe
gilt der offene Zeitraum: Buchungsdatum gleich Wertstellung, beim Storno das Buchungsdatum
der Ursprungsbuchung. Liegt das in einem gesperrten Zeitraum, lehnt der Kern ab.
"""

import re
import uuid
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Final

from sqlalchemy import select
from sqlalchemy import text as sql_text
from sqlalchemy.orm import Session

from app.kern.geld import EURO, ist_waehrung, speicherbar
from app.kern.haushalt import Haushalt
from app.kern.ledger.fehler import (
    BuchungUnbekanntError,
    BuchungUngueltigError,
    HaushaltUnbekanntError,
    KontoGesperrtError,
    KontoUnbekanntError,
    KontoUngueltigError,
    StornoNichtMoeglichError,
)
from app.kern.ledger.modelle import (
    EXTERNE_MITTEL,
    KERN_PRAEFIX,
    KONTOARTEN,
    NAMENSMUSTER,
    STORNO,
    Buchung,
    Konto,
    Kontoart,
    Posting,
)
from app.kern.ledger.sperre import sperrdaten, uebersetze_sperrfehler
from app.kern.zeit import datum_text

_NAME = re.compile(NAMENSMUSTER)

VIELE_BUCHUNGEN: Final = 100
"""Ab so vielen Buchungen auf einmal plant die Datenbank ihre Prüfungen neu, siehe ``_schreibe``."""


@dataclass(frozen=True, slots=True)
class PostingEingabe:
    """Ein Posting eines Buchungsentwurfs. Soll positiv, Haben negativ (Kap. 4.1)."""

    konto_id: uuid.UUID
    betrag: Decimal


@dataclass(frozen=True, slots=True)
class Buchungsentwurf:
    """Was ``buche`` für eine Buchung braucht; ohne ``buchungsdatum`` gilt die Wertstellung."""

    art: str
    wertstellung: date
    postings: Sequence[PostingEingabe]
    text: str | None = None
    buchungsdatum: date | None = None
    stornierbar: bool = True

    @property
    def datum(self) -> date:
        return self.wertstellung if self.buchungsdatum is None else self.buchungsdatum


def _ist_name(wert: str) -> bool:
    """``<modul>.<name>`` (E-17); ``fullmatch``, damit kein Zeilenumbruch am Ende durchrutscht."""
    return _NAME.fullmatch(wert) is not None


def _ist_decimal(wert: object) -> bool:
    """Laufzeitprüfung trotz Typannotation: Aufrufer ohne Typprüfung übergeben auch Text."""
    return isinstance(wert, Decimal)


def pruefe_konto(kontoart: Kontoart, rolle: str) -> None:
    """Kontoart ist eine der fünf Grundarten, die Rolle folgt dem Schema (Kap. 4.2, E-17).

    Von den Rollen des Kerns gibt es nur ``kern.externe_mittel``; dieses Konto ist
    Eigenkapital (Kap. 4.2).
    """
    if kontoart not in KONTOARTEN:
        msg = f"Unbekannte Kontoart; zulässig sind {', '.join(KONTOARTEN)}."
        raise KontoUngueltigError(msg)
    if not _ist_name(rolle):
        msg = "Rolle muss die Form <modul>.<name> haben (Kleinbuchstaben, Unterstrich)."
        raise KontoUngueltigError(msg)
    if rolle.startswith(KERN_PRAEFIX) and rolle != EXTERNE_MITTEL:
        msg = f"Der Kern kennt nur die Rolle {EXTERNE_MITTEL}; andere Rollen meldet ein Modul an."
        raise KontoUngueltigError(msg)
    if rolle == EXTERNE_MITTEL and kontoart != "eigenkapital":
        msg = f"Das Konto {EXTERNE_MITTEL} hat die Kontoart Eigenkapital."
        raise KontoUngueltigError(msg)


def pruefe_buchungsentwurf(
    art: str,
    wertstellung: date,
    postings: Sequence[PostingEingabe],
    buchungsdatum: date | None = None,
) -> None:
    """Regeln aus Kap. 3 und 4.4, soweit sie ohne Datenbank prüfbar sind.

    Raises:
        TypeError: wenn Wertstellung oder Buchungsdatum kein ``date`` oder ein Betrag kein
            ``Decimal`` ist.
        BuchungUngueltigError: wenn eine Regel verletzt ist.
    """
    if not _ist_name(art):
        msg = "Art muss die Form <modul>.<name> haben (Kleinbuchstaben, Unterstrich)."
        raise BuchungUngueltigError(msg)
    if art == STORNO:
        msg = f"Die Art {STORNO} entsteht nur über storniere()."
        raise BuchungUngueltigError(msg)
    if art.startswith(KERN_PRAEFIX):
        msg = f"Der Kern kennt nur die Art {STORNO}; andere Arten meldet ein Modul an."
        raise BuchungUngueltigError(msg)
    # datetime ist eine Unterklasse von date, aber kein fachliches Datum (CLAUDE.md).
    if type(wertstellung) is not date:
        msg = "Wertstellung muss ein datetime.date sein."
        raise TypeError(msg)
    if buchungsdatum is not None:
        if type(buchungsdatum) is not date:
            msg = "Buchungsdatum muss ein datetime.date sein."
            raise TypeError(msg)
        if buchungsdatum < wertstellung:
            msg = "Das Buchungsdatum liegt nie vor der Wertstellung."
            raise BuchungUngueltigError(msg)
    if len(postings) < 2:
        msg = "Eine Buchung braucht mindestens zwei Postings."
        raise BuchungUngueltigError(msg)
    if len({posting.konto_id for posting in postings}) < 2:
        msg = "Eine Buchung bebucht mindestens zwei verschiedene Konten."
        raise BuchungUngueltigError(msg)
    summe = Decimal(0)
    for posting in postings:
        if not _ist_decimal(posting.betrag):
            msg = "Beträge sind Decimal (CLAUDE.md, Geld); Text oder Zahl übersetzt der Aufrufer."
            raise TypeError(msg)
        try:
            betrag = speicherbar(posting.betrag)
        except ValueError as fehler:
            raise BuchungUngueltigError(str(fehler)) from fehler
        if betrag == 0:
            msg = "Ein Posting mit dem Betrag null ist nicht zulässig."
            raise BuchungUngueltigError(msg)
        summe += betrag
    if summe != 0:
        msg = "Die Summe der Postings einer Buchung muss null sein."
        raise BuchungUngueltigError(msg)


def lege_konto_an(
    session: Session,
    *,
    haushalt_id: uuid.UUID,
    kontoart: Kontoart,
    rolle: str,
    bezeichnung: str,
    waehrung: str = EURO,
) -> Konto:
    """Konto anlegen und in die Datenbank schreiben (ohne Commit). Seine Währung steht damit fest
    (E-77)."""
    pruefe_konto(kontoart, rolle)
    if not ist_waehrung(waehrung):
        msg = "Unbekannte Währung; zulässig sind die Kürzel aus kern/geld."
        raise KontoUngueltigError(msg)
    if session.get(Haushalt, haushalt_id) is None:
        raise HaushaltUnbekanntError(str(haushalt_id))
    konto = Konto(
        haushalt_id=haushalt_id,
        kontoart=kontoart,
        rolle=rolle,
        waehrung=waehrung,
        bezeichnung=bezeichnung,
    )
    session.add(konto)
    session.flush()
    return konto


def buche(
    session: Session,
    *,
    haushalt_id: uuid.UUID,
    art: str,
    wertstellung: date,
    postings: Sequence[PostingEingabe],
    text: str | None = None,
    buchungsdatum: date | None = None,
    stornierbar: bool = True,
) -> Buchung:
    """Buchung mit ihren Postings schreiben (ohne Commit).

    Ohne ``buchungsdatum`` gilt die Wertstellung. ``stornierbar=False`` schützt die Buchung
    vor einem Storno, etwa die Buchungen einer Festschreibung (E-28).

    Buchung und Postings gehen in getrennten Anweisungen an die Datenbank: Postings
    entstehen nur in der Transaktion ihrer Buchung, und die Datenbank erkennt eine neue
    Buchung erst nach deren INSERT (Kap. 4.4).

    Raises:
        KontoGesperrtError: wenn ein Konto bis zum Buchungsdatum gesperrt ist.
        KontoBelegtError: wenn eine andere Transaktion eines der Konten gerade sperrt.
    """
    entwurf = Buchungsentwurf(art, wertstellung, postings, text, buchungsdatum, stornierbar)
    return buche_alle(session, haushalt_id=haushalt_id, entwuerfe=[entwurf])[0]


def buche_alle(
    session: Session, *, haushalt_id: uuid.UUID, entwuerfe: Sequence[Buchungsentwurf]
) -> list[Buchung]:
    """Viele Buchungen eines Haushalts mit wenigen Anweisungen schreiben (ohne Commit), etwa für
    einen Import. Regeln und Fehler wie bei ``buche``; liefert die Buchungen in derselben
    Reihenfolge.
    """
    for entwurf in entwuerfe:
        pruefe_buchungsentwurf(
            entwurf.art, entwurf.wertstellung, entwurf.postings, entwurf.buchungsdatum
        )
        if type(entwurf.stornierbar) is not bool:
            msg = "stornierbar muss ein bool sein."
            raise TypeError(msg)
    if session.get(Haushalt, haushalt_id) is None:
        raise HaushaltUnbekanntError(str(haushalt_id))
    konto_ids = {posting.konto_id for entwurf in entwuerfe for posting in entwurf.postings}
    konten = {
        konto_id: (konto_haushalt, waehrung)
        for konto_id, konto_haushalt, waehrung in session.execute(
            select(Konto.id, Konto.haushalt_id, Konto.waehrung).where(Konto.id.in_(konto_ids))
        )
    }
    if fehlend := konto_ids - konten.keys():
        raise KontoUnbekanntError(", ".join(sorted(str(konto_id) for konto_id in fehlend)))
    if any(konto_haushalt != haushalt_id for konto_haushalt, _ in konten.values()):
        msg = "Alle Konten einer Buchung gehören zum Haushalt der Buchung."
        raise BuchungUngueltigError(msg)
    if any(len({konten[p.konto_id][1] for p in entwurf.postings}) > 1 for entwurf in entwuerfe):
        msg = "Alle Konten einer Buchung haben dieselbe Währung."
        raise BuchungUngueltigError(msg)
    gesperrt = sperrdaten(session, konto_ids)
    for entwurf in entwuerfe:
        _pruefe_sperre(gesperrt, {p.konto_id for p in entwurf.postings}, entwurf.datum)
    return _schreibe(
        session,
        [
            (
                Buchung(
                    haushalt_id=haushalt_id,
                    art=entwurf.art,
                    wertstellung=entwurf.wertstellung,
                    buchungsdatum=entwurf.datum,
                    text=entwurf.text,
                    stornierbar=entwurf.stornierbar,
                ),
                entwurf.postings,
            )
            for entwurf in entwuerfe
        ],
    )


def storniere(
    session: Session,
    *,
    buchung_id: uuid.UUID,
    text: str | None = None,
    buchungsdatum: date | None = None,
) -> Buchung:
    """Stornobuchung zu ``buchung_id`` schreiben (ohne Commit).

    Das Storno besteht genau aus den negierten Postings und trägt die Wertstellung der
    Ursprungsbuchung (E-18); wann storniert wurde, steht in ``erfasst_am``. Ohne
    ``buchungsdatum`` übernimmt es das Buchungsdatum der Ursprungsbuchung (offener
    Zeitraum); liegt deren Wertstellung in einem festgeschriebenen Zeitraum, gibt das Modul
    den Tag der Erfassung an (E-26). Es liegt nie vor dem der Ursprungsbuchung (E-28).

    Raises:
        StornoNichtMoeglichError: wenn die Buchung ein Storno, schon storniert oder nicht
            stornierbar ist oder das Buchungsdatum vor dem der Ursprungsbuchung liegt.
        KontoGesperrtError: wenn ein Konto bis zum Buchungsdatum gesperrt ist.
        KontoBelegtError: wenn eine andere Transaktion eines der Konten gerade sperrt.
    """
    return storniere_alle(
        session, buchung_ids=[buchung_id], text=text, buchungsdatum=buchungsdatum
    )[0]


def storniere_alle(
    session: Session,
    *,
    buchung_ids: Sequence[uuid.UUID],
    text: str | None = None,
    buchungsdatum: date | None = None,
) -> list[Buchung]:
    """Viele Buchungen mit wenigen Anweisungen stornieren (ohne Commit). Regeln und Fehler wie bei
    ``storniere``; liefert die Stornos in derselben Reihenfolge.
    """
    if buchungsdatum is not None and type(buchungsdatum) is not date:
        msg = "Buchungsdatum muss ein datetime.date sein."
        raise TypeError(msg)
    originale = {
        b.id: b for b in session.scalars(select(Buchung).where(Buchung.id.in_(buchung_ids)))
    }
    if fehlend := set(buchung_ids) - originale.keys():
        raise BuchungUnbekanntError(", ".join(sorted(str(b) for b in fehlend)))
    for original in originale.values():
        if original.storno_von is not None:
            msg = "Ein Storno wird nicht storniert; die Korrektur ist eine Neubuchung."
            raise StornoNichtMoeglichError(msg)
        if not original.stornierbar:
            msg = "Die Buchung ist nicht stornierbar."
            raise StornoNichtMoeglichError(msg)
        if buchungsdatum is not None and buchungsdatum < original.buchungsdatum:
            msg = "Das Buchungsdatum eines Stornos liegt nicht vor dem der Ursprungsbuchung."
            raise StornoNichtMoeglichError(msg)
    if len(originale) != len(buchung_ids) or session.scalar(
        select(Buchung.id).where(Buchung.storno_von.in_(buchung_ids)).limit(1)
    ):
        msg = "Die Buchung ist bereits storniert."
        raise StornoNichtMoeglichError(msg)
    gegenpostings: dict[uuid.UUID, list[PostingEingabe]] = {b: [] for b in buchung_ids}
    for posting in session.scalars(select(Posting).where(Posting.buchung_id.in_(buchung_ids))):
        gegenpostings[posting.buchung_id].append(PostingEingabe(posting.konto_id, -posting.betrag))
    sperren = sperrdaten(session, {p.konto_id for liste in gegenpostings.values() for p in liste})
    stornos: list[tuple[Buchung, Sequence[PostingEingabe]]] = []
    for buchung_id in buchung_ids:
        original, postings = originale[buchung_id], gegenpostings[buchung_id]
        datum = original.buchungsdatum if buchungsdatum is None else buchungsdatum
        _pruefe_sperre(sperren, {p.konto_id for p in postings}, datum)
        storno = Buchung(
            haushalt_id=original.haushalt_id,
            art=STORNO,
            wertstellung=original.wertstellung,
            buchungsdatum=datum,
            storno_von=original.id,
            text=text,
            stornierbar=True,
        )
        stornos.append((storno, postings))
    return _schreibe(session, stornos)


def _pruefe_sperre(
    sperren: Mapping[uuid.UUID, date], konto_ids: set[uuid.UUID], buchungsdatum: date
) -> None:
    """Vorab: Kein Konto ist bis zum Buchungsdatum gesperrt (E-27)."""
    gesperrt = [
        sperren[konto_id]
        for konto_id in konto_ids
        if konto_id in sperren and buchungsdatum <= sperren[konto_id]
    ]
    if gesperrt:
        msg = (
            f"Ein Konto der Buchung ist bis {datum_text(max(gesperrt))} gesperrt;"
            " das Buchungsdatum muss danach liegen."
        )
        raise KontoGesperrtError(msg)


def _schreibe(
    session: Session, buchungen: Sequence[tuple[Buchung, Sequence[PostingEingabe]]]
) -> list[Buchung]:
    """Erst alle Buchungen, dann alle Postings.

    PostgreSQL merkt sich je Verbindung, wie es die Abfragen in den Triggern und
    Fremdschlüsselprüfungen ausführt. Stammt so ein Plan aus der Zeit einer kleinen Tabelle, liest
    er sie ganz. Er bliebe bis zum Commit gültig, und jede Zeile eines großen Imports läse alle
    anderen. ``DISCARD PLANS`` verwirft nur diese Pläne: Jede Prüfung läuft weiter, und bei wenigen
    Buchungen lohnt das neue Planen nicht.
    """
    with uebersetze_sperrfehler():
        if len(buchungen) >= VIELE_BUCHUNGEN:
            session.execute(sql_text("DISCARD PLANS"))
        session.add_all(buchung for buchung, _ in buchungen)
        session.flush()
        session.add_all(
            Posting(buchung_id=buchung.id, konto_id=posting.konto_id, betrag=posting.betrag)
            for buchung, postings in buchungen
            for posting in postings
        )
        session.flush()
    return [buchung for buchung, _ in buchungen]
