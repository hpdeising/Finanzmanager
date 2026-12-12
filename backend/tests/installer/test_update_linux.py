# SPDX-License-Identifier: AGPL-3.0-or-later
"""Tests für ``installer/linux/update.sh`` (Fachkonzept Kap. 11.2, „Ablauf eines Updates“).

Das Skript läuft in einem nachgebauten Installationsordner mit einem PATH, der nur die nötigen
Werkzeuge kennt. Docker, ``sichern.sh``, ``wiederherstellen.sh`` und das ``install.sh`` im
Archiv der neuen Fassung sind Attrappen: Sie schreiben ihre Aufrufe in ein Protokoll und
antworten, wie die Umgebungsvariablen ``ATTRAPPE_*`` es vorgeben.
"""

from __future__ import annotations

import hashlib
import io
import shutil
import stat
import subprocess
import tarfile
from dataclasses import dataclass
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[3]
SKRIPT = REPO / "installer" / "linux" / "update.sh"
GEMEINSAM = REPO / "installer" / "gemeinsam" / "aktualisieren.sh"
VOR_UPDATE_SKRIPT = REPO / "installer" / "gemeinsam" / "vor-update.sh"
VOR_UPDATE = "finanzmanager-vor-update.txt"
# Aus den Systemordnern, nicht aus dem PATH der Testumgebung, der eigene Hüllen enthalten kann.
SYSTEMPFAD = "/usr/local/bin:/usr/bin:/bin"
WERKZEUGE = (
    "awk",
    "basename",
    "cat",
    "chmod",
    "cp",
    "dirname",
    "find",
    "gzip",
    "head",
    "mkdir",
    "mv",
    "rm",
    "sed",
    "sort",
    "tail",
    "tar",
)

ALT_BILD = "ghcr.io/beispiel/finanzmanager-backend@sha256:" + "a" * 64
NEU_BILD = "ghcr.io/beispiel/finanzmanager-backend@sha256:" + "c" * 64
NEUE_SICHERUNG = "finanzmanager-20261209T150000Z.sicherung"
# Markierung des Sicherungsziels (Fachkonzept 11.1); derselbe Name wie in app.kern.sicherung.
MARKIERUNG = "finanzmanager-sicherungsziel.txt"
ALTE_SICHERUNG = "finanzmanager-20261208T033000Z.sicherung"

ENV = f"""# Erzeugt von installer/linux/install.sh. Nicht weitergeben.
POSTGRES_PASSWORT={"1" * 48}
FINANZMANAGER_OWNER_PASSWORT={"2" * 48}
FINANZMANAGER_APP_PASSWORT={"3" * 48}
FINANZMANAGER_SICHERUNGSZIEL=./sicherungen
FINANZMANAGER_SICHERUNG_UHRZEIT=03:30
FINANZMANAGER_VERSION=v0.1.0
FINANZMANAGER_BACKEND_BILD={ALT_BILD}
"""

ALTE_BILDER_ENV = f"FINANZMANAGER_VERSION=v0.1.0\nFINANZMANAGER_BACKEND_BILD={ALT_BILD}\n"
NEUE_BILDER_ENV = f"""# Images der Fassung v0.2.0 mit festem Digest; erzeugt beim Veröffentlichen.
FINANZMANAGER_VERSION=v0.2.0
FINANZMANAGER_BACKEND_BILD={NEU_BILD}
FINANZMANAGER_FRONTEND_BILD=ghcr.io/beispiel/finanzmanager-frontend@sha256:{"d" * 64}
FINANZMANAGER_QUELLCODE_URL=https://github.com/beispiel/Finanzmanager/tree/v0.2.0
"""

DOCKER = """#!/bin/sh
echo "docker $*" >> "$PROTOKOLL"
case "$*" in
    "compose ps --all --quiet einrichtung") echo "${ATTRAPPE_EINRICHTUNG-c0ffee}" ;;
    "inspect --format {{.Config.Image}} "*) echo "${ATTRAPPE_EINRICHTUNG_BILD:-$NEU_BILD}" ;;
    "compose exec -T backend "*) echo "${ATTRAPPE_FASSUNG-0.2.0}" ;;
    "compose exec -T frontend "*) [ "${ATTRAPPE_OBERFLAECHE:-ok}" = ok ] ;;
esac
"""

