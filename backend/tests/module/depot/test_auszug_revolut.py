# SPDX-License-Identifier: AGPL-3.0-or-later
"""Auszugsvorlage „Revolut“ (Fachkonzept Kap. 5.7, E-74). Alle Zeilen sind erfunden."""

from collections.abc import Callable
from datetime import date
from decimal import Decimal

import pytest

from app.kern.import_ import ImportUngueltigError
from app.kern.zeit import datum_text, heute
from app.module.depot.auszug import revolut
from app.module.depot.auszug.vorlage import Auszug, Auszugszeile
from app.module.depot.bestand import Vorgangsart
from tests.exceldatei import Roh, Zelle, aufgeteilt, englisches_excel, nicht_aufgeteilt

KOPF = "Date,Ticker,Type,Quantity,Price per share,Total Amount,Currency,FX Rate"
KAUF_EURO = "2025-03-03T09:15:00.123456Z,ABCD,BUY - MARKET,0.50000000,EUR 10.00,EUR 5,EUR,1.0000"
KAUF_DOLLAR = "2025-03-04T09:15:00.123Z,WXYZ,BUY - MARKET,0.20000000,USD 25.00,USD 6.10,USD,1.1000"


def lies(*zeilen: str) -> Auszug:
    return revolut.VORLAGE.lies("\n".join((KOPF, *zeilen, "")).encode())


def eine(zeile: str) -> Auszugszeile:
    auszug = lies(zeile)
    assert auszug.fehler == ()
    [gelesen] = auszug.zeilen
    return gelesen


def fehler(zeile: str) -> str:
    auszug = lies(zeile)
    assert auszug.zeilen == ()
    [gelesen] = auszug.fehler
    assert gelesen.nummer == 2
    return gelesen.fehler


def zeile(  # eine Zeile mit einzelnen abweichenden Feldern
    zeitpunkt: str = "2025-03-03T09:15:00Z",
    kuerzel: str = "ABCD",
    art: str = "BUY - MARKET",
    stueck: str = "2",
    preis: str = "EUR 10.00",
    gesamt: str = "EUR 20.00",
    waehrung: str = "EUR",
    kurs: str = "1.0000",
) -> str:
    return ",".join((zeitpunkt, kuerzel, art, stueck, preis, gesamt, waehrung, kurs))


def test_kauf_in_euro() -> None:
    z = eine(KAUF_EURO)
    assert (z.nummer, z.kuerzel, z.art, z.tag) == (2, "ABCD", Vorgangsart.KAUF, date(2025, 3, 3))
    assert (z.stueck, z.gesamt, z.gebuehr) == (Decimal("0.5"), Decimal(5), Decimal(0))
    assert (z.waehrung, z.kurs, z.abweichung) == (None, None, False)


def test_kauf_in_dollar_mit_vermuteter_gebuehr() -> None:
    """6,10 / 1,1 = 5,545… → 5,55; Differenz 1,10 / 1,1 = 1,00."""
    z = eine(KAUF_DOLLAR)
    assert (z.gesamt, z.gebuehr, z.betrag) == (Decimal("5.55"), Decimal("1.00"), Decimal("4.55"))
    assert (z.waehrung, z.kurs) == ("USD", Decimal("1.1"))


def test_verkauf_mit_gebuehr() -> None:
    """2 mal 10 sind 20, gutgeschrieben 19: Betrag 20, Gebühr 1."""
    z = eine(zeile(art="SELL - MARKET", gesamt="EUR 19.00"))
    assert (z.art, z.gesamt, z.gebuehr, z.betrag) == (
        Vorgangsart.VERKAUF,
        Decimal(19),
        Decimal(1),
        Decimal(20),
    )


@pytest.mark.parametrize("gesamt", ["EUR 20.00", "EUR -20", "EUR 20.0000"])
def test_vorzeichen_und_nullen_zaehlen_nicht(gesamt: str) -> None:
    z = eine(zeile(gesamt=gesamt))
    assert (z.gesamt, z.gebuehr, z.abweichung) == (Decimal(20), Decimal(0), False)


