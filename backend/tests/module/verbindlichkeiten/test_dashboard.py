# SPDX-License-Identifier: AGPL-3.0-or-later
"""Auswertungen für das Dashboard (Fachkonzept Kap. 10), ohne Datenbank.

Grundlage ist je Akte der Stand zum heutigen Tag: Berechnung (Kap. 5.2, 5.3), Fristen
(Kap. 5.4) und Status (Kap. 6). Alle Daten sind erfunden.
"""

import uuid
from datetime import date, timedelta
from decimal import Decimal

import pytest

from app.kern.stammdaten import lade_basiszinsreihe
from app.module.verbindlichkeiten.berechnung import berechne
from app.module.verbindlichkeiten.dashboard import (
    Akteninfo,
    Aktenstand,
    Ampel,
    ampel,
    ampel_aus_warnstufen,
    deckt_zinszuwachs_nicht,
    nachwirkung,
    naechste_fristen,
    raten,
    summe_restschuld,
    verteilung_nach_status,
    zinszuwachs,
    zinszuwachs_pro_monat,
)
from app.module.verbindlichkeiten.domain import (
    Aktenparameter,
    Bestandteil,
    Bestandteilart,
    Ereignis,
    Ereignistyp,
    Zahltag,
    Zahlung,
    Zinsregel,
    Zinsregeltyp,
)
from app.module.verbindlichkeiten.fristen import Frist, Fristart, warnstufen
from app.module.verbindlichkeiten.status import (
    Aufgabe,
    Aufgabentyp,
    Merkmal,
    Status,
    Statusergebnis,
)

REIHE = lade_basiszinsreihe()
HEUTE = date(2025, 6, 30)
D = Decimal


def bestandteil(betrag: str = "1000.00", satz: str = "5") -> Bestandteil:
    return Bestandteil(
        "hauptforderung",
        Bestandteilart.HAUPTFORDERUNG,
        D(betrag),
        [Zinsregel(Zinsregeltyp.FEST, ab=date(2025, 1, 1), satz=D(satz))],
        date(2024, 12, 1),
    )


def stand(
    *,
    zahlungen: tuple[Zahlung, ...] = (),
    parameter: Aktenparameter | None = None,
    bestandteile: tuple[Bestandteil, ...] | None = None,
    fristen: tuple[Frist, ...] = (),
    status: Statusergebnis | None = None,
    rate: str | None = None,
    vergleichsrate: str | None = None,
    berechnet: bool = True,
    name: str = "Muster Inkasso",
    erledigt_uebernommen: bool = False,
) -> Aktenstand:
    parameter = parameter or Aktenparameter()
    teile = bestandteile if bestandteile is not None else (bestandteil(),)
    ergebnis = berechne(parameter, teile, zahlungen, HEUTE, REIHE) if berechnet else None
    return Aktenstand(
        stichtag=HEUTE,
        akte=Akteninfo(uuid.uuid4(), name, "AZ-1"),
        parameter=parameter,
        zahlungen=zahlungen,
        ergebnis=ergebnis,
        fristen=fristen,
        status=status or (Statusergebnis(Status.OFFEN, frozenset()) if berechnet else None),
        laufende_rate=D(rate) if rate else None,
        vergleichsrate=D(vergleichsrate) if vergleichsrate else None,
        erledigt_uebernommen=erledigt_uebernommen,
    )


def frist(ende: date, art: Fristart, name: str = "Frist") -> Frist:
    return Frist(
        name,
        "§ 1 Test",
        Ereignis(Ereignistyp.ZUSTELLUNG_MAHNBESCHEID, ende - timedelta(days=14)),
        ende,
        art,
        warnstufen(ende, art),
    )


# --- Restschuld --------------------------------------------------------------------------------