SICHERN = """#!/bin/sh
cd "$(dirname "$0")"
echo "sichern.sh" >> "$PROTOKOLL"
[ "${ATTRAPPE_SICHERN:-ok}" = ok ] || exit 1
: > "sicherungen/${ATTRAPPE_NAME:-finanzmanager-20261209T150000Z.sicherung}"
"""

WIEDERHERSTELLEN = """#!/bin/sh
cd "$(dirname "$0")"
echo "wiederherstellen.sh $* | $(head -n 1 docker-compose.yml)" >> "$PROTOKOLL"
[ "${ATTRAPPE_WIEDERHERSTELLEN:-ok}" = ok ]
"""

NEUES_INSTALL = """#!/bin/sh
plattform="$(basename "$(dirname "$0")")"
cd "$(dirname "$0")/../.."
echo "neues $plattform/install.sh $* | $(head -n 1 docker-compose.yml)" >> "$PROTOKOLL"
echo "FINANZMANAGER_BACKEND_BILD=$NEU_BILD" >> .env
[ "${ATTRAPPE_INSTALL:-ok}" = ok ]
"""

# HTTPS-Prüfung der neuen Fassung im Heimnetz-Betrieb (E-49); läuft im Installationsordner.
HTTPS_PRUEFEN = """#!/bin/sh
cd "$(dirname "$0")/../.."
echo "https-pruefen.sh | $(head -n 1 docker-compose.yml)" >> "$PROTOKOLL"
[ "${ATTRAPPE_HTTPS:-ok}" = ok ]
"""

# Das Skript der neuen Fassung ersetzt das laufende; es darf dabei nicht weiterlaufen. Größer
# als der Lesepuffer der Shell, damit sie über das Ende des alten Skripts hinaus läse.
NEUES_UPDATE = "#!/bin/sh\n" + "# neue Fassung\n" * 4000 + "echo kaputt; exit 99\n"


@dataclass
class Installation:
    """Nachgebauter Installationsordner, Archiv der neuen Fassung und Protokoll."""

    ordner: Path
    bin: Path
    archiv: Path
    protokoll: Path

    def aufrufe(self) -> list[str]:
        if not self.protokoll.exists():
            return []
        return self.protokoll.read_text(encoding="utf-8").splitlines()

    def lies(self, name: str) -> str:
        return (self.ordner / name).read_text(encoding="utf-8")

    @property
    def arbeit(self) -> Path:
        return self.ordner / ".aktualisierung"


@dataclass
class Lauf:
    code: int
    aus: str
    fehler: str


def _ausfuehrbar(pfad: Path, inhalt: str) -> None:
    pfad.parent.mkdir(parents=True, exist_ok=True)
    pfad.write_text(inhalt, encoding="utf-8")
    pfad.chmod(pfad.stat().st_mode | stat.S_IXUSR)


def _datei(archiv: tarfile.TarFile, name: str, inhalt: str, ausfuehrbar: bool = False) -> None:
    daten = inhalt.encode()
    eintrag = tarfile.TarInfo(f"finanzmanager-v0.2.0/{name}")
    eintrag.size = len(daten)
    eintrag.mode = 0o755 if ausfuehrbar else 0o644
    archiv.addfile(eintrag, io.BytesIO(daten))


def baue_archiv(
    ziel: Path, *, bilder_env: str | None = NEUE_BILDER_ENV, pruefsumme: str | None = None
) -> Path:
    archiv = ziel / "finanzmanager-v0.2.0.tar.gz"
    with tarfile.open(archiv, "w:gz") as tar:
        _datei(tar, "docker-compose.yml", "# neu\n")
        if bilder_env is not None:
            _datei(tar, "bilder.env", bilder_env)
        _datei(tar, "installer/linux/install.sh", NEUES_INSTALL, ausfuehrbar=True)
        _datei(tar, "installer/macos/install.sh", NEUES_INSTALL, ausfuehrbar=True)
        _datei(tar, "installer/linux/update.sh", NEUES_UPDATE, ausfuehrbar=True)
        _datei(tar, "installer/gemeinsam/aktualisieren.sh", NEUES_UPDATE)
        _datei(tar, "installer/gemeinsam/https-pruefen.sh", HTTPS_PRUEFEN, ausfuehrbar=True)
        _datei(tar, "nur-neu.txt", "neu\n")
    summe = pruefsumme or hashlib.sha256(archiv.read_bytes()).hexdigest()
    (ziel / f"{archiv.name}.sha256").write_text(f"{summe}  {archiv.name}\n", encoding="utf-8")
    return archiv


