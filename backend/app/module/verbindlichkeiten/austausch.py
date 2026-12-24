# SPDX-License-Identifier: AGPL-3.0-or-later
"""Was das Modul Verbindlichkeiten anderen Modulen über den Kern mitteilt (Fachkonzept
Kap. 4.6, 8, 10; E-68, E-69, E-72).

- Vermögenslage: die Restschuld wie im Widget „Restschuld“, als negativer Betrag.
- Zahlungsplan: künftige Raten und Vergleichszahlungen der Akten.
- Zuordnung von Umsätzen: Belastungen, die Zahlungen auf eine Akte sind.

Alles nur für Akten, die die Person sieht; zuordnen nur zu Akten, die sie bearbeiten darf.
"""

import uuid
from collections import defaultdict
from collections.abc import Collection, Sequence
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal
from typing import Final

from sqlalchemy import exists, select
from sqlalchemy.orm import Session, aliased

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
from app.kern.ledger import EXTERNE_MITTEL, Buchung, Konto, Posting
from app.kern.stammdaten import StammdatenError
from app.kern.zeit import datum_text
from app.module.verbindlichkeiten.akten import (
    AkteGesperrtError,
    AktenKopf,
    akten,
    erfasse_zahlung,
    lade_akte,
    stufen,
)
from app.module.verbindlichkeiten.api.dashboard import MODULNAME, staende
from app.module.verbindlichkeiten.dashboard import summe_restschuld
from app.module.verbindlichkeiten.db import EreignisZeile
from app.module.verbindlichkeiten.domain import Ereignistyp, Zahlung
from app.module.verbindlichkeiten.status import vereinbarter_vergleich
from app.module.verbindlichkeiten.zuordnung import Grund, laufender_ratenplan, merkmale, schlage_vor
from app.module.verbindlichkeiten.zuordnung.plan import (
    Planzahlung,
    plan_der_raten,
    plan_des_vergleichs,
)
from app.rechenwerk.berechnung import berechne

# Abstand zwischen Umsatz und schon erfasster Zahlung (Kap. 8, Import in ein eigenes Konto).
TAGE_ABSTAND: Final = timedelta(days=5)

GRUNDTEXT: Final = {
    Grund.GEGEN_IBAN: "IBAN des Gläubigers",
    Grund.AKTENZEICHEN: "Aktenzeichen im Verwendungszweck",
    Grund.RATE: "Betrag der vereinbarten Rate",
}


# --- Vermögenslage ------------------------------------------------------------------------------


def lage(blick: Blick, stichtag: date) -> Lage | None:
    """Restschuld aller sichtbaren Akten als Schuld; ohne Akte ``None``."""
    alle = staende(blick.session, blick.person, blick.stammdaten, stichtag)
    if not alle:
        return None
    summe = summe_restschuld(alle)
    fehlend = summe.nicht_berechnet
    hinweis = None
    if fehlend:
        hinweis = "1 Akte ohne Berechnung" if fehlend == 1 else f"{fehlend} Akten ohne Berechnung"
    return Lage(-summe.gesamt, hinweis)


# --- Zahlungsplan -------------------------------------------------------------------------------


def erwartete_zahlungen(blick: Blick, von: date, bis: date) -> tuple[ErwarteteZahlung, ...]:
    """Künftige Raten und Vergleichszahlungen der sichtbaren Akten, nach Tag.

    Ein vereinbarter Vergleich geht einem Ratenplan vor. Der Stand ist der des Tages vor ``von``.
    """
    session, haushalt_id = blick.session, blick.person.haushalt_id
    stichtag = von - timedelta(days=1)
    ergebnis: list[ErwarteteZahlung] = []
    for kopf in akten(session, haushalt_id=haushalt_id, person=blick.person):
        inhalt = lade_akte(session, haushalt_id=haushalt_id, akte_id=kopf.id)
        try:
            berechnet = berechne(
                inhalt.parameter,
                inhalt.bestandteile,
                inhalt.zahlungen,
                stichtag,
                blick.stammdaten.basiszinsreihe,
                inhalt.erlasse,
            )
        except StammdatenError:
            berechnet = None
        if berechnet is not None and berechnet.gesamt <= 0:
            continue
        vergleich = (
            vereinbarter_vergleich(inhalt.ereignisse, stichtag, berechnet) if berechnet else None
        )
        ratenplan = laufender_ratenplan(inhalt.ereignisse, stichtag)
        plan: tuple[Planzahlung, ...] = ()
        if vergleich is not None:
            plan = plan_des_vergleichs(vergleich, inhalt.zahlungen, von=von, bis=bis)
        elif ratenplan is not None and ratenplan.datum is not None and ratenplan.rate is not None:
            plan = plan_der_raten(
                vereinbart_am=ratenplan.datum,
                rate=ratenplan.rate,
                restschuld=berechnet.gesamt if berechnet else None,
                zahlungen=inhalt.zahlungen,
                von=von,
                bis=bis,
            )
        ergebnis += [
            ErwarteteZahlung(p.tag, p.betrag, Zahlungsrichtung.AUSGANG, bezeichnung(kopf))
            for p in plan
        ]
    return tuple(sorted(ergebnis, key=lambda z: (z.tag, z.herkunft)))


