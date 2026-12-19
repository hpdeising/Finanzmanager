# SPDX-License-Identifier: AGPL-3.0-or-later
"""Übernahme mit Stand gegen PostgreSQL (Fachkonzept Kap. 4.3, 4.5, 6, 8; E-65).

Aufteilen der Nebenforderung: gleiche Summe, Storno statt Änderung. Dazu die Sperren der
eigenen Ereignisse, ``bgb_497`` mit nicht aufgeteilter Nebenforderung, der Titel ohne Stelle
und Aktenzeichen, die Liste der fehlenden Angaben und die Summe im Dashboard. Alle Namen und
Beträge sind erfunden.
"""

import uuid
from dataclasses import replace
from datetime import date
from decimal import Decimal

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.kern.ledger import Buchung, Posting, saldo
from app.kern.stammdaten import lade_basiszinsreihe
from app.module.verbindlichkeiten.akten import (
    Fehlangabe,
    FehlendeAngabe,
    Titelangaben,
    erfasse_ereignis,
    erfasse_zahlung,
    fehlende_angaben,
    lade_akte,
    lege_bestandteil_an,
    lege_titel_an,
    loesche_ereignis,
    markiere_stand_uebernommen,
    markiere_vollstaendig,
    schliesse_erledigt_uebernommen,
    teile_nebenforderung_auf,
)
from app.module.verbindlichkeiten.berechnung import berechne
from app.module.verbindlichkeiten.db import BestandteilZeile, EreignisZeile
from app.module.verbindlichkeiten.domain import (
    Aktenparameter,
    Anrechnungsregel,
    Bestandteil,
    Bestandteilart,
    EingabeUngueltigError,
    Ereignis,
    Ereignistyp,
    Erlassumfang,
    Nachweis,
    Titelart,
    Zahlung,
)
from app.module.verbindlichkeiten.status import Merkmal, status_berechnen
from tests.module.verbindlichkeiten.test_akten import neue_akte

T = date
D = Decimal
E = Ereignistyp
UEBERNAHME = T(2026, 12, 19)
STICHTAG = T(2027, 6, 30)
HF = Bestandteil("hauptforderung", Bestandteilart.HAUPTFORDERUNG, D("1000.00"), [])
NF = Bestandteil("nebenforderung", Bestandteilart.NEBENFORDERUNG_UNAUFGETEILT, D("250.00"), [])
ZINSEN = Bestandteil("zinsen", Bestandteilart.ZINSEN, D("180.00"), [], T(2023, 12, 31))
KOSTEN = Bestandteil("kosten", Bestandteilart.KOSTEN_VORGERICHTLICH, D("70.00"), [])


def akte_mit_stand(session: Session, **optionen: object) -> tuple[uuid.UUID, uuid.UUID]:
    haushalt_id, akte_id = neue_akte(session, **optionen)
    markiere_stand_uebernommen(session, akte_id=akte_id, tag=UEBERNAHME)
    lege_bestandteil_an(session, akte_id=akte_id, bestandteil=HF)
    lege_bestandteil_an(session, akte_id=akte_id, bestandteil=NF)
    return haushalt_id, akte_id


def restschuld(session: Session, haushalt_id: uuid.UUID, akte_id: uuid.UUID) -> Decimal:
    inhalt = lade_akte(session, haushalt_id=haushalt_id, akte_id=akte_id)
    return berechne(
        inhalt.parameter, inhalt.bestandteile, inhalt.zahlungen, STICHTAG, lade_basiszinsreihe()
    ).gesamt


def buchungen_des_kontos(session: Session, konto_id: uuid.UUID) -> list[Buchung]:
    return list(
        session.scalars(
            select(Buchung)
            .join(Posting, Posting.buchung_id == Buchung.id)
            .where(Posting.konto_id == konto_id)
            .order_by(Buchung.storno_von.is_not(None), Buchung.id)
        )
    )


# --- Aufteilen ------------------------------------------------------------------------------