@pytest.fixture
def inst(tmp_path: Path) -> Installation:
    ordner = tmp_path / "finanzmanager"
    _ausfuehrbar(ordner / "installer" / "linux" / "update.sh", SKRIPT.read_text(encoding="utf-8"))
    (ordner / "installer" / "gemeinsam").mkdir()
    shutil.copy2(GEMEINSAM, ordner / "installer" / "gemeinsam" / "aktualisieren.sh")
    shutil.copy2(VOR_UPDATE_SKRIPT, ordner / "installer" / "gemeinsam" / "vor-update.sh")
    _ausfuehrbar(ordner / "installer" / "linux" / "install.sh", "#!/bin/sh\n# alt\n")
    _ausfuehrbar(ordner / "sichern.sh", SICHERN)
    _ausfuehrbar(ordner / "wiederherstellen.sh", WIEDERHERSTELLEN)
    (ordner / "docker-compose.yml").write_text("# alt\n", encoding="utf-8")
    (ordner / ".env").write_text(ENV, encoding="utf-8")
    (ordner / ".env").chmod(0o600)
    (ordner / "bilder.env").write_text(ALTE_BILDER_ENV, encoding="utf-8")
    (ordner / "sicherungen").mkdir(mode=0o700)
    (ordner / "sicherungen" / ALTE_SICHERUNG).write_text("", encoding="utf-8")
    (ordner / "sicherungen" / MARKIERUNG).write_text("Ziel der Sicherungen\n", encoding="utf-8")
    bin_ = tmp_path / "bin"
    bin_.mkdir()
    for name in WERKZEUGE:
        quelle = shutil.which(name, path=SYSTEMPFAD)
        assert quelle is not None, name
        (bin_ / name).symlink_to(quelle)
    # Prüfsumme: sha256sum unter Linux, shasum unter macOS.
    pruefer = [n for n in ("sha256sum", "shasum") if shutil.which(n, path=SYSTEMPFAD)]
    assert pruefer
    for name in pruefer:
        (bin_ / name).symlink_to(str(shutil.which(name, path=SYSTEMPFAD)))
    _ausfuehrbar(bin_ / "docker", DOCKER)
    downloads = tmp_path / "downloads"
    downloads.mkdir()
    return Installation(
        ordner=ordner, bin=bin_, archiv=baue_archiv(downloads), protokoll=tmp_path / "protokoll"
    )


def starte(
    inst: Installation,
    *args: str,
    cwd: Path | None = None,
    umgebung: dict[str, str] | None = None,
    plattform: str = "linux",
    **attrappen: str,
) -> Lauf:
    env = {"PATH": str(inst.bin), "PROTOKOLL": str(inst.protokoll), "NEU_BILD": NEU_BILD}
    env.update(umgebung or {})
    env.update(attrappen)
    if not args:
        args = (str(inst.archiv),)
    ergebnis = subprocess.run(  # noqa: S603 - Skript aus diesem Repository, feste Argumente
        [str(inst.ordner / "installer" / plattform / "update.sh"), *args],
        capture_output=True,
        text=True,
        env=env,
        cwd=cwd or inst.archiv.parent,
        check=False,
        timeout=60,
    )
    return Lauf(code=ergebnis.returncode, aus=ergebnis.stdout, fehler=ergebnis.stderr)


