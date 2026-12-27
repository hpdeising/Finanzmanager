# SPDX-License-Identifier: AGPL-3.0-or-later
"""Kurse in fremder Währung ohne Datenbank und ohne Netz: Rechnung, Wahl des Referenzkurses,
Datei der EZB (Fachkonzept Kap. 5.7, 11.1; E-75). Alle Kurse sind erfunden."""

from datetime import date, timedelta
from decimal import Decimal
from fractions import Fraction

import pytest
from hypothesis import given
from hypothesis import strategies as st

from app.module.depot.bestand import AbgerufenerKurs, Umrechnung
from app.module.depot.kursabruf import wechselkurse
from app.module.depot.kursabruf.fehler import Abrufart, KursabrufError
from app.module.depot.kursabruf.umrechnung import Referenzkurse, in_euro, rechne_um
from app.module.depot.kursabruf.wechselkurse import lies
from tests.module.depot.ezb import FUSS, KOPF, datei

FREITAG = date(2025, 6, 6)
SAMSTAG = date(2025, 6, 7)
MONTAG = date(2025, 6, 9)
KURS = Decimal(141)

# Der Montag ist hier ein erfundener Feiertag der EZB; der Rubel hat keinen Referenzkurs.
REFERENZ = Referenzkurse(
    von=date(2025, 3, 3),
    bis=date(2025, 6, 10),
    kurse={
        date(2025, 6, 5): {"USD": Decimal("1.20"), "GBP": Decimal("0.80")},
        FREITAG: {"USD": Decimal("1.25"), "GBP": Decimal("0.85")},
        date(2025, 6, 10): {"USD": Decimal("1.50"), "GBP": Decimal("0.90")},
    },
)


def euro(kurs: str, waehrung: str, tag: date, referenz: Referenzkurse = REFERENZ) -> Decimal:
    umrechnung = rechne_um(Decimal(kurs), waehrung, tag, referenz)
    assert umrechnung is not None
    return in_euro(umrechnung, vorlaeufig=False).kurs


@pytest.mark.parametrize(
    ("tag", "stand", "kurs"),
    [
        (FREITAG, FREITAG, "1.25"),
        (SAMSTAG, FREITAG, "1.25"),
        (MONTAG, FREITAG, "1.25"),
        (date(2025, 6, 10), date(2025, 6, 10), "1.50"),
    ],
)
def test_referenzkurs_des_tages_oder_der_letzte_davor(tag: date, stand: date, kurs: str) -> None:
    assert rechne_um(KURS, "USD", tag, REFERENZ) == Umrechnung(KURS, "USD", Decimal(kurs), stand)


def test_geteilt_und_einmal_gerundet() -> None:
    assert euro("141", "USD", FREITAG) == Decimal("112.80000000")
    assert euro("100", "USD", date(2025, 6, 10)) == Decimal("66.66666667")


def test_pence_durch_hundert_und_zum_kurs_des_pfunds() -> None:
    assert rechne_um(Decimal(850), "GBX", FREITAG, REFERENZ) == Umrechnung(
        Decimal(850), "GBX", Decimal("0.85"), FREITAG
    )
    assert euro("850", "GBX", FREITAG) == euro("8.50", "GBP", FREITAG) == Decimal(10)


def test_vor_erscheinen_vorlaeufig_und_nur_nach_heutigem_laden() -> None:
    """Ohne Laden von heute ist nicht bekannt, ob der Referenzkurs fehlt oder nur hier."""
    mittwoch = date(2025, 6, 11)
    assert rechne_um(KURS, "USD", mittwoch, REFERENZ) is None
    geladen = Referenzkurse(REFERENZ.von, REFERENZ.bis, heute_geladen=True, kurse=REFERENZ.kurse)
    assert rechne_um(KURS, "USD", mittwoch, geladen) == Umrechnung(
        KURS, "USD", Decimal("1.50"), date(2025, 6, 10), vorlaeufig=True
    )


