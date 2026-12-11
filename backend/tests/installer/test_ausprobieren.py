# SPDX-License-Identifier: AGPL-3.0-or-later
"""Tests für ``ausprobieren.sh`` und ``sichern.sh`` (README „Ausprobieren“, Fachkonzept 11.1).

Markierung des Sicherungsziels: ``ausprobieren.sh`` legt nur die Vorgabe ``./sicherungen`` an.
Ein selbst gewähltes Ziel, das fehlt, lehnt es vor jeder Änderung ab; ein vorhandenes markiert es
erst nach derselben Prüfung auf ein nicht eingehängtes Laufwerk wie ``install.sh``
(``installer/gemeinsam/sicherungsziel.sh``). ``sichern.sh`` sichert nur in ein Ziel mit
Markierung und legt weder Ziel noch Markierung an. ``ausprobieren.sh`` baut aus dem Quellcode
und bricht deshalb ab, wenn Images einer veröffentlichten Fassung eingetragen sind. Docker,
``findmnt``, ``mount`` und ``uname`` sind Attrappen; Docker und ``findmnt`` protokollieren ihre
Aufrufe. Die PowerShell-Fassungen prüft die CI mit ``pwsh``.
"""

from __future__ import annotations

import re
import shutil
import stat
import subprocess
from dataclasses import dataclass
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[3]
SYSTEMPFAD = "/usr/local/bin:/usr/bin:/bin"
WERKZEUGE = ("cat", "chmod", "dirname", "grep", "head", "mkdir", "od", "sed", "tail", "tr")
MARKIERUNG = "finanzmanager-sicherungsziel.txt"
BILD = "ghcr.io/beispiel/finanzmanager-backend@sha256:" + "a" * 64
OHNE_MARKIERUNG = "Ziel nicht eingehängt oder falsch gewählt"
ZIEL_FEHLT = "Ziel fehlt: Ist die Platte oder das NAS eingehängt?"
GESTARTET = "docker compose up --build --detach --wait"
# Einmalcode der Einrichtung (Fachkonzept 11.2): drei Gruppen zu vier Zeichen ohne 0, 1, I, O.
EINMALCODE = re.compile(r"[A-HJ-NP-Z2-9]{4}-[A-HJ-NP-Z2-9]{4}-[A-HJ-NP-Z2-9]{4}")

DOCKER = """#!/bin/sh
echo "docker $*" >> "$PROTOKOLL"
"""
# Auch auf einem Rechner mit macOS (CI) wähnt sich das Skript unter Linux, wenn nicht anders gesagt.
UNAME = '#!/bin/sh\necho "${ATTRAPPE_UNAME:-Linux}"\n'
FINDMNT = """#!/bin/sh
echo "findmnt $*" >> "$PROTOKOLL"
echo "${ATTRAPPE_EINHAENGEPUNKT:-/}"
"""
MOUNT = """#!/bin/sh
echo "/dev/disk3s1s1 on / (apfs, sealed, local, read-only, journaled)"
nas="//nutzer@nas._smb._tcp.local/fm"
[ -z "${ATTRAPPE_EINGEHAENGT:-}" ] || echo "$nas on $ATTRAPPE_EINGEHAENGT (smbfs, nodev, nosuid)"
"""


@dataclass
class Ordner:
    pfad: Path
    bin: Path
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
    pfad.write_text(inhalt, encoding="utf-8")
    pfad.chmod(pfad.stat().st_mode | stat.S_IXUSR)


@pytest.fixture
def ordner(tmp_path: Path) -> Ordner:
    pfad = tmp_path / "finanzmanager"
    pfad.mkdir()
    for skript in ("ausprobieren.sh", "sichern.sh"):
        shutil.copy2(REPO / skript, pfad / skript)
    gemeinsam = Path("installer") / "gemeinsam"
    (pfad / gemeinsam).mkdir(parents=True)
    for teil in ("sicherungsziel.sh", "einmalcode.sh"):
        shutil.copy2(REPO / gemeinsam / teil, pfad / gemeinsam / teil)
    bin_ = tmp_path / "bin"
    bin_.mkdir()
    for name in WERKZEUGE:
        quelle = shutil.which(name, path=SYSTEMPFAD)
        assert quelle is not None, name
        (bin_ / name).symlink_to(quelle)
    _ausfuehrbar(bin_ / "docker", DOCKER)
    _ausfuehrbar(bin_ / "uname", UNAME)
    _ausfuehrbar(bin_ / "findmnt", FINDMNT)
    _ausfuehrbar(bin_ / "mount", MOUNT)
    return Ordner(pfad=pfad, bin=bin_, protokoll=tmp_path / "protokoll")


