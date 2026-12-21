# SPDX-License-Identifier: AGPL-3.0-or-later
"""Rahmen von ``paket.json``, Register der Abschnitte und Schema (Fachkonzept Kap. 8, E-63).

Geprüft wird mit dem Testmodul, das nur im Register dieser Tests angemeldet ist. Alle Namen
und Werte sind erfunden.
"""

import io
import json
from typing import Any

import pytest

from app.kern.uebernahme import (
    REGISTER,
    Abschnitt,
    Abschnittsregister,
    Archiv,
    PaketAbgelehntError,
    pruefe_paket,
    schema,
    zeiger,
)
from app.kern.uebernahme.modelle import DATEI_MUSTER
from tests.kern.uebernahme.testmodul import (
    GRUPPEN,
    PDF,
    PNG,
    POSTEN,
    Gruppen,
    archiv,
    beleg,
    gruppen_einheiten,
    paket_json,
    register_des_testmoduls,
)

NAME = "Erika Musterfrau-Wolkenkuckuck"


def pruefe(roh: bytes, register: Abschnittsregister | None = None) -> Any:
    geoeffnet = Archiv.oeffne(io.BytesIO(roh))
    return pruefe_paket(
        geoeffnet.paket, (register or register_des_testmoduls()).abschnitte(), geoeffnet.dokumente
    )


def befunde(roh: bytes, register: Abschnittsregister | None = None) -> list[str]:
    with pytest.raises(PaketAbgelehntError) as fehler:
        pruefe(roh, register)
    return [str(befund) for befund in fehler.value.befunde]


def gruppe(schluessel: str = "G-1", **weiter: object) -> dict[str, object]:
    return {"schluessel": schluessel, "name": NAME, **weiter}


# --- Rahmen --------------------------------------------------------------------------------------


def test_gueltiges_paket_liefert_die_geprueften_abschnitte() -> None:
    roh = archiv(
        paket_json(
            gruppen=[gruppe(belege=[beleg("brief.pdf", PDF)])],
            posten=[{"schluessel": "P-1", "gruppe": "G-1", "betrag": "12.30"}],
        ),
        {"dokumente/brief.pdf": PDF},
    )
    paket = pruefe(roh)
    assert set(paket.werte) == {"gruppen", "posten"}
    assert paket.werte["gruppen"].root[0].name == NAME


def test_unbekanntes_feld_der_obersten_ebene_bricht_ab() -> None:
    roh = archiv(paket_json(gruppen=[], farben=["blau"]))
    assert befunde(roh) == [
        "/farben: Unbekanntes Feld: Kein Modul hat diesen Abschnitt angemeldet."
    ]


def test_abschnitt_ohne_modul_bricht_ab() -> None:
    """Ist das Modul der Posten nicht geladen, kennt der Kern den Abschnitt nicht."""
    ohne_posten = Abschnittsregister()
    ohne_posten.melde_an(GRUPPEN)
    roh = archiv(paket_json(gruppen=[], posten=[]))
    assert befunde(roh, ohne_posten) == [
        "/posten: Unbekanntes Feld: Kein Modul hat diesen Abschnitt angemeldet."
    ]


@pytest.mark.parametrize(
    ("aenderung", "erwartet"),
    [
        ({"format": "anderes-format"}, '/format: Erwartet wird "finanzmanager-uebernahme".'),
        ({"fassung": 2}, "/fassung: Erwartet wird die Fassung 1."),
        ({"fassung": True}, "/fassung: Erwartet wird die Fassung 1."),
        ({"fassung": 1.0}, "/fassung: Erwartet wird die Fassung 1."),
        ({"fassung": "1"}, "/fassung: Erwartet wird die Fassung 1."),
    ],
)
def test_format_und_fassung_werden_geprueft(aenderung: dict[str, object], erwartet: str) -> None:
    assert befunde(archiv({**paket_json(gruppen=[]), **aenderung})) == [erwartet]


def test_fehlende_rahmenfelder_und_pflichtabschnitte_brechen_ab() -> None:
    assert befunde(archiv({})) == [
        '/format: Erwartet wird "finanzmanager-uebernahme".',
        "/fassung: Erwartet wird die Fassung 1.",
        "/gruppen: Das Feld fehlt.",
    ]


def test_oberste_ebene_muss_ein_objekt_sein() -> None:
    assert befunde(archiv(b"[]")) == ["paket.json: Die oberste Ebene muss ein Objekt sein."]


def test_doppelte_namen_in_einem_objekt_brechen_ab() -> None:
    roh = archiv(b'{"format": "x", "format": "finanzmanager-uebernahme"}')
    assert befunde(roh) == ['paket.json: Ein Objekt nennt das Feld "format" doppelt.']


@pytest.mark.parametrize(
    ("roh", "grund"),
    [
        (b'{"fassung": NaN}', "NaN und Infinity"),
        (b'{"fassung": ', "Kein gültiges JSON"),
        (b'\xef\xbb\xbf{"fassung": 1}', "BOM"),
        (b'{"name": "\xff"}', "kein UTF-8"),
    ],
)
def test_kein_sauberes_json_bricht_ab(roh: bytes, grund: str) -> None:
    (befund,) = befunde(archiv(roh))
    assert grund in befund


