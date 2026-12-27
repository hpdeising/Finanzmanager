# SPDX-License-Identifier: AGPL-3.0-or-later
"""Vorlage „Revolut“ für Kontoauszüge lesen (Fachkonzept Kap. 8, E-78). Alle Zeilen sind
erfunden."""

from datetime import date
from decimal import Decimal

import pytest

from app.kern.import_ import ImportUngueltigError, Kontokennung
from app.module.konten.auszug.datei import Auslassungsgrund, Auszugsdatei
from app.module.konten.auszug.revolut import KOPF, VORLAGE
from app.module.konten.auszug.vorlagen import erkenne_format, topfname
from app.module.konten.db import Auszugsformat, Kontotyp
from tests.exceldatei import (
    Roh,
    Zelle,
    aufgeteilt,
    englisches_excel,
    falsch_gelesen,
    nicht_aufgeteilt,
)
from tests.module.konten.revolutdatei import AUS_TOPF, ERSPARTES, Auszugsbau, als_datei, in_topf

GIRO_EUR = Kontokennung(waehrung="EUR", vorlage="revolut", produkt="Giro")
SPAREN_EUR = Kontokennung(waehrung="EUR", vorlage="revolut", produkt=ERSPARTES)
# Die Beispiele aus dem Auftrag, wörtlich.
BEISPIEL = "\n".join(
    (
        ",".join(KOPF),
        "Kartenbezahlung,Giro,2025-03-03 09:15:00,2025-03-04 10:20:30,Musterladen"
        ",-12.50,0.00,EUR,ABGESCHLOSSEN,87.50",
        "Belastung,Giro,2025-03-05 08:00:00,2025-03-05 08:00:00,Mustergebühr"
        ",0.00,2.00,EUR,ABGESCHLOSSEN,85.50",
        "Transfer,Giro,2025-03-06 07:00:00,2025-03-06 07:00:00"
        ",Um EUR Mustertopf von EUR einzustecken,-5.00,0.00,EUR,ABGESCHLOSSEN,80.50",
        "Transfer,Erspartes,2025-03-06 07:00:00,2025-03-06 07:00:00"
        ",Um EUR Mustertopf von EUR einzustecken,5.00,0.00,EUR,ABGESCHLOSSEN,5.00",
        "",
    )
).encode()


def lies(daten: bytes) -> Auszugsdatei:
    return VORLAGE.lies(daten)


def grund(datei: Auszugsdatei) -> dict[tuple[Auslassungsgrund, str | None], int]:
    return {(u.grund, u.name): u.zeilen for u in datei.uebergangen}


def test_beispiel() -> None:
    datei = lies(BEISPIEL)
    assert (datei.fehler, datei.luecken, datei.uebergangen) == ((), (), ())
    eins, zwei, drei, vier = datei.zeilen
    a = eins.angaben
    # Buchungstag ist der Tag des Abschlusses, der Beginn bleibt sichtbar.
    assert (a.buchungstag, a.begonnen_am) == (date(2025, 3, 4), date(2025, 3, 3))
    assert (a.gegenueber, a.verwendungszweck, a.gebuehr) == ("Musterladen", "Kartenbezahlung", None)
    # Bei einer Gebühr zählt Betrag minus Gebühr.
    assert (zwei.angaben.betrag, zwei.angaben.gebuehr) == (Decimal("-2.00"), Decimal("2.00"))
    assert (drei.konto, vier.konto.topf) == (GIRO_EUR, "Mustertopf")
    salden = {
        k: (s.schlusssaldo.tag, s.schlusssaldo.betrag)
        for k, s in datei.salden.items()
        if s.schlusssaldo
    }
    assert salden == {
        GIRO_EUR: (date(2025, 3, 6), Decimal("80.50")),
        SPAREN_EUR: (date(2025, 3, 6), Decimal("5.00")),
    }


@pytest.mark.parametrize("anfang", [b"", b"\xef\xbb\xbf"], ids=["ohne", "mit_bom"])
def test_vorlage_am_kopf_erkannt(anfang: bytes) -> None:
    assert erkenne_format(anfang + BEISPIEL) is Auszugsformat.REVOLUT


def test_andere_sprache_wird_nicht_erraten() -> None:
    kopf = (
        b"Type,Product,Started Date,Completed Date,Description,Amount,Fee,Currency,State,Balance\n"
    )
    assert erkenne_format(kopf) is Auszugsformat.CSV


