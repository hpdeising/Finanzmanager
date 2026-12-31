# SPDX-License-Identifier: AGPL-3.0-or-later
"""Workflow „Veröffentlichen“ (README „Veröffentlichen“, Entscheidung vom 11.12.2026).

Statisch: Auslöser, Rechte je Job und Reihenfolge der Schritte in
``.github/workflows/veroeffentlichen.yml``. Mit Attrappen für ``git`` und ``gh``: die Abbrüche
der Vorprüfung in ``.github/skripte/vorpruefung.sh``. Der Probelauf auf GitHub baut und prüft
die Images wirklich; hier wird nichts gebaut.
"""

from __future__ import annotations

import re
import shutil
import stat
import subprocess
import tomllib
from dataclasses import dataclass
from pathlib import Path
from typing import Any, cast

import pytest
import yaml

REPO = Path(__file__).resolve().parents[3]
WORKFLOW = REPO / ".github" / "workflows" / "veroeffentlichen.yml"
AKTION = REPO / ".github" / "actions" / "images-pruefen" / "action.yml"
VORPRUEFUNG = REPO / ".github" / "skripte" / "vorpruefung.sh"
VERSIONEN = REPO / "docs" / "versionen"
SYSTEMPFAD = "/usr/local/bin:/usr/bin:/bin"
WERKZEUGE = ("cat", "grep", "sed", "tr")
SHA = "0123456789abcdef0123456789abcdef01234567"
FASSUNG = re.compile(r"v[0-9]+\.[0-9]+\.[0-9]+((a|b|rc)[0-9]+)?")

GIT = """#!/bin/sh
echo "git $*" >> "$PROTOKOLL"
case "$1" in
    fetch) exit 0 ;;
    merge-base) [ "${ATTRAPPE_VORFAHR:-ja}" = ja ] ;;
    *) exit 2 ;;
esac
"""
GH = """#!/bin/sh
echo "gh $*" >> "$PROTOKOLL"
case "$*" in
    *git/ref/tags/*)
        case "${ATTRAPPE_TAG:-fehlt}" in
            da) echo '{"ref":"refs/tags/v0.0.1"}' ;;
            fehlt) echo "gh: Not Found (HTTP 404)" >&2; exit 1 ;;
            *) echo "gh: Server Error (HTTP 500)" >&2; exit 1 ;;
        esac
        ;;
    *actions/workflows/ci.yml/runs*) echo "${ATTRAPPE_CI:-completed success}" ;;
    *) exit 2 ;;
esac
"""


# --- statisch ----------------------------------------------------------------------------------


def _lade(pfad: Path) -> dict[Any, Any]:
    return cast(dict[Any, Any], yaml.safe_load(pfad.read_text(encoding="utf-8")))


@pytest.fixture(scope="module")
def workflow() -> dict[Any, Any]:
    return _lade(WORKFLOW)


def _jobs(workflow: dict[Any, Any]) -> dict[str, dict[str, Any]]:
    return cast(dict[str, dict[str, Any]], workflow["jobs"])


def _schritte(job: dict[str, Any]) -> list[str]:
    return [cast(str, schritt["name"]) for schritt in job["steps"]]


def test_ausloeser(workflow: dict[Any, Any]) -> None:
    # PyYAML liest den Schlüssel „on“ als True.
    ausloeser = cast(dict[str, Any], workflow[True])
    assert set(ausloeser) == {"push", "workflow_dispatch"}
    assert ausloeser["push"] == {"tags": ["v*"]}
    eingabe = ausloeser["workflow_dispatch"]["inputs"]["veroeffentlichen"]
    assert eingabe["type"] == "boolean"
    assert eingabe["default"] is False


def test_rechte(workflow: dict[Any, Any]) -> None:
    """Schreiben und Signieren nur im Job, der Tag, Images und Release ablegt."""
    assert workflow["permissions"] == {"contents": "read"}
    jobs = _jobs(workflow)
    assert set(jobs) == {"vorpruefung", "probelauf", "veroeffentlichen"}
    assert jobs["vorpruefung"]["permissions"] == {"contents": "read", "actions": "read"}
    assert jobs["probelauf"]["permissions"] == {"contents": "read"}
    assert jobs["veroeffentlichen"]["permissions"] == {
        "contents": "write",
        "packages": "write",
        "id-token": "write",
        "attestations": "write",
    }
    schreibend = [name for name, job in jobs.items() if "write" in job["permissions"].values()]
    assert schreibend == ["veroeffentlichen"]


def test_nur_nach_der_vorpruefung(workflow: dict[Any, Any]) -> None:
    jobs = _jobs(workflow)
    assert jobs["probelauf"]["needs"] == "vorpruefung"
    assert jobs["probelauf"]["if"] == "needs.vorpruefung.outputs.ablegen == 'nein'"
    assert jobs["veroeffentlichen"]["needs"] == "vorpruefung"
    assert jobs["veroeffentlichen"]["if"] == "needs.vorpruefung.outputs.ablegen == 'ja'"
    schritt = jobs["vorpruefung"]["steps"][-1]
    assert schritt["run"] == ".github/skripte/vorpruefung.sh"
    assert "inputs.veroeffentlichen" in schritt["env"]["EINGABE_VEROEFFENTLICHEN"]


def test_tag_erst_nach_der_pruefung(workflow: dict[Any, Any]) -> None:
    """Images, Quellarchive und Schwachstellen prüfen, dann Tag, Images, Stücklisten,
    Signaturen, Release."""
    job = _jobs(workflow)["veroeffentlichen"]
    assert _schritte(job) == [
        "Code auschecken",
        "Images bauen und prüfen",
        "Quellarchive laden und prüfen",
        "Auf bekannte Schwachstellen prüfen",
        "Tag setzen",
        "Images ablegen",
        "Stücklisten erzeugen",
        "Backend signieren",
        "Oberfläche signieren",
        "Stücklisten signieren",
        "Release anlegen",
    ]
    tag = job["steps"][4]
    assert tag["if"] == "needs.vorpruefung.outputs.tag_setzen == 'ja'"
    assert 'sha="$GITHUB_SHA"' in tag["run"]
    assert tag["env"]["GH_TOKEN"] == "${{ secrets.GITHUB_TOKEN }}"  # noqa: S105 - kein Geheimnis
    # Kein Schritt hängt mehr am Ereignis: Abgelegt wird, wenn die Vorprüfung es sagt.
    assert all("if" not in schritt for schritt in job["steps"][5:])


def test_probelauf_und_veroeffentlichen_pruefen_dasselbe(workflow: dict[Any, Any]) -> None:
    jobs = _jobs(workflow)
    for name in ("probelauf", "veroeffentlichen"):
        schritt = jobs[name]["steps"][1]
        assert schritt["uses"] == "./.github/actions/images-pruefen"
    aktion = _lade(AKTION)
    assert [s["name"] for s in aktion["runs"]["steps"]] == [
        "Images bauen",
        "Lizenzhinweise in den Images",
        "Im Testbetrieb prüfen",
        "Protokolle bei Fehler",
        "Testbetrieb aufräumen",
    ]


def test_release_text_aus_der_datei(workflow: dict[Any, Any]) -> None:
    release = _jobs(workflow)["veroeffentlichen"]["steps"][-1]["run"]
    assert 'notizen="docs/versionen/$TAG.md"' in release
    assert '--notes-file "$notizen"' in release
    assert "--verify-tag" in release


def test_actions_auf_commits_festgeschrieben(workflow: dict[Any, Any]) -> None:
    for job in _jobs(workflow).values():
        for schritt in job["steps"]:
            uses = schritt.get("uses")
            if uses is None or uses.startswith("./"):
                continue
            assert re.fullmatch(r"[\w.-]+/[\w.-]+@[0-9a-f]{40}", uses), uses


def test_versionstexte_tragen_den_namen_einer_fassung() -> None:
    dateien = sorted(VERSIONEN.glob("*"))
    assert dateien
    for datei in dateien:
        assert datei.suffix == ".md", datei.name
        assert FASSUNG.fullmatch(datei.stem), datei.name