# --- Zuordnung von Umsätzen -------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class _Erfasst:
    """Eine erfasste, nicht stornierte Zahlung einer Akte."""

    akte_id: uuid.UUID
    buchung_id: uuid.UUID
    datum: date
    betrag: Decimal


def bezeichnung(kopf: AktenKopf) -> str:
    zeichen = kopf.aktenzeichen_glaeubiger
    return kopf.glaeubiger_name if zeichen is None else f"{kopf.glaeubiger_name}, {zeichen}"


def _bearbeitbar(blick: Blick) -> list[AktenKopf]:
    erlaubt = {a for a, s in stufen(blick.session, blick.person).items() if s != "lesen"}
    return [
        kopf
        for kopf in akten(blick.session, haushalt_id=blick.person.haushalt_id, person=blick.person)
        if kopf.id in erlaubt
    ]


def _erfasste(session: Session, akte_ids: Collection[uuid.UUID]) -> list[_Erfasst]:
    storno = aliased(Buchung)
    zeilen = session.execute(
        select(
            EreignisZeile.akte_id, EreignisZeile.buchung_id, Buchung.wertstellung, Posting.betrag
        )
        .join(Buchung, Buchung.id == EreignisZeile.buchung_id)
        .join(Posting, Posting.buchung_id == Buchung.id)
        .join(Konto, Konto.id == Posting.konto_id)
        .where(
            EreignisZeile.akte_id.in_(akte_ids),
            EreignisZeile.typ == Ereignistyp.ZAHLUNG.value,
            Konto.rolle == EXTERNE_MITTEL,
            ~exists().where(storno.storno_von == Buchung.id),
        )
        .order_by(Buchung.wertstellung, Buchung.id)
    )
    return [
        _Erfasst(akte_id, buchung_id, datum, -betrag)
        for akte_id, buchung_id, datum, betrag in zeilen
        if akte_id is not None and buchung_id is not None
    ]


def ziele(blick: Blick, richtung: Richtung) -> tuple[Ziel, ...]:
    """Akten, denen die Person eine Belastung zuordnen kann; eine Gutschrift keiner (P-17)."""
    if richtung is not Richtung.BELASTUNG:
        return ()
    return tuple(Ziel(str(kopf.id), bezeichnung(kopf)) for kopf in _bearbeitbar(blick))


def schlage_ziele_vor(blick: Blick, umsaetze: Sequence[Umsatz]) -> list[tuple[Zielvorschlag, ...]]:
    """Vorschläge je Umsatz nach den Regeln des Imports (Kap. 8), dazu schon erfasste Zahlungen.

    Eine erfasste Zahlung passt bei gleichem Betrag im Abstand von höchstens fünf Tagen; gibt es
    genau eine, ist sie empfohlen, damit nichts doppelt erfasst wird.
    """
    koepfe = {kopf.id: kopf for kopf in _bearbeitbar(blick)}
    if not koepfe or not any(u.ist_kandidat for u in umsaetze):
        return [() for _ in umsaetze]
    akten_merkmale = merkmale(
        blick.session, blick.person.haushalt_id, koepfe.keys(), blick.stammdaten.basiszinsreihe
    )
    nach_betrag: dict[Decimal, list[_Erfasst]] = defaultdict(list)
    for zahlung in _erfasste(blick.session, koepfe.keys()):
        nach_betrag[zahlung.betrag].append(zahlung)

    def vorschlaege(umsatz: Umsatz) -> tuple[Zielvorschlag, ...]:
        if not umsatz.ist_kandidat:
            return ()
        tag = umsatz.buchungstag
        regel = schlage_vor(
            umsatz.gegen_iban,
            umsatz.verwendungszweck,
            akten_merkmale,
            betrag=umsatz.betrag,
            datum=tag,
        )
        gruende = {t.akte_id: tuple(GRUNDTEXT[g] for g in t.gruende) for t in regel.treffer}
        nahe = [z for z in nach_betrag[umsatz.betrag] if abs(z.datum - tag) <= TAGE_ABSTAND]
        # Passt eine Regel, zählen nur Zahlungen auf Akten, die sie nennt; ein gleicher Betrag
        # an einen anderen Gläubiger ist sonst nur Zufall.
        if gruende:
            nahe = [z for z in nahe if z.akte_id in gruende]
        ergebnis = [
            Zielvorschlag(
                Ziel(str(z.akte_id), bezeichnung(koepfe[z.akte_id])),
                (
                    f"Zahlung vom {datum_text(z.datum)} ist schon erfasst",
                    *gruende.get(z.akte_id, ()),
                ),
                empfohlen=len(nahe) == 1,
                buchung_id=z.buchung_id,
            )
            for z in nahe
        ]
        ergebnis += [
            Zielvorschlag(
                Ziel(str(akte_id), bezeichnung(koepfe[akte_id])),
                texte,
                empfohlen=not nahe and akte_id == regel.akte_id,
            )
            for akte_id, texte in gruende.items()
        ]
        return tuple(ergebnis)

    return [vorschlaege(umsatz) for umsatz in umsaetze]