def starte(ordner: Ordner, skript: str, **umgebung: str) -> Lauf:
    env = {"PATH": str(ordner.bin), "PROTOKOLL": str(ordner.protokoll)}
    env.update(umgebung)
    ergebnis = subprocess.run(  # noqa: S603 - Skript aus diesem Repository, feste Argumente
        [str(ordner.pfad / skript)],
        capture_output=True,
        text=True,
        env=env,
        cwd=ordner.pfad.parent,
        check=False,
        timeout=30,
    )
    return Lauf(code=ergebnis.returncode, aus=ergebnis.stdout, fehler=ergebnis.stderr)


# --- ausprobieren.sh ---------------------------------------------------------------------------


def test_ausprobieren_legt_ziel_und_markierung_an(ordner: Ordner) -> None:
    lauf = starte(ordner, "ausprobieren.sh")
    assert lauf.code == 0, lauf.fehler
    ziel = ordner.pfad / "sicherungen"
    assert stat.S_IMODE(ziel.stat().st_mode) == 0o700
    assert [p.name for p in ziel.iterdir()] == [MARKIERUNG]
    markierung = (ziel / MARKIERUNG).read_text(encoding="utf-8")
    assert "Ziel der Sicherungen des Finanzmanagers" in markierung
    assert str(ordner.pfad) not in markierung
    assert "docker compose up --build --detach --wait" in ordner.aufrufe()


def test_ausprobieren_nennt_den_port(ordner: Ordner) -> None:
    """Ohne FINANZMANAGER_PORT in der .env gilt 8080, sonst die letzte Angabe."""
    lauf = starte(ordner, "ausprobieren.sh")
    assert "Der Finanzmanager läuft: http://127.0.0.1:8080" in lauf.aus
    with (ordner.pfad / ".env").open("a", encoding="utf-8") as env:
        env.write("FINANZMANAGER_PORT=8090\nFINANZMANAGER_PORT=8091\n")
    lauf = starte(ordner, "ausprobieren.sh")
    assert lauf.code == 0, lauf.fehler
    assert "Der Finanzmanager läuft: http://127.0.0.1:8091" in lauf.aus
    lauf = starte(ordner, "ausprobieren.sh", FINANZMANAGER_PORT="8092")
    assert "Der Finanzmanager läuft: http://127.0.0.1:8092" in lauf.aus


def _einmalcodes(ordner: Ordner) -> list[str]:
    env = (ordner.pfad / ".env").read_text(encoding="utf-8")
    return re.findall(r"^FINANZMANAGER_EINMALCODE=(.*)$", env, flags=re.MULTILINE)


def test_ausprobieren_erzeugt_und_zeigt_den_einmalcode(ordner: Ordner) -> None:
    """Der Code steht in der .env und erscheint nur im Terminal; ein zweiter Start behält ihn."""
    lauf = starte(ordner, "ausprobieren.sh")
    assert lauf.code == 0, lauf.fehler
    codes = _einmalcodes(ordner)
    assert len(codes) == 1
    assert EINMALCODE.fullmatch(codes[0]), codes[0]
    assert f"Einmalcode für die Einrichtung des Haushalts: {codes[0]}\n" in lauf.aus
    assert codes[0] not in lauf.fehler
    assert stat.S_IMODE((ordner.pfad / ".env").stat().st_mode) == 0o600

    lauf = starte(ordner, "ausprobieren.sh")
    assert lauf.code == 0, lauf.fehler
    assert _einmalcodes(ordner) == codes
    assert f"Einmalcode für die Einrichtung des Haushalts: {codes[0]}\n" in lauf.aus


def test_ausprobieren_einmalcode_ist_zufaellig(ordner: Ordner, tmp_path: Path) -> None:
    assert starte(ordner, "ausprobieren.sh").code == 0
    erster = _einmalcodes(ordner)
    (ordner.pfad / ".env").unlink()
    assert starte(ordner, "ausprobieren.sh").code == 0
    assert _einmalcodes(ordner) != erster