def test_restschuld_summiert_nach_gruppen() -> None:
    erste, zweite = stand(), stand(bestandteile=(bestandteil("500.00"),))
    summe = summe_restschuld([erste, zweite, stand(berechnet=False)])
    assert erste.ergebnis is not None
    assert zweite.ergebnis is not None
    assert summe.hauptforderung == D("1500.00")
    assert summe.zinsen == erste.ergebnis.zinsen + zweite.ergebnis.zinsen
    assert summe.kosten == D("0.00")
    assert summe.gesamt == summe.hauptforderung + summe.zinsen + summe.kosten
    assert summe.nicht_berechnet == 1


def test_restschuld_ohne_erledigt_uebernommene_akten() -> None:
    """Eine als erledigt übernommene Akte zählt nicht zur Restschuld (E-65)."""
    offen = stand()
    erledigt = stand(bestandteile=(bestandteil("500.00"),), erledigt_uebernommen=True)
    ohne_ergebnis = stand(berechnet=False, erledigt_uebernommen=True)
    assert summe_restschuld([offen, erledigt, ohne_ergebnis]) == summe_restschuld([offen])


# --- Fristen und Ampel -------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("tage_bis", "art", "erwartet"),
    [
        (8, Fristart.NOTFRIST, Ampel.GRUEN),
        (7, Fristart.NOTFRIST, Ampel.GELB),
        (4, Fristart.NOTFRIST, Ampel.GELB),
        (3, Fristart.NOTFRIST, Ampel.ROT),
        (7, Fristart.PROZESSUAL, Ampel.GELB),
        (3, Fristart.PROZESSUAL, Ampel.ROT),
        (30, Fristart.INFORMATION, Ampel.GELB),
        (1, Fristart.INFORMATION, Ampel.GELB),
        (0, Fristart.INFORMATION, Ampel.ROT),
        (5, Fristart.MATERIELL, Ampel.GRUEN),
        (0, Fristart.MATERIELL, Ampel.ROT),
    ],
)
def test_ampel_aus_den_warnstufen(tage_bis: int, art: Fristart, erwartet: Ampel) -> None:
    """Gelb ab der ersten Warnstufe, rot ab der zweiten und am letzten Tag (Kap. 5.4, E-36)."""
    assert ampel(frist(HEUTE + timedelta(days=tage_bis), art), HEUTE) is erwartet


@pytest.mark.parametrize(
    ("tage_bis", "erwartet"),
    [(31, Ampel.GRUEN), (30, Ampel.GELB), (1, Ampel.GELB), (0, Ampel.ROT), (-1, Ampel.ROT)],
)
def test_ampel_aus_ende_und_warnstufen(tage_bis: int, erwartet: Ampel) -> None:
    """Dieselbe Regel für alles mit Ende und Warnstufen, etwa die Verjährung (Kap. 5.4, 10)."""
    ende = HEUTE + timedelta(days=tage_bis)
    stufen = warnstufen(ende, Fristart.INFORMATION)
    assert ampel_aus_warnstufen(ende, stufen, HEUTE) is erwartet
    assert ampel(frist(ende, Fristart.INFORMATION), HEUTE) is erwartet


def test_naechste_fristen_notfristen_oben() -> None:
    abgelaufen = frist(HEUTE - timedelta(days=1), Fristart.NOTFRIST, "abgelaufen")
    info = frist(HEUTE + timedelta(days=2), Fristart.INFORMATION, "info")
    notfrist = frist(HEUTE + timedelta(days=10), Fristart.NOTFRIST, "notfrist")
    prozessual = frist(HEUTE + timedelta(days=5), Fristart.PROZESSUAL, "prozessual")
    eintraege = naechste_fristen(
        [stand(fristen=(abgelaufen, info)), stand(fristen=(notfrist, prozessual))], HEUTE
    )
    assert [e.frist.name for e in eintraege] == ["notfrist", "info", "prozessual"]
    assert [e.tage_bis for e in eintraege] == [10, 2, 5]


def test_naechste_fristen_begrenzt() -> None:
    fristen = tuple(
        frist(HEUTE + timedelta(days=n), Fristart.PROZESSUAL, f"f{n}") for n in range(1, 15)
    )
    assert len(naechste_fristen([stand(fristen=fristen)], HEUTE, anzahl=10)) == 10