def test_text_der_ersten_vorabversion() -> None:
    text = (VERSIONEN / "v0.1.0a1.md").read_text(encoding="utf-8")
    assert "## Bekannte Einschränkungen" in text
    assert "Vorabversion, nicht für den produktiven Einsatz freigegeben." in text
    assert "Ein Installer für Windows folgt." in text


def test_text_der_zweiten_vorabversion() -> None:
    text = (VERSIONEN / "v0.1.0a2.md").read_text(encoding="utf-8")
    assert "## Änderungen seit v0.1.0a1" in text
    assert (
        "Im Heimnetz-Betrieb standen die Adressen der Geräte im Protokoll der Oberfläche; "
        "behoben. Die alten Protokolle verschwinden mit dem Update."
    ) in text
    assert "Die Namen hochgeladener Dokumente standen in den Protokollen; behoben." in text
    assert "## Bekannte Einschränkungen" in text
    assert "Vorabversion, nicht für den produktiven Einsatz freigegeben." in text
    assert "IPv6" in text
    assert "Docker Desktop" in text
    assert "Ein Installer für Windows folgt." in text


def test_text_der_dritten_vorabversion() -> None:
    """Der Text nennt, was seit v0.1.0a2 neu ist.

    Der Hinweis auf sichern.ps1 in der Warnung der Oberfläche kam schon mit v0.1.0a2 (der Tag
    zeigt auf den Commit von #128); der Text führt ihn nicht als Änderung.
    """
    text = (VERSIONEN / "v0.1.0a3.md").read_text(encoding="utf-8")
    aenderungen = text.split("## Änderungen seit v0.1.0a2", 1)[1].split("## Installation", 1)[0]
    assert "`installer/windows/install.ps1`" in aenderungen
    assert "`installer/windows/update.ps1`" in aenderungen
    assert "Kompaktere Darstellung, die die Breite des Bildschirms nutzt." in aenderungen
    assert "sichern.ps1" not in aenderungen
    assert "finanzmanager-v0.1.0a3.tar.gz" in text
    assert "## Bekannte Einschränkungen" in text
    assert "Vorabversion, nicht für den produktiven Einsatz freigegeben." in text
    assert "Die Erkennung von BitLocker ist auf echter Hardware nicht geprüft." in text
    assert "IPv6" in text


def test_text_der_vierten_vorabversion() -> None:
    """Der Text nennt, was seit v0.1.0a3 neu ist, vor allem mehrere Personen, was beim Update
    von v0.1.0a3 zu tun ist, und die Grenzen der Trennung."""
    text = (VERSIONEN / "v0.1.0a4.md").read_text(encoding="utf-8")
    aenderungen = text.split("## Änderungen seit v0.1.0a3", 1)[1].split(
        "## Update von v0.1.0a3", 1
    )[0]
    for thema in (
        "Mehrere Personen",
        "Einladung",
        "Betriebsarten",
        "Freigaben",
        "Übertragen",
        "Entfernen mit Schlüsselwechsel",
        "Behalten nach einer Wiederherstellung",
        "Sicherungen mit den Schlüsseln aller",
        "Änderungsprotokoll",
    ):
        assert f"- {thema}" in aenderungen, thema
    update = text.split("## Update von v0.1.0a3", 1)[1].split("## Installation", 1)[0]
    assert "neuer Wiederherstellungsschlüssel" in update
    assert "bestätige ihn" in update
    assert "nur noch ältere Sicherungen" in update
    assert "Bewahre ihn auf, bis diese Sicherungen abgelaufen sind." in update
    assert "„einzel“" in update
    assert "finanzmanager-v0.1.0a4.tar.gz" in text
    assert "0.1.0a3.tar.gz" not in text
    grenzen = text.split("## Bekannte Einschränkungen", 1)[1]
    assert "Vorabversion, nicht für den produktiven Einsatz freigegeben." in grenzen
    assert "Die Trennung der Akten leistet nur die Oberfläche." in grenzen
    assert "eine Sicherung öffnen kann, sieht alle Daten des Haushalts" in grenzen
    assert "Entfernen zwei Verwalter gleichzeitig" in grenzen
    assert "Die Erkennung von BitLocker ist auf echter Hardware nicht geprüft." in grenzen
    assert "IPv6" in grenzen


def test_text_der_fuenften_vorabversion() -> None:
    """Der Text nennt, was seit v0.1.0a4 neu ist, vor allem die Verhandlungsakte, Liquidität und
    Übernahme, was beim Update von v0.1.0a4 zu beachten ist, und was lesbar gespeichert bleibt."""
    text = (VERSIONEN / "v0.1.0a5.md").read_text(encoding="utf-8")
    aenderungen = text.split("## Änderungen seit v0.1.0a4", 1)[1].split(
        "## Update von v0.1.0a4", 1
    )[0]
    for thema in (
        "Akte",
        "Gläubiger",
        "Vertreter",
        "Titel",
        "Öffentlich-rechtliche Forderungen",
        "Schriftverkehr und Chronik",
        "Ruhen und Bestreiten",
        "Wiedervorlagen",
        "Stand von Schriftstücken",
        "Vergleich und Erlass",
        "Liquidität",
        "Übernahme aus anderen Programmen",
    ):
        assert f"- {thema}:" in aenderungen, thema
    assert "`uebernehmen.sh`" in aenderungen
    assert "`uebernehmen.ps1`" in aenderungen
    update = text.split("## Update von v0.1.0a4", 1)[1].split("## Installation", 1)[0]
    assert "Docker Engine 25 und Docker Compose 2.24" in update
    assert "v0.1.0a4 läuft wieder" in update
    assert "bei der ersten Anmeldung danach in seine verschlüsselte Notiz" in update
    assert "lesbar in den Sicherungen" in update
    assert "finanzmanager-v0.1.0a5.tar.gz" in text
    assert "0.1.0a4.tar.gz" not in text
    grenzen = text.split("## Bekannte Einschränkungen", 1)[1]
    assert "Vorabversion, nicht für den produktiven Einsatz freigegeben." in grenzen
    assert "Die Trennung der Akten leistet nur die Oberfläche." in grenzen
    assert "Dort nichts Vertrauliches eintragen." in grenzen
    assert "warnt noch nicht 30 Tage vor dem Ende der Verjährung" in grenzen
    assert "Die Übernahme läuft nur im Terminal" in grenzen
    assert "Die Erkennung von BitLocker ist auf echter Hardware nicht geprüft." in grenzen
    assert "IPv6" in grenzen


def test_text_der_sechsten_vorabversion() -> None:
    """Der Text nennt, was seit v0.1.0a5 neu ist, dass das Update dieselben Voraussetzungen hat,
    und die neuen Einschränkungen (Basiszinssatz ab 2027, Sprachmodelle als Vorschau). Die
    Einschränkung zur Warnung vor der Verjährung entfällt."""
    text = (VERSIONEN / "v0.1.0a6.md").read_text(encoding="utf-8")
    aenderungen = text.split("## Änderungen seit v0.1.0a5", 1)[1].split(
        "## Update von v0.1.0a5", 1
    )[0]
    for thema in (
        "Layout „Haushaltsbuch“",
        "Übernahme mit Stand",
        "Festschreibung",
        "Warnung vor dem Ende der Verjährung",
        "Zugang für Sprachmodelle (Vorschau)",
        "Lizenzhinweise",
    ):
        assert f"- {thema}:" in aenderungen, thema
    assert "`haushalt`" in aenderungen
    assert "komprimiert" in aenderungen
    update = text.split("## Update von v0.1.0a5", 1)[1].split("## Installation", 1)[0]
    assert "Docker Engine 25 und Docker Compose 2.24" in update
    assert "`update.sh`" in update
    assert "finanzmanager-v0.1.0a6.tar.gz" in text
    assert "0.1.0a5.tar.gz" not in text
    grenzen = text.split("## Bekannte Einschränkungen", 1)[1]
    assert "Vorabversion, nicht für den produktiven Einsatz freigegeben." in grenzen
    assert "Der Basiszinssatz ab dem 01.01.2027 fehlt noch." in grenzen
    assert "Der Zugang für Sprachmodelle ist eine Vorschau." in grenzen
    assert "Die Trennung der Akten leistet nur die Oberfläche." in grenzen
    assert "Dort nichts Vertrauliches eintragen." in grenzen
    assert "Die Übernahme läuft nur im Terminal" in grenzen
    assert "IPv6" in grenzen
    assert "Verjährung" not in grenzen


