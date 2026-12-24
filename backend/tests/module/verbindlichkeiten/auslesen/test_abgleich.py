# SPDX-License-Identifier: AGPL-3.0-or-later
"""Abgleich der gefundenen Werte mit der Akte (Fachkonzept 11.1, E-67). Alles erfunden."""

from datetime import date
from decimal import Decimal
from typing import Any

import pytest

from app.module.verbindlichkeiten.auslesen.abgleich import (
    Aktenstand,
    Neu,
    NeueRegel,
    NeuerPosten,
    NeueZahlung,
    Pruefwert,
    Stand,
    folgen,
    gleiche_ab,
    pruefe_summe,
)
from app.module.verbindlichkeiten.auslesen.ablage import Ergebnis
from app.module.verbindlichkeiten.auslesen.antwort import Auslesung, Beleg, lies_antwort
from app.module.verbindlichkeiten.domain import (
    Bestandteil,
    Bestandteilart,
    Stelle,
    Zahlung,
    Zinsregel,
    Zinsregeltyp,
)
from tests.module.verbindlichkeiten.auslesen.test_antwort import antwort, posten

ORT = {"seite": 1, "fundstelle": "Stelle"}


def lies(**felder: Any) -> Auslesung:
    return lies_antwort(antwort(**felder), 1)


def akte(**angaben: Any) -> Aktenstand:
    werte: dict[str, Any] = {
        "glaeubiger": "Muster Bank AG",
        "vertreter": ["Muster Inkasso GmbH"],
        "aktenzeichen": ["MI 4711/26"],
        "datum_schreiben": None,
        "bestandteile": [],
        "zahlungen": [],
        "wiedervorlagen": [],
        "restschuld": None,
        **angaben,
    }
    return Aktenstand(**werte)


def einer(auslesung: Auslesung, stand: Aktenstand) -> Pruefwert:
    return alle(auslesung, stand)[-1]


def alle(auslesung: Auslesung, stand: Aktenstand) -> list[Pruefwert]:
    anzahl = len(list(auslesung.funde()))
    return gleiche_ab(Ergebnis(auslesung=auslesung, belege=[Beleg.GEFUNDEN] * anzahl), stand)


def haupt(betrag: str = "1234.50", *regeln: Zinsregel) -> Bestandteil:
    return Bestandteil("Rechnung 7", Bestandteilart.HAUPTFORDERUNG, Decimal(betrag), regeln)


@pytest.mark.parametrize(
    ("name", "stand"),
    [
        ("Muster Bank", Stand.GLEICH),
        ("MUSTER INKASSO GmbH", Stand.GLEICH),
        ("Andere GmbH", Stand.ABWEICHEND),
    ],
)
def test_absender(name: str, stand: Stand) -> None:
    wert = einer(lies(absender={"name": name, **ORT}), akte())
    assert (wert.stand, wert.vorbelegung) == (stand, None)


def test_aktenzeichen_ohne_unterschied_von_leerzeichen() -> None:
    zeichen = {"zeichen": "mi4711/26", "stelle": "vertreter", **ORT}
    bekannt, neu = alle(
        lies(aktenzeichen=[zeichen, {**zeichen, "zeichen": "8 M 12/26", "stelle": "gericht"}]),
        akte(),
    )
    assert (bekannt.stand, neu.stand) == (Stand.GLEICH, Stand.NEU)
    assert neu.vorbelegung is not None
    assert (neu.vorbelegung.stelle, neu.vorbelegung.aktenzeichen) == (Stelle.GERICHT, "8 M 12/26")


