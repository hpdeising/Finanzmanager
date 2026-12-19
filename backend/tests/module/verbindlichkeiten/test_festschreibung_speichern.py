# SPDX-License-Identifier: AGPL-3.0-or-later
"""Festschreibung speichern, buchen und Konten sperren (Kap. 4.5, 5.2 Schritt 7; E-25 bis E-29).

Die Beträge rechnet ``festschreiben()`` (``test_festschreibung``, Golden File GK-0002); hier
geht es um das, was daraus in der Datenbank wird: die Festschreibung und ihre Buchungen, die
Sperre der Konten, die Regeln für den Stichtag, das Buchungsdatum nachträglicher Buchungen
(E-26), die Korrekturbuchung und die Sperre bei übernommenem Stand (E-65). Alle Namen und
Beträge sind erfunden.
"""

import uuid
from datetime import date
from decimal import Decimal

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.kern.ledger import (
    Buchung,
    Konto,
    KontoGesperrtError,
    PostingEingabe,
    StornoNichtMoeglichError,
    buche,
    sperrdatum,
    storniere,
)
from app.kern.stammdaten import lade_basiszinsreihe
from app.kern.zeit import heute
from app.module.verbindlichkeiten.akten import (
    FestschreibungNichtMoeglichError,
    erfasse_zahlung,
    festschreibe,
    festschreibungen,
    gebuchte_posten,
    lege_bestandteil_an,
    markiere_stand_uebernommen,
    markiere_vollstaendig,
    storniere_zahlung,
    teile_nebenforderung_auf,
)
from app.module.verbindlichkeiten.akten.anlegen import zahlungskonto_id
from app.module.verbindlichkeiten.db import (
    AkteKonto,
    BestandteilZeile,
    EreignisZeile,
    Festschreibung,
    FestschreibungBuchung,
)
from app.module.verbindlichkeiten.domain import (
    Bestandteil,
    Bestandteilart,
    EingabeUngueltigError,
    Zahlung,
)
from app.module.verbindlichkeiten.festschreibung import (
    Bestandteilkonto,
    Buchungsart,
    Gegenkonto,
)
from tests.module.verbindlichkeiten.test_akten import HF, neue_akte

T = date
D = Decimal
ERSTER = T(2024, 3, 31)
ZWEITER = T(2024, 6, 30)
UEBERNOMMEN_AM = T(2026, 11, 2)
# Übernommen mit Stand, ohne Zinsregel (E-65).
STAND = Bestandteil("hauptforderung", Bestandteilart.HAUPTFORDERUNG, D("1000.00"), [])
NEBENFORDERUNG = Bestandteil(
    "nebenforderung", Bestandteilart.NEBENFORDERUNG_UNAUFGETEILT, D("250.00"), []
)


def _akte_mit_zahlung(session: Session) -> tuple[uuid.UUID, uuid.UUID, uuid.UUID]:
    """Akte mit verzinslicher Hauptforderung und einer Zahlung am 15.03.2024."""
    haushalt_id, akte_id = neue_akte(session)
    lege_bestandteil_an(session, akte_id=akte_id, bestandteil=HF)
    zahlung = erfasse_zahlung(session, akte_id=akte_id, zahlung=Zahlung(T(2024, 3, 15), D("200")))
    return haushalt_id, akte_id, zahlung


def _festschreibe(
    session: Session, haushalt_id: uuid.UUID, akte_id: uuid.UUID, stichtag: date, tag: date
) -> uuid.UUID:
    return festschreibe(
        session,
        haushalt_id=haushalt_id,
        akte_id=akte_id,
        stichtag=stichtag,
        heute=tag,
        reihe=lade_basiszinsreihe(),
    )


def _konten(session: Session, akte_id: uuid.UUID) -> list[uuid.UUID]:
    return list(session.scalars(select(AkteKonto.konto_id).where(AkteKonto.akte_id == akte_id)))


