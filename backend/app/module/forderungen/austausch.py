# SPDX-License-Identifier: AGPL-3.0-or-later
"""Was das Modul Forderungen anderen Modulen über den Kern mitteilt (Fachkonzept Kap. 4.6, 8,
10; E-68, E-69, E-70, E-72).

- Vermögenslage: die offenen Beträge der eigenen Forderungen.
- Zahlungsplan: erwartete Raten und Beträge, die noch fällig werden.
- Zuordnung von Umsätzen: Gutschriften, die Zahlungen auf eine Forderung sind.

Alles nur für die eigenen Forderungen der Person.
"""

import re
import uuid
from collections.abc import Sequence
from datetime import date, timedelta
from decimal import Decimal
from typing import Final

from app.kern.austausch import (
    LAGEN,
    ZAHLUNGSPLAENE,
    ZUORDNUNGEN,
    Blick,
    ErwarteteZahlung,
    Lage,
    Lagequelle,
    Planquelle,
    Teilzuordnung,
    Zahlungsrichtung,
    Ziel,
    ZielUnbekanntError,
    Zielvorschlag,
    Zuordnungsquelle,
    ZuordnungUngueltigError,
)
from app.kern.import_ import Richtung, Umsatz
from app.kern.zeit import datum_text, heute
from app.module.forderungen.fehler import NichtMoeglichError, UnbekanntError
from app.module.forderungen.forderungen import erfasse_zahlung
from app.module.forderungen.inhalt import Inhalt, lade, rechne
from app.rechenwerk import Zahlung
from app.rechenwerk.zahlungsplan import laufende_rate, laufender_ratenplan, plan_der_raten

MODULNAME: Final = "Eigene Forderungen"
# Abstand zwischen Umsatz und schon erfasster Zahlung (Kap. 8, Import in ein eigenes Konto).
TAGE_ABSTAND: Final = timedelta(days=5)
_WORT: Final = re.compile(r"\w{3,}")


def _geltende(blick: Blick) -> list[Inhalt]:
    return [
        i
        for i in lade(blick.session, person=blick.person, bund=blick.bund)
        if i.irrtuemlich_am is None
    ]


# --- Vermögenslage ------------------------------------------------------------------------------


def lage(blick: Blick, stichtag: date) -> Lage | None:
    """Summe der offenen Beträge; ohne Forderung ``None``."""
    offen = [rechne(i, stichtag, blick.stammdaten).offen for i in _geltende(blick)]
    if not offen:
        return None
    fehlend = sum(o is None for o in offen)
    hinweis = None
    if fehlend:
        hinweis = (
            "1 Forderung ohne Berechnung"
            if fehlend == 1
            else f"{fehlend} Forderungen ohne Berechnung"
        )
    return Lage(sum((o for o in offen if o is not None), Decimal(0)), hinweis)


# --- Zahlungsplan -------------------------------------------------------------------------------


def erwartete_zahlungen(blick: Blick, von: date, bis: date) -> tuple[ErwarteteZahlung, ...]:
    """Künftige Raten; ohne Ratenplan Beträge, die zwischen ``von`` und ``bis`` fällig werden.

    Ein Betrag, der schon fällig war, erscheint nicht: Wann er kommt, weiß niemand. Es wird nie
    mehr erwartet, als am Tag vor ``von`` offen ist.
    """
    stichtag = von - timedelta(days=1)
    ergebnis: list[ErwarteteZahlung] = []
    for inhalt in _geltende(blick):
        offen = rechne(inhalt, stichtag, blick.stammdaten).offen
        if offen is not None and offen <= 0:
            continue
        plan = laufender_ratenplan(inhalt.geltende_ereignisse, stichtag)
        zahlungen: list[tuple[date, Decimal]] = []
        if plan is not None and plan.datum is not None and plan.rate is not None:
            zahlungen = [
                (p.tag, p.betrag)
                for p in plan_der_raten(
                    vereinbart_am=plan.datum,
                    rate=plan.rate,
                    restschuld=offen,
                    zahlungen=inhalt.zahlungen,
                    von=von,
                    bis=bis,
                )
            ]
        else:
            rest = offen
            for teil in sorted(inhalt.geltende_teile, key=lambda t: t.faellig_am or date.max):
                if teil.faellig_am is None or not von <= teil.faellig_am <= bis:
                    continue
                betrag = teil.betrag if rest is None else min(teil.betrag, rest)
                if betrag > 0:
                    zahlungen.append((teil.faellig_am, betrag))
                    rest = None if rest is None else rest - betrag
        ergebnis += [
            ErwarteteZahlung(tag, betrag, Zahlungsrichtung.EINGANG, inhalt.anzeige)
            for tag, betrag in zahlungen
        ]
    return tuple(sorted(ergebnis, key=lambda z: (z.tag, z.herkunft)))


