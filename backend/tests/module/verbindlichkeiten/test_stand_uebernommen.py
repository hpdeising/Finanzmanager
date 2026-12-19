# SPDX-License-Identifier: AGPL-3.0-or-later
"""Übernahme mit Stand in der Rechnung (Entscheidung vom 19.12.2026, E-65; Kap. 5.3).

Eine übernommene Akte ohne Zinsregel behält ihren Stand. Eine nicht aufgeteilte Nebenforderung
wird bei ``bgb_367`` vor allem anderen angerechnet, bei ``individuell`` dort, wo die Reihenfolge
sie nennt; ``bgb_497`` ist mit ihr nicht wählbar. Alle Beträge sind erfunden.
"""

from datetime import date, timedelta
from decimal import Decimal

import pytest
from hypothesis import given
from hypothesis import strategies as st

from app.kern.stammdaten import lade_basiszinsreihe, lade_feiertagskalender
from app.module.verbindlichkeiten.berechnung import berechne
from app.module.verbindlichkeiten.domain import (
    Aktenparameter,
    Anrechnungsregel,
    Bestandteil,
    Bestandteilart,
    EingabeUngueltigError,
    Ereignis,
    Ereignistyp,
    Gruppe,
    Zahlung,
    Zinsregel,
    Zinsregeltyp,
)
from app.module.verbindlichkeiten.status import HINWEIS_ERLEDIGT, Merkmal, Status
from app.module.verbindlichkeiten.verjaehrung import (
    Fehlend,
    Verjaehrungsergebnis,
    verjaehrung_berechnen,
)
from tests.module.verbindlichkeiten.test_berechnung import anrechnungen, fest, hf, kosten, rechne
from tests.module.verbindlichkeiten.test_status import status

T = date
D = Decimal
REIHE = lade_basiszinsreihe()
KALENDER = lade_feiertagskalender()
STAND = T(2024, 11, 30)


def neben(betrag: str, *regeln: Zinsregel) -> Bestandteil:
    return Bestandteil(
        "nebenforderung", Bestandteilart.NEBENFORDERUNG_UNAUFGETEILT, D(betrag), regeln
    )


@given(
    hauptforderung=st.decimals("0.01", "99999.99", places=2),
    nebenforderung=st.decimals("0.01", "9999.99", places=2),
    tage=st.integers(0, 3650),
)
def test_ohne_zinsregel_bleibt_der_stand(
    hauptforderung: Decimal, nebenforderung: Decimal, tage: int
) -> None:
    """Restschuld gleich Stand, an jedem späteren Stichtag (E-65)."""
    ergebnis = berechne(
        Aktenparameter(),
        [
            Bestandteil("hauptforderung", Bestandteilart.HAUPTFORDERUNG, hauptforderung),
            Bestandteil(
                "nebenforderung", Bestandteilart.NEBENFORDERUNG_UNAUFGETEILT, nebenforderung
            ),
        ],
        [],
        STAND + timedelta(days=tage),
        REIHE,
    )
    assert ergebnis.gesamt == hauptforderung + nebenforderung
    assert (ergebnis.hauptforderung, ergebnis.nebenforderung) == (hauptforderung, nebenforderung)
    assert ergebnis.abschnitte == ()


def test_bgb_367_zuerst_auf_die_nebenforderung() -> None:
    ergebnis = rechne(
        hf("1000.00"),
        neben("120.00"),
        zahlungen=((T(2025, 1, 10), "150.00"),),
        stichtag=T(2025, 1, 31),
    )
    assert anrechnungen(ergebnis) == [
        ("2025-01-10", "nebenforderung", "nebenforderung", "120.00", "0.00"),
        ("2025-01-10", "hauptforderung", "hauptforderung", "30.00", "970.00"),
    ]
    assert (ergebnis.nebenforderung, ergebnis.hauptforderung, ergebnis.gesamt) == (
        D("0.00"),
        D("970.00"),
        D("970.00"),
    )


def test_bgb_367_vor_kosten_und_zinsen() -> None:
    """Gibt es daneben Kosten und Zinsen, kommt die nicht aufgeteilte Nebenforderung zuerst."""
    ergebnis = rechne(
        hf("3650.00", fest(T(2025, 1, 1))),
        kosten("kosten_verfahren", "50.00"),
        neben("20.00"),
        zahlungen=((T(2025, 1, 10), "100.00"),),
        stichtag=T(2025, 1, 10),
    )
    assert anrechnungen(ergebnis) == [
        ("2025-01-10", "nebenforderung", "nebenforderung", "20.00", "0.00"),
        ("2025-01-10", "kosten_verfahren", "kosten", "50.00", "0.00"),
        ("2025-01-10", "hauptforderung", "zinsen", "10.00", "0.00"),
        ("2025-01-10", "hauptforderung", "hauptforderung", "20.00", "3630.00"),
    ]