def _buchung_der_zahlung(session: Session, ereignis_id: uuid.UUID) -> Buchung:
    zeile = session.get(EreignisZeile, ereignis_id)
    assert zeile is not None
    assert zeile.buchung_id is not None
    buchung = session.get(Buchung, zeile.buchung_id)
    assert buchung is not None
    return buchung


# --- Speichern, Buchen, Sperren ------------------------------------------------------------


def test_festschreibung_bucht_und_sperrt_die_konten_der_akte(session: Session) -> None:
    haushalt_id, akte_id, _ = _akte_mit_zahlung(session)
    festschreibung_id = _festschreibe(session, haushalt_id, akte_id, ERSTER, T(2024, 4, 1))

    zeile = session.get(Festschreibung, festschreibung_id)
    assert zeile is not None
    assert (zeile.akte_id, zeile.stichtag) == (akte_id, ERSTER)
    # Zinsen und Anrechnung des Zeitraums sind gebucht, nicht stornierbar, am Stichtag (E-28).
    buchungen = session.scalars(
        select(Buchung)
        .join(FestschreibungBuchung, FestschreibungBuchung.buchung_id == Buchung.id)
        .where(FestschreibungBuchung.festschreibung_id == festschreibung_id)
    ).all()
    assert sorted(b.art for b in buchungen) == [
        "verbindlichkeiten.anrechnung",
        "verbindlichkeiten.zinslauf",
    ]
    for buchung in buchungen:
        assert not buchung.stornierbar
        assert buchung.buchungsdatum == buchung.wertstellung == ERSTER
        assert buchung.text is not None
        assert "31.03.2024" in buchung.text
    # Alle Konten der Akte sind bis zum Stichtag gesperrt (E-27) ...
    for konto_id in _konten(session, akte_id):
        assert sperrdatum(session, konto_id=konto_id) == ERSTER
    # ... die Konten je Haushalt nicht.
    for konto in session.scalars(
        select(Konto).where(
            Konto.haushalt_id == haushalt_id, Konto.id.not_in(_konten(session, akte_id))
        )
    ):
        assert sperrdatum(session, konto_id=konto.id) is None


def test_posten_der_festschreibung_aus_dem_ledger(session: Session) -> None:
    haushalt_id, akte_id, _ = _akte_mit_zahlung(session)
    _festschreibe(session, haushalt_id, akte_id, ERSTER, T(2024, 4, 1))
    posten = gebuchte_posten(session, akte_id=akte_id)
    hf = Bestandteilkonto("hauptforderung", None)
    zinsen = Bestandteilkonto("hauptforderung", 0)
    je_konto = {(p.art, p.konto): p.betrag for p in posten}
    assert all(p.stichtag == ERSTER and p.korrigiert is None for p in posten)
    # Zinslauf: Soll Zinsaufwand, Haben Zinskonto; gleich hoch.
    assert je_konto[(Buchungsart.ZINSLAUF, Gegenkonto.ZINSAUFWAND)] > 0
    assert (
        je_konto[(Buchungsart.ZINSLAUF, zinsen)]
        == -je_konto[(Buchungsart.ZINSLAUF, Gegenkonto.ZINSAUFWAND)]
    )
    # Anrechnung der Zahlung von 200,00 €: Soll Bestandteile, Haben Zahlungen.
    assert je_konto[(Buchungsart.ANRECHNUNG, Gegenkonto.ZAHLUNGEN)] == D("-200")
    angerechnet = sum(
        (
            b
            for (art, konto), b in je_konto.items()
            if art is Buchungsart.ANRECHNUNG and konto in {hf, zinsen}
        ),
        D(0),
    )
    assert angerechnet == D("200")


def test_festschreibung_ohne_buchungen_wird_gespeichert(session: Session) -> None:
    """Kap. 4.5: Sie wird auch gespeichert, wenn nichts zu buchen ist."""
    haushalt_id, akte_id = neue_akte(session)
    festschreibung_id = _festschreibe(session, haushalt_id, akte_id, ERSTER, T(2024, 4, 1))
    assert session.get(Festschreibung, festschreibung_id) is not None
    assert gebuchte_posten(session, akte_id=akte_id) == ()
    (zahlungskonto,) = _konten(session, akte_id)
    assert sperrdatum(session, konto_id=zahlungskonto) == ERSTER