def test_aufteilen_gleiche_summe_storno_statt_aenderung(session: Session) -> None:
    """E-65: Storno des Bestandteils und Neubuchung der Teile; bestehende Buchungen bleiben."""
    haushalt_id, akte_id = akte_mit_stand(session)
    vorher = restschuld(session, haushalt_id, akte_id)
    konto_id = session.scalars(
        select(BestandteilZeile.konto_id).where(
            BestandteilZeile.akte_id == akte_id, BestandteilZeile.kennung == "nebenforderung"
        )
    ).one()
    (entstehung,) = buchungen_des_kontos(session, konto_id)
    postings_vorher = sorted(
        (p.konto_id, p.betrag)
        for p in session.scalars(select(Posting).where(Posting.buchung_id == entstehung.id))
    )

    ereignis_id = teile_nebenforderung_auf(
        session, akte_id=akte_id, kennung="nebenforderung", teile=[ZINSEN, KOSTEN], tag=UEBERNAHME
    )

    assert restschuld(session, haushalt_id, akte_id) == vorher == D("1250.00")
    original, storno = buchungen_des_kontos(session, konto_id)
    assert original.id == entstehung.id
    assert storno.storno_von == entstehung.id
    assert (
        sorted(
            (p.konto_id, p.betrag)
            for p in session.scalars(select(Posting).where(Posting.buchung_id == entstehung.id))
        )
        == postings_vorher
    )
    assert saldo(session, konto_id=konto_id, stichtag=STICHTAG) == D(0)
    inhalt = lade_akte(session, haushalt_id=haushalt_id, akte_id=akte_id)
    assert {b.kennung for b in inhalt.bestandteile} == {"hauptforderung", "zinsen", "kosten"}
    assert inhalt.aufgeteilt == ((NF, UEBERNAHME),)
    (aufteilung,) = [e for e in inhalt.erfasst if e.id == ereignis_id]
    assert aufteilung.ereignis == Ereignis(
        E.NEBENFORDERUNG_AUFGETEILT, UEBERNAHME, bestandteile=("nebenforderung",)
    )
    # Die Zeile des Bestandteils bleibt unverändert.
    zeile = session.scalars(
        select(BestandteilZeile).where(
            BestandteilZeile.akte_id == akte_id, BestandteilZeile.kennung == "nebenforderung"
        )
    ).one()
    assert (zeile.art, zeile.ursprungsbetrag) == ("nebenforderung_unaufgeteilt", D("250.00"))


def test_aufteilen_mit_zahlung_vorher_gleiche_restschuld(session: Session) -> None:
    """Die Anrechnung folgt nach der Aufteilung den Teilen; die Summe ändert sich nicht."""
    haushalt_id, akte_id = akte_mit_stand(session)
    erfasse_zahlung(session, akte_id=akte_id, zahlung=Zahlung(T(2027, 1, 15), D("300.00")))
    vorher = restschuld(session, haushalt_id, akte_id)
    teile_nebenforderung_auf(
        session, akte_id=akte_id, kennung="nebenforderung", teile=[ZINSEN, KOSTEN], tag=UEBERNAHME
    )
    assert restschuld(session, haushalt_id, akte_id) == vorher == D("950.00")


@pytest.mark.parametrize(
    ("kennung", "teile", "meldung"),
    [
        ("nebenforderung", [ZINSEN], "nicht den Betrag"),
        ("nebenforderung", [ZINSEN, replace(KOSTEN, betrag=D("70.01"))], "nicht den Betrag"),
        (
            "nebenforderung",
            [replace(HF, kennung="hf2", betrag=D("250.00"))],
            "Kosten oder Zinsen",
        ),
        (
            "nebenforderung",
            [replace(NF, kennung="nf2")],
            "Kosten oder Zinsen",
        ),
        ("nebenforderung", [], "mindestens einen Teil"),
        ("hauptforderung", [ZINSEN, KOSTEN], "nur eine nicht aufgeteilte"),
        ("unbekannt", [ZINSEN, KOSTEN], "nur eine nicht aufgeteilte"),
    ],
    ids=["zu-wenig", "zu-viel", "hauptforderung", "unaufgeteilt", "leer", "falsche-art", "fehlt"],
)
def test_aufteilen_abgelehnt(
    session: Session, kennung: str, teile: list[Bestandteil], meldung: str
) -> None:
    _, akte_id = akte_mit_stand(session)
    with pytest.raises(EingabeUngueltigError, match=meldung):
        teile_nebenforderung_auf(
            session, akte_id=akte_id, kennung=kennung, teile=teile, tag=UEBERNAHME
        )