def test_text_der_siebten_vorabversion() -> None:
    """Der Text nennt, was seit v0.1.0a6 neu ist, dass ein schon freigeschalteter Zugang für
    Sprachmodelle nach dem Update mehr liest, und dass der Basiszinssatz ab 2027 weiter fehlt.
    Die Einschränkung „nur eine Vorschau“ entfällt."""
    text = (VERSIONEN / "v0.1.0a7.md").read_text(encoding="utf-8")
    aenderungen = text.split("## Änderungen seit v0.1.0a6", 1)[1].split(
        "## Update von v0.1.0a6", 1
    )[0]
    for thema in (
        "Werkzeuge für Sprachmodelle",
        "Vorschläge eines Sprachmodells",
        "Sprachmodelle über SSH",
        "Neue Übersicht",
        "Neue Aktenseite",
        "Kühles Grau statt warmem Papier",
        "Grenzen des Imports",
    ):
        assert f"- {thema}:" in aenderungen, thema
    assert "Seite „Vorschläge“" in aenderungen
    assert "`docs/import/schema.json`" in aenderungen
    update = text.split("## Update von v0.1.0a6", 1)[1].split("## Installation", 1)[0]
    assert "Docker Engine 25 und Docker Compose 2.24" in update
    assert "`update.sh`" in update
    assert "gilt nach dem Update weiter" in update
    assert "17.998 Zeichen" in update
    assert "finanzmanager-v0.1.0a7.tar.gz" in text
    assert "0.1.0a6.tar.gz" not in text
    grenzen = text.split("## Bekannte Einschränkungen", 1)[1]
    assert "Vorabversion, nicht für den produktiven Einsatz freigegeben." in grenzen
    assert "Der Basiszinssatz ab dem 01.01.2027 fehlt noch." in grenzen
    assert "Vorschau" not in grenzen
    assert "Die Trennung der Akten leistet nur die Oberfläche." in grenzen
    assert "Dort nichts Vertrauliches eintragen." in grenzen
    assert "Die Übernahme läuft nur im Terminal" in grenzen
    assert "IPv6" in grenzen


def test_text_der_achten_vorabversion() -> None:
    """Der Text nennt, was seit v0.1.0a7 neu ist, vor allem den Basiszinssatz ab 2027, und dass
    das Update dieselben Voraussetzungen hat. Die Einschränkung zum fehlenden Basiszinssatz
    entfällt."""
    text = (VERSIONEN / "v0.1.0a8.md").read_text(encoding="utf-8")
    aenderungen = text.split("## Änderungen seit v0.1.0a7", 1)[1].split(
        "## Update von v0.1.0a7", 1
    )[0]
    for thema in (
        "Basiszinssatz ab 01.01.2027",
        "Übersicht in zwei Spalten",
        "Einmalcode nur noch bis zur Einrichtung",
        "Sprachmodelle unter Windows",
        "Stückliste und Signatur",
        "Lizenztexte und Quelltexte",
    ):
        assert f"- {thema}:" in aenderungen, thema
    assert "2,02 %" in aenderungen
    assert "30.06.2027" in aenderungen
    update = text.split("## Update von v0.1.0a7", 1)[1].split("## Installation", 1)[0]
    assert "Docker Engine 25 und Docker Compose 2.24" in update
    assert "`update.sh`" in update
    assert "vor dem 1. Januar" in update
    assert "finanzmanager-v0.1.0a8.tar.gz" in text
    assert "0.1.0a7.tar.gz" not in text
    grenzen = text.split("## Bekannte Einschränkungen", 1)[1]
    assert "Vorabversion, nicht für den produktiven Einsatz freigegeben." in grenzen
    assert "Basiszinssatz" not in grenzen
    assert "Die Trennung der Akten leistet nur die Oberfläche." in grenzen
    assert "Dort nichts Vertrauliches eintragen." in grenzen
    assert "Die Übernahme läuft nur im Terminal" in grenzen
    assert "IPv6" in grenzen


def test_text_der_neunten_vorabversion() -> None:
    """Der Text nennt den Chat in der Akte mit seiner Einrichtung ohne Verweis auf die README, den
    geänderten Zugang über MCP gleich am Anfang des Updates, die Migrationen und was am Chat noch
    nicht erprobt ist (E-66)."""
    text = (VERSIONEN / "v0.1.0a9.md").read_text(encoding="utf-8")
    aenderungen, rest = text.split("## Änderungen seit v0.1.0a8", 1)[1].split(
        "## Chat in der Akte einrichten", 1
    )
    for thema in (
        "Chat in der Akte",
        "Sprachmodelle anderer Personen",
        "Texte",
        "Lizenztext zu lxml",
    ):
        assert f"- {thema}:" in aenderungen, thema
    assert "Ein Vorschlag wirkt erst, wenn du ihn übernimmst." in aenderungen
    einrichtung, rest = rest.split("## Update von v0.1.0a8", 1)
    assert "README" not in einrichtung
    for hinweis in (
        "**Diese Daten gehen an den Anbieter:**",
        "Der Anbieter kann dir die Nutzung berechnen.",
        "sind keine Rechtsberatung",
    ):
        assert hinweis in einrichtung, hinweis
    # Die Schritte nennen Schaltflächen und Felder so, wie sie auf der Seite „Zugang“ stehen.
    zugang = (REPO / "frontend" / "src" / "kern" / "ChatZugang.tsx").read_text(encoding="utf-8")
    for beschriftung in (
        "Chat einschalten",
        "Modelle beim Anbieter laden",
        "Modell speichern",
        "Verbindung prüfen",
        "Chat ausschalten und Schlüssel entfernen",
        "Anderer Anbieter oder eigener Rechner",
    ):
        assert f"„{beschriftung}“" in einrichtung, beschriftung
        assert beschriftung in zugang, beschriftung
    update = rest.split("## Installation", 1)[0]
    assert update.lstrip().startswith("> **Zugang für Sprachmodelle (MCP) geändert:** ")
    assert "„Andere dürfen diese Akte mit einem Sprachmodell besprechen“" in update
    assert "Für alle bestehenden Akten ist es aus." in update
    assert "Docker Engine 25 und Docker Compose 2.24" in update
    assert "`update.sh`" in update
    for migration in ("0040", "0041"):
        assert migration in update, migration
        assert list((REPO / "backend" / "migrations" / "versions").glob(f"{migration}_*.py"))
    assert "finanzmanager-v0.1.0a9.tar.gz" in text
    assert "0.1.0a8.tar.gz" not in text
    grenzen = text.split("## Bekannte Einschränkungen", 1)[1]
    assert "Vorabversion, nicht für den produktiven Einsatz freigegeben." in grenzen
    assert "Der Chat liest noch keine PDFs" in grenzen
    assert "nur gegen nachgestellte Anbieter getestet" in grenzen
    assert "Auch Ollama ist noch nicht mit einem echten Modell erprobt." in grenzen
    assert "Die Trennung der Akten leistet nur die Oberfläche." in grenzen
    assert "Dort nichts Vertrauliches eintragen." in grenzen
    assert "Die Übernahme läuft nur im Terminal" in grenzen
    assert "IPv6" in grenzen