def test_individuell_dort_wo_eingereiht() -> None:
    ergebnis = rechne(
        hf("1000.00"),
        neben("120.00"),
        zahlungen=((T(2025, 1, 10), "150.00"),),
        stichtag=T(2025, 1, 31),
        anrechnung=Anrechnungsregel.INDIVIDUELL,
        reihenfolge=(Gruppe.KOSTEN, Gruppe.HAUPTFORDERUNG, Gruppe.NEBENFORDERUNG, Gruppe.ZINSEN),
    )
    assert anrechnungen(ergebnis) == [
        ("2025-01-10", "hauptforderung", "hauptforderung", "150.00", "850.00"),
    ]
    assert ergebnis.nebenforderung == D("120.00")


def test_individuell_ohne_einreihung_zuerst() -> None:
    """Nennt die Reihenfolge die Nebenforderung nicht, steht sie vorne wie bei ``bgb_367``."""
    parameter = Aktenparameter(
        anrechnung=Anrechnungsregel.INDIVIDUELL,
        reihenfolge=(Gruppe.HAUPTFORDERUNG, Gruppe.ZINSEN, Gruppe.KOSTEN),
    )
    assert parameter.anrechnungsfolge[0] is Gruppe.NEBENFORDERUNG


@pytest.mark.parametrize(
    "reihenfolge",
    [
        (Gruppe.KOSTEN, Gruppe.ZINSEN),
        (Gruppe.KOSTEN, Gruppe.ZINSEN, Gruppe.HAUPTFORDERUNG, Gruppe.KOSTEN),
        (Gruppe.NEBENFORDERUNG, Gruppe.KOSTEN, Gruppe.ZINSEN, Gruppe.NEBENFORDERUNG),
    ],
    ids=["unvollstaendig", "doppelt", "nebenforderung-doppelt"],
)
def test_individuell_jede_gruppe_einmal(reihenfolge: tuple[Gruppe, ...]) -> None:
    with pytest.raises(EingabeUngueltigError, match="genau einmal"):
        Aktenparameter(anrechnung=Anrechnungsregel.INDIVIDUELL, reihenfolge=reihenfolge)


def test_bgb_497_abgelehnt() -> None:
    with pytest.raises(EingabeUngueltigError, match="497"):
        berechne(
            Aktenparameter(anrechnung=Anrechnungsregel.BGB_497),
            [hf("1000.00"), neben("120.00")],
            [Zahlung(T(2025, 1, 10), D("150.00"))],
            T(2025, 1, 31),
            REIHE,
        )


@pytest.mark.parametrize(
    "typ", [Zinsregeltyp.FEST, Zinsregeltyp.GESETZLICH_288_1], ids=["fest", "gesetzlich"]
)
def test_nicht_verzinslich(typ: Zinsregeltyp) -> None:
    """Bis zur Aufteilung ist die Zusammensetzung der Summe unbekannt; deshalb trägt sie keine
    Zinsregel und keine Zinsen (E-65). Die Meldung nennt keine Norm."""
    regel = Zinsregel(typ, ab=T(2025, 1, 1), satz=D("5") if typ is Zinsregeltyp.FEST else None)
    with pytest.raises(EingabeUngueltigError, match="bis zur Aufteilung") as fehler:
        neben("120.00", regel)
    assert "§" not in str(fehler.value)


def test_keine_zinsregel_ist_erlaubt() -> None:
    assert neben("120.00", Zinsregel(Zinsregeltyp.KEINE)).zinsregeln[0].typ is Zinsregeltyp.KEINE


# --- Verjährung: kein Ersatzdatum (E-65, Kap. 5.5) ----------------------------------------------

UEBERNOMMEN = Ereignis(Ereignistyp.STAND_UEBERNOMMEN, T(2026, 12, 19))


def verjaehrung(
    bestandteile: list[Bestandteil], *ereignisse: Ereignis, verbraucherdarlehen: bool = False
) -> Verjaehrungsergebnis:
    return verjaehrung_berechnen(
        bestandteile,
        list(ereignisse),
        T(2026, 12, 31),
        KALENDER,
        "SH",
        verbraucherdarlehen=verbraucherdarlehen,
    )