def test_alle_status_und_unbekanntes_werden_genannt() -> None:
    bau = Auszugsbau()
    bau.zeile("10.00").zeile("-3.00", status="AUSSTEHEND").zeile("-4.00", status="STORNIERT")
    bau.zeile("-1.00", status="GEPRÜFT").zeile("5.00", produkt="Gold").zeile("6.00", produkt="Gold")
    bau.zeile("1.00", art="Ganz neue Art")
    datei = lies(bau.daten())
    assert [z.angaben.betrag for z in datei.zeilen] == [Decimal("10.00"), Decimal("1.00")]
    assert grund(datei) == {
        (Auslassungsgrund.AUSSTEHEND, None): 1,
        (Auslassungsgrund.STORNIERT, None): 1,
        (Auslassungsgrund.UNBEKANNTER_STATUS, "GEPRÜFT"): 1,
        (Auslassungsgrund.UNBEKANNTES_PRODUKT, "Gold"): 2,
    }


def test_zeile_ohne_betrag_haelt_die_kette_nicht_an() -> None:
    datei = lies(Auszugsbau().zeile("10.00").zeile("0.00", "Prüfung").zeile("-1.00").daten())
    assert (len(datei.zeilen), datei.luecken) == (2, ())
    assert grund(datei) == {(Auslassungsgrund.OHNE_BETRAG, None): 1}


@pytest.mark.parametrize(
    ("text", "name"),
    [
        (in_topf("Mustertopf"), "Mustertopf"),
        (in_topf("Reise von Anna"), "Reise von Anna"),
        (in_topf("Von EUR von USD"), "Von EUR von USD"),
        (in_topf('Käse, "Brot" & 🏖 100 %'), 'Käse, "Brot" & 🏖 100 %'),
        (in_topf("Yen", "JPY"), "Yen"),
        (AUS_TOPF, None),
        ("Um EUR  von EUR einzustecken", None),
        ("Musterladen", None),
    ],
)
def test_topfname(text: str, name: str | None) -> None:
    assert topfname((None, text)) == name
    [zeile] = lies(Auszugsbau().zeile("5.00", text, produkt=ERSPARTES).daten()).zeilen
    assert (zeile.konto.topf, zeile.topf_offen) == (name, name is None)
    # Im Giro nennt derselbe Text nur, wohin das Geld ging.
    [im_giro] = lies(Auszugsbau().zeile("-5.00", text).daten()).zeilen
    assert (im_giro.konto.topf, im_giro.topf_offen) == (None, False)


def test_je_waehrung_ein_konto() -> None:
    bau = Auszugsbau().zeile("10.00").zeile("7.00", waehrung="USD").zeile("-1.00")
    datei = lies(bau.zeile("3.00", waehrung="USD", produkt=ERSPARTES).daten())
    assert {(k.produkt, k.waehrung) for k in datei.salden} == {
        ("Giro", "EUR"),
        ("Giro", "USD"),
        (ERSPARTES, "USD"),
    }
    assert datei.luecken == ()
    arten = {k.produkt: VORLAGE.kontoart(k) for k in datei.salden}
    assert arten == {"Giro": Kontotyp.GIRO, ERSPARTES: Kontotyp.SPAREN}


# --- Reihenfolge und Kette ----------------------------------------------------------------------


def test_reihenfolge_der_datei_ist_gleichgueltig() -> None:
    bau = Auszugsbau(Giro="100.00")
    for betrag in ("-10.00", "-20.00", "50.00", "-5.00"):
        bau.zeile(betrag)
    erwartet = [z.angaben.betrag for z in lies(bau.daten()).zeilen]
    umgekehrt = lies(als_datei(bau.zeilen[::-1]))
    gemischt = lies(als_datei([bau.zeilen[i] for i in (2, 0, 3, 1)]))
    assert [z.angaben.betrag for z in umgekehrt.zeilen] == erwartet
    assert [z.angaben.betrag for z in gemischt.zeilen] == erwartet
    assert umgekehrt.luecken == gemischt.luecken == ()


def test_gleiche_sekunde_ordnet_die_kette() -> None:
    """Drei Zeilen in derselben Sekunde stehen durcheinander; die Kontostände ordnen sie."""
    bau = Auszugsbau(Giro="100.00")
    for betrag in ("-10.00", "-20.00", "-30.00"):
        bau.am("2025-03-03 09:00:00").zeile(betrag)
    datei = lies(als_datei([bau.zeilen[i] for i in (1, 2, 0)]))
    assert [z.angaben.betrag for z in datei.zeilen] == [Decimal(-10), Decimal(-20), Decimal(-30)]
    assert datei.luecken == ()


def test_gerissene_kette_nennt_die_zeile() -> None:
    bau = Auszugsbau()
    for betrag in ("10.00", "20.00", "30.00", "40.00"):
        bau.zeile(betrag)
    del bau.zeilen[1]
    datei = lies(bau.daten())
    # Kopf ist Zeile 1; es fehlt etwas vor der dritten.
    assert datei.luecken == (3,)
    assert len(datei.zeilen) == 3
    schluss = datei.salden[GIRO_EUR].schlusssaldo
    assert schluss is not None
    assert schluss.betrag == Decimal("100.00")


