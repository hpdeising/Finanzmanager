# SPDX-License-Identifier: AGPL-3.0-or-later
"""Befehl ``python -m app.kern.uebernahme`` (Fachkonzept Kap. 8, 11.2; E-63).

Anmeldename und Passwort kommen ohne Terminal als erste und zweite Zeile der Standardeingabe.
Der Befehl öffnet damit den Haushaltsschlüssel wie die Anmeldung, arbeitet mit der
Laufzeitrolle und endet mit einem Fehlercode, wenn etwas scheitert. Alle Namen und Werte sind
erfunden.
"""

import io
from pathlib import Path

import pytest
from sqlalchemy import Engine, text
from sqlalchemy.orm import Session

from app.kern.audit import handle_als
from app.kern.db.engine import URL_VARIABLE
from app.kern.dokumente import ABLAGE_VARIABLE, Ablage
from app.kern.haushalt import lege_haushalt_an
from app.kern.sicherheit import lege_benutzer_an
from app.kern.uebernahme.__main__ import ERST_OBERFLAECHE, FEHLSCHLAG, main
from tests.anmeldung import GUENSTIG, PASSWORT
from tests.datenbank import Sitzungsdatenbank
from tests.kern.uebernahme.testmodul import (
    PDF,
    Person,
    archiv,
    beleg,
    paket_json,
    register_des_testmoduls,
    stand,
    zeilen,
)

NAME = "Erika Musterfrau-Wolkenkuckuck"


@pytest.fixture
def umgebung(monkeypatch: pytest.MonkeyPatch, datenbank: Sitzungsdatenbank, ablage: Ablage) -> None:
    monkeypatch.setenv(URL_VARIABLE, datenbank.app_url.render_as_string(hide_password=False))
    monkeypatch.setenv(ABLAGE_VARIABLE, str(ablage.verzeichnis))


@pytest.fixture
def paket(tmp_path: Path) -> Path:
    pfad = tmp_path / "paket.zip"
    pfad.write_bytes(
        archiv(
            paket_json(
                gruppen=[{"schluessel": "G-1", "name": NAME, "belege": [beleg("a.pdf", PDF)]}],
                posten=[{"schluessel": "P-1", "gruppe": "G-1", "betrag": "12.00"}],
            ),
            {"dokumente/a.pdf": PDF},
        )
    )
    return pfad


def starte(monkeypatch: pytest.MonkeyPatch, eingabe: str, *argumente: str) -> int:
    monkeypatch.setattr("sys.stdin", io.StringIO(eingabe))
    return main(list(argumente), hasher=GUENSTIG, register=register_des_testmoduls())


@pytest.mark.usefixtures("umgebung")
def test_probelauf_ist_die_vorgabe_und_schreibt_nichts(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    owner: Engine,
    person: Person,
    paket: Path,
) -> None:
    vorher = stand(owner)
    assert starte(monkeypatch, f"{person.anmeldename}\n{PASSWORT}\n", str(paket)) == 0
    assert stand(owner) == vorher
    ausgabe = capsys.readouterr().out
    assert "gruppen: 1 gelesen, 1 übernommen, 0 übersprungen, 0 gescheitert" in ausgabe
    assert (
        "Probelauf: Es wurde nichts geschrieben. Übernehmen mit --echt (unter Windows -Echt)."
        in ausgabe
    )
    assert NAME not in ausgabe


@pytest.mark.usefixtures("umgebung")
def test_echt_uebernimmt_als_angemeldeter_benutzer(
    monkeypatch: pytest.MonkeyPatch, owner: Engine, person: Person, paket: Path, ablage: Ablage
) -> None:
    eingabe = f"{person.anmeldename}\n{PASSWORT}\n"
    assert starte(monkeypatch, eingabe, str(paket), "--echt") == 0
    assert zeilen(owner, person.haushalt_id) == [
        ("beleg", "B-1", ""),
        ("gruppe", "G-1", NAME),
        ("posten", "P-1", "12.00"),
    ]
    assert len(list(ablage.verzeichnis.iterdir())) == 1
    # Ein zweiter Lauf überspringt alles und endet ohne Fehler.
    assert starte(monkeypatch, eingabe, "--echt", str(paket)) == 0


@pytest.mark.usefixtures("umgebung")
def test_falsches_passwort_endet_mit_code_3_und_zaehlt_den_fehlversuch(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    owner: Engine,
    person: Person,
    paket: Path,
) -> None:
    assert starte(monkeypatch, f"{person.anmeldename}\nfalsch\n", str(paket), "--echt") == 3
    assert capsys.readouterr().err.strip() == FEHLSCHLAG
    assert zeilen(owner, person.haushalt_id) == []
    with owner.connect() as verbindung:
        fehlversuche = verbindung.execute(
            text(
                "SELECT fehlversuche FROM geraetesperre WHERE benutzer_id = :b AND geraet = 'lokal'"
            ),
            {"b": person.benutzer_id},
        ).scalar_one()
    assert fehlversuche == 1


@pytest.mark.usefixtures("umgebung")
def test_ohne_schluessel_erst_in_die_oberflaeche(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    app: Engine,
    owner: Engine,
    paket: Path,
) -> None:
    """Hier entstünde ein Wiederherstellungsschlüssel, den niemand zu sehen bekäme."""
    with Session(app) as session:
        haushalt = lege_haushalt_an(session, betriebsart="einzel", bundesland="SH")
        benutzer = lege_benutzer_an(
            session,
            haushalt_id=haushalt.id,
            anmeldename="ohne-schluessel",
            passwort=PASSWORT,
            hasher=GUENSTIG,
        )
        handle_als(session, benutzer.id)
        session.commit()
    vorher = stand(owner)
    assert starte(monkeypatch, f"ohne-schluessel\n{PASSWORT}\n", str(paket)) == 3
    assert capsys.readouterr().err.strip() == ERST_OBERFLAECHE
    assert stand(owner) == vorher


@pytest.mark.usefixtures("umgebung")
def test_abgelehntes_paket_endet_mit_code_1(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    person: Person,
    tmp_path: Path,
) -> None:
    falsch = tmp_path / "falsch.zip"
    falsch.write_bytes(archiv(paket_json(gruppen=[], unbekannt=1)))
    assert starte(monkeypatch, f"{person.anmeldename}\n{PASSWORT}\n", str(falsch)) == 1
    assert "/unbekannt: Unbekanntes Feld" in capsys.readouterr().out


@pytest.mark.usefixtures("umgebung")
def test_gescheiterte_einheit_endet_mit_code_1(
    monkeypatch: pytest.MonkeyPatch, person: Person, tmp_path: Path
) -> None:
    paket = tmp_path / "teilweise.zip"
    paket.write_bytes(
        archiv(
            paket_json(
                gruppen=[{"schluessel": "G-1", "name": NAME}],
                posten=[{"schluessel": "P-1", "gruppe": "G-9", "betrag": "1.00"}],
            )
        )
    )
    eingabe = f"{person.anmeldename}\n{PASSWORT}\n"
    assert starte(monkeypatch, eingabe, "--echt", str(paket)) == 1


@pytest.mark.usefixtures("umgebung")
def test_fehlendes_paket_endet_mit_code_2(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    assert starte(monkeypatch, "", str(tmp_path / "gibt-es-nicht.zip")) == 2