def uebernimm_umsatz(
    blick: Blick, umsatz: Umsatz, teile: Sequence[Teilzuordnung]
) -> list[uuid.UUID]:
    """Je Teil eine Zahlung auf die Akte erfassen oder die genannte verwenden (Kap. 4.2, 8).

    Eine neue Zahlung trägt den Buchungstag des Umsatzes als Wertstellung (E-39).

    Raises:
        ZielUnbekanntError: wenn die Person eine Akte nicht bearbeiten darf.
        ZuordnungUngueltigError: wenn der Umsatz keine Zahlung sein kann, eine Akte doppelt
            steht oder die genannte Zahlung nicht zur Akte gehört.
    """
    if not umsatz.ist_kandidat:
        msg = "Nur eine Belastung ist eine Zahlung auf eine Akte."
        raise ZuordnungUngueltigError(msg)
    if len({t.ziel for t in teile}) != len(teile):
        msg = "Jede Akte steht höchstens einmal in der Zuordnung."
        raise ZuordnungUngueltigError(msg)
    session = blick.session
    erlaubt = {str(kopf.id): kopf.id for kopf in _bearbeitbar(blick)}
    buchungen: list[uuid.UUID] = []
    for teil in teile:
        akte_id = erlaubt.get(teil.ziel)
        if akte_id is None:
            msg = "Diese Akte gibt es nicht, oder du darfst sie nicht bearbeiten."
            raise ZielUnbekanntError(msg)
        if teil.buchung_id is not None:
            if not any(
                z.buchung_id == teil.buchung_id and z.betrag == teil.betrag
                for z in _erfasste(session, [akte_id])
            ):
                msg = "Diese Zahlung gibt es an der Akte nicht, oder ihr Betrag ist ein anderer."
                raise ZuordnungUngueltigError(msg)
            buchungen.append(teil.buchung_id)
            continue
        try:
            ereignis_id = erfasse_zahlung(
                session, akte_id=akte_id, zahlung=Zahlung(umsatz.buchungstag, teil.betrag)
            )
        except AkteGesperrtError as fehler:
            raise ZuordnungUngueltigError(str(fehler)) from fehler
        buchung_id = session.get_one(EreignisZeile, ereignis_id).buchung_id
        if buchung_id is None:
            msg = "Eine Zahlung ohne Buchung kann es nicht geben."
            raise RuntimeError(msg)
        buchungen.append(buchung_id)
    return buchungen


LAGEN.melde_an(Lagequelle("verbindlichkeiten.restschuld", MODULNAME, 40, lage))
ZAHLUNGSPLAENE.melde_an(
    Planquelle(
        "verbindlichkeiten.raten",
        "Raten und Vergleiche der Akten",
        10,
        Zahlungsrichtung.AUSGANG,
        erwartete_zahlungen,
    )
)
ZUORDNUNGEN.melde_an(
    Zuordnungsquelle(
        "verbindlichkeiten.akte",
        "Zahlung auf eine Akte",
        "Zahlungen auf Akten",
        10,
        schlage_ziele_vor,
        ziele,
        uebernimm_umsatz,
    )
)