def test_liste_der_festschreibungen(session: Session) -> None:
    haushalt_id, akte_id, _ = _akte_mit_zahlung(session)
    _festschreibe(session, haushalt_id, akte_id, ERSTER, T(2024, 4, 1))
    _festschreibe(session, haushalt_id, akte_id, ZWEITER, T(2024, 7, 1))
    liste = festschreibungen(session, akte_id=akte_id)
    assert [f.stichtag for f in liste] == [ERSTER, ZWEITER]
    assert [f.vorige for f in liste] == [None, ERSTER]
    erste = liste[0]
    assert {b.art for b in erste.buchungen} == {Buchungsart.ZINSLAUF, Buchungsart.ANRECHNUNG}
    for buchung in erste.buchungen:
        assert buchung.korrigiert is None
        assert sum((p.betrag for p in buchung.posten), D(0)) == 0
        assert all(p.konto for p in buchung.posten)


# --- Stichtag ------------------------------------------------------------------------------


@pytest.mark.parametrize("tag", [ERSTER, T(2024, 3, 30)], ids=["am-stichtag", "davor"])
def test_stichtag_hoechstens_am_vortag(session: Session, tag: date) -> None:
    """E-25: Der Stichtag liegt höchstens auf dem Vortag der Erfassung."""
    haushalt_id, akte_id, _ = _akte_mit_zahlung(session)
    with pytest.raises(EingabeUngueltigError, match="Vortag"):
        _festschreibe(session, haushalt_id, akte_id, ERSTER, tag)
    assert (
        session.scalars(select(Festschreibung).where(Festschreibung.akte_id == akte_id)).all() == []
    )


@pytest.mark.parametrize("stichtag", [ERSTER, T(2024, 2, 29)], ids=["gleich", "frueher"])
def test_stichtag_nach_dem_vorigen(session: Session, stichtag: date) -> None:
    """E-25: Die Stichtage einer Akte steigen streng."""
    haushalt_id, akte_id, _ = _akte_mit_zahlung(session)
    _festschreibe(session, haushalt_id, akte_id, ERSTER, T(2024, 4, 1))
    with pytest.raises(EingabeUngueltigError, match="vorigen"):
        _festschreibe(session, haushalt_id, akte_id, stichtag, T(2024, 7, 1))


# --- Abschluss des Zeitraums ---------------------------------------------------------------


def test_buchung_im_gesperrten_zeitraum_abgelehnt(session: Session) -> None:
    """E-27: Ein Posting mit Buchungsdatum bis zum Sperrdatum lehnt der Kern ab."""
    haushalt_id, akte_id, _ = _akte_mit_zahlung(session)
    _festschreibe(session, haushalt_id, akte_id, ERSTER, T(2024, 4, 1))
    zahlungskonto = zahlungskonto_id(session, akte_id)
    extern = session.scalars(
        select(Konto.id).where(
            Konto.haushalt_id == haushalt_id, Konto.rolle == "kern.externe_mittel"
        )
    ).one()
    with pytest.raises(KontoGesperrtError):
        buche(
            session,
            haushalt_id=haushalt_id,
            art="verbindlichkeiten.zahlung",
            wertstellung=T(2024, 3, 20),
            postings=[PostingEingabe(zahlungskonto, D("10")), PostingEingabe(extern, D("-10"))],
        )


def test_storno_einer_festschreibungsbuchung_abgelehnt(session: Session) -> None:
    """E-28: Die Buchungen einer Festschreibung werden nie storniert."""
    haushalt_id, akte_id, _ = _akte_mit_zahlung(session)
    festschreibung_id = _festschreibe(session, haushalt_id, akte_id, ERSTER, T(2024, 4, 1))
    buchung_id = session.scalars(
        select(FestschreibungBuchung.buchung_id).where(
            FestschreibungBuchung.festschreibung_id == festschreibung_id
        )
    ).first()
    assert buchung_id is not None
    with pytest.raises(StornoNichtMoeglichError):
        storniere(session, buchung_id=buchung_id, buchungsdatum=heute())


