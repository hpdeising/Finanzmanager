# SPDX-License-Identifier: AGPL-3.0-or-later
"""Was das Modul Depot anderen Modulen über den Kern mitteilt (Fachkonzept Kap. 4.6, 8, 10;
E-68, E-69, E-71, E-72).

- Vermögenslage: die Kurswerte der eigenen Bestände.
- Zahlungsplan: die Raten der Sparpläne.
- Zuordnung von Umsätzen: schon erfasste Vorgänge; Ausschüttung, Gebühr oder Steuer auch neu.

Alles nur für die eigenen Depots der Person.
"""

import re
import uuid
from collections.abc import Sequence
from datetime import date, timedelta
from decimal import Decimal
from typing import Final

from sqlalchemy import select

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
from app.kern.rhythmus import faelligkeiten
from app.kern.zeit import datum_text, heute
from app.module.depot.angaben import Vorgangsangaben
from app.module.depot.bestand import NULL, Vorgangsart
from app.module.depot.db import DepotVorgang
from app.module.depot.depots import erfasse_vorgaenge
from app.module.depot.fehler import EingabeUngueltigError, NichtMoeglichError, UnbekanntError
from app.module.depot.inhalt import Depot, Vorgangsdaten, Wertpapier, lade

MODULNAME: Final = "Depot"
# Abstand zwischen Umsatz und schon erfasstem Vorgang (Kap. 8, Import in ein eigenes Konto).
TAGE_ABSTAND: Final = timedelta(days=5)
ARTNAME: Final = {
    Vorgangsart.KAUF: "Kauf",
    Vorgangsart.VERKAUF: "Verkauf",
    Vorgangsart.AUSSCHUETTUNG: "Ausschüttung",
    Vorgangsart.GEBUEHR: "Gebühr",
    Vorgangsart.STEUER: "Steuer",
}
_ISIN: Final = re.compile(r"\b[A-Z]{2}[A-Z0-9]{9}[0-9]\b")


def _depots(blick: Blick, stichtag: date) -> list[Depot]:
    return lade(blick.session, person=blick.person, bund=blick.bund, stichtag=stichtag)


# --- Vermögenslage ------------------------------------------------------------------------------


def lage(blick: Blick, stichtag: date) -> Lage | None:
    """Summe der Kurswerte; ohne Depot ``None``."""
    depots = _depots(blick, stichtag)
    if not depots:
        return None
    ohne = {p.wertpapier.id for d in depots for p in d.bestaende if p.kurswert is None}
    hinweis = None
    if ohne:
        anzahl = "1 Wertpapier" if len(ohne) == 1 else f"{len(ohne)} Wertpapiere"
        hinweis = f"{anzahl} ohne Kurs"
    return Lage(sum((d.kurswert for d in depots), Decimal(0)), hinweis)


# --- Zahlungsplan -------------------------------------------------------------------------------


def raten(blick: Blick, von: date, bis: date) -> tuple[ErwarteteZahlung, ...]:
    """Raten der Sparpläne offener Depots von ``von`` bis ``bis``."""
    ergebnis = [
        ErwarteteZahlung(
            tag, plan.betrag, Zahlungsrichtung.AUSGANG, f"Sparplan {plan.wertpapier.anzeige}"
        )
        for depot in _depots(blick, von)
        if depot.geschlossen_am is None
        for plan in depot.sparplaene
        for tag in faelligkeiten(plan.rhythmus, plan.beginn, plan.ende, von, bis)
    ]
    return tuple(sorted(ergebnis, key=lambda z: (z.tag, z.herkunft)))


# --- Zuordnung von Umsätzen -------------------------------------------------------------------


def _kennung(art: Vorgangsart, depot: Depot, wertpapier_id: uuid.UUID | None) -> str:
    """Art, Depot und Wertpapier; so bleibt sie bei der Korrektur eines Vorgangs gleich."""
    return ":".join([art.value, str(depot.id), *([str(wertpapier_id)] if wertpapier_id else [])])


def _ziel(art: Vorgangsart, depot: Depot, papier: Wertpapier | None = None) -> Ziel:
    was = f"{ARTNAME[art]} {papier.anzeige}" if papier else ARTNAME[art]
    return Ziel(_kennung(art, depot, papier.id if papier else None), f"{was} ({depot.anzeige})")


