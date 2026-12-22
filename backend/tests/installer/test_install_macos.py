# SPDX-License-Identifier: AGPL-3.0-or-later
"""Tests für ``installer/macos/install.sh`` (Fachkonzept Kap. 11.2).

Den gemeinsamen Teil (``installer/gemeinsam/installieren.sh``) prüfen die Tests für Linux
ausführlich; hier geht es um das, was nur macOS betrifft: Docker Desktop oder OrbStack finden
und sonst den Download anbieten, Laufwerke unter ``/Volumes`` und FileVault. Docker, ``mount``,
``df``, ``diskutil``, ``open`` und ``uname`` sind Attrappen, die ihre Aufrufe protokollieren.
"""

from __future__ import annotations

import shutil
import stat
import subprocess
from dataclasses import dataclass
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[3]
SKRIPT = REPO / "installer" / "macos" / "install.sh"
GEMEINSAM = REPO / "installer" / "gemeinsam" / "installieren.sh"
SICHERUNGSZIEL = REPO / "installer" / "gemeinsam" / "sicherungsziel.sh"
EINMALCODE_SKRIPT = REPO / "installer" / "gemeinsam" / "einmalcode.sh"
SYSTEMPFAD = "/usr/local/bin:/usr/bin:/bin"
WERKZEUGE = (
    "awk",
    "cat",
    "chmod",
    "dirname",
    "grep",
    "head",
    "mv",
    "od",
    "rm",
    "sed",
    "tail",
    "tr",
)
DOCKER_DESKTOP = "https://docs.docker.com/desktop/setup/install/mac-install/"
ORBSTACK = "https://orbstack.dev/download"

DOCKER = """#!/bin/sh
echo "docker $*" >> "$PROTOKOLL"
case "$1 $2" in
    "compose version")
        [ "${ATTRAPPE_COMPOSE:-ja}" = ja ] || exit 1
        echo "${ATTRAPPE_COMPOSE_FASSUNG-2.31.0-desktop.2}"
        ;;
    "version --format") echo "${ATTRAPPE_ENGINE-27.4.0}" ;;
    "compose exec") echo "${ATTRAPPE_EINGERICHTET-False}" ;;
    "info --format")
        [ "${ATTRAPPE_INFO:-ok}" = ok ] || exit 1
        echo "${ATTRAPPE_SYSTEM:-Docker Desktop}"
        ;;
esac
"""
UNAME = '#!/bin/sh\necho "${ATTRAPPE_UNAME:-Darwin}"\n'
OPEN = '#!/bin/sh\necho "open $*" >> "$PROTOKOLL"\n'
MOUNT = """#!/bin/sh
echo "/dev/disk3s1s1 on / (apfs, sealed, local, read-only, journaled)"
nas="//nutzer@nas._smb._tcp.local/fm"
[ -z "${ATTRAPPE_EINGEHAENGT:-}" ] || echo "$nas on $ATTRAPPE_EINGEHAENGT (smbfs, nodev, nosuid)"
"""
DF = """#!/bin/sh
echo "Filesystem 512-blocks Used Available Capacity  Mounted on"
punkt="${ATTRAPPE_EINHAENGEPUNKT:-/System/Volumes/Data}"
echo "/dev/disk3s5 965595304 431602512 495346656    47%    $punkt"
"""
# Unter /Volumes legt der Test nichts an, auch nicht als root auf einem Rechner ohne /Volumes.
MKDIR = """#!/bin/sh
case "$*" in
    *"/Volumes/"*) echo "mkdir $*" >> "$PROTOKOLL"; exit 1 ;;
esac
exec {mkdir} "$@"
"""
DISKUTIL = """#!/bin/sh
echo "diskutil $*" >> "$PROTOKOLL"
[ "${ATTRAPPE_DISKUTIL:-ok}" = ok ] || exit 1
echo "   Device Identifier:         disk3s5"
echo "   Mount Point:               $2"
[ -z "${ATTRAPPE_FILEVAULT:-}" ] || echo "   FileVault:                 $ATTRAPPE_FILEVAULT"
[ -z "${ATTRAPPE_ENCRYPTED:-}" ] || echo "   Encrypted:                 $ATTRAPPE_ENCRYPTED"
true
"""