def test_text_der_zehnten_vorabversion() -> None:
    """Der Text nennt je Modul, was es kann, wie man anfängt und was es nicht kann, die Weitergabe
    von Daten beim Auslesen, alle Migrationen und was noch nicht geht (E-67 bis E-72)."""
    text = (VERSIONEN / "v0.1.0a10.md").read_text(encoding="utf-8")
    aenderungen, rest = text.split("## Änderungen seit v0.1.0a9", 1)[1].split("## Die Module", 1)
    module, rest = rest.split("## Was beim Auslesen eines Dokuments weitergegeben wird", 1)
    # Je Modul drei Angaben; die Schaltflächen heißen in der Oberfläche genauso.
    schaltflaechen = {
        "Schreiben einlesen": ("verbindlichkeiten", ["Mit Sprachmodell auslesen"]),
        "Konten": ("konten", ["Konto anlegen", "Kontoauszug einlesen", "Zuordnen"]),
        "Liquidität": ("liquiditaet", ["Einnahmen und Ausgaben", "Grundlagen", "Vorschau"]),
        "Eigene Forderungen": ("forderungen", ["Forderung anlegen", "Geld verliehen"]),
        "Depot": ("depot", ["Depot anlegen", "Wertpapiere und Kurse", "Kurse einlesen"]),
    }
    abschnitte = {a.split("\n", 1)[0]: a for a in module.split("\n### ")[1:]}
    assert list(abschnitte) == list(schaltflaechen)
    for name, (ordner, texte) in schaltflaechen.items():
        assert f"- {name}: " in aenderungen, name
        for angabe in ("Was es kann", "Anfangen", "Was es nicht kann"):
            assert f"- **{angabe}:** " in abschnitte[name], (name, angabe)
        dateien = (REPO / "frontend" / "src" / "module" / ordner).glob("*.tsx")
        quelle = "".join(d.read_text(encoding="utf-8") for d in dateien)
        for beschriftung in texte:
            assert f"„{beschriftung}“" in abschnitte[name], beschriftung
            assert beschriftung in quelle, beschriftung
    weitergabe, rest = rest.split("## Update von v0.1.0a9", 1)
    for hinweis in (
        "Der ganze Inhalt des Dokuments geht an den Anbieter",
        "sendet nur den Text",
        "Jedes Dokument gibst du einzeln frei",
        "Die gefundenen Werte können falsch sein.",
    ):
        assert hinweis in weitergabe, hinweis
    update = rest.split("## Installation", 1)[0]
    assert "Docker Engine 25 und Docker Compose 2.24" in update
    assert "`update.sh`" in update
    versionen = (REPO / "backend" / "migrations" / "versions").glob("[0-9]*_*.py")
    # 0050 ist die letzte Migration dieser Fassung; spätere gehören in den Text der nächsten.
    neue = sorted(v.name[:4] for v in versionen if "0041" < v.name[:4] <= "0050")
    assert re.findall(r"(?m)^- (\d{4}): ", update) == neue
    assert "finanzmanager-v0.1.0a10.tar.gz" in text
    assert "0.1.0a9.tar.gz" not in text
    grenzen = text.split("## Bekannte Einschränkungen", 1)[1]
    assert "Vorabversion, nicht für den produktiven Einsatz freigegeben." in grenzen
    assert "nur gegen nachgestellte Anbieter getestet" in grenzen
    assert "**Was noch nicht geht:** Eine Zahlung auf eine eigene Forderung" in grenzen
    assert "Die Trennung der Akten leistet nur die Oberfläche." in grenzen
    assert "Dort nichts Vertrauliches eintragen." in grenzen
    assert "Die Übernahme läuft nur im Terminal" in grenzen
    assert "IPv6" in grenzen


def test_text_der_elften_vorabversion() -> None:
    """Der Text nennt Kursabruf und Vorlage „Revolut“ mit dem, was sie nicht können, die Weitergabe
    von Daten, die Filter der Vorgänge, alle Migrationen und dass der Abruf nur gegen einen
    nachgestellten Anbieter getestet ist (E-73, E-74)."""
    text = (VERSIONEN / "v0.1.0a11.md").read_text(encoding="utf-8")
    aenderungen, rest = text.split("## Änderungen seit v0.1.0a10", 1)[1].split("## Neu im Depot", 1)
    assert "mit Filtern nach Wertpapier, Art und Jahr" in aenderungen
    neues, rest = rest.split("## Was beim Kursabruf weitergegeben wird", 1)
    # Die Schaltflächen heißen in der Oberfläche genauso.
    schaltflaechen = {
        "Kursabruf": [
            "Kurse jetzt abrufen",
            "Ältere Kurse nachladen",
            "Eigene Adresse",
            "Kursabruf einschalten",
            "Kurs testen",
        ],
        "Vorlage „Revolut“": ["CSV einlesen", "Revolut", "Auch für den Kursabruf verwenden"],
    }
    seitdem_umbenannt = {"CSV einlesen": "Datei einlesen"}  # E-79
    dateien = (REPO / "frontend" / "src" / "module" / "depot").glob("*.ts*")
    quelle = "".join(d.read_text(encoding="utf-8") for d in dateien if ".test." not in d.name)
    abschnitte = {a.split("\n", 1)[0]: a for a in neues.split("\n### ")[1:]}
    assert list(abschnitte) == list(schaltflaechen)
    for name, texte in schaltflaechen.items():
        assert f"- {name}: " in aenderungen, name
        for angabe in ("Was es kann", "Anfangen", "Was es nicht kann"):
            assert f"- **{angabe}:** " in abschnitte[name], (name, angabe)
        for beschriftung in texte:
            assert f"„{beschriftung}“" in abschnitte[name], beschriftung
            assert seitdem_umbenannt.get(beschriftung, beschriftung) in quelle, beschriftung
    weitergabe, rest = rest.split("## Update von v0.1.0a10", 1)
    for hinweis in (
        "die ISIN deiner Wertpapiere, den abgefragten Zeitraum und deine IP-Adresse",
        "**Nicht gesendet** werden Stückzahlen, Beträge und Namen.",
        "Es gelten die Bedingungen des Anbieters",
        "„Kursabruf ausschalten“",
    ):
        assert hinweis in weitergabe, hinweis
    update = rest.split("## Installation", 1)[0]
    assert "Docker Engine 25 und Docker Compose 2.24" in update
    assert "`update.sh`" in update
    versionen = (REPO / "backend" / "migrations" / "versions").glob("[0-9]*_*.py")
    # Der Text einer veröffentlichten Fassung bleibt; spätere Migrationen gehören in den nächsten.
    neue = sorted(v.name[:4] for v in versionen if "0050" < v.name[:4] <= "0053")
    assert re.findall(r"(?m)^- (\d{4}): ", update) == neue
    assert "finanzmanager-v0.1.0a11.tar.gz" in text
    assert "0.1.0a10.tar.gz" not in text
    grenzen = text.split("## Bekannte Einschränkungen", 1)[1]
    assert "Vorabversion, nicht für den produktiven Einsatz freigegeben." in grenzen
    assert "Kursabruf ist bisher nur gegen einen nachgestellten Anbieter getestet" in grenzen
    assert "**Was noch nicht geht:** Eine Zahlung auf eine eigene Forderung" in grenzen
    assert "Die Trennung der Akten leistet nur die Oberfläche." in grenzen
    assert "Dort nichts Vertrauliches eintragen." in grenzen
    assert "Die Übernahme läuft nur im Terminal" in grenzen
    assert "IPv6" in grenzen