@pytest.mark.parametrize(
    ("bestand", "stand", "in_akte"),
    [
        ([], Stand.NEU, ()),
        ([haupt()], Stand.GLEICH, ("Rechnung 7: 1.234,50 €",)),
        ([haupt("1000.00")], Stand.ABWEICHEND, ("Rechnung 7: 1.000,00 €",)),
    ],
)
def test_hauptforderung(bestand: list[Bestandteil], stand: Stand, in_akte: tuple[str, ...]) -> None:
    wert = einer(lies(hauptforderungen=[posten()]), akte(bestandteile=bestand))
    assert (wert.stand, tuple(t.replace("\u00a0", " ") for t in wert.in_akte)) == (stand, in_akte)
    # Weicht genau ein Bestandteil ab, lässt er sich berichtigen.
    assert wert.berichtigen == ("Rechnung 7" if stand is Stand.ABWEICHEND else None)


def test_mehrere_abweichende_bestandteile_lassen_sich_nicht_zuordnen() -> None:
    zweiter = Bestandteil("Rechnung 8", Bestandteilart.HAUPTFORDERUNG, Decimal("70.00"))
    wert = einer(lies(hauptforderungen=[posten()]), akte(bestandteile=[haupt("1000.00"), zweiter]))
    assert wert.berichtigen is None


def test_kennung_eines_stornierten_bestandteils_bleibt_vergeben() -> None:
    wert = einer(
        lies(kosten=[posten("5.00", bezeichnung="Mahnkosten")]), akte(vergeben=["Mahnkosten"])
    )
    assert wert.vorbelegung is not None
    assert wert.vorbelegung.kennung == "Mahnkosten (2)"


def test_kosten_ohne_art_und_mit_eigener_kennung() -> None:
    """Welche Kosten es sind, sagt das Schreiben nicht sicher; das wählt die Person."""
    vorhanden = Bestandteil("Mahnkosten", Bestandteilart.KOSTEN_VORGERICHTLICH, Decimal("5.00"))
    kosten = [posten(b, bezeichnung="Mahnkosten") for b in ("5.00", "7.00", "7.00")]
    werte = alle(lies(kosten=kosten), akte(bestandteile=[vorhanden]))
    assert [w.stand for w in werte] == [Stand.DUBLETTE, Stand.NEU, Stand.DUBLETTE]
    vorbelegt = [w.vorbelegung for w in werte if w.vorbelegung is not None]
    assert [v.kennung for v in vorbelegt] == ["Mahnkosten (2)", "Mahnkosten (3)", "Mahnkosten (4)"]
    assert {v.bestandteilart for v in vorbelegt} == {None}


@pytest.mark.parametrize(
    ("tag", "stand"),
    [
        ("2026-03-10", Stand.GLEICH),
        ("2026-03-15", Stand.DUBLETTE),
        (None, Stand.DUBLETTE),
        ("2026-03-16", Stand.NEU),
    ],
)
def test_zahlung(tag: str | None, stand: Stand) -> None:
    wert = einer(
        lies(zahlungen=[{"betrag": "50.00", "tag": tag, **ORT}]),
        akte(zahlungen=[Zahlung(date(2026, 3, 10), Decimal("50.00"))]),
    )
    assert wert.stand is stand
    assert wert.vorbelegung is not None
    assert wert.vorbelegung.tag == (None if tag is None else date.fromisoformat(tag))


@pytest.mark.parametrize(
    ("regel", "stand"),
    [
        (Zinsregel(Zinsregeltyp.GESETZLICH_288_1, ab=date(2025, 4, 3)), Stand.GLEICH),
        (
            Zinsregel(Zinsregeltyp.BASISZINS_PLUS, ab=date(2025, 4, 3), aufschlag=Decimal("5.0")),
            Stand.GLEICH,
        ),
        (Zinsregel(Zinsregeltyp.GESETZLICH_288_1, ab=date(2025, 4, 4)), Stand.ABWEICHEND),
        (Zinsregel(Zinsregeltyp.FEST, ab=date(2025, 4, 3), satz=Decimal(5)), Stand.ABWEICHEND),
        (Zinsregel(Zinsregeltyp.KEINE), Stand.NEU),
    ],
)
def test_zinssatz(regel: Zinsregel, stand: Stand) -> None:
    satz = {"satz": "5", "ueber_basiszins": True, "ab": "2025-04-03", "bis": None, **ORT}
    wert = einer(lies(zinssaetze=[satz]), akte(bestandteile=[haupt("100.00", regel)]))
    assert wert.stand is stand
    assert wert.wert == "5 Prozentpunkte über dem Basiszinssatz"
    vorbelegt = wert.vorbelegung
    assert vorbelegt is not None
    assert (vorbelegt.kennung, vorbelegt.zinsregeltyp) == (
        "Rechnung 7",
        Zinsregeltyp.BASISZINS_PLUS,
    )