def _neue_ziele(depots: Sequence[Depot], richtung: Richtung) -> list[Ziel]:
    """Was sich allein aus Tag und Betrag eines Umsatzes erfassen lässt.

    Kauf und Verkauf brauchen eine Stückzahl; sie erfasst die Person im Depot.
    """
    offene = [d for d in depots if d.geschlossen_am is None]
    if richtung is Richtung.GUTSCHRIFT:
        return [
            _ziel(Vorgangsart.AUSSCHUETTUNG, d, p.wertpapier) for d in offene for p in d.positionen
        ]
    return [_ziel(art, d) for d in offene for art in (Vorgangsart.GEBUEHR, Vorgangsart.STEUER)]


def benenne(blick: Blick, richtung: Richtung) -> dict[str, str]:
    """Bezeichnungen aller Vorgänge, die Geld bewegen, je Kennung."""
    del richtung  # Eine Steuer kann auch eine Erstattung sein.
    ergebnis: dict[str, str] = {}
    for depot in _depots(blick, heute()):
        papiere = (None, *(p.wertpapier for p in depot.positionen))
        for ziel in (_ziel(art, depot, papier) for art in ARTNAME for papier in papiere):
            ergebnis[ziel.kennung] = ziel.bezeichnung
    return ergebnis


def _passt(vorgang: Vorgangsdaten, umsatz: Umsatz) -> bool:
    """Der Vorgang hat dieselbe Richtung, denselben Betrag und eine geltende Buchung."""
    betrag = umsatz.betrag if umsatz.richtung is Richtung.GUTSCHRIFT else -umsatz.betrag
    return vorgang.buchung_id is not None and _bewegt(vorgang) == betrag


def _bewegt(vorgang: Vorgangsdaten) -> Decimal:
    return NULL if vorgang.art is Vorgangsart.EINBUCHUNG else vorgang.geldfluss


def ziele(blick: Blick, richtung: Richtung) -> tuple[Ziel, ...]:
    return tuple(_neue_ziele(_depots(blick, heute()), richtung))


def schlage_ziele_vor(blick: Blick, umsaetze: Sequence[Umsatz]) -> list[tuple[Zielvorschlag, ...]]:
    """Schon erfasste Vorgänge mit gleichem Betrag im Abstand von höchstens fünf Tagen; dazu eine
    Ausschüttung, wenn der Verwendungszweck die ISIN eines Wertpapiers nennt.

    Empfohlen wird ein Vorgang, wenn er der einzige ist. Eine neue Ausschüttung wird nie
    empfohlen, weil die Gutschrift auch ein Verkauf sein kann.
    """
    if not umsaetze:
        return []
    depots = _depots(blick, heute())
    papiere = {p.wertpapier.id: p.wertpapier for d in depots for p in d.positionen}

    def vorschlaege(umsatz: Umsatz) -> tuple[Zielvorschlag, ...]:
        erfasst = [
            (d, v)
            for d in depots
            for v in d.vorgaenge
            if _passt(v, umsatz) and abs(v.tag - umsatz.buchungstag) <= TAGE_ABSTAND
        ]
        ergebnis = [
            Zielvorschlag(
                _ziel(v.art, d, papiere.get(v.wertpapier_id) if v.wertpapier_id else None),
                (f"{ARTNAME[v.art]} vom {datum_text(v.tag)} ist schon erfasst",),
                empfohlen=len(erfasst) == 1,
                buchung_id=v.buchung_id,
            )
            for d, v in erfasst
        ]
        if not erfasst and umsatz.richtung is Richtung.GUTSCHRIFT and not umsatz.rueckbuchung:
            genannt = set(_ISIN.findall(umsatz.verwendungszweck.upper()))
            ergebnis += [
                Zielvorschlag(
                    _ziel(Vorgangsart.AUSSCHUETTUNG, d, p.wertpapier),
                    ("Der Verwendungszweck nennt die ISIN",),
                )
                for d in depots
                if d.geschlossen_am is None
                for p in d.positionen
                if p.wertpapier.isin in genannt
            ]
        return tuple(ergebnis)

    return [vorschlaege(umsatz) for umsatz in umsaetze]