@pytest.mark.parametrize(
    ("stueck", "preis", "gesamt", "gebuehr"),
    [
        # 2 mal 0,005 plus 0,005: Bis 0,015 kann es Rundung sein.
        ("2", "EUR 10.00", "EUR 20.01", "0"),
        ("2", "EUR 10.00", "EUR 20.015", "0.02"),  # drei Stellen: 2 x 0,005 + 0,0005
        ("2", "EUR 10.00", "EUR 20.02", "0.02"),
        # 1 mal 0,005 plus 0,005: genau die Grenze zählt noch als Rundung.
        ("1", "EUR 10.00", "EUR 10.01", "0"),
        ("1", "EUR 10", "EUR 10.01", "0"),
        ("1", "EUR 10.00", "EUR 10.02", "0.02"),
        # Vier Stellen im Preis: 1 mal 0,00005 plus 0,005.
        ("1", "EUR 10.0000", "EUR 10.01", "0.01"),
        # Viele Stücke: 1000 mal 0,005 plus 0,005.
        ("1000", "EUR 1.00", "EUR 1005.00", "0"),
        ("1000", "EUR 1.00", "EUR 1005.01", "5.01"),
    ],
)
def test_rundungsgrenze_der_gebuehr(stueck: str, preis: str, gesamt: str, gebuehr: str) -> None:
    z = eine(zeile(stueck=stueck, preis=preis, gesamt=gesamt))
    assert z.gebuehr == Decimal(gebuehr)
    assert z.betrag + z.gebuehr == z.gesamt


@pytest.mark.parametrize(
    ("art", "gesamt"), [("BUY - MARKET", "EUR 19.00"), ("SELL - MARKET", "EUR 21.00")]
)
def test_differenz_in_die_andere_richtung_ist_nur_ein_hinweis(art: str, gesamt: str) -> None:
    z = eine(zeile(art=art, gesamt=gesamt))
    assert (z.abweichung, z.gebuehr, z.betrag) == (True, Decimal(0), z.gesamt)


def test_gebuehr_ohne_betrag_daneben_wird_nicht_vermutet() -> None:
    """0,0001 Stück zu 10 sind 0,001; vom Cent bliebe nach der Gebühr nichts übrig."""
    z = eine(zeile(stueck="0.0001", gesamt="EUR 0.01"))
    assert (z.gesamt, z.gebuehr, z.betrag) == (Decimal("0.01"), Decimal(0), Decimal("0.01"))


def test_ausschuettung() -> None:
    z = eine("2025-03-05T09:15:00Z,WXYZ,DIVIDEND,,,USD 2.20,USD,1.1000")
    assert (z.art, z.stueck, z.gesamt, z.gebuehr) == (
        Vorgangsart.AUSSCHUETTUNG,
        None,
        Decimal("2.00"),
        Decimal(0),
    )


def test_zurueckgebuchte_ausschuettung_ist_ein_fehler() -> None:
    assert "Total Amount" in fehler("2025-03-05T09:15:00Z,WXYZ,DIVIDEND,,,EUR -2.20,EUR,1.0000")


def test_ein_und_auszahlungen_werden_gezaehlt() -> None:
    auszug = lies(
        "2025-03-01T09:15:00Z,,CASH TOP-UP,,,EUR 100,EUR,1.0000",
        "2025-03-02T09:15:00Z,,CASH WITHDRAWAL,,,EUR -20,EUR,1.0000",
    )
    assert (auszug.ein_auszahlungen, auszug.zeilen, auszug.fehler) == (2, (), ())


def test_unbekannte_arten_werden_mit_anzahl_genannt() -> None:
    auszug = lies(
        zeile(art="BUY - LIMIT"), KAUF_EURO, zeile(art="STOCK SPLIT"), zeile(art="BUY - LIMIT")
    )
    assert auszug.unbekannt == {"BUY - LIMIT": 2, "STOCK SPLIT": 1}
    assert [z.nummer for z in auszug.zeilen] == [3]


@pytest.mark.parametrize(
    ("zeitpunkt", "tag"),
    [
        ("2025-03-03T09:15:00Z", date(2025, 3, 3)),
        ("2025-03-03T09:15:00.123Z", date(2025, 3, 3)),
        ("2025-03-03T09:15:00.123456Z", date(2025, 3, 3)),
        # Winterzeit: eine Stunde vor UTC.
        ("2025-01-15T22:59:59.999999Z", date(2025, 1, 15)),
        ("2025-01-15T23:00:00Z", date(2025, 1, 16)),
        # Sommerzeit: zwei Stunden vor UTC.
        ("2025-07-15T21:59:59Z", date(2025, 7, 15)),
        ("2025-07-15T22:00:00Z", date(2025, 7, 16)),
        # Beginn der Sommerzeit am 30.03.2025, Ende am 26.10.2025.
        ("2025-03-29T23:00:00Z", date(2025, 3, 30)),
        ("2025-03-30T22:00:00Z", date(2025, 3, 31)),
        ("2025-10-25T22:00:00Z", date(2025, 10, 26)),
        ("2025-10-26T22:30:00Z", date(2025, 10, 26)),
    ],
)
def test_es_gilt_der_tag_der_ortszeit(zeitpunkt: str, tag: date) -> None:
    assert eine(zeile(zeitpunkt=zeitpunkt)).tag == tag