def test_frist_wird_wiedervorlage_ohne_text_im_betreff() -> None:
    """Der Betreff liegt unverschlüsselt in der Datenbank; der Wortlaut steht in der Notiz."""
    frist = {"tag": "2026-03-31", "bezeichnung": "Zahlung an Muster Inkasso", **ORT}
    datum = {"tag": "2026-03-01", **ORT}
    wert = einer(lies(datum=datum, fristen=[frist]), akte())
    vorbelegt = wert.vorbelegung
    assert vorbelegt is not None
    assert vorbelegt.betreff == "Frist aus dem Schreiben vom 01.03.2026"
    assert vorbelegt.notiz == "Zahlung an Muster Inkasso\n\nSeite 1: Stelle"
    doppelt = einer(lies(fristen=[frist]), akte(wiedervorlagen=[date(2026, 3, 31)]))
    assert doppelt.stand is Stand.DUBLETTE


def test_gesamtsumme_neben_der_restschuld_am_tag_des_schreibens() -> None:
    felder = {"datum": {"tag": "2026-03-01", **ORT}, "gesamtsumme": {"betrag": "100.00", **ORT}}
    gleich = einer(lies(**felder), akte(restschuld=Decimal("100.00")))
    anders = einer(lies(**felder), akte(restschuld=Decimal("99.99")))
    unbekannt = einer(lies(**felder), akte())
    assert [w.stand for w in (gleich, anders, unbekannt)] == [
        Stand.GLEICH,
        Stand.ABWEICHEND,
        Stand.NEU,
    ]
    assert gleich.vorbelegung is None


@pytest.mark.parametrize(
    ("genannt", "stimmt", "differenz"),
    [
        ("130.00", True, "50.00"),
        ("80.00", True, "0.00"),
        ("90.00", False, "10.00"),
    ],
)
def test_summe_mit_und_ohne_zahlungen(genannt: str, stimmt: bool, differenz: str) -> None:
    summe = pruefe_summe(
        lies(
            hauptforderungen=[posten("100.00")],
            kosten=[posten("20.00")],
            zinsbetraege=[posten("10.00")],
            zahlungen=[{"betrag": "50.00", "tag": None, **ORT}],
            gesamtsumme={"betrag": genannt, **ORT},
        )
    )
    assert summe is not None
    assert (summe.teile, summe.stimmt, summe.differenz) == (
        Decimal("130.00"),
        stimmt,
        Decimal(differenz),
    )


def test_ohne_summe_oder_teile_keine_pruefung() -> None:
    assert pruefe_summe(lies(hauptforderungen=[posten()])) is None
    assert pruefe_summe(lies(gesamtsumme={"betrag": "5.00", **ORT})) is None


# --- Folgen der Übernahme -----------------------------------------------------------------------

HAUPT = Bestandteilart.HAUPTFORDERUNG
KOSTEN = Bestandteilart.KOSTEN_VORGERICHTLICH


def posten_(art: Bestandteilart, betrag: str, kennung: str = "Alt") -> Bestandteil:
    return Bestandteil(kennung, art, Decimal(betrag), [])


def klar(texte: list[str | None]) -> list[str | None]:
    """Mit einfachem statt geschütztem Leerzeichen vor dem Eurozeichen."""
    return [None if t is None else t.replace("\u00a0", " ") for t in texte]