def test_ausprobieren_ergaenzt_den_einmalcode_in_einer_aelteren_env(ordner: Ordner) -> None:
    """Eine .env aus der Zeit vor dem Einmalcode bekommt ihn, sonst bleibt sie, wie sie ist."""
    env = f"POSTGRES_PASSWORT={'1' * 48}\nFINANZMANAGER_SICHERUNGSZIEL=./sicherungen\n"
    (ordner.pfad / ".env").write_text(env, encoding="utf-8")
    lauf = starte(ordner, "ausprobieren.sh")
    assert lauf.code == 0, lauf.fehler
    inhalt = (ordner.pfad / ".env").read_text(encoding="utf-8")
    assert inhalt.startswith(env)
    codes = _einmalcodes(ordner)
    assert len(codes) == 1
    assert EINMALCODE.fullmatch(codes[0])
    assert codes[0] in lauf.aus


def test_ausprobieren_einmalcode_aus_der_umgebung(ordner: Ordner) -> None:
    """Wie bei Compose geht die Umgebung der .env vor."""
    lauf = starte(ordner, "ausprobieren.sh", FINANZMANAGER_EINMALCODE="TEST-CODE-2345")
    assert lauf.code == 0, lauf.fehler
    assert "Einmalcode für die Einrichtung des Haushalts: TEST-CODE-2345\n" in lauf.aus
    assert _einmalcodes(ordner) == []


@pytest.mark.parametrize("vorgabe", ["./sicherungen", "sicherungen/"])
def test_ausprobieren_legt_die_vorgabe_aus_der_env_an(ordner: Ordner, vorgabe: str) -> None:
    (ordner.pfad / ".env").write_text(f"FINANZMANAGER_SICHERUNGSZIEL={vorgabe}\n", encoding="utf-8")
    lauf = starte(ordner, "ausprobieren.sh")
    assert lauf.code == 0, lauf.fehler
    assert (ordner.pfad / "sicherungen" / MARKIERUNG).is_file()


def test_ausprobieren_ohne_eigenes_ziel_bricht_vor_jeder_aenderung_ab(
    ordner: Ordner, tmp_path: Path
) -> None:
    """Ein selbst gewähltes Ziel, das fehlt: Platte oder NAS sind wohl nicht eingehängt."""
    ziel = tmp_path / "platte" / "sicherungen"
    lauf = starte(ordner, "ausprobieren.sh", FINANZMANAGER_SICHERUNGSZIEL=str(ziel))
    assert lauf.code == 1
    assert ZIEL_FEHLT in lauf.fehler
    assert f"FINANZMANAGER_SICHERUNGSZIEL={ziel}" in lauf.fehler
    assert ordner.aufrufe() == []
    assert not (ordner.pfad / ".env").exists()
    assert not (tmp_path / "platte").exists()


def test_ausprobieren_ohne_eigenes_ziel_aus_der_env(ordner: Ordner, tmp_path: Path) -> None:
    ziel = tmp_path / "nas" / "finanzmanager"
    env = f"FINANZMANAGER_SICHERUNGSZIEL={ziel}\n"
    (ordner.pfad / ".env").write_text(env, encoding="utf-8")
    lauf = starte(ordner, "ausprobieren.sh")
    assert lauf.code == 1
    assert ZIEL_FEHLT in lauf.fehler
    assert ordner.aufrufe() == []
    assert (ordner.pfad / ".env").read_text(encoding="utf-8") == env
    assert not (tmp_path / "nas").exists()


@pytest.mark.parametrize(
    ("ziel", "einhaengepunkt"),
    [
        ("/mnt/nas/finanzmanager", "/"),
        ("/media/platte/sicherungen", "/"),
        ("/run/media/benutzer/platte/sicherungen", "/run/media/benutzer"),
    ],
)
def test_ausprobieren_nicht_eingehaengter_einhaengepunkt(
    ordner: Ordner, ziel: str, einhaengepunkt: str
) -> None:
    """Dieselbe Prüfung wie install.sh: Unter dem Einhängepunkt ist kein Laufwerk."""
    lauf = starte(
        ordner,
        "ausprobieren.sh",
        FINANZMANAGER_SICHERUNGSZIEL=ziel,
        ATTRAPPE_EINHAENGEPUNKT=einhaengepunkt,
    )
    assert lauf.code == 1
    assert f"Unter {ziel} ist kein Laufwerk eingehängt" in lauf.fehler
    assert "Häng das NAS oder die Platte ein und starte ausprobieren.sh erneut." in lauf.fehler
    assert any(aufruf.startswith("findmnt -n -o TARGET -T") for aufruf in ordner.aufrufe())
    assert not any(aufruf.startswith("docker") for aufruf in ordner.aufrufe())
    assert not (ordner.pfad / ".env").exists()
    assert not (ordner.pfad / "sicherungen").exists()
    assert not Path(ziel).exists()