@pytest.mark.parametrize(
    ("felder", "spalte"),
    [
        ({"zeitpunkt": ""}, "Date"),
        ({"zeitpunkt": "03.03.2025 09:15"}, "Date"),
        ({"zeitpunkt": "2025-03-03T09:15:00"}, "Date"),
        ({"zeitpunkt": "2025-03-03T09:15:00.12Z"}, "Date"),
        ({"zeitpunkt": "2025-13-03T09:15:00Z"}, "Date"),
        ({"zeitpunkt": "2999-01-01T09:15:00Z"}, "Date"),
        ({"kuerzel": ""}, "Ticker"),
        ({"kuerzel": "A" * 41}, "Ticker"),
        ({"art": ""}, "Type"),
        ({"stueck": ""}, "Quantity"),
        ({"stueck": "0"}, "Quantity"),
        ({"stueck": "-1"}, "Quantity"),
        ({"stueck": "0.123456789"}, "Quantity"),
        ({"preis": ""}, "Price per share"),
        ({"preis": "10.00"}, "Price per share"),
        ({"preis": "USD 10.00"}, "Price per share"),
        ({"gesamt": ""}, "Total Amount"),
        ({"gesamt": "EUR 20,00".replace(",", ";")}, "Total Amount"),
        ({"gesamt": "EUR 0"}, "Total Amount"),
        ({"gesamt": "EUR 0.004"}, "Total Amount"),
        ({"gesamt": "USD 20.00"}, "Total Amount"),
        ({"waehrung": ""}, "Currency"),
        ({"waehrung": "euro"}, "Currency"),
        ({"kurs": "1.1000"}, "FX Rate"),
        ({"waehrung": "USD", "preis": "USD 10", "gesamt": "USD 20", "kurs": ""}, "FX Rate"),
        ({"waehrung": "USD", "preis": "USD 10", "gesamt": "USD 20", "kurs": "0"}, "FX Rate"),
        ({"waehrung": "USD", "preis": "USD 10", "gesamt": "USD 20", "kurs": "-1.1"}, "FX Rate"),
    ],
)
def test_fehler_nennen_die_spalte_und_keinen_wert(felder: dict[str, str], spalte: str) -> None:
    # Der heutige Tag in der Meldung ist kein Wert der Datei.
    meldung = fehler(zeile(**felder)).replace(datum_text(heute()), "")
    assert f"„{spalte}“" in meldung
    assert not any(ziffer in meldung for ziffer in "123456789")
    assert "ABCD" not in meldung
    assert "USD" not in meldung


def test_euro_ohne_kurs_ist_erlaubt() -> None:
    assert eine(zeile(kurs="")).gesamt == Decimal(20)


@pytest.mark.parametrize("zusatz", [",mehr", ""])
def test_zeile_mit_falscher_zahl_von_spalten(zusatz: str) -> None:
    kaputt = zeile() + zusatz if zusatz else zeile().rsplit(",", 2)[0]
    assert fehler(kaputt)


def test_gleiche_zeile_in_anderer_schreibweise_hat_dasselbe_merkmal() -> None:
    grund = eine(zeile(zeitpunkt="2025-03-03T09:15:00.123Z", stueck="2", gesamt="EUR 20"))
    gleich = eine(
        zeile(zeitpunkt="2025-03-03T09:15:00.123000Z", stueck="2.00000000", gesamt="EUR 20.00")
    )
    assert grund.merkmal == gleich.merkmal
    for anders in (
        zeile(zeitpunkt="2025-03-03T09:15:00.124Z"),
        zeile(kuerzel="WXYZ"),
        zeile(art="SELL - MARKET"),
        zeile(stueck="3"),
        zeile(gesamt="EUR 21"),
    ):
        assert eine(anders).merkmal != eine(zeile()).merkmal


# --- Datei --------------------------------------------------------------------------------------