def test_kette_je_konto_und_nicht_ueber_alle() -> None:
    bau = Auszugsbau(Giro="50.00").sparen("5.00", "A").sparen("6.00", "B").entnehmen("1.00")
    assert lies(bau.daten()).luecken == ()


def test_gleiche_zeilen_in_derselben_sekunde_sind_verschiedene() -> None:
    """Einzahlung und Rückzahlung im Wechsel: Zwei Zeilen gleichen sich bis zum Kontostand."""
    bau = Auszugsbau()
    for betrag in ("5.00", "-5.00", "5.00", "-5.00"):
        bau.am("2025-03-03 09:00:00").zeile(betrag, "Muster")
    datei = lies(bau.daten())
    assert datei.luecken == ()
    assert len({z.angaben.merkmal for z in datei.zeilen}) == 4


def test_sommerzeit_und_jahreswechsel_behalten_den_tag() -> None:
    """Zeitpunkte haben keine Zeitzone: Es gilt der genannte Tag."""
    bau = Auszugsbau().am("2025-03-30 02:30:00").zeile("1.00")
    bau.am("2025-10-26 02:30:00").zeile("1.00")
    bau.am("2025-12-31 23:59:59").zeile("1.00")
    bau.am("2026-01-01 00:00:01").zeile("1.00", beginn="2025-12-31 23:58:00")
    zeilen = lies(bau.daten()).zeilen
    assert [z.tag for z in zeilen] == [
        date(2025, 3, 30),
        date(2025, 10, 26),
        date(2025, 12, 31),
        date(2026, 1, 1),
    ]
    assert zeilen[-1].angaben.begonnen_am == date(2025, 12, 31)


# --- Fehler -------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("spalte", "wert", "teil"),
    [
        (2, "03.03.2025 09:00", "kein Zeitpunkt"),
        (2, "2025-02-30 09:00:00", "kein Zeitpunkt"),
        (3, "2999-01-01 09:00:00", "Zukunft"),
        (3, "", "fehlt etwas"),
        (5, "1.234,50", "nicht lesbar"),
        (5, "1.005", "Nachkommastellen"),
        (7, "XXQ", "Währung kennt"),
        (9, "", "fehlt etwas"),
    ],
)
def test_unlesbare_zeile_nennt_zeile_und_spalte_aber_nie_den_wert(
    spalte: int, wert: str, teil: str
) -> None:
    bau = Auszugsbau().zeile("10.00").zeile("20.00")
    bau.zeilen[1][spalte] = wert
    datei = lies(bau.daten())
    assert len(datei.zeilen) == 1
    [fehler] = datei.fehler
    assert fehler.nummer == 3
    assert teil in fehler.fehler
    assert not wert or wert not in fehler.fehler


def test_falscher_kopf() -> None:
    with pytest.raises(ImportUngueltigError):
        lies(b"a,b\n1,2\n")


# --- Aus Excel (E-79) ---------------------------------------------------------------------------


IN_EXCEL = englisches_excel(
    {"Betrag", "Gebühr", "Kontostand"},
    {
        "Datum des Beginns": "%Y-%m-%d %H:%M:%S",
        "Datum des Abschlusses": "%Y-%m-%d %H:%M:%S",
    },
)


def test_excel_ergibt_dieselben_umsaetze_und_merkmale() -> None:
    erwartet = lies(BEISPIEL)
    assert lies(nicht_aufgeteilt(BEISPIEL)) == erwartet
    assert lies(aufgeteilt(BEISPIEL, wandle=IN_EXCEL)) == erwartet
    assert erkenne_format(aufgeteilt(BEISPIEL)) is Auszugsformat.REVOLUT


def test_falsch_gelesene_ueberschriften_werden_erkannt() -> None:
    falsch = falsch_gelesen(BEISPIEL.decode()).encode()
    for datei in (nicht_aufgeteilt(falsch), aufgeteilt(falsch, wandle=None)):
        assert erkenne_format(datei) is Auszugsformat.REVOLUT
        assert lies(datei) == lies(BEISPIEL)


def test_betrag_als_datum_reisst_die_kette() -> None:
    """„-5.00“ bleibt Text, „5.00“ wird in deutschem Excel ein Datum."""

    def wandle(spalte: str, text: str) -> Zelle:
        return Roh("45717", "mmm-yy") if (spalte, text) == ("Betrag", "5.00") else text

    datei = lies(aufgeteilt(BEISPIEL, wandle=wandle))
    [fehler] = datei.fehler
    assert (fehler.nummer, fehler.fehler.startswith("Spalte „Betrag“: ")) == (5, True)