def test_hoechstens_sieben_tage_alt() -> None:
    spaeter = Referenzkurse(
        REFERENZ.von, date(2025, 7, 1), heute_geladen=True, kurse=REFERENZ.kurse
    )
    siebter = date(2025, 6, 17)
    umrechnung = rechne_um(KURS, "USD", siebter, spaeter)
    assert umrechnung is not None
    assert umrechnung.tag == date(2025, 6, 10)
    with pytest.raises(KursabrufError):
        rechne_um(KURS, "USD", siebter + timedelta(days=1), spaeter)
    # Reicht das Vorhandene nicht weit genug, ist das kein fehlender Referenzkurs.
    lange_nichts = Referenzkurse(REFERENZ.von, REFERENZ.bis, heute_geladen=True, kurse={})
    assert rechne_um(KURS, "USD", siebter, lange_nichts) is None
    assert rechne_um(KURS, "USD", date(2025, 3, 5), REFERENZ) is None
    assert rechne_um(KURS, "USD", FREITAG, Referenzkurse()) is None


def test_waehrung_ohne_referenzkurs_mit_namen() -> None:
    with pytest.raises(KursabrufError) as fehler:
        rechne_um(KURS, "TWD", FREITAG, REFERENZ)
    assert fehler.value.art is Abrufart.REFERENZKURS
    assert "Neuer Taiwan-Dollar (TWD)" in str(fehler.value)


@given(
    kurs=st.decimals("0.0001", "99999999", places=10),
    referenz=st.decimals("0.0001", "99999", places=5),
    pence=st.booleans(),
)
def test_rechnung_gegen_exakte_brueche(kurs: Decimal, referenz: Decimal, pence: bool) -> None:
    ergebnis = in_euro(
        Umrechnung(kurs, "GBX" if pence else "USD", referenz, FREITAG), vorlaeufig=True
    )
    genau = Fraction(kurs) / Fraction(referenz) / (100 if pence else 1)
    ganze = (genau * 10**8 * 2 + 1) // 2  # kaufmännisch auf acht Stellen
    assert ergebnis.kurs == Decimal(ganze).scaleb(-8)
    assert ergebnis == AbgerufenerKurs(ergebnis.kurs, True, ergebnis.umrechnung)


# --- Datei der EZB ------------------------------------------------------------------------------


def test_feste_adresse_ist_https() -> None:
    assert wechselkurse.ADRESSE == "https://www.ecb.europa.eu/stats/eurofxref/"


def test_datei_lesen() -> None:
    inhalt = datei({"2025-06-05": {"USD": "1.0000"}, "2025-06-06": {"USD": "1.25", "JPY": "173.2"}})
    assert lies(inhalt.encode()) == {
        FREITAG: {"USD": Decimal("1.25"), "JPY": Decimal("173.2")},
        date(2025, 6, 5): {"USD": Decimal(1)},
    }


TAG = '<Cube time="2025-06-06"><Cube currency="USD" rate="1.25"/></Cube>'


@pytest.mark.parametrize(
    "inhalt",
    [
        "",
        "<html><body>Wartung</body></html>",
        KOPF + FUSS,
        KOPF + TAG,
        KOPF + TAG + TAG + FUSS,
        KOPF + '<Cube time="06.06.2025"><Cube currency="USD" rate="1.25"/></Cube>' + FUSS,
        KOPF + '<Cube time="2025-06-06"></Cube>' + FUSS,
        KOPF + TAG.replace("1.25", "0") + FUSS,
        KOPF + TAG.replace("1.25", "-1") + FUSS,
        KOPF + TAG.replace("1.25", "1,25") + FUSS,
        KOPF + TAG.replace("1.25", "NaN") + FUSS,
        KOPF + TAG.replace("USD", "usd") + FUSS,
        KOPF + TAG.replace('currency="USD" ', "") + FUSS,
        '<!DOCTYPE x [<!ENTITY a "1.25">]>' + (KOPF + TAG.replace("1.25", "&a;") + FUSS)[38:],
        '<!DOCTYPE x SYSTEM "http://ezb.test/x.dtd">' + (KOPF + TAG + FUSS)[38:],
        '<!DOCTYPE x [<!ENTITY a SYSTEM "file:///etc/hostname">]>' + (KOPF + TAG + FUSS)[38:],
    ],
)
def test_kaputte_datei_wird_ganz_verworfen(inhalt: str) -> None:
    with pytest.raises(KursabrufError) as fehler:
        lies(inhalt.encode())
    assert fehler.value.art is Abrufart.WECHSELKURS


def test_der_dokumenttyp_allein_genuegt_zum_ablehnen() -> None:
    """Gegenprobe: Ohne ihn ist dieselbe Datei lesbar."""
    assert lies((KOPF + TAG + FUSS)[38:].encode()) == {FREITAG: {"USD": Decimal("1.25")}}