def test_nachtraegliche_zahlung_im_offenen_zeitraum(session: Session) -> None:
    """E-26: Wertstellung im festgeschriebenen Zeitraum, Buchungsdatum am Tag der Erfassung."""
    haushalt_id, akte_id, _ = _akte_mit_zahlung(session)
    _festschreibe(session, haushalt_id, akte_id, ERSTER, T(2024, 4, 1))
    nachtrag = erfasse_zahlung(session, akte_id=akte_id, zahlung=Zahlung(T(2024, 3, 20), D("50")))
    buchung = _buchung_der_zahlung(session, nachtrag)
    assert (buchung.wertstellung, buchung.buchungsdatum) == (T(2024, 3, 20), heute())
    # Im offenen Zeitraum bleiben beide gleich.
    spaeter = erfasse_zahlung(session, akte_id=akte_id, zahlung=Zahlung(T(2024, 4, 10), D("50")))
    buchung = _buchung_der_zahlung(session, spaeter)
    assert buchung.wertstellung == buchung.buchungsdatum == T(2024, 4, 10)


def test_storno_im_festgeschriebenen_zeitraum_und_korrekturbuchung(session: Session) -> None:
    """E-26 und Kap. 5.2 Schritt 7: Das Storno steht im offenen Zeitraum; die nächste
    Festschreibung gleicht den früheren Zeitraum mit Korrekturbuchungen aus."""
    haushalt_id, akte_id, zahlung = _akte_mit_zahlung(session)
    erste = _festschreibe(session, haushalt_id, akte_id, ERSTER, T(2024, 4, 1))
    storniere_zahlung(session, akte_id=akte_id, ereignis_id=zahlung)
    original = _buchung_der_zahlung(session, zahlung)
    storno = session.scalars(select(Buchung).where(Buchung.storno_von == original.id)).one()
    assert (storno.wertstellung, storno.buchungsdatum) == (T(2024, 3, 15), heute())

    zweite = _festschreibe(session, haushalt_id, akte_id, ZWEITER, T(2024, 7, 1))
    korrekturen = session.scalars(
        select(FestschreibungBuchung).where(
            FestschreibungBuchung.festschreibung_id == zweite,
            FestschreibungBuchung.korrigiert == erste,
        )
    ).all()
    assert korrekturen
    for zeile in korrekturen:
        buchung = session.get(Buchung, zeile.buchung_id)
        assert buchung is not None
        assert not buchung.stornierbar
        assert buchung.text is not None
        assert "Korrektur" in buchung.text
        assert "31.03.2024" in buchung.text
    # Nach der Korrektur ist für den ersten Zeitraum nichts mehr angerechnet.
    anrechnung_erster = sum(
        (
            p.betrag
            for p in gebuchte_posten(session, akte_id=akte_id)
            if (p.korrigiert or p.stichtag) == ERSTER
            and p.art is Buchungsart.ANRECHNUNG
            and p.konto == Gegenkonto.ZAHLUNGEN
        ),
        D(0),
    )
    assert anrechnung_erster == 0


def test_neues_konto_nach_festschreibung_bis_zum_stichtag_gesperrt(session: Session) -> None:
    """Kap. 5.2 Schritt 7: Ein später angelegtes Konto der Akte wird in derselben Transaktion
    bis zum letzten Stichtag gesperrt; die Entstehung im festgeschriebenen Zeitraum bucht im
    offenen (E-26)."""
    haushalt_id, akte_id, _ = _akte_mit_zahlung(session)
    _festschreibe(session, haushalt_id, akte_id, ERSTER, T(2024, 4, 1))
    kosten = Bestandteil(
        "kosten_vorgerichtlich", Bestandteilart.KOSTEN_VORGERICHTLICH, D("40"), [], T(2024, 1, 10)
    )
    bestandteil_id = lege_bestandteil_an(session, akte_id=akte_id, bestandteil=kosten)
    zeile = session.get(BestandteilZeile, bestandteil_id)
    assert zeile is not None
    assert sperrdatum(session, konto_id=zeile.konto_id) == ERSTER
    entstehung = session.scalars(
        select(Buchung)
        .where(Buchung.art.in_(["verbindlichkeiten.entstehung", "verbindlichkeiten.kosten"]))
        .where(Buchung.wertstellung == T(2024, 1, 10))
    ).one()
    assert entstehung.buchungsdatum == heute()