@dataclass
class Installation:
    ordner: Path
    bin: Path
    home: Path
    protokoll: Path

    def aufrufe(self) -> list[str]:
        if not self.protokoll.exists():
            return []
        return self.protokoll.read_text(encoding="utf-8").splitlines()


@dataclass
class Lauf:
    code: int
    aus: str
    fehler: str


def _ausfuehrbar(pfad: Path, inhalt: str) -> None:
    pfad.parent.mkdir(parents=True, exist_ok=True)
    pfad.write_text(inhalt, encoding="utf-8")
    pfad.chmod(pfad.stat().st_mode | stat.S_IXUSR)


@pytest.fixture
def inst(tmp_path: Path) -> Installation:
    ordner = tmp_path / "finanzmanager"
    (ordner / "installer" / "macos").mkdir(parents=True)
    (ordner / "installer" / "gemeinsam").mkdir()
    shutil.copy2(SKRIPT, ordner / "installer" / "macos" / "install.sh")
    shutil.copy2(GEMEINSAM, ordner / "installer" / "gemeinsam" / "installieren.sh")
    shutil.copy2(SICHERUNGSZIEL, ordner / "installer" / "gemeinsam" / "sicherungsziel.sh")
    shutil.copy2(EINMALCODE_SKRIPT, ordner / "installer" / "gemeinsam" / "einmalcode.sh")
    (ordner / "docker-compose.yml").write_text("services: {}\n", encoding="utf-8")
    bin_ = tmp_path / "bin"
    bin_.mkdir()
    for name in WERKZEUGE:
        quelle = shutil.which(name, path=SYSTEMPFAD)
        assert quelle is not None, name
        (bin_ / name).symlink_to(quelle)
    mkdir = shutil.which("mkdir", path=SYSTEMPFAD)
    assert mkdir is not None
    _ausfuehrbar(bin_ / "mkdir", MKDIR.replace("{mkdir}", mkdir))
    _ausfuehrbar(bin_ / "uname", UNAME)
    _ausfuehrbar(bin_ / "docker", DOCKER)
    _ausfuehrbar(bin_ / "open", OPEN)
    _ausfuehrbar(bin_ / "mount", MOUNT)
    _ausfuehrbar(bin_ / "df", DF)
    _ausfuehrbar(bin_ / "diskutil", DISKUTIL)
    home = tmp_path / "home"
    home.mkdir()
    return Installation(ordner=ordner, bin=bin_, home=home, protokoll=tmp_path / "protokoll")


def starte(inst: Installation, *args: str, eingabe: str = "", **umgebung: str) -> Lauf:
    env = {"PATH": str(inst.bin), "HOME": str(inst.home), "PROTOKOLL": str(inst.protokoll)}
    env.update(umgebung)
    ergebnis = subprocess.run(  # noqa: S603 - Skript aus diesem Repository, feste Argumente
        [str(inst.ordner / "installer" / "macos" / "install.sh"), *args],
        input=eingabe,
        capture_output=True,
        text=True,
        env=env,
        cwd=inst.home,
        check=False,
        timeout=30,
    )
    return Lauf(code=ergebnis.returncode, aus=ergebnis.stdout, fehler=ergebnis.stderr)


@pytest.mark.parametrize(("antwort", "gezeigt"), [("True", False), ("False", True), ("", True)])
def test_einmalcode_nur_bis_zur_einrichtung(
    inst: Installation, antwort: str, gezeigt: bool
) -> None:
    lauf = starte(inst, "--ohne-rueckfragen", ATTRAPPE_EINGERICHTET=antwort)
    assert lauf.code == 0, lauf.fehler
    assert ("Einmalcode für die Einrichtung des Haushalts: " in lauf.aus) is gezeigt
    assert ("Dort legst du den Haushalt" in lauf.aus) is gezeigt
    assert ("nur für die Ersteinrichtung" in lauf.aus) is (antwort == "")