def test_nebenforderung_erst_nach_aufteilung() -> None:
    (eintrag,) = verjaehrung([neben("120.00")], UEBERNOMMEN).eintraege
    assert (eintrag.bestandteil, eintrag.ende, eintrag.fehlt) == (
        "nebenforderung",
        None,
        Fehlend.AUFTEILUNG,
    )


def test_ohne_faelligkeit_datum_fehlt() -> None:
    ergebnis = verjaehrung([hf("1000.00")], UEBERNOMMEN)
    (eintrag,) = ergebnis.eintraege
    assert (eintrag.ende, eintrag.fehlt) == (None, Fehlend.FAELLIGKEIT)
    assert ergebnis.warnungen == ("hauptforderung: Fälligkeit fehlt; keine Verjährung berechnet.",)


def test_vollstreckungskosten_ohne_entstehung() -> None:
    kosten_ohne_tag = Bestandteil("kosten", Bestandteilart.KOSTEN_VOLLSTRECKUNG, D("30.00"))
    (eintrag,) = verjaehrung([kosten_ohne_tag], UEBERNOMMEN).eintraege
    assert (eintrag.ende, eintrag.fehlt) == (None, Fehlend.ENTSTEHUNG)


def test_verzug_ohne_entstehung_kein_ersatzdatum() -> None:
    """Bei Verbraucherdarlehen zählen die zehn Jahre der Hemmung ab Entstehung (§ 497 Abs. 3
    BGB). Fehlt sie, rechnet das Programm bei einer übernommenen Akte nicht ab dem Verzug."""
    bestandteil = Bestandteil(
        "hauptforderung", Bestandteilart.HAUPTFORDERUNG, D("1000.00"), faellig_am=T(2019, 5, 1)
    )
    verzug = Ereignis(Ereignistyp.VERZUG_EINGETRETEN, T(2019, 6, 1))
    ergebnis = verjaehrung([bestandteil], verzug, UEBERNOMMEN, verbraucherdarlehen=True)
    (eintrag,) = ergebnis.eintraege
    assert (eintrag.ende, eintrag.fehlt) == (None, Fehlend.ENTSTEHUNG)
    assert "hauptforderung: Entstehung fehlt; keine Verjährung berechnet." in ergebnis.warnungen
    # Ohne Übernahme bleibt es beim bisherigen Weg: zehn Jahre ab dem Verzug.
    (bisher,) = verjaehrung([bestandteil], verzug, verbraucherdarlehen=True).eintraege
    assert bisher.ende is not None
    assert bisher.fehlt is None


# --- Status und Merkmale (E-65, Kap. 6) ---------------------------------------------------------


def test_merkmal_stand_uebernommen_bis_vollstaendig() -> None:
    ergebnis = status([UEBERNOMMEN], stichtag=T(2027, 1, 31))
    assert Merkmal.STAND_UEBERNOMMEN in ergebnis.merkmale
    # Das Merkmal hängt nicht am Stichtag.
    assert Merkmal.STAND_UEBERNOMMEN in status([UEBERNOMMEN], stichtag=T(2025, 1, 31)).merkmale
    vollstaendig = Ereignis(Ereignistyp.ALS_VOLLSTAENDIG_MARKIERT, T(2027, 1, 5))
    assert Merkmal.STAND_UEBERNOMMEN not in status([UEBERNOMMEN, vollstaendig]).merkmale


def test_ohne_uebernahme_kein_merkmal() -> None:
    assert Merkmal.STAND_UEBERNOMMEN not in status([]).merkmale


def test_erledigt_uebernommen_schliesst_ohne_aufgaben() -> None:
    """Mit ihrem Stand geschlossen, auch wenn noch etwas offen ist; keine Nachwirkung (E-65)."""
    erledigt = Ereignis(Ereignistyp.ERLEDIGT_UEBERNOMMEN, T(2024, 6, 1))
    ergebnis = status([UEBERNOMMEN, erledigt], zahlungen=[Zahlung(T(2024, 5, 2), D("1000.00"))])
    assert ergebnis.status is Status.GESCHLOSSEN
    assert ergebnis.aufgaben == ()
    assert ergebnis.hinweise == (HINWEIS_ERLEDIGT,)
    offen = status([erledigt])
    assert (offen.status, offen.aufgaben) == (Status.GESCHLOSSEN, ())
    # Vor dem Tag der Erledigung gilt der Status aus den Ereignissen.
    assert status([erledigt], stichtag=T(2024, 5, 31)).status is Status.OFFEN
