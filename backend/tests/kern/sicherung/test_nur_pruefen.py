# SPDX-License-Identifier: AGPL-3.0-or-later
"""Wiederherstellungsprobe: einspielen und prüfen, nicht umschalten (Fachkonzept 11.1, E-44).

Die Probe läuft, während der Finanzmanager weiterläuft: Sie benutzt nur die Prüfdatenbank und
einen eigenen Ordner in der Ablage, beides räumt sie danach weg. Der laufende Bestand und die
Sitzungen bleiben, wie sie sind. Alle Daten sind erfunden.
"""

import io
import sys
from pathlib import Path

import pytest

from app.kern.sicherung import (
    Bericht,
    GeheimnisFalschError,
    PruefungFehlgeschlagenError,
    stelle_wieder_her,
)
from app.kern.sicherung.__main__ import GEHEIMNIS_FALSCH, main
from tests.anmeldung import PASSWORT
from tests.datenbank import HEAD
from tests.kern.sicherung.instanz import Instanz
from tests.kern.sicherung.test_rundlauf import (
    aendere_bestand,
    datenbanken,
    sichere,
    stand,
    verfaelsche,
)

pytestmark = pytest.mark.usefixtures("pg_bin")

SITZUNGEN = "SELECT token_hash FROM sitzung ORDER BY token_hash"


def pruefe(
    instanz: Instanz, datei: Path, geheimnis: str = PASSWORT, *, nur_schluessel: bool = False
) -> Bericht:
    """Ohne ``neu_verbinden``: Die Anwendung läuft während der Probe weiter."""
    return stelle_wieder_her(
        datei,
        geheimnis,
        admin_url=instanz.admin_url,
        owner_url=instanz.datenbank.owner_url,
        ablage=instanz.ablage,
        nur_pruefen=True,
        nur_schluessel=nur_schluessel,
    )


def ordner_in_der_ablage(instanz: Instanz) -> list[Path]:
    return [p for p in instanz.ablage.iterdir() if p.is_dir()]


def test_probe_laesst_den_bestand_unberuehrt(instanz: Instanz) -> None:
    datei = sichere(instanz)
    aendere_bestand(instanz)
    nachher = stand(instanz)
    sitzungen = instanz.zeilen(SITZUNGEN)
    assert sitzungen

    bericht = pruefe(instanz, datei)

    assert bericht.umgeschaltet is False
    assert bericht.revision == HEAD
    assert bericht.dokumente == 2  # die beiden aus der Instanz, ohne den Nachtrag
    assert bericht.entschluesselt == 2
    # Bestand, Dateien und Sitzungen wie vorher; Prüfdatenbank und Ordner sind weg.
    assert stand(instanz) == nachher
    assert instanz.zeilen(SITZUNGEN) == sitzungen
    assert datenbanken(instanz) == [instanz.datenbank.name]
    assert ordner_in_der_ablage(instanz) == []


def test_wiederherstellen_schaltet_um(instanz: Instanz) -> None:
    datei = sichere(instanz)
    instanz.neu_verbinden()
    bericht = stelle_wieder_her(
        datei,
        PASSWORT,
        admin_url=instanz.admin_url,
        owner_url=instanz.datenbank.owner_url,
        ablage=instanz.ablage,
    )
    instanz.neu_verbinden()
    assert bericht.umgeschaltet is True


def test_probe_mit_falschem_geheimnis(instanz: Instanz) -> None:
    datei = sichere(instanz)
    vorher = stand(instanz)

    with pytest.raises(GeheimnisFalschError):
        pruefe(instanz, datei, "Falsches-Passwort-1")

    assert stand(instanz) == vorher
    assert ordner_in_der_ablage(instanz) == []


def test_gescheiterte_probe_meldet_die_befunde(instanz: Instanz, tmp_path: Path) -> None:
    datei = verfaelsche(sichere(instanz), tmp_path / "kaputt.sicherung", kippe=True)
    aendere_bestand(instanz)
    nachher = stand(instanz)

    with pytest.raises(PruefungFehlgeschlagenError) as fehler:
        pruefe(instanz, datei)

    assert any("entschlüsseln" in befund for befund in fehler.value.befunde)
    assert stand(instanz) == nachher
    assert datenbanken(instanz) == [instanz.datenbank.name]
    assert ordner_in_der_ablage(instanz) == []