def _vor(aufrufe: list[str], *reihenfolge: str) -> bool:
    """Ob die Aufrufe, die mit den Präfixen beginnen, in dieser Reihenfolge vorkommen."""
    positionen = [
        next(i for i, a in enumerate(aufrufe) if a.startswith(praefix)) for praefix in reihenfolge
    ]
    return positionen == sorted(positionen)


def test_hilfe(inst: Installation) -> None:
    lauf = starte(inst, "--help")
    assert lauf.code == 0
    assert "finanzmanager-<Fassung>.tar.gz.sha256" in lauf.aus
    assert inst.aufrufe() == []


def test_erfolgreiches_update(inst: Installation) -> None:
    lauf = starte(inst)
    assert lauf.code == 0, lauf.fehler
    assert "Aktualisiert auf v0.2.0" in lauf.aus
    assert f"./sicherungen/{NEUE_SICHERUNG}" in lauf.aus
    assert "v0.1.0 → v0.2.0" in lauf.aus

    assert inst.lies("docker-compose.yml") == "# neu\n"
    assert inst.lies("bilder.env") == NEUE_BILDER_ENV
    assert inst.lies("nur-neu.txt") == "neu\n"
    # Die Passwörter bleiben; die neue Fassung ergänzt nur ihre Zeilen.
    assert inst.lies(".env").startswith(ENV)
    assert (inst.ordner / "sicherungen" / NEUE_SICHERUNG).exists()
    assert not inst.arbeit.exists()

    aufrufe = inst.aufrufe()
    assert _vor(
        aufrufe,
        "docker compose stop frontend backend sicherung",
        "sichern.sh",
        "neues linux/install.sh --ohne-rueckfragen | # neu",
        "docker compose exec -T backend ",
        "docker compose exec -T frontend ",
    )
    assert not [a for a in aufrufe if a.startswith(("docker compose down", "wiederherstellen"))]


def test_ersetzt_sich_selbst_ohne_die_neue_datei_weiterzulesen(inst: Installation) -> None:
    lauf = starte(inst)
    assert lauf.code == 0, lauf.fehler
    assert "kaputt" not in lauf.aus
    assert inst.lies("installer/linux/update.sh") == NEUES_UPDATE
    assert inst.lies("installer/gemeinsam/aktualisieren.sh") == NEUES_UPDATE


def test_pruefsumme_mit_shasum(inst: Installation) -> None:
    """Unter macOS fehlt sha256sum mitunter; dann rechnet shasum."""
    if not shutil.which("shasum", path=SYSTEMPFAD):
        # Ohne shasum auf diesem Rechner prüft der Test den anderen Weg.
        assert (inst.bin / "sha256sum").exists()
        return
    (inst.bin / "sha256sum").unlink(missing_ok=True)
    baue_archiv(inst.archiv.parent, pruefsumme="0" * 64)
    assert "Die Prüfsumme stimmt nicht" in starte(inst).fehler
    baue_archiv(inst.archiv.parent)
    lauf = starte(inst)
    assert lauf.code == 0, lauf.fehler


def test_relativer_pfad_zum_archiv(inst: Installation) -> None:
    lauf = starte(inst, inst.archiv.name, cwd=inst.archiv.parent)
    assert lauf.code == 0, lauf.fehler


def test_falsche_pruefsumme_aendert_nichts(inst: Installation) -> None:
    baue_archiv(inst.archiv.parent, pruefsumme="0" * 64)
    lauf = starte(inst)
    assert lauf.code == 1
    assert "Die Prüfsumme stimmt nicht" in lauf.fehler
    assert inst.aufrufe() == []
    assert inst.lies("docker-compose.yml") == "# alt\n"
    assert not inst.arbeit.exists()


def test_fehlende_pruefsumme(inst: Installation) -> None:
    (inst.archiv.parent / f"{inst.archiv.name}.sha256").unlink()
    lauf = starte(inst)
    assert lauf.code == 1
    assert "Die Prüfsumme fehlt" in lauf.fehler
    assert inst.aufrufe() == []


def test_archiv_ohne_bilder_env(inst: Installation) -> None:
    baue_archiv(inst.archiv.parent, bilder_env=None)
    lauf = starte(inst)
    assert lauf.code == 1
    assert "keine veröffentlichte Fassung" in lauf.fehler
    assert inst.aufrufe() == []
    assert not inst.arbeit.exists()