# --- Zinszuwachs -------------------------------------------------------------------------------


def test_zinszuwachs_pro_monat_aus_dem_laufenden_abschnitt() -> None:
    """1.000 € zu 5 % bei act_365: 1000 x 5 / 100 x 30 / 365 = 4,109… → 4,11 €."""
    ergebnis = stand().ergebnis
    assert ergebnis is not None
    assert zinszuwachs_pro_monat(ergebnis, HEUTE) == D("4.11")


def test_zinszuwachs_ohne_laufende_verzinsung() -> None:
    ohne = stand(
        bestandteile=(Bestandteil("kosten", Bestandteilart.KOSTEN_VERFAHREN, D("50"), []),)
    )
    assert ohne.ergebnis is not None
    assert zinszuwachs_pro_monat(ohne.ergebnis, HEUTE) == D("0.00")


def test_zinszuwachs_ueber_alle_akten() -> None:
    gesamt = zinszuwachs(
        [stand(), stand(bestandteile=(bestandteil("2000.00"),)), stand(berechnet=False)], HEUTE
    )
    assert gesamt.gesamt == D("4.11") + D("8.22")
    assert [z.betrag for z in gesamt.je_akte] == [D("4.11"), D("8.22")]
    assert gesamt.nicht_berechnet == 1


def test_zinszuwachs_je_akte_nur_ueber_null() -> None:
    """Akten ohne laufende Zinsen fehlen in der Liste je Akte; Summe und Zählung bleiben."""
    ohne_zinsen = (Bestandteil("kosten", Bestandteilart.KOSTEN_VERFAHREN, D("50"), []),)
    gesamt = zinszuwachs([stand(bestandteile=ohne_zinsen), stand(), stand(berechnet=False)], HEUTE)
    assert gesamt.gesamt == D("4.11")
    assert [z.betrag for z in gesamt.je_akte] == [D("4.11")]
    assert gesamt.nicht_berechnet == 1
    leer = zinszuwachs([stand(bestandteile=ohne_zinsen)], HEUTE)
    assert (leer.gesamt, leer.je_akte, leer.nicht_berechnet) == (D("0.00"), (), 0)


# --- Raten -------------------------------------------------------------------------------------


@pytest.mark.parametrize("zahltag", [Zahltag.ALTER_BETRAG, Zahltag.VERMINDERTER_BETRAG])
def test_rate_deckt_zinszuwachs_nicht(zahltag: Zahltag) -> None:
    """Kap. 5.3: Ist eine Rate kleiner als der Zinszuwachs seit der vorigen Rate, sinkt die
    Hauptforderung nie. Zwischen 1.3. und 1.6.2025 laufen auf 1.000 € zu 5 % rund 12,6 € auf."""
    parameter = Aktenparameter(zahltag=zahltag)
    klein = (Zahlung(date(2025, 3, 1), D("10.00")), Zahlung(date(2025, 6, 1), D("10.00")))
    gross = (Zahlung(date(2025, 3, 1), D("10.00")), Zahlung(date(2025, 6, 1), D("20.00")))
    assert deckt_zinszuwachs_nicht(stand(zahlungen=klein, parameter=parameter))
    assert not deckt_zinszuwachs_nicht(stand(zahlungen=gross, parameter=parameter))


def test_rate_ohne_vorige_rate_keine_warnung() -> None:
    assert not deckt_zinszuwachs_nicht(stand(zahlungen=(Zahlung(date(2025, 6, 1), D("1.00")),)))