def test_text_der_zwoelften_vorabversion() -> None:
    """Der Text nennt je Neuerung, was sie kann, wie man anfängt und was sie nicht kann, was die EZB
    erfährt, was vorhandene Installationen wissen müssen und alle Migrationen (E-69, E-71, E-75 bis
    E-79)."""
    text = (VERSIONEN / "v0.1.0a12.md").read_text(encoding="utf-8")
    aenderungen, rest = text.split("## Änderungen seit v0.1.0a11", 1)[1].split(
        "## Die Neuerungen im Einzelnen", 1
    )
    neues, rest = rest.split("## Was beim Laden von Wechselkursen weitergegeben wird", 1)
    # Die Schaltflächen und Felder heißen in der Oberfläche genauso.
    beschriftungen = {
        "Bekannter Kontostand": ["Konto ändern", "Stand aus der Datei übernehmen"],
        "Konten in jeder Währung": [
            "Konto anlegen",
            "Zuordnen",
            "Wechselkurse ansehen und eintragen",
        ],
        "Unterkonten und Vorlage „Revolut“ für Kontoauszüge": [
            "Kontoauszug einlesen",
            "Töpfe",
            "Umschichtung",
        ],
        "Excel-Dateien": ["Kontoauszug einlesen", "Datei einlesen"],
        "Kurse in fremder Währung": ["Kursabruf", "Kurs testen"],
        "Täglich und wöchentlich": ["täglich (Montag bis Freitag)", "wöchentlich"],
    }
    dateien = (REPO / "frontend" / "src").rglob("*.ts*")
    quelle = "".join(d.read_text(encoding="utf-8") for d in dateien if ".test." not in d.name)
    abschnitte = {a.split("\n", 1)[0]: a for a in neues.split("\n### ")[1:]}
    assert list(abschnitte) == list(beschriftungen)
    for name, texte in beschriftungen.items():
        assert f"- {name}: " in aenderungen, name
        for angabe in ("Was es kann", "Anfangen", "Was es nicht kann"):
            assert f"- **{angabe}:** " in abschnitte[name], (name, angabe)
        for beschriftung in texte:
            assert f"„{beschriftung}“" in abschnitte[name], beschriftung
            assert beschriftung in quelle, beschriftung
    weitergabe, rest = rest.split("## Update von v0.1.0a11", 1)
    for hinweis in (
        "**Die EZB erfährt** nur deine IP-Adresse, keine Wertpapiere, keine Konten und keine",
        "Bevor du zugestimmt hast, geht für dich nichts dorthin.",
        "Hast du nur Konten und Wertpapiere in Euro, lädt das Programm keine Wechselkurse.",
    ):
        assert hinweis in weitergabe, hinweis
    update = rest.split("## Installation", 1)[0]
    assert "**Deine Kontostände bleiben beim Update unverändert.**" in update
    assert "**Früher eingelesene Umsätze erkennt das Programm wieder,**" in update
    assert "Docker Engine 25 und Docker Compose 2.24" in update
    assert "`update.sh`" in update
    versionen = (REPO / "backend" / "migrations" / "versions").glob("[0-9]*_*.py")
    # Der Text einer veröffentlichten Fassung bleibt; spätere Migrationen gehören in den nächsten.
    neue = sorted(v.name[:4] for v in versionen if "0053" < v.name[:4] <= "0058")
    assert re.findall(r"(?m)^- (\d{4}): ", update) == neue
    assert "finanzmanager-v0.1.0a12.tar.gz" in text
    assert "0.1.0a11.tar.gz" not in text
    grenzen = text.split("## Bekannte Einschränkungen", 1)[1]
    assert "Vorabversion, nicht für den produktiven Einsatz freigegeben." in grenzen
    assert "Kursabruf ist bisher nur gegen einen nachgestellten Anbieter getestet" in grenzen
    assert "Excel-Dateien" in grenzen
    assert "Feiertage der Börsen kennt das Programm nicht" in grenzen
    assert "**Was noch nicht geht:** Eine Zahlung auf eine eigene Forderung" in grenzen
    assert "Die Trennung der Akten leistet nur die Oberfläche." in grenzen
    assert "Dort nichts Vertrauliches eintragen." in grenzen
    assert "Die Übernahme läuft nur im Terminal" in grenzen
    assert "IPv6" in grenzen


def test_text_der_dreizehnten_vorabversion() -> None:
    """Der Text zu v0.1.0a13: je Neuerung, was sie kann, wie man anfängt und was sie nicht kann, die
    Reihenfolge beim Nachladen älterer Kurse, was vorhandene Installationen wissen müssen und alle
    Migrationen (E-69, E-80 bis E-83)."""
    text = (VERSIONEN / "v0.1.0a13.md").read_text(encoding="utf-8")
    aenderungen, rest = text.split("## Änderungen seit v0.1.0a12", 1)[1].split(
        "## Die Neuerungen im Einzelnen", 1
    )
    neues, rest = rest.split("## Ältere Kurse nachladen: die richtige Reihenfolge", 1)
    reihenfolge, rest = rest.split("## Update von v0.1.0a12", 1)
    update = rest.split("## Installation", 1)[0]
    # Die Schaltflächen und Felder heißen in der Oberfläche genauso.
    beschriftungen = {
        "Eigene Konten vorschlagen": [
            "Vielleicht gehören dir auch diese Konten",
            "Konto anlegen",
            "Vorhandenes Konto wählen",
            "Nur als Umschichtung zählen",
            "Gehört mir nicht",
            "Stand noch nicht bekannt",
            "Eigenen Namen angeben",
        ],
        "Falsches Wertpapier früher erkennen": [
            "Kursabruf",
            "Kurs testen",
            "Trotzdem speichern",
            "Wertpapier ändern",
            "Wechselkurse ansehen und eintragen",
        ],
        "Depot auswerten": [
            "Bestand",
            "Als CSV speichern",
            "Ertrag und Ziele",
            "Ziel festlegen",
            "Grenze festlegen",
        ],
        "Wertverlauf auf der Übersicht": [
            "Vermögen in deinen Depots",
            "6 Monate",
            "1 Jahr",
            "Gesamt",
        ],
        "Große Auszüge schneller einlesen": ["Kontoauszug einlesen"],
    }
    dateien = (REPO / "frontend" / "src").rglob("*.ts*")
    quelle = "".join(d.read_text(encoding="utf-8") for d in dateien if ".test." not in d.name)
    abschnitte = {a.split("\n", 1)[0]: a for a in neues.split("\n### ")[1:]}
    assert list(abschnitte) == list(beschriftungen)
    for name in beschriftungen:
        assert f"- {name}: " in aenderungen, name
        for angabe in ("Was es kann", "Anfangen", "Was es nicht kann"):
            assert f"- **{angabe}:** " in abschnitte[name], (name, angabe)
    schritte = ["Zuordnung ändern", "Kurs testen", "Ältere Kurse nachladen"]
    stellen = [
        *((abschnitte[name], texte) for name, texte in beschriftungen.items()),
        (reihenfolge, [*schritte, "Alle Kurse"]),
        (update, ["Deine Antworten zu eigenen Konten", "Rückgängig machen", *schritte[:2]]),
    ]
    for stelle, texte in stellen:
        for beschriftung in texte:
            assert f"„{beschriftung}“" in stelle, beschriftung
            assert beschriftung in quelle, beschriftung
    # Erst zuordnen, dann prüfen, dann nachladen.
    orte = [reihenfolge.index(f"„{schritt}“") for schritt in schritte]
    assert orte == sorted(orte)
    assert "Geschätzt wird nichts." in reihenfolge
    assert "Das Programm rät dir zu nichts" in abschnitte["Depot auswerten"]
    hinweise, technik = update.split("Das Update läuft wie bisher mit `update.sh`", 1)
    for hinweis in (
        "**Deine Kontostände bleiben unverändert,**",
        "**Prüfe einmal ISIN und Börsenplatz deiner Wertpapiere,**",
        "Hinterlegungsscheinen (ADR)",
        "**Ziel und Grenze sind leer,**",
    ):
        assert hinweis in hinweise, hinweis
    assert "Docker Engine 25 und Docker Compose 2.24" in technik
    versionen = (REPO / "backend" / "migrations" / "versions").glob("[0-9]*_*.py")
    # Der Text einer veröffentlichten Fassung bleibt; spätere Migrationen gehören in den nächsten.
    neue = sorted(v.name[:4] for v in versionen if "0058" < v.name[:4] <= "0062")
    assert re.findall(r"(?m)^- (\d{4}): ", technik) == neue
    assert "finanzmanager-v0.1.0a13.tar.gz" in text
    assert "0.1.0a12.tar.gz" not in text
    grenzen = text.split("## Bekannte Einschränkungen", 1)[1]
    assert "Vorabversion, nicht für den produktiven Einsatz freigegeben." in grenzen
    assert "Kursabruf ist bisher nur gegen einen nachgestellten Anbieter getestet" in grenzen
    assert "Excel-Dateien" in grenzen
    assert "Feiertage der Börsen kennt das Programm nicht" in grenzen
    assert "**Was noch nicht geht:** Eine Zahlung auf eine eigene Forderung" in grenzen
    assert "Die Trennung der Akten leistet nur die Oberfläche." in grenzen
    assert "Dort nichts Vertrauliches eintragen." in grenzen
    assert "Die Übernahme läuft nur im Terminal" in grenzen
    assert "IPv6" in grenzen