def test_aufteilen_nur_einmal(session: Session) -> None:
    _, akte_id = akte_mit_stand(session)
    teile_nebenforderung_auf(
        session, akte_id=akte_id, kennung="nebenforderung", teile=[ZINSEN, KOSTEN], tag=UEBERNAHME
    )
    with pytest.raises(EingabeUngueltigError, match="schon aufgeteilt"):
        teile_nebenforderung_auf(
            session,
            akte_id=akte_id,
            kennung="nebenforderung",
            teile=[replace(ZINSEN, kennung="z2"), replace(KOSTEN, kennung="k2")],
            tag=UEBERNAHME,
        )


def test_aufteilen_nicht_solange_ein_erlass_sie_nennt(session: Session) -> None:
    _, akte_id = akte_mit_stand(session)
    erfasse_ereignis(
        session,
        akte_id=akte_id,
        ereignis=Ereignis(
            E.ERLASS,
            T(2027, 1, 1),
            umfang=Erlassumfang.BETRAG,
            betrag=D("10.00"),
            bestandteile=("nebenforderung",),
        ),
    )
    with pytest.raises(EingabeUngueltigError, match="Erlass"):
        teile_nebenforderung_auf(
            session,
            akte_id=akte_id,
            kennung="nebenforderung",
            teile=[ZINSEN, KOSTEN],
            tag=UEBERNAHME,
        )


# --- bgb_497 -----------------------------------------------------------------------------------


def test_bgb_497_nimmt_keine_nicht_aufgeteilte_nebenforderung(session: Session) -> None:
    """E-65: Solange eine nicht aufgeteilte Nebenforderung besteht, ist bgb_497 nicht wählbar."""
    _, akte_id = neue_akte(session, parameter=Aktenparameter(anrechnung=Anrechnungsregel.BGB_497))
    lege_bestandteil_an(session, akte_id=akte_id, bestandteil=HF)
    with pytest.raises(EingabeUngueltigError, match="497"):
        lege_bestandteil_an(session, akte_id=akte_id, bestandteil=NF)


# --- Eigene Ereignisse -------------------------------------------------------------------------


@pytest.mark.parametrize(
    "ereignis",
    [
        Ereignis(E.STAND_UEBERNOMMEN, UEBERNAHME),
        Ereignis(E.ALS_VOLLSTAENDIG_MARKIERT, UEBERNAHME),
        Ereignis(E.ERLEDIGT_UEBERNOMMEN, UEBERNAHME),
        Ereignis(E.NEBENFORDERUNG_AUFGETEILT, UEBERNAHME, bestandteile=("nebenforderung",)),
    ],
    ids=lambda e: e.typ.value,
)
def test_eigene_ereignisse_nicht_ueber_das_formular(session: Session, ereignis: Ereignis) -> None:
    _, akte_id = akte_mit_stand(session)
    with pytest.raises(EingabeUngueltigError):
        erfasse_ereignis(session, akte_id=akte_id, ereignis=ereignis)


def test_ereignisse_der_uebernahme_bleiben(session: Session) -> None:
    """Nichts wird überschrieben: Die Ereignisse der Übernahme mit Stand löscht niemand."""
    _, akte_id = akte_mit_stand(session)
    markiere_vollstaendig(session, akte_id=akte_id, tag=STICHTAG)
    schliesse_erledigt_uebernommen(session, akte_id=akte_id, tag=STICHTAG)
    teile_nebenforderung_auf(
        session, akte_id=akte_id, kennung="nebenforderung", teile=[ZINSEN, KOSTEN], tag=STICHTAG
    )
    for zeile in session.scalars(select(EreignisZeile).where(EreignisZeile.akte_id == akte_id)):
        with pytest.raises(EingabeUngueltigError, match="bleibt"):
            loesche_ereignis(session, akte_id=akte_id, ereignis_id=zeile.id)