def test_raten_fortschritt_je_akte() -> None:
    zahlungen = (Zahlung(date(2025, 3, 1), D("100.00")), Zahlung(date(2025, 6, 1), D("100.00")))
    mit = stand(zahlungen=zahlungen, rate="100.00")
    ohne_zahlung_mit_plan = stand(rate="50.00")
    eintraege = raten([mit, ohne_zahlung_mit_plan, stand(), stand(berechnet=False, rate="5")])
    assert [e.akte for e in eintraege] == [mit.akte, ohne_zahlung_mit_plan.akte]
    erster = eintraege[0]
    assert mit.ergebnis is not None
    assert erster.gezahlt == D("200.00")
    assert erster.restschuld == mit.ergebnis.gesamt
    # 200 / (200 + Restschuld), auf ganze Prozent abgeschnitten
    assert erster.fortschritt == int(D("200.00") * 100 / (D("200.00") + mit.ergebnis.gesamt))
    assert erster.laufende_rate == D("100.00")
    assert eintraege[1].fortschritt == 0


def test_raten_mit_vergleichsrate_ohne_zahlung() -> None:
    """Kap. 10: Auch eine Akte mit vereinbartem Vergleich mit Rate erscheint (E-58)."""
    vergleich = stand(vergleichsrate="25.00")
    (eintrag,) = raten([vergleich, stand()])
    assert eintrag.akte == vergleich.akte
    assert eintrag.vergleichsrate == D("25.00")
    assert eintrag.laufende_rate is None
    assert eintrag.fortschritt == 0


def test_raten_zahlungen_nach_heute_zaehlen_nicht() -> None:
    spaeter = stand(zahlungen=(Zahlung(HEUTE + timedelta(days=1), D("100.00")),), rate="50.00")
    (eintrag,) = raten([spaeter])
    assert eintrag.gezahlt == D("0.00")


# --- Status und Nachwirkung --------------------------------------------------------------------


def test_verteilung_nach_status() -> None:
    staende = [
        stand(status=Statusergebnis(Status.TITULIERT, frozenset())),
        stand(status=Statusergebnis(Status.TITULIERT, frozenset())),
        stand(status=Statusergebnis(Status.OFFEN, frozenset())),
        stand(berechnet=False),
    ]
    verteilung = verteilung_nach_status(staende)
    assert verteilung.anzahl == {Status.TITULIERT: 2, Status.OFFEN: 1}
    assert verteilung.nicht_berechnet == 1


def test_nachwirkung_offene_aufgaben_und_loeschdaten() -> None:
    aufgaben = (
        Aufgabe(Aufgabentyp.QUITTUNG_ANFORDERN, date(2025, 6, 1)),
        Aufgabe(Aufgabentyp.TITEL_HERAUSVERLANGEN, date(2025, 6, 1), erledigt_am=date(2025, 6, 10)),
        Aufgabe(Aufgabentyp.AUSKUNFTEI_LOESCHDATUM_UEBERWACHEN, None),
    )
    loeschung = Frist(
        "Löschung im Schuldnerverzeichnis",
        "§ 882e Abs. 1 ZPO",
        Ereignis(Ereignistyp.EINTRAGUNGSANORDNUNG, date(2024, 7, 1)),
        date(2027, 7, 1),
        Fristart.INFORMATION,
        warnstufen(date(2027, 7, 1), Fristart.INFORMATION),
    )
    eingetragen = stand(
        status=Statusergebnis(
            Status.NACHWIRKUNG,
            frozenset({Merkmal.SCHULDNERVERZEICHNIS_EINGETRAGEN}),
            aufgaben,
            ausgeglichen_am=date(2025, 6, 1),
        ),
        fristen=(loeschung,),
    )
    geloescht = stand(fristen=(loeschung,))  # ohne Merkmal: nicht mehr eingetragen
    ergebnis = nachwirkung([eingetragen, geloescht])
    assert [(a.akte, a.aufgabe.typ) for a in ergebnis.aufgaben] == [
        (eingetragen.akte, Aufgabentyp.QUITTUNG_ANFORDERN),
        (eingetragen.akte, Aufgabentyp.AUSKUNFTEI_LOESCHDATUM_UEBERWACHEN),
    ]
    assert [(x.akte, x.tag, x.norm) for x in ergebnis.loeschdaten] == [
        (eingetragen.akte, date(2027, 7, 1), "§ 882e Abs. 1 ZPO")
    ]