def test_ausprobieren_eingehaengt_aber_ziel_fehlt(ordner: Ordner) -> None:
    """Das Laufwerk ist da, der Ordner darauf nicht: Auch dann legt ausprobieren nichts an."""
    lauf = starte(
        ordner,
        "ausprobieren.sh",
        FINANZMANAGER_SICHERUNGSZIEL="/mnt/nas/finanzmanager",
        ATTRAPPE_EINHAENGEPUNKT="/mnt/nas",
    )
    assert lauf.code == 1
    assert ZIEL_FEHLT in lauf.fehler
    assert "kein Laufwerk eingehängt" not in lauf.fehler
    assert not (ordner.pfad / ".env").exists()
    assert not Path("/mnt/nas/finanzmanager").exists()


def test_ausprobieren_nicht_eingehaengtes_laufwerk_unter_macos(ordner: Ordner) -> None:
    lauf = starte(
        ordner,
        "ausprobieren.sh",
        FINANZMANAGER_SICHERUNGSZIEL="/Volumes/NAS 2/finanzmanager",
        ATTRAPPE_UNAME="Darwin",
        ATTRAPPE_EINGEHAENGT="/Volumes/NAS",
    )
    assert lauf.code == 1
    assert "Unter /Volumes/NAS 2 ist kein Laufwerk eingehängt" in lauf.fehler
    assert "verbinde das NAS im Finder und starte ausprobieren.sh erneut." in lauf.fehler
    assert ordner.aufrufe() == []
    assert not (ordner.pfad / ".env").exists()
    assert not Path("/Volumes/NAS 2").exists()


def test_ausprobieren_markiert_ein_vorhandenes_ziel(ordner: Ordner, tmp_path: Path) -> None:
    """Bestehender Testbetrieb: Der nächste Start legt die Markierung an."""
    ziel = tmp_path / "platte"
    ziel.mkdir()
    (ziel / "finanzmanager-20261208T033000Z.sicherung").write_bytes(b"alt")
    lauf = starte(ordner, "ausprobieren.sh", FINANZMANAGER_SICHERUNGSZIEL=str(ziel))
    assert lauf.code == 0, lauf.fehler
    assert (ziel / MARKIERUNG).is_file()
    assert (ziel / "finanzmanager-20261208T033000Z.sicherung").read_bytes() == b"alt"


def test_ausprobieren_laesst_eine_vorhandene_markierung(ordner: Ordner, tmp_path: Path) -> None:
    ziel = tmp_path / "platte"
    ziel.mkdir()
    (ziel / MARKIERUNG).write_text("eigener Hinweis\n", encoding="utf-8")
    assert starte(ordner, "ausprobieren.sh", FINANZMANAGER_SICHERUNGSZIEL=str(ziel)).code == 0
    assert (ziel / MARKIERUNG).read_text(encoding="utf-8") == "eigener Hinweis\n"


@pytest.mark.parametrize("variable", ["FINANZMANAGER_BACKEND_BILD", "FINANZMANAGER_FRONTEND_BILD"])
def test_ausprobieren_mit_image_in_der_umgebung_bricht_ab(ordner: Ordner, variable: str) -> None:
    lauf = starte(ordner, "ausprobieren.sh", **{variable: BILD})
    assert lauf.code == 1
    assert variable in lauf.fehler
    assert "install.sh" in lauf.fehler
    assert ordner.aufrufe() == []
    # Abbruch, bevor etwas angelegt ist.
    assert not (ordner.pfad / ".env").exists()
    assert not (ordner.pfad / "sicherungen").exists()


@pytest.mark.parametrize("variable", ["FINANZMANAGER_BACKEND_BILD", "FINANZMANAGER_FRONTEND_BILD"])
def test_ausprobieren_mit_image_in_der_env_bricht_ab(ordner: Ordner, variable: str) -> None:
    env = f"FINANZMANAGER_SICHERUNGSZIEL=./sicherungen\n{variable}={BILD}\n"
    (ordner.pfad / ".env").write_text(env, encoding="utf-8")
    lauf = starte(ordner, "ausprobieren.sh")
    assert lauf.code == 1
    assert variable in lauf.fehler
    assert "installer/linux/install.sh" in lauf.fehler
    assert ordner.aufrufe() == []
    assert (ordner.pfad / ".env").read_text(encoding="utf-8") == env
    assert not (ordner.pfad / "sicherungen").exists()