def test_kein_installierter_finanzmanager(inst: Installation) -> None:
    (inst.ordner / ".env").unlink()
    lauf = starte(inst)
    assert lauf.code == 1
    assert "ist kein Finanzmanager installiert" in lauf.fehler
    assert inst.aufrufe() == []


def test_frueheres_update_nicht_abgeschlossen(inst: Installation) -> None:
    (inst.arbeit / "vorher").mkdir(parents=True)
    lauf = starte(inst)
    assert lauf.code == 1
    assert "Ein früheres Update ist nicht abgeschlossen" in lauf.fehler
    assert inst.aufrufe() == []
    assert (inst.arbeit / "vorher").is_dir()


@pytest.mark.parametrize(
    ("umgebung", "meldung"),
    [
        ({"ATTRAPPE_SICHERN": "fehler"}, "Die Sicherung ist gescheitert"),
        ({"ATTRAPPE_NAME": ALTE_SICHERUNG}, "keine neue Sicherung"),
    ],
)
def test_ohne_neue_sicherung_aendert_sich_nichts(
    inst: Installation, umgebung: dict[str, str], meldung: str
) -> None:
    lauf = starte(inst, umgebung=umgebung)
    assert lauf.code == 1
    assert meldung in lauf.fehler
    assert "der Finanzmanager läuft weiter" in lauf.fehler or "nichts wurde geändert" in lauf.fehler
    aufrufe = inst.aufrufe()
    assert _vor(aufrufe, "docker compose stop", "sichern.sh", "docker compose up --detach --wait")
    assert not [a for a in aufrufe if a.startswith("neues ")]
    assert inst.lies("docker-compose.yml") == "# alt\n"
    assert not inst.arbeit.exists()


@pytest.mark.parametrize("ziel_fehlt", [False, True], ids=["ohne-markierung", "ohne-ziel"])
def test_ziel_ohne_markierung_bricht_in_schritt_2_ab(inst: Installation, ziel_fehlt: bool) -> None:
    """Platte oder NAS nicht eingehängt: Schritt 2 bricht ab, bevor er etwas anhält."""
    if ziel_fehlt:
        shutil.rmtree(inst.ordner / "sicherungen")
    else:
        (inst.ordner / "sicherungen" / MARKIERUNG).unlink()
    lauf = starte(inst)
    assert lauf.code == 1
    assert "2. Sichern" in lauf.aus
    assert "Ziel nicht eingehängt oder falsch gewählt" in lauf.fehler
    assert MARKIERUNG in lauf.fehler
    assert "nichts wurde geändert" in lauf.fehler
    assert inst.aufrufe() == []
    assert inst.lies("docker-compose.yml") == "# alt\n"
    assert inst.lies(".env") == ENV
    assert not inst.arbeit.exists()
    # Das Update legt weder das Ziel noch die Markierung an.
    assert ziel_fehlt != (inst.ordner / "sicherungen").exists()
    assert not (inst.ordner / "sicherungen" / MARKIERUNG).exists()


def test_start_scheitert_vor_der_migration(inst: Installation) -> None:
    lauf = starte(inst, ATTRAPPE_INSTALL="fehler", ATTRAPPE_EINRICHTUNG_BILD=ALT_BILD)
    assert lauf.code == 1
    grund = "Laden oder Start der neuen Fassung ist gescheitert. Zurück zur Vorversion."
    assert grund in lauf.fehler
    assert "die Vorversion v0.1.0 läuft wieder" in lauf.fehler

    assert inst.lies("docker-compose.yml") == "# alt\n"
    assert inst.lies(".env") == ENV
    assert inst.lies("bilder.env") == ALTE_BILDER_ENV
    assert inst.lies("installer/linux/update.sh") == SKRIPT.read_text(encoding="utf-8")
    assert inst.lies("installer/gemeinsam/aktualisieren.sh") == GEMEINSAM.read_text(
        encoding="utf-8"
    )
    assert not (inst.ordner / "nur-neu.txt").exists()
    assert not inst.arbeit.exists()
    # Die Sicherung von vor dem Update bleibt gekennzeichnet; auch ohne Migration ist sie die
    # jüngste Sicherung der Vorversion.
    assert sorted(p.name for p in (inst.ordner / "sicherungen").iterdir()) == [
        ALTE_SICHERUNG,
        NEUE_SICHERUNG,
        MARKIERUNG,
        VOR_UPDATE,
    ]
    aufrufe = inst.aufrufe()
    assert _vor(
        aufrufe, "neues linux/install.sh", "docker compose down", "docker compose up --detach"
    )
    assert not [a for a in aufrufe if a.startswith("wiederherstellen")]