def test_fehler_im_abschnitt_nennen_die_stelle_als_json_pointer() -> None:
    roh = archiv(
        paket_json(
            gruppen=[gruppe(), {"schluessel": "G-2"}, gruppe("G-3", farbe="blau")],
            posten=[{"schluessel": "P 1", "gruppe": "G-1", "betrag": "1.00"}],
        )
    )
    stellen = [befund.split(": ", 1)[0] for befund in befunde(roh)]
    assert stellen == ["/gruppen/1/name", "/gruppen/2/farbe", "/posten/0/schluessel"]


def test_befunde_nennen_keine_werte() -> None:
    roh = archiv(
        paket_json(gruppen=[gruppe(), {"schluessel": NAME, "name": NAME}, gruppe(name=42)])
    )
    text = "\n".join(befunde(roh))
    assert "/gruppen/1/schluessel" in text
    assert "Erika" not in text
    assert "42" not in text


# --- Verweise auf Dateien ------------------------------------------------------------------------


def test_verweis_ohne_datei_bricht_ab() -> None:
    roh = archiv(paket_json(gruppen=[gruppe(belege=[beleg("fehlt.pdf", PDF)])]))
    assert befunde(roh) == ["/gruppen/0/belege/0/datei: Die Datei fehlt im Archiv."]


def test_datei_ohne_verweis_bricht_ab() -> None:
    roh = archiv(
        paket_json(gruppen=[gruppe(belege=[beleg("brief.pdf", PDF)])]),
        {"dokumente/brief.pdf": PDF, "dokumente/Erika-Musterfrau.png": PNG},
    )
    assert befunde(roh) == ["Archiv, Eintrag 3: Kein Verweis in paket.json nennt die Datei."]


def test_sha256_muss_zur_datei_passen() -> None:
    roh = archiv(
        paket_json(gruppen=[gruppe(belege=[beleg("brief.pdf", PNG)])]),
        {"dokumente/brief.pdf": PDF},
    )
    assert befunde(roh) == ["/gruppen/0/belege/0/sha256: SHA-256 passt nicht zur Datei."]


# --- Register ------------------------------------------------------------------------------------


def test_reihenfolge_folgt_nach_nicht_der_anmeldung() -> None:
    assert [a.feld for a in register_des_testmoduls().abschnitte()] == ["gruppen", "posten"]


def test_kreis_und_unbekannte_vorgaenger_brechen_ab() -> None:
    kreis = Abschnittsregister()
    kreis.melde_an(Abschnitt("a", Gruppen, gruppen_einheiten, nach=("b",)))
    kreis.melde_an(Abschnitt("b", Gruppen, gruppen_einheiten, nach=("a",)))
    with pytest.raises(ValueError, match="im Kreis"):
        kreis.abschnitte()
    unbekannt = Abschnittsregister()
    unbekannt.melde_an(POSTEN)
    with pytest.raises(ValueError, match="unbekannten"):
        unbekannt.abschnitte()


def test_ein_feld_gehoert_genau_einem_abschnitt() -> None:
    register = register_des_testmoduls()
    register.melde_an(GRUPPEN)  # derselbe Abschnitt noch einmal: nichts passiert
    with pytest.raises(ValueError, match="schon angemeldet"):
        register.melde_an(Abschnitt("gruppen", Gruppen, gruppen_einheiten))


@pytest.mark.parametrize("feld", ["format", "fassung", "Gruppen", "", "1gruppen", "gruppen-x"])
def test_ungueltige_felder(feld: str) -> None:
    with pytest.raises(ValueError, match="Ungültiges Feld"):
        Abschnitt(feld, Gruppen, gruppen_einheiten)


def test_abschnitt_nicht_nach_sich_selbst() -> None:
    with pytest.raises(ValueError, match="nach sich selbst"):
        Abschnitt("gruppen", Gruppen, gruppen_einheiten, nach=("gruppen",))


def test_im_kern_ist_kein_abschnitt_des_testmoduls_angemeldet() -> None:
    assert {"gruppen", "posten"}.isdisjoint(a.feld for a in REGISTER.abschnitte())


def test_zeiger_nach_rfc_6901() -> None:
    assert zeiger("a/b", "m~n", 0) == "/a~1b/m~0n/0"


# --- Schema --------------------------------------------------------------------------------------


def test_schema_setzt_sich_aus_rahmen_und_abschnitten_zusammen() -> None:
    erzeugt = schema(register_des_testmoduls().abschnitte())
    assert erzeugt["$schema"] == "https://json-schema.org/draft/2020-12/schema"
    assert erzeugt["$id"] == "urn:finanzmanager:uebernahme:1"
    assert erzeugt["additionalProperties"] is False
    assert erzeugt["properties"]["format"] == {
        "const": "finanzmanager-uebernahme",
        "title": "Format",
        "type": "string",
    }
    assert erzeugt["properties"]["fassung"]["const"] == 1
    assert set(erzeugt["properties"]) == {"format", "fassung", "gruppen", "posten"}
    assert set(erzeugt["required"]) == {"format", "fassung", "gruppen"}
    beleg_schema = erzeugt["$defs"]["Beleg"]
    assert beleg_schema["additionalProperties"] is False
    assert beleg_schema["properties"]["datei"]["pattern"] == DATEI_MUSTER
    assert beleg_schema["properties"]["datei"]["maxLength"] == len("dokumente/") + 255
    assert beleg_schema["properties"]["sha256"]["pattern"] == "^[0-9a-f]{64}$"
    json.dumps(erzeugt)  # als JSON darstellbar