def test_befehlszeile_prueft_nur(
    instanz: Instanz, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv(
        "FINANZMANAGER_MIGRATION_DATABASE_URL",
        instanz.datenbank.owner_url.render_as_string(hide_password=False),
    )
    monkeypatch.setenv(
        "FINANZMANAGER_ADMIN_DATABASE_URL", instanz.admin_url.render_as_string(hide_password=False)
    )
    monkeypatch.setenv("FINANZMANAGER_DOKUMENTE", str(instanz.ablage))
    datei = sichere(instanz)
    aendere_bestand(instanz)
    nachher = stand(instanz)
    monkeypatch.setattr(sys, "stdin", io.StringIO(PASSWORT + "\n"))

    assert main(["wiederherstellen", "--nur-pruefen", str(datei)]) == 0

    ausgabe = capsys.readouterr().out
    assert "Probe bestanden" in ausgabe
    assert "nichts ersetzt" in ausgabe
    assert "neu anmelden" not in ausgabe
    assert stand(instanz) == nachher

    monkeypatch.setattr(sys, "stdin", io.StringIO("falsch\n"))
    assert main(["wiederherstellen", "--nur-pruefen", str(datei)]) == GEHEIMNIS_FALSCH
    assert "damalige" in capsys.readouterr().err


def test_probe_nur_mit_dem_wiederherstellungsschluessel(instanz: Instanz) -> None:
    """Der Installer beweist, dass der aufgeschriebene Schlüssel die Sicherung öffnet (11.1).

    Das Passwort öffnet sie auch, beweist aber nichts über den Schlüssel; deshalb zählt es hier
    nicht.
    """
    datei = sichere(instanz)
    vorher = stand(instanz)

    with pytest.raises(GeheimnisFalschError, match="Wiederherstellungsschlüssel"):
        pruefe(instanz, datei, PASSWORT, nur_schluessel=True)
    assert ordner_in_der_ablage(instanz) == []

    schluessel = instanz.wiederherstellungsschluessel.lower().replace("-", " ")
    bericht = pruefe(instanz, datei, schluessel, nur_schluessel=True)
    assert bericht.umgeschaltet is False
    assert stand(instanz) == vorher


def test_befehlszeile_prueft_nur_mit_dem_schluessel(
    instanz: Instanz, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv(
        "FINANZMANAGER_MIGRATION_DATABASE_URL",
        instanz.datenbank.owner_url.render_as_string(hide_password=False),
    )
    monkeypatch.setenv(
        "FINANZMANAGER_ADMIN_DATABASE_URL", instanz.admin_url.render_as_string(hide_password=False)
    )
    monkeypatch.setenv("FINANZMANAGER_DOKUMENTE", str(instanz.ablage))
    datei = sichere(instanz)
    befehl = ["wiederherstellen", "--nur-pruefen", "--nur-schluessel", str(datei)]

    # Falscher Schlüssel: eigener Exit-Code, damit der Installer ihn von anderen Fehlschlägen
    # unterscheidet.
    monkeypatch.setattr(sys, "stdin", io.StringIO(PASSWORT + "\n"))
    assert main(befehl) == GEHEIMNIS_FALSCH == 3
    assert "nicht der Wiederherstellungsschlüssel" in capsys.readouterr().err

    monkeypatch.setattr(sys, "stdin", io.StringIO(instanz.wiederherstellungsschluessel + "\n"))
    assert main(befehl) == 0
    assert "Probe bestanden" in capsys.readouterr().out


def test_befehlszeile_defekte_sicherung_ist_kein_falscher_schluessel(
    instanz: Instanz,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Ein Defekt der Sicherung endet mit Fehler, aber nicht mit dem Code des falschen Schlüssels.

    Sonst schöbe der Installer einen Defekt dem Nutzer und seinem Schlüssel zu.
    """
    monkeypatch.setenv(
        "FINANZMANAGER_MIGRATION_DATABASE_URL",
        instanz.datenbank.owner_url.render_as_string(hide_password=False),
    )
    monkeypatch.setenv(
        "FINANZMANAGER_ADMIN_DATABASE_URL", instanz.admin_url.render_as_string(hide_password=False)
    )
    monkeypatch.setenv("FINANZMANAGER_DOKUMENTE", str(instanz.ablage))
    gekippt = verfaelsche(sichere(instanz), tmp_path / "gekippt.sicherung", kippe=True)
    kaputt = tmp_path / "kaputt.sicherung"
    kaputt.write_bytes(b"keine Sicherung")
    for datei in (gekippt, kaputt):
        monkeypatch.setattr(sys, "stdin", io.StringIO(instanz.wiederherstellungsschluessel + "\n"))
        with pytest.raises(SystemExit) as ende:
            main(["wiederherstellen", "--nur-pruefen", "--nur-schluessel", str(datei)])
        assert ende.value.code not in (0, None, GEHEIMNIS_FALSCH)
        assert "Wiederherstellungsschlüssel" not in str(ende.value.code)
        assert "Wiederherstellungsschlüssel" not in capsys.readouterr().err