@pytest.mark.parametrize(
    ("umgebung", "grund"),
    [
        ({"ATTRAPPE_INSTALL": "fehler"}, "Laden oder Start der neuen Fassung ist gescheitert"),
        ({"ATTRAPPE_INSTALL": "fehler", "ATTRAPPE_EINRICHTUNG": ""}, "Laden oder Start"),
        ({"ATTRAPPE_FASSUNG": "0.1.9"}, "Das Backend meldet die Fassung „0.1.9“ statt 0.2.0"),
        ({"ATTRAPPE_FASSUNG": ""}, "Das Backend meldet die Fassung „keine“"),
        ({"ATTRAPPE_OBERFLAECHE": "fehler"}, "Die Oberfläche antwortet nicht"),
    ],
)
def test_nach_der_migration_kommt_die_sicherung_zurueck(
    inst: Installation, umgebung: dict[str, str], grund: str
) -> None:
    lauf = starte(inst, umgebung=umgebung)
    assert lauf.code == 1
    assert grund in lauf.fehler
    assert "die Sicherung von vorher wird zurückgespielt" in lauf.fehler
    assert "die Vorversion v0.1.0 läuft wieder" in lauf.fehler
    aufrufe = inst.aufrufe()
    # Zurückgespielt wird mit den Dateien der Vorversion.
    assert f"wiederherstellen.sh ./sicherungen/{NEUE_SICHERUNG} | # alt" in aufrufe
    assert _vor(aufrufe, "docker compose down", "wiederherstellen.sh")
    assert inst.lies(".env") == ENV
    assert not inst.arbeit.exists()


def test_zurueckspielen_scheitert(inst: Installation) -> None:
    lauf = starte(inst, ATTRAPPE_FASSUNG="0.1.9", ATTRAPPE_WIEDERHERSTELLEN="fehler")
    assert lauf.code == 1
    assert "Das Zurückspielen ist gescheitert" in lauf.fehler
    assert f"Bitte erneut: ./wiederherstellen.sh ./sicherungen/{NEUE_SICHERUNG}" in lauf.fehler
    assert inst.lies("docker-compose.yml") == "# alt\n"
    # Die alten Dateien bleiben zusätzlich liegen, ohne die Sicherungen.
    vorher = inst.arbeit / "vorher"
    assert (vorher / "docker-compose.yml").read_text(encoding="utf-8") == "# alt\n"
    assert (vorher / ".env").read_text(encoding="utf-8") == ENV
    assert not (vorher / "sicherungen").exists()


def test_bilder_env_der_neuen_fassung_verschwindet_beim_zurueckkehren(inst: Installation) -> None:
    (inst.ordner / "bilder.env").unlink()
    lauf = starte(inst, ATTRAPPE_INSTALL="fehler", ATTRAPPE_EINRICHTUNG_BILD=ALT_BILD)
    assert lauf.code == 1
    assert not (inst.ordner / "bilder.env").exists()


def test_ohne_heimnetz_keine_https_pruefung(inst: Installation) -> None:
    assert starte(inst).code == 0
    assert not [a for a in inst.aufrufe() if a.startswith("https-pruefen")]