def test_text_der_vierzehnten_vorabversion() -> None:
    """Der Text zu v0.1.0a14: eine Sicherheitsfassung, die das Update empfiehlt, die Regel für
    eigene und fremde Images nennt, sagt, was offen bleibt, und ohne neue Migration auskommt
    (Fachkonzept 11.2)."""
    text = (VERSIONEN / "v0.1.0a14.md").read_text(encoding="utf-8")
    einleitung, rest = text.split("## Änderungen seit v0.1.0a13", 1)
    aenderungen, rest = rest.split("## Bekannte Schwachstellen", 1)
    schwachstellen, rest = rest.split("## Ältere Kurse nachladen", 1)
    kurse, rest = rest.split("## Update von v0.1.0a13", 1)
    update, rest = rest.split("## Installation", 1)
    installation, grenzen = rest.split("## Bekannte Einschränkungen", 1)
    assert "Sicherheitsfassung ohne neue Funktionen" in einleitung
    assert "**Wir empfehlen allen das Update.**" in einleitung
    assert "v0.1.0a13 und ältere Fassungen enthalten solche Schwachstellen" in einleitung
    for neuerung in ("nginx 1.31.11", "PostgreSQL 18.7", "ohne den Browser Chromium", "0.168.5"):
        assert neuerung in aenderungen, neuerung
    regel, offen = schwachstellen.split("### Was offen bleibt", 1)
    assert "- **Eigene Images** (Programm und Oberfläche): " in regel
    assert "- **Fremde Images** (PostgreSQL, Gotenberg und Caddy): " in regel
    assert "Jede Woche" in regel
    assert "diese Fassung hat keine" in regel
    assert "haben zwei fremde Images bekannte schwere Schwachstellen" in offen
    # Je Image die Zahl aus dem Probelauf dieser Fassung.
    zahlen = re.findall(r"(?m)^- (.+?)(?: \(.+\))?: (\d+)$", offen)
    assert [name for name, _ in zahlen] == ["Gotenberg", "Caddy", "PostgreSQL", "Eigene Images"]
    # Die Reihenfolge und die Falle bei geänderter Kennung stehen ausführlich im Text zu v0.1.0a13.
    vorher = (VERSIONEN / "v0.1.0a13.md").read_text(encoding="utf-8")
    assert "releases/tag/v0.1.0a13" in kurse
    assert "„Ältere Kurse nachladen: die richtige Reihenfolge“" in kurse
    assert "## Ältere Kurse nachladen: die richtige Reihenfolge" in vorher
    assert "Änderst du nur die Kennung, bleiben die schon abgerufenen Kurse stehen" in kurse
    assert "**Deine Daten, Konten und Einstellungen bleiben unverändert.**" in update
    assert "Es gibt keine neue Migration" in update
    # Die Fassung endet wie v0.1.0a13 bei 0062; spätere Migrationen gehören in den nächsten Text.
    assert not re.search(r"(?m)^- \d{4}: ", update)
    assert "Docker Engine 25 und Docker Compose 2.24" in update
    assert "finanzmanager-v0.1.0a14.tar.gz" in installation
    assert "0.1.0a13" not in installation
    # Seit v0.1.0a13 ist keine Einschränkung weggefallen.
    punkte = vorher.split("## Bekannte Einschränkungen", 1)[1].strip().splitlines()
    assert len(punkte) > 15
    for punkt in punkte:
        assert punkt in grenzen, punkt
    assert (
        "In den Images von Gotenberg und Caddy bleiben bekannte schwere Schwachstellen" in grenzen
    )


def test_text_der_fuenfzehnten_vorabversion() -> None:
    """Der Text zu v0.1.0a15: je Neuerung, was sie kann, wie man anfängt und was sie nicht kann, die
    Reihenfolge bei Geldmarktfonds von Revolut, den Ausweg aus der Falle bei geänderter Kennung, was
    offen bleibt, alle Migrationen und den Rückweg (E-73, E-80, E-81, E-83, E-84)."""
    text = (VERSIONEN / "v0.1.0a15.md").read_text(encoding="utf-8")
    aenderungen, rest = text.split("## Änderungen seit v0.1.0a14", 1)[1].split(
        "## Die Neuerungen im Einzelnen", 1
    )
    neues, rest = rest.split("## Geldmarktfonds von Revolut: die richtige Reihenfolge", 1)
    reihenfolge, rest = rest.split("## Bekannte Schwachstellen", 1)
    schwachstellen, rest = rest.split("## Update von v0.1.0a14", 1)
    update, rest = rest.split("## Installation", 1)
    installation, grenzen = rest.split("## Bekannte Einschränkungen", 1)
    # Die Schaltflächen und Felder heißen in der Oberfläche genauso.
    beschriftungen = {
        "Geldmarktfonds als Konto": [
            "Kontoauszug einlesen",
            "Stimmt",
            "Anderen Stand angeben",
            "Entwicklung",
            "Wechselkurs",
        ],
        "Kurse vom falschen Wertpapier entfernen": [
            "Kursabruf",
            "Entfernen und speichern",
            "Behalten und speichern",
            "Wertpapiere und Kurse",
            "Alle Kurse",
            "Abgerufene Kurse entfernen",
        ],
        "Wertverlauf auf der Seite „Depot“": ["Vermögen in deinen Depots", "Kursabruf", "Bestand"],
    }
    dateien = (REPO / "frontend" / "src").rglob("*.ts*")
    quelle = "".join(d.read_text(encoding="utf-8") for d in dateien if ".test." not in d.name)
    abschnitte = {a.split("\n", 1)[0]: a for a in neues.split("\n### ")[1:]}
    assert list(abschnitte) == list(beschriftungen)
    for name in beschriftungen:
        assert f"- {name}: " in aenderungen, name
        for angabe in ("Was es kann", "Anfangen", "Was es nicht kann"):
            assert f"- **{angabe}:** " in abschnitte[name], (name, angabe)
    antworten = ["Deine Antworten zu eigenen Konten", "Rückgängig machen"]
    stellen = [
        *((abschnitte[name], texte) for name, texte in beschriftungen.items()),
        (reihenfolge, ["Vorhandenes Konto wählen", *antworten]),
        (update, ["Wertpapiere und Kurse", "Alle Kurse", "Abgerufene Kurse entfernen"]),
    ]
    for stelle, texte in stellen:
        for beschriftung in texte:
            assert f"„{beschriftung}“" in stelle, beschriftung
            assert beschriftung in quelle, beschriftung
    # Erst die Fonds, dann die Vorschläge.
    assert reihenfolge.index("Auszüge deiner Geldmarktfonds") < reihenfolge.index("Vorschläge")
    assert "„Umgetauscht in ⟨Währung⟩“" in reihenfolge
    assert "Eine Ausnahme gibt es in dieser Fassung nicht." in schwachstellen
    # Darauf verweisen die Einschränkungen. Je Image die Zahl aus dem Probelauf dieser Fassung.
    offen = schwachstellen.split("### Was offen bleibt", 1)[1]
    assert "oben unter „Was offen bleibt“" in grenzen
    zahlen = re.findall(r"(?m)^- (.+?)(?: \(.+\))?: (\d+)$", offen)
    assert [name for name, _ in zahlen] == ["Gotenberg", "Caddy", "PostgreSQL", "Eigene Images"]
    hinweise, technik = update.split("Das Update läuft wie bisher mit `update.sh`", 1)
    assert "**Deine Kontostände und Depots bleiben unverändert.**" in hinweise
    assert "v0.1.0a13 oder v0.1.0a14" in hinweise
    assert "Docker Engine 25 und Docker Compose 2.24" in technik
    versionen = (REPO / "backend" / "migrations" / "versions").glob("[0-9]*_*.py")
    neue = sorted(v.name[:4] for v in versionen if "0062" < v.name[:4] <= "0063")
    assert re.findall(r"(?m)^- (\d{4}): ", technik) == neue == ["0063"]
    assert "solange es keinen Geldmarktfonds gibt" in technik
    assert "finanzmanager-v0.1.0a15.tar.gz" in installation
    assert "0.1.0a14" not in installation
    # Seit v0.1.0a14 ist nur die Einschränkung zu erfundenen Auszügen genauer gefasst.
    vorher = (VERSIONEN / "v0.1.0a14.md").read_text(encoding="utf-8")
    punkte = vorher.split("## Bekannte Einschränkungen", 1)[1].strip().splitlines()
    geaendert = [punkt for punkt in punkte if punkt not in grenzen]
    assert [punkt.split(",", 1)[0] for punkt in geaendert] == [
        "- Kontoauszüge und Dateien von Depotbanken"
    ]
    assert "Die Tests des Projekts verwenden nur erfundene Kontoauszüge" in grenzen