def test_installation(inst: Installation) -> None:
    lauf = starte(inst, "--ohne-rueckfragen")
    assert lauf.code == 0, lauf.fehler
    assert "Docker (Docker Desktop) und Compose sind da." in lauf.aus
    assert "Der Finanzmanager läuft: http://127.0.0.1:8080" in lauf.aus
    assert "Einmalcode für die Einrichtung des Haushalts: " in lauf.aus
    assert "„Beim Anmelden starten“" in lauf.aus
    env = (inst.ordner / ".env").read_text(encoding="utf-8")
    assert env.startswith("# Erzeugt von installer/macos/install.sh.")
    assert "FINANZMANAGER_SICHERUNGSZIEL=./sicherungen" in env
    assert "docker compose up --build --detach --wait" in inst.aufrufe()
    # Markierung des Sicherungsziels (Fachkonzept 11.1), wie unter Linux.
    assert (inst.ordner / "sicherungen" / "finanzmanager-sicherungsziel.txt").is_file()


def test_hilfe_nennt_das_skript(inst: Installation) -> None:
    lauf = starte(inst, "--help")
    assert lauf.code == 0
    assert lauf.aus.startswith("Aufruf: installer/macos/install.sh ")


def test_nicht_unter_macos(inst: Installation) -> None:
    lauf = starte(inst, "--ohne-rueckfragen", ATTRAPPE_UNAME="Linux")
    assert lauf.code == 1
    assert "ist für macOS" in lauf.fehler
    assert not (inst.ordner / ".env").exists()


@pytest.mark.parametrize(
    ("ort", "system"),
    [(".docker/bin", "Docker Desktop"), (".orbstack/bin", "OrbStack")],
)
def test_findet_docker_ausserhalb_des_path(inst: Installation, ort: str, system: str) -> None:
    (inst.bin / "docker").rename(inst.home / "docker")
    _ausfuehrbar(inst.home / ort / "docker", (inst.home / "docker").read_text(encoding="utf-8"))
    lauf = starte(inst, "--ohne-rueckfragen", ATTRAPPE_SYSTEM=system)
    assert lauf.code == 0, lauf.fehler
    assert f"Docker ({system}) und Compose sind da." in lauf.aus


@pytest.mark.parametrize(
    ("eingabe", "geoeffnet"),
    [("1\n", DOCKER_DESKTOP), ("2\n", ORBSTACK), ("\n", None), ("", None)],
)
def test_ohne_docker_wird_der_download_angeboten(
    inst: Installation, eingabe: str, geoeffnet: str | None
) -> None:
    (inst.bin / "docker").unlink()
    lauf = starte(inst, eingabe=eingabe)
    assert lauf.code == 1
    assert f"Docker Desktop: {DOCKER_DESKTOP}" in lauf.fehler
    assert f"OrbStack:       {ORBSTACK}" in lauf.fehler
    assert "Downloadseite öffnen?" in lauf.fehler
    assert "install.sh erneut aufrufen" in lauf.fehler
    assert inst.aufrufe() == ([f"open {geoeffnet}"] if geoeffnet else [])
    assert not (inst.ordner / ".env").exists()


def test_ohne_rueckfragen_wird_nichts_geoeffnet(inst: Installation) -> None:
    (inst.bin / "docker").unlink()
    lauf = starte(inst, "--ohne-rueckfragen", eingabe="1\n")
    assert lauf.code == 1
    assert "Downloadseite öffnen?" not in lauf.fehler
    assert inst.aufrufe() == []


def test_ohne_compose(inst: Installation) -> None:
    lauf = starte(inst, "--ohne-rueckfragen", ATTRAPPE_COMPOSE="nein")
    assert lauf.code == 1
    assert "Docker Compose fehlt" in lauf.fehler
    assert not (inst.ordner / ".env").exists()


def test_zu_altes_docker_desktop(inst: Installation) -> None:
    lauf = starte(
        inst,
        "--ohne-rueckfragen",
        ATTRAPPE_ENGINE="24.0.6",
        ATTRAPPE_COMPOSE_FASSUNG="2.22.0-desktop.2",
    )
    assert lauf.code == 1
    assert (
        "Docker ist zu alt: Docker Engine 24.0.6, Docker Compose 2.22.0-desktop.2. "
        "Nötig sind Docker Engine 25 und Docker Compose 2.24 oder neuer."
    ) in lauf.fehler
    assert "Docker Desktop oder OrbStack auf die aktuelle Fassung aktualisieren" in lauf.fehler
    assert not (inst.ordner / ".env").exists()