@pytest.mark.parametrize("quelle", ["env", "umgebung"])
def test_heimnetz_bleibt_und_wird_ueber_https_geprueft(inst: Installation, quelle: str) -> None:
    """Die .env bleibt beim Update und mit ihr die Erreichbarkeit (E-49)."""
    umgebung: dict[str, str] = {}
    if quelle == "env":
        (inst.ordner / ".env").write_text(ENV + "COMPOSE_PROFILES=heimnetz\n", encoding="utf-8")
    else:
        umgebung["COMPOSE_PROFILES"] = "heimnetz"
    lauf = starte(inst, umgebung=umgebung)
    assert lauf.code == 0, lauf.fehler
    aufrufe = inst.aufrufe()
    # Geprüft wird mit dem Skript der neuen Fassung, nach ihrem Start.
    assert "https-pruefen.sh | # neu" in aufrufe
    assert _vor(aufrufe, "neues linux/install.sh", "https-pruefen.sh")
    if quelle == "env":
        assert "COMPOSE_PROFILES=heimnetz" in inst.lies(".env")


def test_heimnetz_ohne_https_fuehrt_zur_vorversion(inst: Installation) -> None:
    env = ENV + "COMPOSE_PROFILES=heimnetz\nFINANZMANAGER_COOKIE_SECURE=1\n"
    (inst.ordner / ".env").write_text(env, encoding="utf-8")
    lauf = starte(inst, ATTRAPPE_HTTPS="fehler")
    assert lauf.code == 1
    assert "Die Oberfläche antwortet nicht über HTTPS" in lauf.fehler
    assert "die Vorversion v0.1.0 läuft wieder" in lauf.fehler
    aufrufe = inst.aufrufe()
    assert _vor(aufrufe, "https-pruefen.sh", "docker compose down", "wiederherstellen.sh")
    # Die Vorversion läuft wieder im Heimnetz-Betrieb.
    assert inst.lies(".env") == env


def test_macos_startet_das_install_sh_fuer_macos(inst: Installation) -> None:
    """installer/macos/update.sh teilt den Ablauf mit Linux und startet das install.sh für macOS."""
    _ausfuehrbar(
        inst.ordner / "installer" / "macos" / "update.sh",
        (REPO / "installer" / "macos" / "update.sh").read_text(encoding="utf-8"),
    )
    assert "Aufruf: installer/macos/update.sh" in starte(inst, "--help", plattform="macos").aus
    lauf = starte(inst, plattform="macos")
    assert lauf.code == 0, lauf.fehler
    aufrufe = inst.aufrufe()
    assert "neues macos/install.sh --ohne-rueckfragen | # neu" in aufrufe
    assert not [a for a in aufrufe if a.startswith("neues linux/")]


# --- Sicherung von vor dem Update (Fachkonzept 11.1, Aufbewahrung) ------------------------------


def test_sicherung_von_vor_dem_update_ist_gekennzeichnet(inst: Installation) -> None:
    lauf = starte(inst)
    assert lauf.code == 0, lauf.fehler
    assert inst.lies(f"sicherungen/{VOR_UPDATE}") == NEUE_SICHERUNG + "\n"
    assert "WARNUNG" not in lauf.fehler


def test_ein_neueres_update_kennzeichnet_seine_sicherung(inst: Installation) -> None:
    (inst.ordner / "sicherungen" / VOR_UPDATE).write_text(ALTE_SICHERUNG + "\n", encoding="utf-8")
    lauf = starte(inst)
    assert lauf.code == 0, lauf.fehler
    assert inst.lies(f"sicherungen/{VOR_UPDATE}") == NEUE_SICHERUNG + "\n"


def test_auch_beim_zurueckkehren_bleibt_die_kennzeichnung(inst: Installation) -> None:
    lauf = starte(inst, ATTRAPPE_INSTALL="kaputt")
    assert lauf.code == 1
    assert inst.lies(f"sicherungen/{VOR_UPDATE}") == NEUE_SICHERUNG + "\n"


def test_kennzeichnung_scheitert_nur_mit_warnung(inst: Installation) -> None:
    (inst.ordner / "sicherungen" / VOR_UPDATE).mkdir()
    lauf = starte(inst)
    assert lauf.code == 0, lauf.fehler
    assert "WARNUNG: Die Sicherung von vor dem Update ist nicht gekennzeichnet" in lauf.fehler
    assert "Aktualisiert auf v0.2.0" in lauf.aus