def test_text_der_sechzehnten_vorabversion() -> None:
    """Die Fassung aus pyproject.toml hat ihren Text: je Neuerung, was sie kann, wie man anfängt und
    was sie nicht kann, was nach dem Update zu prüfen ist, wie man ein doppeltes Konto loswird, was
    offen bleibt, alle Migrationen und den Rückweg. Womit geprüft wurde, sagt er nicht (E-72,
    E-78)."""
    with (REPO / "backend" / "pyproject.toml").open("rb") as datei:
        fassung = tomllib.load(datei)["project"]["version"]
    assert fassung == "0.1.0a16"
    text = (VERSIONEN / f"v{fassung}.md").read_text(encoding="utf-8")
    aenderungen, rest = text.split("## Änderungen seit v0.1.0a15", 1)[1].split(
        "## Die Neuerungen im Einzelnen", 1
    )
    neues, rest = rest.split("## Bekannte Schwachstellen", 1)
    schwachstellen, rest = rest.split("## Update von v0.1.0a15", 1)
    update, rest = rest.split("## Installation", 1)
    installation, grenzen = rest.split("## Bekannte Einschränkungen", 1)
    # Die Schaltflächen und Felder heißen in der Oberfläche genauso.
    beschriftungen = {
        "Töpfe mit unklarem Stand": ["Stand unklar", "Stände angeben", "Noch nicht zugeordnet"],
        "Schon vorhandenes Konto beim Einlesen": [
            "Ja, dorthin einlesen",
            "Nein, neues Konto anlegen",
        ],
        "Ganzes Konto in der Liquidität": [
            "Grundlagen",
            "im Konto enthalten",
            "Startbestand unklar",
        ],
        "Kontenliste": ["Geschlossene Konten"],
    }
    dateien = (REPO / "frontend" / "src").rglob("*.ts*")
    quelle = "".join(d.read_text(encoding="utf-8") for d in dateien if ".test." not in d.name)
    abschnitte = {a.split("\n", 1)[0]: a for a in neues.split("\n### ")[1:]}
    assert list(abschnitte) == list(beschriftungen)
    for name in beschriftungen:
        assert f"- {name}: " in aenderungen, name
        for angabe in ("Was es kann", "Anfangen", "Was es nicht kann"):
            assert f"- **{angabe}:** " in abschnitte[name], (name, angabe)
    hinweise, technik = update.split("Das Update läuft wie bisher mit `update.sh`", 1)
    ablauf = ["Stand unklar", "Grundlagen", "Konto ändern", "Geschlossen am"]
    stellen = [*((abschnitte[name], texte) for name, texte in beschriftungen.items())]
    for stelle, texte in [*stellen, (hinweise, ablauf)]:
        for beschriftung in texte:
            assert f"„{beschriftung}“" in stelle, beschriftung
            assert beschriftung in quelle, beschriftung
    # Geschlossen allein nimmt ein doppeltes Konto nicht aus dem Vermögen.
    assert hinweise.index("setze den Kontostand auf 0,00") < hinweise.index("„Geschlossen am“")
    assert "**Der Startbestand der Liquidität bleibt gleich.**" in hinweise
    # Eine Ausnahme müsste der Text nennen.
    ausnahmen = REPO / ".github" / "skripte" / "schwachstellen-ausnahmen.toml"
    assert "Eine Ausnahme gibt es in dieser Fassung nicht." in schwachstellen
    assert tomllib.loads(ausnahmen.read_text(encoding="utf-8")) == {}
    # Darauf verweisen die Einschränkungen. Je Image die Zahl aus dem Probelauf dieser Fassung.
    offen = schwachstellen.split("### Was offen bleibt", 1)[1]
    assert "oben unter „Was offen bleibt“" in grenzen
    zahlen = re.findall(r"(?m)^- (.+?)(?: \(.+\))?: (\d+)$", offen)
    assert [name for name, _ in zahlen] == ["Gotenberg", "Caddy", "PostgreSQL", "Eigene Images"]
    assert "Docker Engine 25 und Docker Compose 2.24" in technik
    versionen = (REPO / "backend" / "migrations" / "versions").glob("[0-9]*_*.py")
    neue = sorted(v.name[:4] for v in versionen if v.name[:4] > "0063")
    assert re.findall(r"(?m)^- (\d{4}): ", technik) == neue == ["0064"]
    assert "Zurück zu v0.1.0a15 führt der Weg über die Sicherung" in technik
    assert "finanzmanager-v0.1.0a16.tar.gz" in installation
    assert "0.1.0a15" not in installation
    # Womit geprüft wurde, steht nirgends. Nur dafür sind vier Einschränkungen anders gefasst als in
    # v0.1.0a15.
    for wort in ("erfunden", "nachgestellt", "echten Dateien", "echten Auszügen"):
        assert wort not in text, wort
    vorher = (VERSIONEN / "v0.1.0a15.md").read_text(encoding="utf-8")
    punkte = vorher.split("## Bekannte Einschränkungen", 1)[1].strip().splitlines()
    assert [" ".join(punkt.split()[1:4]) for punkt in punkte if punkt not in grenzen] == [
        "Chat und Auslesen",
        "Der Kursabruf ist",
        "Das Laden der",
        "Die Tests des",
    ]
    assert len(grenzen.strip().splitlines()) == len(punkte)


# --- Vorprüfung --------------------------------------------------------------------------------


@dataclass
class Lauf:
    code: int
    fehler: str
    ausgaben: dict[str, str]
    aufrufe: list[str]


@dataclass
class Ordner:
    pfad: Path
    bin: Path
    protokoll: Path
    ausgabe: Path


def _ausfuehrbar(pfad: Path, inhalt: str) -> None:
    pfad.write_text(inhalt, encoding="utf-8")
    pfad.chmod(pfad.stat().st_mode | stat.S_IXUSR)


@pytest.fixture
def ordner(tmp_path: Path) -> Ordner:
    pfad = tmp_path / "repo"
    (pfad / "backend").mkdir(parents=True)
    (pfad / "backend" / "pyproject.toml").write_text(
        '[project]\nname = "finanzmanager"\nversion = "0.2.0rc1"\n', encoding="utf-8"
    )
    bin_ = tmp_path / "bin"
    bin_.mkdir()
    for name in WERKZEUGE:
        quelle = shutil.which(name, path=SYSTEMPFAD)
        assert quelle is not None, name
        (bin_ / name).symlink_to(quelle)
    _ausfuehrbar(bin_ / "git", GIT)
    _ausfuehrbar(bin_ / "gh", GH)
    return Ordner(
        pfad=pfad, bin=bin_, protokoll=tmp_path / "protokoll", ausgabe=tmp_path / "ausgabe"
    )


