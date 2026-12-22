# SPDX-License-Identifier: AGPL-3.0-or-later
"""Tests für ``installer/linux/install.sh`` (Fachkonzept Kap. 11.2).

Das Skript läuft in einer Kopie des Installationsordners mit einem PATH, der nur die nötigen
Werkzeuge kennt. Docker, findmnt, lsblk und systemctl sind Attrappen: Sie schreiben ihre Aufrufe
in ein Protokoll und antworten, wie die Umgebungsvariablen ``ATTRAPPE_*`` es vorgeben.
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
SKRIPT = REPO / "installer" / "linux" / "install.sh"
GEMEINSAM = REPO / "installer" / "gemeinsam" / "installieren.sh"
SICHERUNGSZIEL = REPO / "installer" / "gemeinsam" / "sicherungsziel.sh"
EINMALCODE_SKRIPT = REPO / "installer" / "gemeinsam" / "einmalcode.sh"
VOR_UPDATE_SKRIPT = REPO / "installer" / "gemeinsam" / "vor-update.sh"
VOR_UPDATE = "finanzmanager-vor-update.txt"
# Aus den Systemordnern, nicht aus dem PATH der Testumgebung, der eigene Hüllen enthalten kann.
SYSTEMPFAD = "/usr/local/bin:/usr/bin:/bin"
WERKZEUGE = (
    "awk",
    "cat",
    "chmod",
    "dirname",
    "grep",
    "head",
    "mkdir",
    "mv",
    "od",
    "rm",
    "sed",
    "tail",
    "tr",
)

DOCKER = """#!/bin/sh
ziel="${FINANZMANAGER_SICHERUNGSZIEL-}"
uhrzeit="${FINANZMANAGER_SICHERUNG_UHRZEIT-}"
echo "docker $* | ZIEL=$ziel UHRZEIT=$uhrzeit" >> "$PROTOKOLL"
backend="${FINANZMANAGER_BACKEND_BILD-}"
frontend="${FINANZMANAGER_FRONTEND_BILD-}"
case "$1" in
    compose)
        case "$2" in
            version)
                [ "${ATTRAPPE_COMPOSE:-ja}" = ja ] || exit 1
                if [ "${3-}" = --short ]; then
                    echo "${ATTRAPPE_COMPOSE_FASSUNG-2.30.0}"
                else
                    echo "Docker Compose version v${ATTRAPPE_COMPOSE_FASSUNG-2.30.0}"
                fi
                ;;
            pull)
                echo "bilder $backend $frontend" >> "$PROTOKOLL"
                [ "${ATTRAPPE_PULL:-ok}" = ok ] || exit 1
                ;;
            up)
                echo "bilder $backend $frontend" >> "$PROTOKOLL"
                [ "${ATTRAPPE_UP:-ok}" = ok ] || exit 1
                ;;
            exec)
                # Wie das echte „exec -T“ liest es die Standardeingabe leer.
                cat > /dev/null
                case "$*" in
                    *"/api/sitzung"*'["eingerichtet"]'*) ;;
                    *) exit 2 ;;
                esac
                [ "${ATTRAPPE_EINGERICHTET-False}" != kaputt ] || exit 1
                echo "${ATTRAPPE_EINGERICHTET-False}"
                ;;
        esac
        ;;
    version) echo "${ATTRAPPE_ENGINE-27.3.1}" ;;
    info)
        case "${ATTRAPPE_INFO:-ok}" in
            ok)
                echo "WARNING: No swap limit support" >&2
                [ "${2-}" = --format ] && echo /var/lib/docker
                ;;
            verweigert)
                echo "permission denied while trying to connect to the Docker daemon socket" >&2
                exit 1
                ;;
            *)
                echo "Cannot connect to the Docker daemon at unix:///var/run/docker.sock." >&2
                exit 1
                ;;
        esac
        ;;
esac
"""

FINDMNT = """#!/bin/sh
echo "findmnt $*" >> "$PROTOKOLL"
case "$3" in
    TARGET) echo "${ATTRAPPE_EINHAENGEPUNKT:-/}" ;;
    SOURCE) echo "${ATTRAPPE_QUELLE:-/dev/sda1}" ;;