def test_als_vollstaendig_markieren_beendet_das_merkmal(session: Session) -> None:
    haushalt_id, akte_id = akte_mit_stand(session)

    def merkmale() -> frozenset[Merkmal]:
        inhalt = lade_akte(session, haushalt_id=haushalt_id, akte_id=akte_id)
        ergebnis = berechne(
            inhalt.parameter,
            inhalt.bestandteile,
            inhalt.zahlungen,
            STICHTAG,
            lade_basiszinsreihe(),
        )
        return status_berechnen(inhalt.ereignisse, STICHTAG, ergebnis).merkmale

    assert Merkmal.STAND_UEBERNOMMEN in merkmale()
    markiere_vollstaendig(session, akte_id=akte_id, tag=STICHTAG)
    assert Merkmal.STAND_UEBERNOMMEN not in merkmale()
    with pytest.raises(EingabeUngueltigError, match="trägt das Zeichen"):
        markiere_vollstaendig(session, akte_id=akte_id, tag=STICHTAG)


def test_ohne_merkmal_nicht_als_vollstaendig_markierbar(session: Session) -> None:
    _, akte_id = neue_akte(session)
    with pytest.raises(EingabeUngueltigError, match="trägt das Zeichen"):
        markiere_vollstaendig(session, akte_id=akte_id, tag=STICHTAG)


# --- Titel und fehlende Angaben ----------------------------------------------------------------


def test_titel_ohne_stelle_und_aktenzeichen(session: Session) -> None:
    """E-65: Beide Felder sind optional; leer heißt „fehlt“."""
    haushalt_id, akte_id = akte_mit_stand(session)
    titel_id = lege_titel_an(
        session,
        haushalt_id=haushalt_id,
        akte_id=akte_id,
        angaben=Titelangaben(
            art=Titelart.VOLLSTRECKUNGSBESCHEID,
            stelle=None,
            aktenzeichen="  ",
            nachweis=Nachweis.LIEGT_VOR,
        ),
    )
    (titel,) = lade_akte(session, haushalt_id=haushalt_id, akte_id=akte_id).titel
    assert (titel.id, titel.stelle, titel.aktenzeichen) == (titel_id, None, None)


def test_fehlende_angaben(session: Session) -> None:
    haushalt_id, akte_id = akte_mit_stand(session)
    titel_id = lege_titel_an(
        session,
        haushalt_id=haushalt_id,
        akte_id=akte_id,
        angaben=Titelangaben(
            art=Titelart.URTEIL, stelle=None, aktenzeichen=None, nachweis=Nachweis.LIEGT_VOR
        ),
    )
    zustellung = erfasse_ereignis(
        session, akte_id=akte_id, ereignis=Ereignis(E.ZUSTELLUNG_URTEIL, None)
    )
    inhalt = lade_akte(session, haushalt_id=haushalt_id, akte_id=akte_id)
    assert fehlende_angaben(inhalt) == (
        FehlendeAngabe(Fehlangabe.ZINSREGEL, bestandteil="hauptforderung"),
        FehlendeAngabe(Fehlangabe.ENTSTEHUNG, bestandteil="hauptforderung"),
        FehlendeAngabe(Fehlangabe.FAELLIGKEIT, bestandteil="hauptforderung"),
        FehlendeAngabe(Fehlangabe.AUFTEILUNG, bestandteil="nebenforderung"),
        FehlendeAngabe(Fehlangabe.TITEL_STELLE, titel_id=titel_id),
        FehlendeAngabe(Fehlangabe.TITEL_AKTENZEICHEN, titel_id=titel_id),
        FehlendeAngabe(Fehlangabe.ZUSTELLUNG, ereignis_id=zustellung),
    )


def test_aufgeteilte_nebenforderung_fehlt_nicht_mehr(session: Session) -> None:
    haushalt_id, akte_id = akte_mit_stand(session)
    teile_nebenforderung_auf(
        session, akte_id=akte_id, kennung="nebenforderung", teile=[ZINSEN, KOSTEN], tag=UEBERNAHME
    )
    angaben = fehlende_angaben(lade_akte(session, haushalt_id=haushalt_id, akte_id=akte_id))
    assert Fehlangabe.AUFTEILUNG not in {a.angabe for a in angaben}
    # Die Teile bringen ihre eigenen Lücken mit: den Kosten fehlt die Entstehung.
    assert FehlendeAngabe(Fehlangabe.ENTSTEHUNG, bestandteil="kosten") in angaben