def test_docker_laeuft_nicht(inst: Installation) -> None:
    lauf = starte(inst, "--ohne-rueckfragen", ATTRAPPE_INFO="fehler")
    assert lauf.code == 1
    assert "Docker Desktop oder OrbStack starten" in lauf.fehler
    assert not (inst.ordner / ".env").exists()


def test_laufwerk_unter_volumes_nicht_eingehaengt(inst: Installation) -> None:
    lauf = starte(inst, "--ohne-rueckfragen", "--ziel", "/Volumes/NAS/finanzmanager")
    assert lauf.code == 1
    assert "Unter /Volumes/NAS ist kein Laufwerk eingehängt" in lauf.fehler
    assert "verbinde das NAS im Finder und starte installer/macos/install.sh erneut." in lauf.fehler
    assert not [a for a in inst.aufrufe() if a.startswith("docker compose up")]


def test_laufwerk_unter_volumes_eingehaengt(inst: Installation) -> None:
    lauf = starte(
        inst,
        "--ohne-rueckfragen",
        "--ziel",
        "/Volumes/NAS/finanzmanager",
        ATTRAPPE_EINGEHAENGT="/Volumes/NAS",
    )
    # Die Prüfung lässt das Ziel durch; anlegen verweigert die Attrappe von mkdir.
    assert "kein Laufwerk eingehängt" not in lauf.fehler
    assert "Der Ordner /Volumes/NAS/finanzmanager lässt sich nicht anlegen." in lauf.fehler
    assert "mkdir -p /Volumes/NAS/finanzmanager" in inst.aufrufe()


def test_anderer_name_mit_gleichem_anfang_gilt_nicht(inst: Installation) -> None:
    lauf = starte(
        inst,
        "--ohne-rueckfragen",
        "--ziel",
        "/Volumes/NAS 2/finanzmanager",
        ATTRAPPE_EINGEHAENGT="/Volumes/NAS",
    )
    assert "Unter /Volumes/NAS 2 ist kein Laufwerk eingehängt" in lauf.fehler


@pytest.mark.parametrize(
    ("umgebung", "erwartet"),
    [
        (
            {"ATTRAPPE_FILEVAULT": "Yes"},
            "Datenbank und .env liegen auf verschlüsselten Laufwerken.",
        ),
        ({"ATTRAPPE_FILEVAULT": "Yes", "ATTRAPPE_ENCRYPTED": "No"}, "verschlüsselten Laufwerken"),
        ({"ATTRAPPE_ENCRYPTED": "Yes"}, "verschlüsselten Laufwerken"),
        ({"ATTRAPPE_FILEVAULT": "No"}, "WARNUNG: Nicht verschlüsselt:"),
        ({}, "HINWEIS: Ob diese Ordner verschlüsselt liegen, ließ sich nicht feststellen:"),
        ({"ATTRAPPE_DISKUTIL": "fehler"}, "ließ sich nicht feststellen"),
    ],
)
def test_filevault(inst: Installation, umgebung: dict[str, str], erwartet: str) -> None:
    lauf = starte(inst, "--ohne-rueckfragen", **umgebung)
    assert lauf.code == 0, lauf.fehler
    assert erwartet in lauf.aus
    if "WARNUNG" in erwartet:
        assert f"Nicht verschlüsselt: {inst.home}/Library {inst.ordner}" in lauf.aus
        assert "Empfohlen ist FileVault: Systemeinstellungen" in lauf.aus


def test_einhaengepunkt_mit_leerzeichen(inst: Installation) -> None:
    lauf = starte(
        inst,
        "--ohne-rueckfragen",
        ATTRAPPE_EINHAENGEPUNKT="/Volumes/Meine Platte",
        ATTRAPPE_FILEVAULT="Yes",
    )
    assert lauf.code == 0, lauf.fehler
    assert "diskutil info /Volumes/Meine Platte" in inst.aufrufe()