# --- Übernahme mit Stand (E-65) ----------------------------------------------------------------

FESTGESCHRIEBEN = T(2026, 11, 30)
ERFASST = T(2026, 12, 1)


def _keine_festschreibung(session: Session, akte_id: uuid.UUID) -> bool:
    abfrage = select(Festschreibung).where(Festschreibung.akte_id == akte_id)
    return not session.scalars(abfrage).all()


def test_stand_uebernommen_sperrt_die_festschreibung(session: Session) -> None:
    """E-65: Solange das Merkmal „Stand übernommen“ gilt, ist keine Festschreibung möglich."""
    haushalt_id, akte_id = neue_akte(session)
    markiere_stand_uebernommen(session, akte_id=akte_id, tag=UEBERNOMMEN_AM)
    lege_bestandteil_an(session, akte_id=akte_id, bestandteil=STAND)
    with pytest.raises(FestschreibungNichtMoeglichError, match="vollständig"):
        _festschreibe(session, haushalt_id, akte_id, FESTGESCHRIEBEN, ERFASST)
    assert _keine_festschreibung(session, akte_id)


def test_nicht_aufgeteilte_nebenforderung_sperrt_die_festschreibung(session: Session) -> None:
    """E-65: Solange eine nicht aufgeteilte Nebenforderung besteht, ist keine Festschreibung
    möglich, auch wenn die Akte schon als vollständig markiert ist."""
    haushalt_id, akte_id = neue_akte(session)
    markiere_stand_uebernommen(session, akte_id=akte_id, tag=UEBERNOMMEN_AM)
    lege_bestandteil_an(session, akte_id=akte_id, bestandteil=STAND)
    lege_bestandteil_an(session, akte_id=akte_id, bestandteil=NEBENFORDERUNG)
    markiere_vollstaendig(session, akte_id=akte_id, tag=UEBERNOMMEN_AM)
    with pytest.raises(FestschreibungNichtMoeglichError, match="aufgeteilt"):
        _festschreibe(session, haushalt_id, akte_id, FESTGESCHRIEBEN, ERFASST)
    assert _keine_festschreibung(session, akte_id)


def test_nach_aufteilung_und_vollstaendig_festschreibbar(session: Session) -> None:
    """E-65: Ist die Nebenforderung aufgeteilt und die Akte als vollständig markiert, lässt sie
    sich festschreiben."""
    haushalt_id, akte_id = neue_akte(session)
    markiere_stand_uebernommen(session, akte_id=akte_id, tag=UEBERNOMMEN_AM)
    lege_bestandteil_an(session, akte_id=akte_id, bestandteil=STAND)
    lege_bestandteil_an(session, akte_id=akte_id, bestandteil=NEBENFORDERUNG)
    teile_nebenforderung_auf(
        session,
        akte_id=akte_id,
        kennung="nebenforderung",
        teile=[
            Bestandteil("zinsen", Bestandteilart.ZINSEN, D("180.00"), []),
            Bestandteil("kosten", Bestandteilart.KOSTEN_VORGERICHTLICH, D("70.00"), []),
        ],
        tag=UEBERNOMMEN_AM,
    )
    markiere_vollstaendig(session, akte_id=akte_id, tag=UEBERNOMMEN_AM)
    festschreibung_id = _festschreibe(session, haushalt_id, akte_id, FESTGESCHRIEBEN, ERFASST)
    assert session.get(Festschreibung, festschreibung_id) is not None