# --- Zuordnung von Umsätzen -------------------------------------------------------------------


def _ist_eingang(umsatz: Umsatz) -> bool:
    """Eine Gutschrift, die keine Rückbuchung ist; wie eine solche wirkt, klärt P-17."""
    return umsatz.richtung is Richtung.GUTSCHRIFT and not umsatz.rueckbuchung


def ziele(blick: Blick, richtung: Richtung) -> tuple[Ziel, ...]:
    """Forderungen, denen die Person eine Gutschrift zuordnen kann."""
    if richtung is not Richtung.GUTSCHRIFT:
        return ()
    return tuple(Ziel(str(i.id), i.anzeige) for i in _geltende(blick))


def _woerter(text: str | None) -> frozenset[str]:
    return frozenset(w.casefold() for w in _WORT.findall(text or ""))


def schlage_ziele_vor(blick: Blick, umsaetze: Sequence[Umsatz]) -> list[tuple[Zielvorschlag, ...]]:
    """Vorschläge je Gutschrift: Name des Schuldners, Betrag, schon erfasste Zahlung (Kap. 8).

    Empfohlen ist eine schon erfasste Zahlung mit gleichem Betrag im Abstand von höchstens fünf
    Tagen, sonst die einzige Forderung, zu der der Name passt; passen mehrere, die einzige davon,
    zu der auch der Betrag passt. Ein passender Betrag allein ist nur ein Vorschlag.
    """
    if not any(_ist_eingang(u) for u in umsaetze):
        return [() for _ in umsaetze]
    tag = heute()
    kandidaten = [
        (
            inhalt,
            _woerter(inhalt.schuldner.name),
            rechne(inhalt, tag, blick.stammdaten).offen,
            laufende_rate(inhalt.geltende_ereignisse, tag),
        )
        for inhalt in _geltende(blick)
    ]

    def vorschlaege(umsatz: Umsatz) -> tuple[Zielvorschlag, ...]:
        if not _ist_eingang(umsatz):
            return ()
        woerter = _woerter(umsatz.gegen_name) | _woerter(umsatz.verwendungszweck)
        gruende: dict[uuid.UUID, list[str]] = {}
        mit_name: set[uuid.UUID] = set()
        mit_betrag: set[uuid.UUID] = set()
        erfasst: list[tuple[Inhalt, uuid.UUID, date]] = []
        for inhalt, name, offen, rate in kandidaten:
            texte: list[str] = []
            if name and name <= woerter:
                texte.append("Name des Schuldners")
                mit_name.add(inhalt.id)
            if rate == umsatz.betrag:
                texte.append("Betrag der vereinbarten Rate")
                mit_betrag.add(inhalt.id)
            elif offen == umsatz.betrag:
                texte.append("Offener Betrag")
                mit_betrag.add(inhalt.id)
            if texte:
                gruende[inhalt.id] = texte
            erfasst += [
                (inhalt, e.buchung_id, e.datum)
                for e in inhalt.ereignisse
                if e.buchung_id is not None
                and not e.storniert
                and e.betrag == umsatz.betrag
                and abs(e.datum - umsatz.buchungstag) <= TAGE_ABSTAND
            ]
        # Passt ein Name, ist ein gleicher Betrag eines anderen Schuldners nur Zufall.
        if mit_name:
            erfasst = [e for e in erfasst if e[0].id in mit_name]
        treffer = mit_name if len(mit_name) == 1 else mit_name & mit_betrag
        ergebnis = [
            Zielvorschlag(
                Ziel(str(inhalt.id), inhalt.anzeige),
                (f"Zahlung vom {datum_text(datum)} ist schon erfasst", *gruende.get(inhalt.id, ())),
                empfohlen=len(erfasst) == 1,
                buchung_id=buchung_id,
            )
            for inhalt, buchung_id, datum in erfasst
        ]
        ergebnis += [
            Zielvorschlag(
                Ziel(str(inhalt.id), inhalt.anzeige),
                tuple(gruende[inhalt.id]),
                empfohlen=not erfasst and treffer == {inhalt.id},
            )
            for inhalt, _, _, _ in kandidaten
            if inhalt.id in gruende
        ]
        return tuple(ergebnis)

    return [vorschlaege(umsatz) for umsatz in umsaetze]