esac
"""

LSBLK = """#!/bin/sh
echo "lsblk $*" >> "$PROTOKOLL"
printf '%b\\n' "${ATTRAPPE_TYPEN:-part\\ndisk}"
"""

SYSTEMCTL = """#!/bin/sh
echo "systemctl $*" >> "$PROTOKOLL"
echo "${ATTRAPPE_SYSTEMCTL:-enabled}"
"""

ALLES_VERSCHLUESSELT = "Datenbank und .env liegen auf verschlüsselten Laufwerken."
NICHT_FESTSTELLBAR = "HINWEIS: Ob diese Ordner verschlüsselt liegen, ließ sich nicht feststellen"
BACKEND_BILD = "ghcr.io/beispiel/finanzmanager-backend@sha256:" + "a" * 64
FRONTEND_BILD = "ghcr.io/beispiel/finanzmanager-frontend@sha256:" + "b" * 64
QUELLCODE_URL = "https://github.com/beispiel/Finanzmanager/tree/v0.1.0"
BILDER_ENV = f"""# Images der Fassung v0.1.0 mit festem Digest; erzeugt beim Veröffentlichen.
FINANZMANAGER_VERSION=v0.1.0
FINANZMANAGER_BACKEND_BILD={BACKEND_BILD}
FINANZMANAGER_FRONTEND_BILD={FRONTEND_BILD}
FINANZMANAGER_QUELLCODE_URL={QUELLCODE_URL}
"""
PASSWOERTER = ("POSTGRES_PASSWORT", "FINANZMANAGER_OWNER_PASSWORT", "FINANZMANAGER_APP_PASSWORT")
# Markierung des Sicherungsziels (Fachkonzept 11.1); derselbe Name wie in app.kern.sicherung.
MARKIERUNG = "finanzmanager-sicherungsziel.txt"
# Einmalcode der Einrichtung (Fachkonzept 11.2): drei Gruppen zu vier Zeichen ohne 0, 1, I, O.
EINMALCODE = re.compile(r"[A-HJ-NP-Z2-9]{4}-[A-HJ-NP-Z2-9]{4}-[A-HJ-NP-Z2-9]{4}")
CODE = "MNPQ-RSTU-VWXY"
EINRICHTUNGSHINWEIS = "Dort legst du den Haushalt und deinen Zugang an."
NUR_ERSTEINRICHTUNG = "Der Einmalcode gilt\nnur für die Ersteinrichtung"


@dataclass
class Installation:
    """Kopie des Installationsordners mit eigenem PATH und Protokoll der Attrappen."""

    ordner: Path
    bin: Path
    home: Path
    protokoll: Path

    @property
    def env_datei(self) -> Path:
        return self.ordner / ".env"

    def env_werte(self) -> dict[str, list[str]]:
        werte: dict[str, list[str]] = {}
        for zeile in self.env_datei.read_text(encoding="utf-8").splitlines():
            if zeile and not zeile.startswith("#"):
                name, _, wert = zeile.partition("=")
                werte.setdefault(name, []).append(wert)
        return werte

    def kommentare(self) -> list[str]:
        zeilen = self.env_datei.read_text(encoding="utf-8").splitlines()
        return [z for z in zeilen if z.startswith("#")]

    def aufrufe(self) -> list[str]:
        if not self.protokoll.exists():
            return []
        return self.protokoll.read_text(encoding="utf-8").splitlines()

    def gestartet(self) -> list[str]:
        return [a for a in self.aufrufe() if a.startswith("docker compose up ")]


@dataclass
class Lauf:
    code: int
    aus: str
    fehler: str


def _ausfuehrbar(pfad: Path, inhalt: str) -> None:
    pfad.write_text(inhalt, encoding="utf-8")
    pfad.chmod(pfad.stat().st_mode | stat.S_IXUSR)


@pytest.fixture
def inst(tmp_path: Path) -> Installation:
    return baue_installation(tmp_path)


def baue_installation(tmp_path: Path) -> Installation:
    """Installationsordner mit install.sh und Attrappen; auch für test_probe.py."""
    ordner = tmp_path / "finanzmanager"
    (ordner / "installer" / "linux").mkdir(parents=True)
    shutil.copy2(SKRIPT, ordner / "installer" / "linux" / "install.sh")
    (ordner / "installer" / "gemeinsam").mkdir()
    shutil.copy2(GEMEINSAM, ordner / "installer" / "gemeinsam" / "installieren.sh")
    shutil.copy2(SICHERUNGSZIEL, ordner / "installer" / "gemeinsam" / "sicherungsziel.sh")
    shutil.copy2(EINMALCODE_SKRIPT, ordner / "installer" / "gemeinsam" / "einmalcode.sh")
    shutil.copy2(VOR_UPDATE_SKRIPT, ordner / "installer" / "gemeinsam" / "vor-update.sh")
    (ordner / "docker-compose.yml").write_text("services: {}\n", encoding="utf-8")
    bin_ = tmp_path / "bin"
    bin_.mkdir()
    for name in WERKZEUGE:
        quelle = shutil.which(name, path=SYSTEMPFAD)
        assert quelle is not None, name
        (bin_ / name).symlink_to(quelle)
    # Auch auf einem Rechner mit macOS (CI) soll das Skript sich unter Linux wähnen.
    _ausfuehrbar(bin_ / "uname", "#!/bin/sh\necho Linux\n")
    _ausfuehrbar(bin_ / "docker", DOCKER)
    _ausfuehrbar(bin_ / "findmnt", FINDMNT)
    _ausfuehrbar(bin_ / "lsblk", LSBLK)
    home = tmp_path / "home"
    home.mkdir()
    return Installation(ordner=ordner, bin=bin_, home=home, protokoll=tmp_path / "protokoll")


def starte(inst: Installation, *args: str, eingabe: str = "", **umgebung: str) -> Lauf:
    env = {"PATH": str(inst.bin), "HOME": str(inst.home), "PROTOKOLL": str(inst.protokoll)}
    env.update(umgebung)
    ergebnis = subprocess.run(  # noqa: S603 - Skript aus diesem Repository, feste Argumente
        [str(inst.ordner / "installer" / "linux" / "install.sh"), *args],
        input=eingabe,
        capture_output=True,
        text=True,
        env=env,
        cwd=inst.home,
        check=False,
        timeout=30,
    )
    return Lauf(code=ergebnis.returncode, aus=ergebnis.stdout, fehler=ergebnis.stderr)


def test_hilfe_nennt_die_angaben(inst: Installation) -> None:
    lauf = starte(inst, "--help")
    assert lauf.code == 0
    for angabe in ("--ziel", "--uhrzeit", "--ohne-rueckfragen"):
        assert angabe in lauf.aus
    assert inst.aufrufe() == []


def test_unbekannte_angabe_bricht_ab(inst: Installation) -> None:
    lauf = starte(inst, "--betriebsart", "einzel")
    assert lauf.code == 1
    assert "Unbekannte Angabe: --betriebsart" in lauf.fehler
    assert not inst.env_datei.exists()


def test_ohne_docker_nennt_die_offizielle_anleitung(inst: Installation) -> None:
    (inst.bin / "docker").unlink()
    lauf = starte(inst, "--ohne-rueckfragen")
    assert lauf.code == 1
    assert "Docker Engine fehlt" in lauf.fehler
    assert "https://docs.docker.com/engine/install/" in lauf.fehler
    assert not inst.env_datei.exists()


def test_ohne_compose_nennt_die_offizielle_anleitung(inst: Installation) -> None:
    lauf = starte(inst, "--ohne-rueckfragen", ATTRAPPE_COMPOSE="nein")
    assert lauf.code == 1
    assert "https://docs.docker.com/compose/install/linux/" in lauf.fehler
    assert not inst.env_datei.exists()
    assert inst.gestartet() == []


def test_ohne_rechte_an_docker_nennt_die_anleitung(inst: Installation) -> None:
    lauf = starte(inst, "--ohne-rueckfragen", ATTRAPPE_INFO="verweigert")
    assert lauf.code == 1
    assert "dein Benutzer darf es nicht verwenden" in lauf.fehler
    assert "https://docs.docker.com/engine/install/linux-postinstall/" in lauf.fehler
    assert not inst.env_datei.exists()


def test_docker_antwortet_nicht(inst: Installation) -> None:
    lauf = starte(inst, "--ohne-rueckfragen", ATTRAPPE_INFO="aus")
    assert lauf.code == 1
    assert "sudo systemctl start docker" in lauf.fehler
    assert not inst.env_datei.exists()


# Die Gesundheitsprüfungen nutzen start_interval: Docker Engine 25, Docker Compose 2.24.
NOETIG = "Nötig sind Docker Engine 25 und Docker Compose 2.24 oder neuer."


@pytest.mark.parametrize(
    ("engine", "compose", "gemeldet"),
    [
        ("24.0.7", "2.30.0", "Docker Engine 24.0.7, Docker Compose 2.30.0"),
        ("27.3.1", "2.23.3", "Docker Engine 27.3.1, Docker Compose 2.23.3"),
        ("20.10.24+dfsg1", "v2.20.2", "Docker Engine 20.10.24+dfsg1, Docker Compose v2.20.2"),
    ],
)
def test_zu_altes_docker_nennt_die_mindestfassung(
    inst: Installation, engine: str, compose: str, gemeldet: str
) -> None:
    lauf = starte(
        inst, "--ohne-rueckfragen", ATTRAPPE_ENGINE=engine, ATTRAPPE_COMPOSE_FASSUNG=compose
    )
    assert lauf.code == 1
    assert f"Docker ist zu alt: {gemeldet}. {NOETIG}" in lauf.fehler
    assert "https://docs.docker.com/engine/install/" in lauf.fehler
    assert "Danach installer/linux/install.sh erneut starten." in lauf.fehler
    assert not inst.env_datei.exists()
    assert inst.gestartet() == []


@pytest.mark.parametrize(("engine", "compose"), [("25.0.0", "2.24.0"), ("29.1.2", "5.0.1")])
def test_mindestfassung_reicht(inst: Installation, engine: str, compose: str) -> None:
    lauf = starte(
        inst, "--ohne-rueckfragen", ATTRAPPE_ENGINE=engine, ATTRAPPE_COMPOSE_FASSUNG=compose
    )
    assert lauf.code == 0, lauf.fehler
    assert "Fassung von Docker" not in lauf.aus
    assert len(inst.gestartet()) == 1


def test_unbekannte_fassung_nur_ein_hinweis(inst: Installation) -> None:
    lauf = starte(inst, "--ohne-rueckfragen", ATTRAPPE_ENGINE="")
    assert lauf.code == 0, lauf.fehler
    assert f"HINWEIS: Die Fassung von Docker ließ sich nicht feststellen. {NOETIG}" in lauf.aus
    assert len(inst.gestartet()) == 1


def test_erste_installation(inst: Installation, tmp_path: Path) -> None:
    ziel = tmp_path / "platte" / "sicherungen"
    lauf = starte(inst, "--ohne-rueckfragen", "--ziel", str(ziel), "--uhrzeit", "02:15")
    assert lauf.code == 0, lauf.fehler

    assert stat.S_IMODE(inst.env_datei.stat().st_mode) == 0o600
    werte = inst.env_werte()
    passwoerter = [werte[name] for name in PASSWOERTER]
    assert all(len(p) == 1 and re.fullmatch(r"[0-9a-f]{48}", p[0]) for p in passwoerter)
    assert len({p[0] for p in passwoerter}) == 3
    assert werte["FINANZMANAGER_SICHERUNGSZIEL"] == [str(ziel)]
    assert werte["FINANZMANAGER_SICHERUNG_UHRZEIT"] == ["02:15"]

    assert stat.S_IMODE(ziel.stat().st_mode) == 0o700
    # Im neuen Ziel liegt nur die Markierung, ohne personenbezogene Daten.
    assert [p.name for p in ziel.iterdir()] == [MARKIERUNG]
    markierung = (ziel / MARKIERUNG).read_text(encoding="utf-8")
    assert "Ziel der Sicherungen des Finanzmanagers" in markierung
    assert str(tmp_path) not in markierung
    assert inst.gestartet() == [
        f"docker compose up --build --detach --wait | ZIEL={ziel} UHRZEIT=02:15"
    ]
    assert "Der Finanzmanager läuft: http://127.0.0.1:8080" in lauf.aus
    assert "Wiederherstellungsschlüssel" in lauf.aus
    # Pfad für die Konfiguration einer MCP-App (M9c): der Ordner der Installation.
    assert f"<Installationsverzeichnis> ist dieser Ordner:\n  {inst.ordner}\n" in lauf.aus
    assert "README, Abschnitt „Sprachmodelle anbinden (MCP)“" in lauf.aus
    # Einmalcode der Einrichtung (Fachkonzept 11.2): in der .env und nur im Terminal.
    codes = werte["FINANZMANAGER_EINMALCODE"]
    assert len(codes) == 1
    assert EINMALCODE.fullmatch(codes[0]), codes[0]
    assert f"Einmalcode für die Einrichtung des Haushalts: {codes[0]}\n" in lauf.aus
    assert codes[0] not in lauf.fehler


def test_vorgaben_beim_ersten_mal(inst: Installation) -> None:
    lauf = starte(inst, "--ohne-rueckfragen")
    assert lauf.code == 0, lauf.fehler
    werte = inst.env_werte()
    assert werte["FINANZMANAGER_SICHERUNGSZIEL"] == ["./sicherungen"]
    assert werte["FINANZMANAGER_SICHERUNG_UHRZEIT"] == ["03:30"]
    assert stat.S_IMODE((inst.ordner / "sicherungen").stat().st_mode) == 0o700
    assert inst.gestartet() == [
        "docker compose up --build --detach --wait | ZIEL=./sicherungen UHRZEIT=03:30"
    ]


def test_vorhandenes_ziel_bekommt_die_markierung(inst: Installation, tmp_path: Path) -> None:
    """Bestehende Installation: Der nächste Lauf legt die Markierung an, Sicherungen bleiben."""
    ziel = tmp_path / "nas"
    ziel.mkdir()
    (ziel / "finanzmanager-20261208T033000Z.sicherung").write_bytes(b"alt")
    lauf = starte(inst, "--ohne-rueckfragen", "--ziel", str(ziel))
    assert lauf.code == 0, lauf.fehler
    assert sorted(p.name for p in ziel.iterdir()) == [
        "finanzmanager-20261208T033000Z.sicherung",
        MARKIERUNG,
    ]
    assert (ziel / "finanzmanager-20261208T033000Z.sicherung").read_bytes() == b"alt"


def test_vorhandene_markierung_bleibt(inst: Installation, tmp_path: Path) -> None:
    ziel = tmp_path / "nas"
    ziel.mkdir()
    (ziel / MARKIERUNG).write_text("eigener Hinweis\n", encoding="utf-8")
    assert starte(inst, "--ohne-rueckfragen", "--ziel", str(ziel)).code == 0
    assert (ziel / MARKIERUNG).read_text(encoding="utf-8") == "eigener Hinweis\n"


def test_wiederholung_behaelt_die_passwoerter(inst: Installation, tmp_path: Path) -> None:
    assert starte(inst, "--ohne-rueckfragen").code == 0
    vorher = inst.env_werte()
    kommentare = inst.kommentare()

    neu = tmp_path / "nas"
    lauf = starte(inst, "--ohne-rueckfragen", "--ziel", str(neu))
    assert lauf.code == 0, lauf.fehler
    assert "Die vorhandene .env bleibt" in lauf.aus
    nachher = inst.env_werte()
    for name in (*PASSWOERTER, "FINANZMANAGER_EINMALCODE"):
        assert nachher[name] == vorher[name]
    code = vorher["FINANZMANAGER_EINMALCODE"][0]
    assert f"Einmalcode für die Einrichtung des Haushalts: {code}" in lauf.aus
    assert nachher["FINANZMANAGER_SICHERUNGSZIEL"] == [str(neu)]
    assert nachher["FINANZMANAGER_SICHERUNG_UHRZEIT"] == ["03:30"]
    assert inst.kommentare() == kommentare
    assert stat.S_IMODE(inst.env_datei.stat().st_mode) == 0o600


def test_doppelte_zeilen_in_der_env_werden_eine(inst: Installation) -> None:
    inst.env_datei.write_text(
        "POSTGRES_PASSWORT=a\nFINANZMANAGER_SICHERUNGSZIEL=./alt\nFINANZMANAGER_PORT=9090\n"
        f"FINANZMANAGER_EINMALCODE={CODE}\nFINANZMANAGER_SICHERUNGSZIEL=./aelter\n",
        encoding="utf-8",
    )
    lauf = starte(inst, "--ohne-rueckfragen", "--ziel", "./neu")
    assert lauf.code == 0, lauf.fehler
    assert inst.env_datei.read_text(encoding="utf-8") == (
        "POSTGRES_PASSWORT=a\nFINANZMANAGER_SICHERUNGSZIEL=./neu\nFINANZMANAGER_PORT=9090\n"
        f"FINANZMANAGER_EINMALCODE={CODE}\nFINANZMANAGER_SICHERUNG_UHRZEIT=03:30\n"
    )
    assert "http://127.0.0.1:9090" in lauf.aus


def test_aeltere_env_bekommt_den_einmalcode(inst: Installation) -> None:
    """Eine Installation aus der Zeit vor dem Einmalcode, noch ohne Haushalt: Ohne den Code
    nähme der Server keine Einrichtung an (Fachkonzept 11.2)."""
    inst.env_datei.write_text(
        "POSTGRES_PASSWORT=a\nFINANZMANAGER_SICHERUNGSZIEL=./sicherungen\n"
        "FINANZMANAGER_SICHERUNG_UHRZEIT=03:30\n",
        encoding="utf-8",
    )
    lauf = starte(inst, "--ohne-rueckfragen")
    assert lauf.code == 0, lauf.fehler
    codes = inst.env_werte()["FINANZMANAGER_EINMALCODE"]
    assert len(codes) == 1
    assert EINMALCODE.fullmatch(codes[0])
    assert inst.env_datei.read_text(encoding="utf-8").startswith(
        "POSTGRES_PASSWORT=a\nFINANZMANAGER_SICHERUNGSZIEL=./sicherungen\n"
        "FINANZMANAGER_SICHERUNG_UHRZEIT=03:30\n"
    )
    assert f"Einmalcode für die Einrichtung des Haushalts: {codes[0]}\n" in lauf.aus
    assert stat.S_IMODE(inst.env_datei.stat().st_mode) == 0o600


def test_einmalcode_aus_der_umgebung_kommt_in_die_env(inst: Installation) -> None:
    """Wie Ziel und Uhrzeit übernimmt install.sh den Code aus der Umgebung in die .env."""
    lauf = starte(inst, "--ohne-rueckfragen", FINANZMANAGER_EINMALCODE=CODE)
    assert lauf.code == 0, lauf.fehler
    assert inst.env_werte()["FINANZMANAGER_EINMALCODE"] == [CODE]
    assert f"Einmalcode für die Einrichtung des Haushalts: {CODE}\n" in lauf.aus


def test_eingerichteter_haushalt_ohne_einmalcode(inst: Installation) -> None:
    """Ist der Haushalt eingerichtet, nennt install.sh weder den Code noch die Einrichtung; in
    der .env bleibt der Code unverändert. So ruft auch das Update install.sh auf."""
    assert starte(inst, "--ohne-rueckfragen").code == 0
    vorher = inst.env_werte()["FINANZMANAGER_EINMALCODE"]
    lauf = starte(inst, "--ohne-rueckfragen", ATTRAPPE_EINGERICHTET="True")
    assert lauf.code == 0, lauf.fehler
    assert "Der Finanzmanager läuft: http://127.0.0.1:8080" in lauf.aus
    assert "Einmalcode" not in lauf.aus
    assert vorher[0] not in lauf.aus
    assert EINRICHTUNGSHINWEIS not in lauf.aus
    assert NUR_ERSTEINRICHTUNG not in lauf.aus
    assert inst.env_werte()["FINANZMANAGER_EINMALCODE"] == vorher


def test_haushalt_noch_nicht_eingerichtet(inst: Installation) -> None:
    lauf = starte(inst, "--ohne-rueckfragen", ATTRAPPE_EINGERICHTET="False")
    assert lauf.code == 0, lauf.fehler
    code = inst.env_werte()["FINANZMANAGER_EINMALCODE"][0]
    assert f"Einmalcode für die Einrichtung des Haushalts: {code}\n" in lauf.aus
    assert EINRICHTUNGSHINWEIS in lauf.aus
    assert NUR_ERSTEINRICHTUNG not in lauf.aus


@pytest.mark.parametrize("antwort", ["kaputt", "", "null"])
def test_haushalt_unklar_zeigt_den_einmalcode_mit_zusatz(inst: Installation, antwort: str) -> None:
    """Antwortet das Backend nicht oder anders als erwartet, bleibt es beim Code, mit dem Satz,
    dass er nur für die Ersteinrichtung gilt."""
    lauf = starte(inst, "--ohne-rueckfragen", ATTRAPPE_EINGERICHTET=antwort)
    assert lauf.code == 0, lauf.fehler
    code = inst.env_werte()["FINANZMANAGER_EINMALCODE"][0]
    assert f"Einmalcode für die Einrichtung des Haushalts: {code}\n" in lauf.aus
    assert EINRICHTUNGSHINWEIS in lauf.aus
    assert NUR_ERSTEINRICHTUNG in lauf.aus


def test_einmalcode_ist_je_installation_zufaellig(tmp_path: Path) -> None:
    codes: set[str] = set()
    for nummer in range(2):
        inst = baue_installation(tmp_path / str(nummer))
        assert starte(inst, "--ohne-rueckfragen").code == 0
        codes.add(inst.env_werte()["FINANZMANAGER_EINMALCODE"][0])
    assert len(codes) == 2


def test_rueckfragen_mit_eingabe(inst: Installation) -> None:
    lauf = starte(inst, eingabe="extern/sicherungen\n04:00\n")
    assert lauf.code == 0, lauf.fehler
    assert "Ordner für die Sicherungen [./sicherungen]" in lauf.fehler
    assert "Uhrzeit der täglichen Sicherung [03:30]" in lauf.fehler
    werte = inst.env_werte()
    assert werte["FINANZMANAGER_SICHERUNGSZIEL"] == ["./extern/sicherungen"]
    assert werte["FINANZMANAGER_SICHERUNG_UHRZEIT"] == ["04:00"]
    assert (inst.ordner / "extern" / "sicherungen").is_dir()


def test_leere_eingabe_behaelt_die_bisherigen_werte(inst: Installation) -> None:
    assert starte(inst, "--ohne-rueckfragen", "--ziel", "./eins", "--uhrzeit", "22:05").code == 0
    lauf = starte(inst, eingabe="\n\n")
    assert lauf.code == 0, lauf.fehler
    assert "[./eins]" in lauf.fehler
    assert "[22:05]" in lauf.fehler
    werte = inst.env_werte()
    assert werte["FINANZMANAGER_SICHERUNGSZIEL"] == ["./eins"]
    assert werte["FINANZMANAGER_SICHERUNG_UHRZEIT"] == ["22:05"]


def test_angabe_geht_der_umgebung_vor(inst: Installation, tmp_path: Path) -> None:
    lauf = starte(
        inst,
        "--ohne-rueckfragen",
        "--ziel",
        "./gewaehlt",
        FINANZMANAGER_SICHERUNGSZIEL=str(tmp_path / "aus-der-umgebung"),
        FINANZMANAGER_SICHERUNG_UHRZEIT="01:00",
    )
    assert lauf.code == 0, lauf.fehler
    assert inst.gestartet() == [
        "docker compose up --build --detach --wait | ZIEL=./gewaehlt UHRZEIT=01:00"
    ]
    assert not (tmp_path / "aus-der-umgebung").exists()


def test_tilde_wird_zum_heimatordner(inst: Installation) -> None:
    lauf = starte(inst, "--ohne-rueckfragen", "--ziel=~/sicherungen")
    assert lauf.code == 0, lauf.fehler
    assert inst.env_werte()["FINANZMANAGER_SICHERUNGSZIEL"] == [str(inst.home / "sicherungen")]
    assert (inst.home / "sicherungen").is_dir()


@pytest.mark.parametrize("uhrzeit", ["3:30", "24:00", "12:60", "mittags", "03:30:00"])
def test_falsche_uhrzeit(inst: Installation, uhrzeit: str) -> None:
    lauf = starte(inst, "--ohne-rueckfragen", "--uhrzeit", uhrzeit)
    assert lauf.code == 1
    assert "Uhrzeit im Format HH:MM" in lauf.fehler
    assert inst.gestartet() == []


@pytest.mark.parametrize(
    "ziel", ["./a:b", "./$HOME", "./a#b", './a"b', "./a'b", "./a\\b", " ./a", "./a ", "./a\nb"]
)
def test_ordner_mit_zeichen_die_compose_zerlegt(inst: Installation, ziel: str) -> None:
    lauf = starte(inst, "--ohne-rueckfragen", "--ziel", ziel)
    assert lauf.code == 1
    assert "darf kein" in lauf.fehler
    assert inst.gestartet() == []
    assert inst.env_werte()["FINANZMANAGER_SICHERUNGSZIEL"] == ["./sicherungen"]


@pytest.mark.parametrize(
    ("ziel", "einhaengepunkt"),
    [
        ("/mnt/nas/finanzmanager", "/"),
        ("/mnt/nas/finanzmanager", "/mnt"),
        ("/media/platte/sicherungen", "/"),
        ("/run/media/benutzer/platte/sicherungen", "/run"),
        ("/run/media/benutzer/platte/sicherungen", "/run/media/benutzer"),
    ],
)
def test_nicht_eingehaengtes_laufwerk(inst: Installation, ziel: str, einhaengepunkt: str) -> None:
    lauf = starte(
        inst, "--ohne-rueckfragen", "--ziel", ziel, ATTRAPPE_EINHAENGEPUNKT=einhaengepunkt
    )
    assert lauf.code == 1
    assert f"Unter {ziel} ist kein Laufwerk eingehängt" in lauf.fehler
    assert "Häng das NAS oder die Platte ein und starte installer/linux/install.sh erneut." in (
        lauf.fehler
    )
    # Kein Ordner und keine Markierung auf der Systemplatte.
    assert inst.gestartet() == []
    assert not Path(ziel).exists()


def test_ordner_ausserhalb_von_mnt_und_media_ohne_einhaengeprobe(
    inst: Installation, tmp_path: Path
) -> None:
    lauf = starte(inst, "--ohne-rueckfragen", "--ziel", str(tmp_path / "ziel"))
    assert lauf.code == 0, lauf.fehler
    assert not [a for a in inst.aufrufe() if "TARGET" in a]


def test_ziel_ohne_schreibrecht(inst: Installation) -> None:
    # In /proc legt niemand Dateien an, auch root nicht; unter macOS (CI) gibt es /proc nicht,
    # dort ist /System schreibgeschützt.
    ziel = "/proc" if Path("/proc/self").exists() else "/System"
    lauf = starte(inst, "--ohne-rueckfragen", "--ziel", ziel)
    assert lauf.code == 1
    assert f"In {ziel} darf dein Benutzer nicht schreiben" in lauf.fehler
    assert inst.gestartet() == []
    assert inst.env_werte()["FINANZMANAGER_SICHERUNGSZIEL"] == ["./sicherungen"]


def test_ziel_ist_eine_datei(inst: Installation, tmp_path: Path) -> None:
    datei = tmp_path / "datei"
    datei.write_text("", encoding="utf-8")
    lauf = starte(inst, "--ohne-rueckfragen", "--ziel", str(datei / "sicherungen"))
    assert lauf.code == 1
    assert "lässt sich nicht anlegen" in lauf.fehler
    assert inst.gestartet() == []


def test_gescheiterter_start(inst: Installation) -> None:
    lauf = starte(inst, "--ohne-rueckfragen", ATTRAPPE_UP="fehler")
    assert lauf.code == 1
    assert "docker compose logs" in lauf.fehler
    assert "läuft:" not in lauf.aus


@pytest.mark.parametrize(
    ("quelle", "typen", "erwartet"),
    [
        ("/dev/mapper/system", "crypt\\npart\\ndisk", ALLES_VERSCHLUESSELT),
        ("/dev/mapper/vg-root", "lvm\\ncrypt\\npart\\ndisk", ALLES_VERSCHLUESSELT),
        ("/dev/sda1", "part\\ndisk", "WARNUNG: Nicht verschlüsselt: /var/lib/docker "),
        ("overlay", "", f"{NICHT_FESTSTELLBAR}: /var/lib/docker "),
    ],
)
def test_systemverschluesselung(inst: Installation, quelle: str, typen: str, erwartet: str) -> None:
    lauf = starte(inst, "--ohne-rueckfragen", ATTRAPPE_QUELLE=quelle, ATTRAPPE_TYPEN=typen)
    assert lauf.code == 0, lauf.fehler
    assert erwartet in lauf.aus
    assert "findmnt -n -o SOURCE -T /var/lib/docker" in inst.aufrufe()
    assert f"findmnt -n -o SOURCE -T {inst.ordner}" in inst.aufrufe()


def test_btrfs_subvolume_wird_abgeschnitten(inst: Installation) -> None:
    lauf = starte(
        inst,
        "--ohne-rueckfragen",
        ATTRAPPE_QUELLE="/dev/mapper/system[/@home]",
        ATTRAPPE_TYPEN="crypt\\npart",
    )
    assert lauf.code == 0, lauf.fehler
    assert "lsblk -n -s -o TYPE /dev/mapper/system" in inst.aufrufe()
    assert "verschlüsselten Laufwerken" in lauf.aus


def test_ohne_findmnt_nur_ein_hinweis(inst: Installation) -> None:
    (inst.bin / "findmnt").unlink()
    lauf = starte(inst, "--ohne-rueckfragen")
    assert lauf.code == 0, lauf.fehler
    assert "ließ sich nicht feststellen" in lauf.aus


@pytest.mark.parametrize(("zustand", "hinweis"), [("disabled", True), ("enabled", False)])
def test_docker_ohne_autostart(inst: Installation, zustand: str, hinweis: bool) -> None:
    _ausfuehrbar(inst.bin / "systemctl", SYSTEMCTL)
    lauf = starte(inst, "--ohne-rueckfragen", ATTRAPPE_SYSTEMCTL=zustand)
    assert lauf.code == 0, lauf.fehler
    assert ("sudo systemctl enable docker" in lauf.aus) is hinweis


def test_veroeffentlichte_fassung_laedt_die_images(inst: Installation) -> None:
    (inst.ordner / "bilder.env").write_text(BILDER_ENV, encoding="utf-8")
    lauf = starte(inst, "--ohne-rueckfragen")
    assert lauf.code == 0, lauf.fehler
    assert "Fassung v0.1.0 mit Images von ghcr.io." in lauf.aus
    werte = inst.env_werte()
    assert werte["FINANZMANAGER_VERSION"] == ["v0.1.0"]
    assert werte["FINANZMANAGER_BACKEND_BILD"] == [BACKEND_BILD]
    assert werte["FINANZMANAGER_FRONTEND_BILD"] == [FRONTEND_BILD]
    assert werte["FINANZMANAGER_QUELLCODE_URL"] == [QUELLCODE_URL]
    compose = [a.split(" | ")[0] for a in inst.aufrufe() if a.startswith("docker compose ")]
    assert compose[-3:-1] == [
        "docker compose pull --quiet",
        "docker compose up --no-build --detach --wait",
    ]
    # Danach nur noch die Frage, ob der Haushalt eingerichtet ist.
    assert "/api/sitzung" in compose[-1]
    assert inst.aufrufe().count(f"bilder {BACKEND_BILD} {FRONTEND_BILD}") == 2


def test_images_lassen_sich_nicht_laden(inst: Installation) -> None:
    (inst.ordner / "bilder.env").write_text(BILDER_ENV, encoding="utf-8")
    lauf = starte(inst, "--ohne-rueckfragen", ATTRAPPE_PULL="fehler")
    assert lauf.code == 1
    assert "Die Images ließen sich nicht laden" in lauf.fehler
    assert inst.gestartet() == []


def test_aus_quellcode_trotz_bilder_env(inst: Installation) -> None:
    (inst.ordner / "bilder.env").write_text(BILDER_ENV, encoding="utf-8")
    lauf = starte(inst, "--ohne-rueckfragen", "--aus-quellcode")
    assert lauf.code == 0, lauf.fehler
    assert "ghcr.io" not in inst.env_datei.read_text(encoding="utf-8")
    assert [a.split(" | ")[0] for a in inst.gestartet()] == [
        "docker compose up --build --detach --wait"
    ]
    assert "bilder  " in inst.aufrufe()


def test_wechsel_von_der_fassung_zum_quellcode(inst: Installation) -> None:
    (inst.ordner / "bilder.env").write_text(BILDER_ENV, encoding="utf-8")
    assert starte(inst, "--ohne-rueckfragen").code == 0
    lauf = starte(inst, "--ohne-rueckfragen", "--aus-quellcode")
    assert lauf.code == 0, lauf.fehler
    werte = inst.env_werte()
    assert werte["FINANZMANAGER_VERSION"] == [""]
    assert werte["FINANZMANAGER_BACKEND_BILD"] == [""]
    assert werte["FINANZMANAGER_FRONTEND_BILD"] == [""]
    assert [a for a in inst.aufrufe() if a.startswith("bilder")][-1] == "bilder  "


@pytest.mark.parametrize(
    ("alt", "neu"),
    [
        (BACKEND_BILD, "docker.io/beispiel/finanzmanager-backend@sha256:" + "a" * 64),
        (BACKEND_BILD, "ghcr.io/beispiel/finanzmanager-backend:v0.1.0"),
        (FRONTEND_BILD, "ghcr.io/beispiel/finanzmanager-frontend@sha256:" + "b" * 63),
        ("FINANZMANAGER_VERSION=v0.1.0", "FINANZMANAGER_VERSION=0.1.0"),
        (QUELLCODE_URL, "https://github.com/$(id)"),
        (QUELLCODE_URL, "http://github.com/beispiel/Finanzmanager"),
        ("FINANZMANAGER_VERSION=v0.1.0\n", "FINANZMANAGER_VERSION=v0.1.0\nPOSTGRES_PASSWORT=x\n"),
        ("FINANZMANAGER_VERSION=v0.1.0\n", ""),
    ],
)
def test_ungueltige_bilder_env_bricht_vor_jeder_aenderung_ab(
    inst: Installation, alt: str, neu: str
) -> None:
    inhalt = BILDER_ENV.replace(alt, neu)
    assert inhalt != BILDER_ENV
    (inst.ordner / "bilder.env").write_text(inhalt, encoding="utf-8")
    lauf = starte(inst, "--ohne-rueckfragen")
    assert lauf.code == 1
    assert "bilder.env" in lauf.fehler
    assert not inst.env_datei.exists()
    assert inst.gestartet() == []


# --- Sicherung von vor dem Update (Fachkonzept 11.1, Aufbewahrung) ------------------------------


def test_im_update_wird_die_juengste_sicherung_gekennzeichnet(inst: Installation) -> None:
    """Auch wenn das Update-Skript einer älteren Fassung (v0.1.0a1) es nicht tut."""
    ziel = inst.ordner / "sicherungen"
    ziel.mkdir(mode=0o700)
    for name in (
        "finanzmanager-20261208T033000Z.sicherung",
        "finanzmanager-20261209T150000Z.sicherung",
    ):
        (ziel / name).write_bytes(b"")
    (inst.ordner / ".aktualisierung" / "vorher").mkdir(parents=True)
    lauf = starte(inst, "--ohne-rueckfragen")
    assert lauf.code == 0, lauf.fehler
    assert (ziel / VOR_UPDATE).read_text(encoding="utf-8") == (
        "finanzmanager-20261209T150000Z.sicherung\n"
    )
    assert "WARNUNG: Die Sicherung von vor dem Update" not in lauf.fehler


def test_ohne_update_keine_kennzeichnung(inst: Installation) -> None:
    ziel = inst.ordner / "sicherungen"
    ziel.mkdir(mode=0o700)
    (ziel / "finanzmanager-20261209T150000Z.sicherung").write_bytes(b"")
    lauf = starte(inst, "--ohne-rueckfragen")
    assert lauf.code == 0, lauf.fehler
    assert not (ziel / VOR_UPDATE).exists()


def test_kennzeichnung_scheitert_nur_mit_warnung(inst: Installation) -> None:
    ziel = inst.ordner / "sicherungen"
    ziel.mkdir(mode=0o700)
    (ziel / "finanzmanager-20261209T150000Z.sicherung").write_bytes(b"")
    (ziel / VOR_UPDATE).mkdir()
    (inst.ordner / ".aktualisierung").mkdir()
    lauf = starte(inst, "--ohne-rueckfragen")
    assert lauf.code == 0, lauf.fehler
    assert "WARNUNG: Die Sicherung von vor dem Update ist nicht gekennzeichnet" in lauf.fehler
    assert list((ziel / VOR_UPDATE).iterdir()) == []