def test_ausprobieren_mit_geleerten_image_variablen(ordner: Ordner) -> None:
    """install.sh --aus-quellcode leert die Variablen; dann baut auch ausprobieren.sh."""
    (ordner.pfad / ".env").write_text(
        "FINANZMANAGER_SICHERUNGSZIEL=./sicherungen\n"
        f"FINANZMANAGER_BACKEND_BILD={BILD}\n"
        "FINANZMANAGER_BACKEND_BILD=\n"
        "FINANZMANAGER_FRONTEND_BILD=\n",
        encoding="utf-8",
    )
    lauf = starte(ordner, "ausprobieren.sh", FINANZMANAGER_BACKEND_BILD="")
    assert lauf.code == 0, lauf.fehler
    assert "docker compose up --build --detach --wait" in ordner.aufrufe()


def test_ausprobieren_im_heimnetz_betrieb_bricht_ab(ordner: Ordner) -> None:
    """Der Testbetrieb läuft nur an 127.0.0.1; den Heimnetz-Betrieb führt install.sh (E-49)."""
    env = "FINANZMANAGER_SICHERUNGSZIEL=./sicherungen\nCOMPOSE_PROFILES=heimnetz\n"
    (ordner.pfad / ".env").write_text(env, encoding="utf-8")
    lauf = starte(ordner, "ausprobieren.sh")
    assert lauf.code == 1
    assert "COMPOSE_PROFILES=heimnetz" in lauf.fehler
    assert "installer/linux/install.sh" in lauf.fehler
    assert ordner.aufrufe() == []
    assert (ordner.pfad / ".env").read_text(encoding="utf-8") == env


def test_ausprobieren_mit_heimnetz_in_der_umgebung_bricht_ab(ordner: Ordner) -> None:
    lauf = starte(ordner, "ausprobieren.sh", COMPOSE_PROFILES="andere,heimnetz")
    assert lauf.code == 1
    assert "COMPOSE_PROFILES=heimnetz" in lauf.fehler
    assert ordner.aufrufe() == []
    assert not (ordner.pfad / ".env").exists()


def test_ausprobieren_mit_geleertem_profil(ordner: Ordner) -> None:
    """Zurück auf Betriebsart 1 leert install.sh das Profil; dann läuft der Testbetrieb."""
    (ordner.pfad / ".env").write_text(
        "FINANZMANAGER_SICHERUNGSZIEL=./sicherungen\nCOMPOSE_PROFILES=heimnetz\nCOMPOSE_PROFILES=\n",
        encoding="utf-8",
    )
    lauf = starte(ordner, "ausprobieren.sh")
    assert lauf.code == 0, lauf.fehler
    assert "docker compose up --build --detach --wait" in ordner.aufrufe()


# --- sichern.sh --------------------------------------------------------------------------------


def test_sichern_ohne_markierung(ordner: Ordner) -> None:
    (ordner.pfad / "sicherungen").mkdir()
    lauf = starte(ordner, "sichern.sh")
    assert lauf.code == 1
    assert OHNE_MARKIERUNG in lauf.fehler
    assert MARKIERUNG in lauf.fehler
    assert ordner.aufrufe() == []
    assert list((ordner.pfad / "sicherungen").iterdir()) == []


def test_sichern_ohne_ziel_legt_es_nicht_an(ordner: Ordner, tmp_path: Path) -> None:
    ziel = tmp_path / "platte" / "sicherungen"
    lauf = starte(ordner, "sichern.sh", FINANZMANAGER_SICHERUNGSZIEL=str(ziel))
    assert lauf.code == 1
    assert OHNE_MARKIERUNG in lauf.fehler
    assert str(ziel) in lauf.fehler
    assert ordner.aufrufe() == []
    assert not ziel.exists()


def test_sichern_mit_markierung(ordner: Ordner) -> None:
    ziel = ordner.pfad / "sicherungen"
    ziel.mkdir()
    (ziel / MARKIERUNG).write_text("", encoding="utf-8")
    lauf = starte(ordner, "sichern.sh")
    assert lauf.code == 0, lauf.fehler
    assert ordner.aufrufe() == [
        "docker compose run --rm -T werkzeug python -m app.kern.sicherung sichern"
    ]