def uebernimm_umsatz(
    blick: Blick, umsatz: Umsatz, teile: Sequence[Teilzuordnung]
) -> list[uuid.UUID]:
    """Je Teil den genannten Vorgang verwenden oder einen neuen erfassen (Kap. 4.2, 8).

    Ein neuer Vorgang trägt den Buchungstag des Umsatzes, ohne Gebühr und Steuer; beides lässt
    sich im Depot nur über eine Korrektur ergänzen.

    Raises:
        ZielUnbekanntError: wenn das Ziel der Person nicht gehört.
        ZuordnungUngueltigError: wenn der Vorgang nicht zum Umsatz passt.
    """
    depots = _depots(blick, heute())
    neue = {z.kennung for z in _neue_ziele(depots, umsatz.richtung)}
    vorgaenge = {
        v.buchung_id: (_kennung(v.art, d, v.wertpapier_id), v)
        for d in depots
        for v in d.vorgaenge
        if v.buchung_id is not None
    }
    buchungen: list[uuid.UUID] = []
    for teil in teile:
        if teil.buchung_id is not None:
            kennung, vorgang = vorgaenge.get(teil.buchung_id, (None, None))
            if vorgang is None:
                msg = "Diesen Vorgang gibt es nicht mehr. Lade die Seite neu."
                raise ZielUnbekanntError(msg)
            if kennung != teil.ziel or abs(_bewegt(vorgang)) != teil.betrag:
                msg = (
                    "Der Vorgang hat sich geändert, oder sein Betrag ist ein anderer. Lade die "
                    "Seite neu und wähle noch einmal."
                )
                raise ZuordnungUngueltigError(msg)
            buchungen.append(teil.buchung_id)
            continue
        if teil.ziel not in neue:
            msg = "Dieses Depot gibt es nicht mehr. Lade die Seite neu."
            raise ZielUnbekanntError(msg)
        buchungen.append(_erfasse(blick, umsatz.buchungstag, teil))
    return buchungen


def _erfasse(blick: Blick, tag: date, teil: Teilzuordnung) -> uuid.UUID:
    """Ausschüttung, Gebühr oder Steuer aus einem Ziel von ``_neue_ziele``."""
    kennung, depot, *papier = teil.ziel.split(":")
    art = Vorgangsart(kennung)
    try:
        [vorgang_id] = erfasse_vorgaenge(
            blick.session,
            person=blick.person,
            bund=blick.bund,
            depot_id=uuid.UUID(depot),
            angaben=[
                Vorgangsangaben(
                    art,
                    tag,
                    uuid.UUID(papier[0]) if papier else None,
                    betrag=teil.betrag if art is Vorgangsart.AUSSCHUETTUNG else None,
                    gebuehr=teil.betrag if art is Vorgangsart.GEBUEHR else None,
                    steuer=teil.betrag if art is Vorgangsart.STEUER else None,
                )
            ],
        )
    except (NichtMoeglichError, UnbekanntError, EingabeUngueltigError) as fehler:
        msg = "Dieses Depot ist geschlossen oder nimmt den Vorgang nicht an. Wähle ein anderes."
        raise ZuordnungUngueltigError(msg) from fehler
    buchung_id = blick.session.scalar(
        select(DepotVorgang.buchung_id).where(DepotVorgang.id == vorgang_id)
    )
    if buchung_id is None:  # Jede dieser drei Arten bewegt Geld.
        msg = "Der Vorgang hat keine Buchung und lässt sich nicht zuordnen. Wähle einen anderen."
        raise ZuordnungUngueltigError(msg)
    return buchung_id


LAGEN.melde_an(Lagequelle("depot.kurswerte", MODULNAME, 20, lage))
ZAHLUNGSPLAENE.melde_an(
    Planquelle("depot.sparplaene", "Raten der Sparpläne", 40, Zahlungsrichtung.AUSGANG, raten)
)
ZUORDNUNGEN.melde_an(
    Zuordnungsquelle(
        "depot.vorgang",
        "Vorgang im Depot",
        MODULNAME,
        30,
        schlage_ziele_vor,
        ziele,
        uebernimm_umsatz,
        benenne,
    )
)
