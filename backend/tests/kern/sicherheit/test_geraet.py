# SPDX-License-Identifier: AGPL-3.0-or-later
"""Gerät eines Anmeldeversuchs (Fachkonzept 11.1, Sperre, Entscheidung vom 11.12.2026).

Als Gerät gilt die Adresse aus ``X-Real-IP``, IPv6 je /64; gespeichert wird nur ein HMAC. Ohne
Adresse ist es der Rechner der Installation. Adressen aus den Bereichen für Dokumentation
(RFC 5737, RFC 3849).
"""

import re

import pytest

from app.kern.sicherheit import LOKALES_GERAET, Geraetekennung

KENNUNG = Geraetekennung(bytes(32))


@pytest.mark.parametrize("adresse", [None, "", "   "])
def test_ohne_adresse_der_rechner_der_installation(adresse: str | None) -> None:
    geraet = KENNUNG.geraet(adresse)
    assert geraet == LOKALES_GERAET
    assert (geraet.kennung, geraet.heimnetz) == ("lokal", False)


def test_ipv4_je_adresse() -> None:
    eins, zwei = KENNUNG.geraet("192.0.2.10"), KENNUNG.geraet("192.0.2.11")
    assert eins.heimnetz
    assert eins != zwei
    assert KENNUNG.geraet(" 192.0.2.10 ") == eins


def test_ipv6_je_64() -> None:
    netz = KENNUNG.geraet("2001:db8:1:2::1")
    assert KENNUNG.geraet("2001:db8:1:2:ffff:ffff:ffff:ffff") == netz
    assert KENNUNG.geraet("2001:0db8:0001:0002:0000:0000:0000:0042") == netz
    assert KENNUNG.geraet("2001:db8:1:3::1") != netz


def test_ipv4_in_ipv6_zaehlt_als_ipv4() -> None:
    assert KENNUNG.geraet("::ffff:192.0.2.10") == KENNUNG.geraet("192.0.2.10")


def test_nur_ein_hmac_der_adresse() -> None:
    geraet = KENNUNG.geraet("192.0.2.10")
    assert re.fullmatch("[0-9a-f]{64}", geraet.kennung)
    assert "192.0.2.10" not in repr(geraet)
    assert "192.0.2" not in geraet.kennung


def test_schluessel_je_start() -> None:
    """Ohne Angabe ein zufälliger Schlüssel: Zwei Starts geben derselben Adresse andere
    Kennungen; mit demselben Schlüssel bleibt sie gleich."""
    assert Geraetekennung().geraet("192.0.2.10") != Geraetekennung().geraet("192.0.2.10")
    assert Geraetekennung(bytes(32)).geraet("192.0.2.10") == KENNUNG.geraet("192.0.2.10")
    assert "schluessel" not in repr(Geraetekennung()).lower()


def test_kaputte_angabe_gilt_als_heimnetz() -> None:
    """Nur bei einer kaputten Kette denkbar; ausgenommen wird sie trotzdem nicht."""
    geraet = KENNUNG.geraet("kein-ip")
    assert geraet.heimnetz
    assert re.fullmatch("[0-9a-f]{64}", geraet.kennung)