def test_neu_gespeicherte_csv_wird_erkannt() -> None:
    with pytest.raises(ImportUngueltigError, match="anderen Trennzeichen neu gespeichert"):
        revolut.VORLAGE.lies((KOPF + "\n" + KAUF_EURO).replace(",", ";").encode())


@pytest.mark.parametrize("vorsatz", ["", "\ufeff"])
def test_kopf_wird_erkannt(vorsatz: str) -> None:
    assert revolut.VORLAGE.passt(f"{vorsatz}{KOPF}\r\n{KAUF_EURO}\r\n".encode())


@pytest.mark.parametrize(
    "inhalt", [b"", b"Datum;ISIN\n", KOPF[5:].encode(), (KOPF + ",Fee").encode(), b"\xff\xfe\x00"]
)
def test_anderer_kopf_passt_nicht(inhalt: bytes) -> None:
    assert not revolut.VORLAGE.passt(inhalt)
    with pytest.raises(ImportUngueltigError):
        revolut.VORLAGE.lies(inhalt)


def test_datei_ohne_zeilen_und_mit_zu_vielen() -> None:
    with pytest.raises(ImportUngueltigError, match="keine Zeilen"):
        lies()
    with pytest.raises(ImportUngueltigError, match=r"mehr als 5\.000"):
        lies(*[KAUF_EURO] * 5_001)


# --- Aus Excel (E-79) ---------------------------------------------------------------------------


UMGEWANDELT = englisches_excel({"Quantity", "FX Rate"})


def aus_excel(*zeilen: str, wandle: Callable[[str, str], Zelle] = UMGEWANDELT) -> Auszug:
    return revolut.VORLAGE.lies(aufgeteilt("\n".join((KOPF, *zeilen, "")).encode(), wandle=wandle))


def test_excel_ergibt_dieselben_zeilen_und_merkmale() -> None:
    zeilen = (
        KAUF_EURO,
        KAUF_DOLLAR,
        zeile(stueck="0.00000001", preis="EUR 99999999.00", gesamt="EUR 1"),
    )
    csv = "\n".join((KOPF, *zeilen, "")).encode()
    erwartet = revolut.VORLAGE.lies(csv)
    assert (len(erwartet.zeilen), erwartet.fehler) == (3, ())
    assert revolut.VORLAGE.lies(nicht_aufgeteilt(csv)) == erwartet
    assert aus_excel(*zeilen) == erwartet


@pytest.mark.parametrize("stueck", ["20", "200", "2000", "0.2", "0.02", "19", "21.5"])
def test_verrutschtes_trennzeichen_in_excel_ist_ein_fehler(stueck: str) -> None:
    """Zwei Stück zu 10 Euro kosten 20 Euro, nicht das Zehnfache."""
    [gelesen] = aus_excel(zeile(stueck=stueck)).fehler
    assert (gelesen.nummer, gelesen.fehler.startswith("Spalte „Quantity“: ")) == (2, True)


@pytest.mark.parametrize("stueck", ["2", "1.5", "2.5", "0.5", "8"])
def test_andere_abweichungen_sind_keine_verrutschten_trennzeichen(stueck: str) -> None:
    assert aus_excel(zeile(stueck=stueck)).fehler == ()


def test_in_der_csv_gilt_die_zahl_wie_sie_dasteht() -> None:
    assert lies(zeile(stueck="20")).fehler == ()
    assert aus_excel(zeile(stueck="20"), wandle=lambda _, text: text).fehler == ()


def test_wechselkurs_ohne_nachkommastellen() -> None:
    """Aus „1.084“ macht deutsches Excel 1084."""
    grund = zeile(preis="USD 10.00", gesamt="USD 20.00", waehrung="USD", kurs="1084")
    [gelesen] = aus_excel(grund).fehler
    assert gelesen.fehler.startswith("Spalte „FX Rate“: ")
    assert aus_excel(grund.replace("1084", "1084.5")).fehler == ()
    assert lies(grund).fehler == ()


def test_umgewandelter_betrag_oder_zeitpunkt() -> None:
    for spalte in ("Date", "Ticker", "Price per share", "Total Amount"):

        def wandle(s: str, text: str, umgewandelt: str = spalte) -> Zelle:
            return Roh("5") if s == umgewandelt else text

        auszug = aus_excel(KAUF_EURO, wandle=wandle)
        [gelesen] = auszug.fehler
        assert gelesen.fehler.startswith(f"Spalte „{spalte}“: ")
        assert not any(z.isdigit() for z in gelesen.fehler)