def pruefe(ordner: Ordner, ereignis: str, **umgebung: str) -> Lauf:
    env = {
        "PATH": str(ordner.bin),
        "PROTOKOLL": str(ordner.protokoll),
        "GITHUB_OUTPUT": str(ordner.ausgabe),
        "GITHUB_EVENT_NAME": ereignis,
        "GITHUB_REF": "refs/heads/main",
        "GITHUB_REF_NAME": "main",
        "GITHUB_SHA": SHA,
        "GITHUB_REPOSITORY": "Beispiel/Finanzmanager",
        "GITHUB_REPOSITORY_OWNER": "Beispiel",
    }
    env.update(umgebung)
    ergebnis = subprocess.run(  # noqa: S603 - Skript aus diesem Repository, feste Argumente
        ["/bin/sh", str(VORPRUEFUNG)],
        capture_output=True,
        text=True,
        env=env,
        cwd=ordner.pfad,
        check=False,
        timeout=30,
    )
    ausgaben: dict[str, str] = {}
    if ordner.ausgabe.exists():
        for zeile in ordner.ausgabe.read_text(encoding="utf-8").splitlines():
            name, _, wert = zeile.partition("=")
            ausgaben[name] = wert
    aufrufe = (
        ordner.protokoll.read_text(encoding="utf-8").splitlines()
        if ordner.protokoll.exists()
        else []
    )
    return Lauf(
        code=ergebnis.returncode, fehler=ergebnis.stderr, ausgaben=ausgaben, aufrufe=aufrufe
    )


def _gh(lauf: Lauf) -> list[str]:
    return [aufruf for aufruf in lauf.aufrufe if aufruf.startswith("gh ")]


def test_probelauf_legt_nichts_ab(ordner: Ordner) -> None:
    lauf = pruefe(ordner, "workflow_dispatch", EINGABE_VEROEFFENTLICHEN="false")
    assert lauf.code == 0, lauf.fehler
    assert lauf.ausgaben == {
        "tag": "v0.2.0rc1",
        "ablegen": "nein",
        "tag_setzen": "nein",
        "backend": "ghcr.io/beispiel/finanzmanager-backend",
        "frontend": "ghcr.io/beispiel/finanzmanager-frontend",
    }
    # Weder Tag noch CI werden abgefragt.
    assert _gh(lauf) == []


def test_probelauf_auch_auf_einem_anderen_zweig(ordner: Ordner) -> None:
    # Ein Stand auf einem Themenzweig liegt noch nicht auf main; geprüft wird er trotzdem.
    lauf = pruefe(
        ordner,
        "workflow_dispatch",
        EINGABE_VEROEFFENTLICHEN="false",
        GITHUB_REF="refs/heads/thema",
        ATTRAPPE_VORFAHR="nein",
    )
    assert lauf.code == 0, lauf.fehler
    assert lauf.ausgaben["ablegen"] == "nein"


def test_veroeffentlichen(ordner: Ordner) -> None:
    lauf = pruefe(ordner, "workflow_dispatch", EINGABE_VEROEFFENTLICHEN="true")
    assert lauf.code == 0, lauf.fehler
    assert lauf.ausgaben["tag"] == "v0.2.0rc1"
    assert lauf.ausgaben["ablegen"] == "ja"
    assert lauf.ausgaben["tag_setzen"] == "ja"
    assert "gh api repos/Beispiel/Finanzmanager/git/ref/tags/v0.2.0rc1" in lauf.aufrufe
    ci = [aufruf for aufruf in _gh(lauf) if "ci.yml/runs" in aufruf]
    assert len(ci) == 1
    assert f"head_sha={SHA}" in ci[0]
    assert "branch=main" in ci[0]
    assert "event=push" in ci[0]


def test_veroeffentlichen_nur_auf_main(ordner: Ordner) -> None:
    lauf = pruefe(
        ordner,
        "workflow_dispatch",
        EINGABE_VEROEFFENTLICHEN="true",
        GITHUB_REF="refs/heads/thema",
    )
    assert lauf.code == 1
    assert "Veröffentlicht wird nur von main, nicht von refs/heads/thema." in lauf.fehler
    assert lauf.ausgaben == {}
    assert _gh(lauf) == []


def test_veroeffentlichen_mit_vorhandenem_tag(ordner: Ordner) -> None:
    lauf = pruefe(ordner, "workflow_dispatch", EINGABE_VEROEFFENTLICHEN="true", ATTRAPPE_TAG="da")
    assert lauf.code == 1
    assert "Den Tag v0.2.0rc1 gibt es schon." in lauf.fehler
    assert lauf.ausgaben == {}


def test_veroeffentlichen_wenn_der_tag_nicht_pruefbar_ist(ordner: Ordner) -> None:
    lauf = pruefe(
        ordner, "workflow_dispatch", EINGABE_VEROEFFENTLICHEN="true", ATTRAPPE_TAG="fehler"
    )
    assert lauf.code == 1
    assert "ließ sich nicht prüfen" in lauf.fehler
    assert "HTTP 500" in lauf.fehler
    assert lauf.ausgaben == {}


@pytest.mark.parametrize(
    ("ci", "meldung"),
    [
        ("in_progress null", "ist nicht grün (in_progress null)"),
        ("completed failure", "ist nicht grün (completed failure)"),
        ("completed cancelled", "ist nicht grün (completed cancelled)"),
        ("null null", "ist die CI nicht gelaufen"),
    ],
)
def test_veroeffentlichen_ohne_gruene_ci(ordner: Ordner, ci: str, meldung: str) -> None:
    lauf = pruefe(ordner, "workflow_dispatch", EINGABE_VEROEFFENTLICHEN="true", ATTRAPPE_CI=ci)
    assert lauf.code == 1
    assert meldung in lauf.fehler
    assert SHA in lauf.fehler
    assert lauf.ausgaben == {}


def test_veroeffentlichen_nur_von_einem_stand_von_main(ordner: Ordner) -> None:
    lauf = pruefe(
        ordner, "workflow_dispatch", EINGABE_VEROEFFENTLICHEN="true", ATTRAPPE_VORFAHR="nein"
    )
    assert lauf.code == 1
    assert f"{SHA} ist kein Stand von main." in lauf.fehler
    assert _gh(lauf) == []


def test_unbekannte_eingabe(ordner: Ordner) -> None:
    lauf = pruefe(ordner, "workflow_dispatch", EINGABE_VEROEFFENTLICHEN="ja")
    assert lauf.code == 1
    assert "true oder false" in lauf.fehler


def test_tag_von_hand(ordner: Ordner) -> None:
    """Der bisherige Weg bleibt: Der Tag existiert schon, die CI muss grün sein."""
    lauf = pruefe(ordner, "push", GITHUB_REF="refs/tags/v0.2.0rc1", GITHUB_REF_NAME="v0.2.0rc1")
    assert lauf.code == 0, lauf.fehler
    assert lauf.ausgaben["tag"] == "v0.2.0rc1"
    assert lauf.ausgaben["ablegen"] == "ja"
    assert lauf.ausgaben["tag_setzen"] == "nein"
    assert not any("git/ref/tags" in aufruf for aufruf in lauf.aufrufe)
    assert any("ci.yml/runs" in aufruf for aufruf in lauf.aufrufe)


def test_tag_von_hand_ohne_gruene_ci(ordner: Ordner) -> None:
    lauf = pruefe(
        ordner,
        "push",
        GITHUB_REF="refs/tags/v0.2.0rc1",
        GITHUB_REF_NAME="v0.2.0rc1",
        ATTRAPPE_CI="completed failure",
    )
    assert lauf.code == 1
    assert "ist nicht grün" in lauf.fehler


@pytest.mark.parametrize(
    ("tag", "meldung"),
    [
        ("v0.2.0", "backend/pyproject.toml nennt 0.2.0rc1, der Tag v0.2.0."),
        ("v0.2", "Tag v0.2 ist keine Fassung"),
        ("version-1", "Tag version-1 ist keine Fassung"),
    ],
)
def test_tag_von_hand_passt_nicht(ordner: Ordner, tag: str, meldung: str) -> None:
    lauf = pruefe(ordner, "push", GITHUB_REF=f"refs/tags/{tag}", GITHUB_REF_NAME=tag)
    assert lauf.code == 1
    assert meldung in lauf.fehler
    assert lauf.ausgaben == {}