def uebernimm_umsatz(
    blick: Blick, umsatz: Umsatz, teile: Sequence[Teilzuordnung]
) -> list[uuid.UUID]:
    """Je Teil eine Zahlung auf die Forderung erfassen oder die genannte verwenden (Kap. 4.2, 8).

    Eine neue Zahlung trägt den Buchungstag des Umsatzes als Wertstellung (E-39).

    Raises:
        ZielUnbekanntError: wenn die Forderung der Person nicht gehört.
        ZuordnungUngueltigError: wenn der Umsatz kein Eingang ist, eine Forderung doppelt steht
            oder die genannte Zahlung nicht zu ihr gehört.
    """
    if not _ist_eingang(umsatz):
        msg = (
            "Dieser Umsatz ist ein Ausgang. Nur ein Eingang kann eine Zahlung auf eine eigene "
            "Forderung sein; wähle einen anderen Umsatz."
        )
        raise ZuordnungUngueltigError(msg)
    if len({t.ziel for t in teile}) != len(teile):
        msg = "Eine Forderung steht doppelt in der Zuordnung. Fasse ihre Beträge zusammen."
        raise ZuordnungUngueltigError(msg)
    eigene = {str(i.id): i for i in _geltende(blick)}
    buchungen: list[uuid.UUID] = []
    for teil in teile:
        inhalt = eigene.get(teil.ziel)
        if inhalt is None:
            msg = "Diese Forderung gibt es nicht mehr. Lade die Seite neu."
            raise ZielUnbekanntError(msg)
        if teil.buchung_id is not None:
            if not any(
                e.buchung_id == teil.buchung_id and not e.storniert and e.betrag == teil.betrag
                for e in inhalt.ereignisse
            ):
                msg = (
                    "Diese Zahlung hat die Forderung nicht, oder ihr Betrag ist ein anderer. "
                    "Lade die Seite neu und wähle noch einmal."
                )
                raise ZuordnungUngueltigError(msg)
            buchungen.append(teil.buchung_id)
            continue
        try:
            _, buchung_id = erfasse_zahlung(
                blick.session,
                person=blick.person,
                forderung_id=inhalt.id,
                zahlung=Zahlung(umsatz.buchungstag, teil.betrag),
            )
        except (NichtMoeglichError, UnbekanntError) as fehler:
            msg = "Diese Forderung ist geschlossen und nimmt keine Zahlung an. Wähle eine andere."
            raise ZuordnungUngueltigError(msg) from fehler
        buchungen.append(buchung_id)
    return buchungen


LAGEN.melde_an(Lagequelle("forderungen.offen", MODULNAME, 30, lage))
ZAHLUNGSPLAENE.melde_an(
    Planquelle(
        "forderungen.eingaenge",
        "Erwartete Zahlungen auf eigene Forderungen",
        30,
        Zahlungsrichtung.EINGANG,
        erwartete_zahlungen,
    )
)
ZUORDNUNGEN.melde_an(
    Zuordnungsquelle(
        "forderungen.forderung",
        "Zahlung auf eine eigene Forderung",
        MODULNAME,
        20,
        schlage_ziele_vor,
        ziele,
        uebernimm_umsatz,
    )
)
