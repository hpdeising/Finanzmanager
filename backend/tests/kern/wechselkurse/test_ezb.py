# SPDX-License-Identifier: AGPL-3.0-or-later
"""Datei der EZB mit den Euro-Referenzkursen lesen (Fachkonzept Kap. 5.7, 11.1; E-75). Alle Kurse
sind erfunden."""

from datetime import date
from decimal import Decimal

import pytest

from app.kern.wechselkurse import WechselkursError, ezb
from tests.kern.wechselkurse.ezb import FUSS, KOPF, datei

FREITAG = date(2025, 6, 6)


def test_feste_adresse_ist_https() -> None:
    assert ezb.ADRESSE == "https://www.ecb.europa.eu/stats/eurofxref/"


def test_datei_lesen() -> None:
    inhalt = datei({"2025-06-05": {"USD": "1.0000"}, "2025-06-06": {"USD": "1.25", "JPY": "173.2"}})
    assert ezb.lies(inhalt.encode()) == {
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
    with pytest.raises(WechselkursError) as fehler:
        ezb.lies(inhalt.encode())
    assert fehler.value.art == "wechselkurs"


def test_der_dokumenttyp_allein_genuegt_zum_ablehnen() -> None:
    """Gegenprobe: Ohne ihn ist dieselbe Datei lesbar."""
    assert ezb.lies((KOPF + TAG + FUSS)[38:].encode()) == {FREITAG: {"USD": Decimal("1.25")}}