def neu(art: Bestandteilart, betrag: str) -> NeuerPosten:
    return NeuerPosten(art, Decimal(betrag))


@pytest.mark.parametrize(
    ("bestand", "auswahl", "erwartet"),
    [
        ([], [neu(HAUPT, "10"), neu(HAUPT, "20")], [None, None]),
        ([posten_(KOSTEN, "5")], [neu(KOSTEN, "6"), neu(HAUPT, "5")], [None, None]),
        (
            [posten_(HAUPT, "900")],
            [neu(HAUPT, "900")],
            [
                "Die Akte hat schon eine Hauptforderung von 900,00 €. Mit dieser sind es zusammen"
                " 1.800,00 €. Der vorhandene Betrag ändert sich dadurch nicht."
            ],
        ),
        (
            [posten_(HAUPT, "900"), posten_(HAUPT, "50", "Zwei")],
            [neu(HAUPT, "30"), neu(HAUPT, "20")],
            [
                "Die Akte hat schon 2 Hauptforderungen von zusammen 950,00 €. Mit deiner Auswahl"
                " sind es zusammen 1.000,00 €. Die vorhandenen Beträge ändern sich dadurch nicht."
            ]
            * 2,
        ),
        (
            [posten_(KOSTEN, "5")],
            [neu(Bestandteilart.KOSTEN_VERFAHREN, "5")],
            [
                "Die Akte hat schon Kosten von 5,00 €. Mit diesen sind es zusammen 10,00 €."
                " Der vorhandene Betrag ändert sich dadurch nicht."
            ],
        ),
        (
            [],
            [neu(Bestandteilart.ZINSEN, "7"), neu(Bestandteilart.ZINSEN, "7")],
            [
                None,
                "Derselbe Betrag steht schon in deiner Auswahl. Danach hat die Akte Zinsen von"
                " zusammen 14,00 €.",
            ],
        ),
    ],
)
def test_folgen_neuer_posten(
    bestand: list[Bestandteil], auswahl: list[Neu], erwartet: list[str | None]
) -> None:
    assert klar(folgen(bestand, [], auswahl)) == erwartet


def test_folgen_neuer_zahlungen() -> None:
    vorhanden = [Zahlung(date(2025, 6, 5), Decimal(50))]
    auswahl = [
        NeueZahlung(Decimal(50), tag)
        for tag in (date(2025, 6, 8), date(2025, 7, 5), date(2025, 7, 5))
    ]
    doppelt, fern, wieder = klar(folgen([], vorhanden, auswahl))
    assert doppelt == (
        "Die Akte hat schon eine Zahlung von 50,00 € vom 05.06.2025. Mit dieser sind es zusammen"
        " 100,00 €. Was schon erfasst ist, ändert sich dadurch nicht."
    )
    assert fern is None
    assert wieder == (
        "Eine Zahlung von 50,00 € am 05.07.2025 steht schon in deiner Auswahl. Übernimmst du"
        " beide, zählt der Betrag zweimal."
    )


def test_folgen_neuer_zinsregeln() -> None:
    regel = Zinsregel(Zinsregeltyp.FEST, ab=date(2025, 1, 1), satz=Decimal(4))
    bestand = [Bestandteil("Alt", HAUPT, Decimal(10), [regel]), posten_(HAUPT, "20", "Zwei")]
    spaeter = Zinsregel(Zinsregeltyp.FEST, ab=date(2025, 1, 2), satz=Decimal(4))
    am_selben, am_anderen, andere = folgen(
        bestand, [], [NeueRegel("Alt", regel), NeueRegel("Zwei", regel), NeueRegel("Zwei", spaeter)]
    )
    assert am_selben is not None
    assert "nimmt das Programm nicht an" in am_selben
    assert am_anderen is not None
    assert "zusätzlich Zinsen auf „Zwei“" in am_anderen
    assert andere is None
