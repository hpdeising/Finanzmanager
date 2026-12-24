# SPDX-License-Identifier: AGPL-3.0-or-later
"""Heimnetz-Betrieb über HTTPS (Fachkonzept 11.1 und 11.2, E-49).

Zwei Teile:

* Der Installer (``installer/gemeinsam/installieren.sh`` über ``installer/linux/install.sh``)
  mit ``--netz heimnetz`` und zurück mit ``--netz lokal``. Docker ist eine Attrappe: Sie
  protokolliert die Aufrufe mit den Variablen, die Compose sähe, liefert das Stammzertifikat
  aus dem Dienst „https“ und beantwortet die HTTPS-Prüfung (``https-pruefen.sh``) im Netz des
  Dienstes „https“.
  Eigene Zertifikatsdateien prüft das Skript mit dem echten openssl; die Testzertifikate
  erzeugt ``cryptography``.
* ``docker-compose.yml`` und ``betrieb/Caddyfile``: Profil, Digest, Ports, Durchreichen von
  ``FINANZMANAGER_COOKIE_SECURE`` an das Backend, Upload-Grenze gleich nginx, HSTS.

Die echte Probe mit Caddy, Anmeldung über HTTPS und Upload läuft in der CI (Compose-Job).
"""

from __future__ import annotations

import datetime
import ipaddress
import re
import shutil
import stat
from collections.abc import Callable
from pathlib import Path
from typing import Any, cast

import pytest
import yaml
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import NameOID

from tests.installer.test_install_linux import (
    PASSWOERTER,
    SYSTEMPFAD,
    Installation,
    Lauf,
    _ausfuehrbar,  # pyright: ignore[reportPrivateUsage]
    baue_installation,
    starte,
)

REPO = Path(__file__).resolve().parents[3]
PRUEFEN = REPO / "installer" / "gemeinsam" / "https-pruefen.sh"
STAMMZERTIFIKAT = "finanzmanager-stammzertifikat.crt"
NAME = "finanzen.fritz.box"
IP = "192.168.178.20"
# Erfundenes Zertifikat; nur Form und Inhalt zählen, nicht die Kette.
STAMM_PEM = "-----BEGIN CERTIFICATE-----\nMIIBattrappe0123456789\n-----END CERTIFICATE-----\n"
FINGERABDRUCK_HEX = "0a1b2c3d" * 8
FINGERABDRUCK = ":".join(re.findall("..", FINGERABDRUCK_HEX.upper()))

# Antwortet wie Docker im Heimnetz-Betrieb. Der Dienst „https“ läuft nach einem „up“ mit dem
# Profil heimnetz, bis „rm“ ihn entfernt; ohne Profil hält Compose ihn nicht an.
DOCKER = """#!/bin/sh
zustand="$PROTOKOLL.https"
BILD=ghcr.io/attrappe/backend@sha256:0
case "$*" in
    "compose up "*)
        echo "docker $* | PROFILE=${COMPOSE_PROFILES-} COOKIE=${FINANZMANAGER_COOKIE_SECURE-}\
 NAME=${FINANZMANAGER_RECHNERNAME-} IP=${FINANZMANAGER_RECHNER_IP-}\
 PORT=${FINANZMANAGER_HTTPS_PORT-} ZERT=${FINANZMANAGER_ZERTIFIKAT-}\
 ORDNER=${FINANZMANAGER_ZERTIFIKATSORDNER-}" >> "$PROTOKOLL"
        case ",${COMPOSE_PROFILES-}," in *,heimnetz,*) echo c0ffee > "$zustand" ;; esac
        # Der Dienst „https“ ist angelegt, startet aber nicht; Docker hält den Grund fest.
        if [ -n "${ATTRAPPE_HTTPS_FEHLER-}" ] && [ -f "$zustand" ]; then
            echo "Error response from daemon: $ATTRAPPE_HTTPS_FEHLER" >&2
            exit 1
        fi
        ;;
    *) echo "docker $*" >> "$PROTOKOLL" ;;
esac
case "$*" in
    "compose version") echo "Docker Compose version v2.30.0" ;;
    "info --format "*) echo /var/lib/docker ;;
    "compose ps --all --quiet https") cat "$zustand" 2> /dev/null || true ;;
    "compose rm --stop --force https") rm -f "$zustand" ;;
    "inspect --format {{.State.Error}} c0ffee") echo "${ATTRAPPE_HTTPS_FEHLER-}" ;;
    "compose exec -T https cat "*)
        [ -f "$zustand" ] || exit 1
        cat "$ATTRAPPE_STAMM"
        ;;
    "compose exec -T https sh -c "*) echo "$ATTRAPPE_HASH  -" ;;
    "compose ps --quiet https") cat "$zustand" 2> /dev/null || true ;;
    "compose ps --quiet backend") echo beef ;;
    "inspect --format {{range "*" c0ffee") echo finanzmanager_https ;;
    "inspect --format {{.Config.Image}} beef") echo "$BILD" ;;
    "run --rm -i --network finanzmanager_https --entrypoint python $BILD - "*)
        cat > "$PROTOKOLL.probe"
        [ "${ATTRAPPE_HTTPS:-ok}" = ok ] || { echo "keine Verbindung über HTTPS" >&2; exit 1; }
        ;;
esac
"""

SLEEP = """#!/bin/sh
echo "sleep $*" >> "$PROTOKOLL"
"""


@pytest.fixture
def inst(tmp_path: Path) -> Installation:
    installation = baue_installation(tmp_path)
    ziel = installation.ordner / "installer" / "gemeinsam" / "https-pruefen.sh"
    shutil.copy2(PRUEFEN, ziel)
    for name in ("cut", "ls", "openssl"):
        quelle = shutil.which(name, path=SYSTEMPFAD)
        assert quelle is not None, name
        (installation.bin / name).symlink_to(quelle)
    _ausfuehrbar(installation.bin / "docker", DOCKER)
    # Eigene Datei, kein Verweis: Ein Verweis auf /bin/sleep würde beim Schreiben überschrieben.
    _ausfuehrbar(installation.bin / "sleep", SLEEP)
    (tmp_path / "stamm.pem").write_text(STAMM_PEM, encoding="utf-8")
    return installation


def heimnetz(inst: Installation, *args: str, eingabe: str = "", **umgebung: str) -> Lauf:
    attrappen = {
        "ATTRAPPE_STAMM": str(inst.protokoll.parent / "stamm.pem"),
        "ATTRAPPE_HASH": FINGERABDRUCK_HEX,
    }
    attrappen.update(umgebung)
    return starte(inst, *args, eingabe=eingabe, **attrappen)


def letzter(inst: Installation, name: str) -> str:
    return inst.env_werte()[name][-1]


def https_laeuft(inst: Installation) -> bool:
    return Path(f"{inst.protokoll}.https").exists()


# --- Installer: Heimnetz mit eigener Zertifizierungsstelle -------------------------------------


def test_heimnetz_mit_eigener_ca(inst: Installation) -> None:
    lauf = heimnetz(
        inst,
        "--ohne-rueckfragen",
        "--netz",
        "heimnetz",
        "--rechnername",
        "Finanzen.Fritz.Box",
        "--ip",
        IP,
    )
    assert lauf.code == 0, lauf.fehler

    werte = inst.env_werte()
    assert werte["COMPOSE_PROFILES"] == ["heimnetz"]
    assert werte["FINANZMANAGER_COOKIE_SECURE"] == ["1"]
    assert werte["FINANZMANAGER_RECHNERNAME"] == [NAME]
    assert werte["FINANZMANAGER_RECHNER_IP"] == [IP]
    assert werte["FINANZMANAGER_HTTPS_PORT"] == ["443"]
    assert werte["FINANZMANAGER_ZERTIFIKAT"] == ["eigene-ca"]
    assert werte["FINANZMANAGER_ZERTIFIKATSORDNER"] == [""]
    assert stat.S_IMODE(inst.env_datei.stat().st_mode) == 0o600

    assert inst.gestartet() == [
        "docker compose up --build --detach --wait | PROFILE=heimnetz COOKIE=1"
        f" NAME={NAME} IP={IP} PORT=443 ZERT=eigene-ca ORDNER="
    ]
    # Nur der öffentliche Teil, für alle lesbar, damit er auf die Geräte kopiert werden kann.
    stamm = inst.ordner / STAMMZERTIFIKAT
    assert stamm.read_text(encoding="utf-8") == STAMM_PEM
    assert stat.S_IMODE(stamm.stat().st_mode) == 0o644
    assert not (inst.ordner / f"{STAMMZERTIFIKAT}.neu").exists()

    # Die HTTPS-Prüfung läuft im Backend gegen das Stammzertifikat mit dem Rechnernamen.
    aufrufe = inst.aufrufe()
    assert (
        "docker run --rm -i --network finanzmanager_https --entrypoint python"
        f" ghcr.io/attrappe/backend@sha256:0 - {NAME} eigene-ca"
    ) in aufrufe
    probe = Path(f"{inst.protokoll}.probe").read_text(encoding="utf-8")
    assert probe.startswith(f'STAMM = """{STAMM_PEM.rstrip()}"""\n')
    assert "server_hostname=name" in probe
    assert not any("rm --stop" in a for a in aufrufe)

    assert f"Der Finanzmanager läuft: https://{NAME}\n" in lauf.aus
    assert f"oder über die IP-Adresse: https://{IP}\n" in lauf.aus
    assert "Der Browser darf auf einem anderen Gerät im Heimnetz laufen" in lauf.aus
    assert f"{inst.ordner}/{STAMMZERTIFIKAT}" in lauf.aus
    assert f"SHA-256: {FINGERABDRUCK}" in lauf.aus
    assert "„Betrieb im Heimnetz“" in lauf.aus
    assert "Auf diesem Rechner zusätzlich: http://127.0.0.1:8080" in lauf.aus
    assert "ACHTUNG" not in lauf.aus
    # Am Ende noch einmal, nach der Wiederherstellungsprobe.
    assert lauf.aus.index("7. Wiederherstellungsprobe") < lauf.aus.rindex(STAMMZERTIFIKAT)


def test_heimnetz_mit_eigenem_port_ohne_ip(inst: Installation) -> None:
    lauf = heimnetz(
        inst, "--ohne-rueckfragen", "--netz=heimnetz", f"--rechnername={NAME}", "--https-port=8443"
    )
    assert lauf.code == 0, lauf.fehler
    assert letzter(inst, "FINANZMANAGER_HTTPS_PORT") == "8443"
    assert letzter(inst, "FINANZMANAGER_RECHNER_IP") == ""
    assert f"Der Finanzmanager läuft: https://{NAME}:8443\n" in lauf.aus
    assert "IP-Adresse" not in lauf.aus


def test_heimnetz_mit_rueckfragen(inst: Installation) -> None:
    # Ziel, Uhrzeit, Erreichbarkeit, Name, IP, Port, Zertifikat.
    lauf = heimnetz(inst, eingabe=f"\n\n2\n{NAME}\n{IP}\n8443\n\n")
    assert lauf.code == 0, lauf.fehler
    assert "Erreichbar 1 = nur auf diesem Rechner, 2 = im Heimnetz über HTTPS [1]" in lauf.fehler
    assert "Name des Rechners im Heimnetz, etwa finanzen.fritz.box: " in lauf.fehler
    assert "[keine]" in lauf.fehler
    assert "Port für HTTPS [443]" in lauf.fehler
    assert "[eigene-ca]" in lauf.fehler
    assert letzter(inst, "COMPOSE_PROFILES") == "heimnetz"
    assert letzter(inst, "FINANZMANAGER_RECHNER_IP") == IP
    assert letzter(inst, "FINANZMANAGER_HTTPS_PORT") == "8443"

    # Beim nächsten Mal sind die bisherigen Angaben die Vorgaben.
    lauf = heimnetz(inst, eingabe="\n\n\n\n\n\n\n")
    assert lauf.code == 0, lauf.fehler
    assert "über HTTPS [2]" in lauf.fehler
    assert f"[{NAME}]" in lauf.fehler
    assert f"[{IP}]" in lauf.fehler
    assert "[8443]" in lauf.fehler
    assert letzter(inst, "FINANZMANAGER_HTTPS_PORT") == "8443"


def test_wiederholung_behaelt_heimnetz_und_stammzertifikat(inst: Installation) -> None:
    assert (
        heimnetz(inst, "--ohne-rueckfragen", "--netz", "heimnetz", "--rechnername", NAME).code == 0
    )
    vorher = inst.env_werte()
    lauf = heimnetz(inst, "--ohne-rueckfragen")
    assert lauf.code == 0, lauf.fehler
    nachher = inst.env_werte()
    for name in (*PASSWOERTER, "COMPOSE_PROFILES", "FINANZMANAGER_RECHNERNAME"):
        assert nachher[name] == vorher[name]
    assert inst.gestartet()[-1].startswith(
        "docker compose up --build --detach --wait | PROFILE=heimnetz COOKIE=1"
    )
    assert "ACHTUNG" not in lauf.aus


def test_neues_stammzertifikat_wird_gemeldet(inst: Installation, tmp_path: Path) -> None:
    """Ging das Volume der Zertifizierungsstelle verloren, braucht jedes Gerät das neue."""
    assert (
        heimnetz(inst, "--ohne-rueckfragen", "--netz", "heimnetz", "--rechnername", NAME).code == 0
    )
    neu = tmp_path / "neu.pem"
    neu.write_text(STAMM_PEM.replace("attrappe", "anderecas"), encoding="utf-8")
    lauf = heimnetz(inst, "--ohne-rueckfragen", ATTRAPPE_STAMM=str(neu))
    assert lauf.code == 0, lauf.fehler
    assert "ACHTUNG: Das Stammzertifikat ist neu" in lauf.aus
    assert (inst.ordner / STAMMZERTIFIKAT).read_text(encoding="utf-8") == neu.read_text(
        encoding="utf-8"
    )


def test_privater_schluessel_statt_stammzertifikat(inst: Installation, tmp_path: Path) -> None:
    falsch = tmp_path / "falsch.pem"
    falsch.write_text(STAMM_PEM + "-----BEGIN PRIVATE KEY-----\nAAAA\n", encoding="utf-8")
    lauf = heimnetz(
        inst,
        "--ohne-rueckfragen",
        "--netz",
        "heimnetz",
        "--rechnername",
        NAME,
        ATTRAPPE_STAMM=str(falsch),
    )
    assert lauf.code == 1
    assert "privater Schlüssel" in lauf.fehler
    assert not (inst.ordner / STAMMZERTIFIKAT).exists()
    assert not (inst.ordner / f"{STAMMZERTIFIKAT}.neu").exists()


def test_https_antwortet_nicht(inst: Installation) -> None:
    lauf = heimnetz(
        inst,
        "--ohne-rueckfragen",
        "--netz",
        "heimnetz",
        "--rechnername",
        NAME,
        ATTRAPPE_HTTPS="nein",
    )
    assert lauf.code == 1
    assert "antwortet nicht über HTTPS" in lauf.fehler
    assert "docker compose logs https" in lauf.fehler
    # Bis zu einer Minute: 30 Versuche mit 2 Sekunden Pause.
    assert inst.aufrufe().count("sleep 2") == 29


BELEGT = (
    "failed to set up container networking: driver failed programming external connectivity on"
    " endpoint finanzmanager-https-1 (0a1b): failed to bind host port 0.0.0.0:443/tcp:"
    " address already in use"
)
# Docker Desktop unter macOS, wenn ein anderer Container den Port hält.
VERGEBEN = "Bind for 0.0.0.0:443 failed: port is already allocated"
# Docker ohne Root (RootlessKit) und Ports unter 1024.
NICHT_ERLAUBT = (
    "driver failed programming external connectivity on endpoint finanzmanager-https-1 (0a1b):"
    " error while calling RootlessKit PortManager.AddPort(): cannot expose privileged port 443,"
    " you can add 'net.ipv4.ip_unprivileged_port_start=443' to /etc/sysctl.conf"
)


@pytest.mark.parametrize(
    ("startfehler", "meldung"),
    [
        (BELEGT, "Port 443 für HTTPS ist auf diesem Rechner schon belegt"),
        (VERGEBEN, "Port 443 für HTTPS ist auf diesem Rechner schon belegt"),
        (NICHT_ERLAUBT, "Port 443 für HTTPS darf Docker hier nicht öffnen"),
    ],
)
def test_https_port_nicht_zu_oeffnen(inst: Installation, startfehler: str, meldung: str) -> None:
    """Statt nur „Der Start ist gescheitert“: Port und Ausweg; danach geht es ohne Handarbeit."""
    lauf = heimnetz(
        inst,
        "--ohne-rueckfragen",
        "--netz",
        "heimnetz",
        "--rechnername",
        NAME,
        ATTRAPPE_HTTPS_FEHLER=startfehler,
    )
    assert lauf.code == 1
    assert meldung in lauf.fehler
    assert "installer/linux/install.sh --https-port 8443" in lauf.fehler
    assert f"https://{NAME}:8443" in lauf.fehler
    assert "installer/linux/install.sh --netz lokal" in lauf.fehler
    # Kein Stammzertifikat, keine HTTPS-Prüfung: Der Dienst lief nie.
    assert not (inst.ordner / STAMMZERTIFIKAT).exists()
    assert not any("backend python" in a for a in inst.aufrufe())
    # Die .env nennt schon den Heimnetz-Betrieb mit dem gescheiterten Port.
    assert letzter(inst, "COMPOSE_PROFILES") == "heimnetz"
    assert letzter(inst, "FINANZMANAGER_HTTPS_PORT") == "443"

    # Erneuter Aufruf mit anderem Port: Name und übrige Angaben kommen aus der .env.
    lauf = heimnetz(inst, "--ohne-rueckfragen", "--https-port", "8443")
    assert lauf.code == 0, lauf.fehler
    assert letzter(inst, "FINANZMANAGER_HTTPS_PORT") == "8443"
    assert f"Der Finanzmanager läuft: https://{NAME}:8443\n" in lauf.aus


def test_nach_gescheitertem_port_zurueck_auf_lokal(inst: Installation) -> None:
    args = ("--ohne-rueckfragen", "--netz", "heimnetz", "--rechnername", NAME)
    assert heimnetz(inst, *args, ATTRAPPE_HTTPS_FEHLER=BELEGT).code == 1
    lauf = heimnetz(inst, "--ohne-rueckfragen", "--netz", "lokal")
    assert lauf.code == 0, lauf.fehler
    # Der angelegte, nie gestartete Dienst wird entfernt.
    assert "docker compose rm --stop --force https" in inst.aufrufe()
    assert not https_laeuft(inst)
    assert letzter(inst, "COMPOSE_PROFILES") == ""
    assert letzter(inst, "FINANZMANAGER_COOKIE_SECURE") == ""
    assert "Der Finanzmanager läuft: http://127.0.0.1:8080" in lauf.aus


def test_anderer_startfehler_bleibt_allgemein(inst: Installation) -> None:
    lauf = heimnetz(
        inst,
        "--ohne-rueckfragen",
        "--netz",
        "heimnetz",
        "--rechnername",
        NAME,
        ATTRAPPE_HTTPS_FEHLER="error mounting /etc/caddy/Caddyfile: not a directory",
    )
    assert lauf.code == 1
    assert "Der Start ist gescheitert. Protokolle: docker compose logs" in lauf.fehler
    assert "--https-port" not in lauf.fehler


# --- Installer: zurück zu „nur dieser Rechner“ -------------------------------------------------


def test_zurueck_auf_lokal_entfernt_den_https_dienst(inst: Installation) -> None:
    assert (
        heimnetz(inst, "--ohne-rueckfragen", "--netz", "heimnetz", "--rechnername", NAME).code == 0
    )
    assert https_laeuft(inst)
    vorher = inst.env_werte()

    lauf = heimnetz(inst, "--ohne-rueckfragen", "--netz", "lokal")
    assert lauf.code == 0, lauf.fehler
    assert not https_laeuft(inst)
    aufrufe = inst.aufrufe()
    rm = aufrufe.index("docker compose rm --stop --force https")
    assert rm < max(i for i, a in enumerate(aufrufe) if a.startswith("docker compose up "))
    # Leer exportiert: Ein Profil aus der Umgebung gilt in diesem Aufruf nicht mehr.
    assert inst.gestartet()[-1].startswith(
        "docker compose up --build --detach --wait | PROFILE= COOKIE= "
    )
    nachher = inst.env_werte()
    assert nachher["COMPOSE_PROFILES"] == [""]
    assert nachher["FINANZMANAGER_COOKIE_SECURE"] == [""]
    # Daten und Passwörter bleiben; die Angaben zum Heimnetz bleiben als Vorgabe.
    for name in (*PASSWOERTER, "FINANZMANAGER_SICHERUNGSZIEL", "FINANZMANAGER_RECHNERNAME"):
        assert nachher[name] == vorher[name]
    assert "Der Finanzmanager läuft: http://127.0.0.1:8080" in lauf.aus
    assert "Der HTTPS-Dienst für das Heimnetz ist angehalten und entfernt." in lauf.aus
    assert "Betrieb im Heimnetz" not in lauf.aus
    # Keine HTTPS-Prüfung mehr; die Frage nach dem Haushalt (/api/sitzung) bleibt im Backend.
    assert not any("backend python" in a and "/api/sitzung" not in a for a in aufrufe[rm:])

    # Und wieder ins Heimnetz: die bisherigen Angaben gelten.
    lauf = heimnetz(inst, "--ohne-rueckfragen", "--netz", "heimnetz")
    assert lauf.code == 0, lauf.fehler
    assert f"https://{NAME}" in lauf.aus


def test_alte_env_ohne_heimnetz_bleibt_unveraendert(inst: Installation) -> None:
    """Betriebsart 1 ist die Vorgabe; eine ältere .env bekommt keine neuen Zeilen."""
    env = (
        f"POSTGRES_PASSWORT={'1' * 48}\nFINANZMANAGER_SICHERUNGSZIEL=./sicherungen\n"
        "FINANZMANAGER_SICHERUNG_UHRZEIT=03:30\nFINANZMANAGER_EINMALCODE=MNPQ-RSTU-VWXY\n"
    )
    inst.env_datei.write_text(env, encoding="utf-8")
    lauf = heimnetz(inst, "--ohne-rueckfragen")
    assert lauf.code == 0, lauf.fehler
    assert inst.env_datei.read_text(encoding="utf-8") == env
    assert inst.gestartet()[-1].startswith(
        "docker compose up --build --detach --wait | PROFILE= COOKIE= "
    )
    assert "docker compose rm --stop --force https" not in inst.aufrufe()
    assert not (inst.ordner / STAMMZERTIFIKAT).exists()


# --- Installer: ungültige Angaben --------------------------------------------------------------


@pytest.mark.parametrize(
    ("args", "meldung"),
    [
        (("--netz", "irgendwo"), "lokal (1) oder heimnetz (2) erwartet"),
        (("--netz", "lokal", "--rechnername", NAME), "gelten nur im Heimnetz"),
        (("--netz", "lokal", "--https-port", "8443"), "gelten nur im Heimnetz"),
        (("--rechnername", NAME), "gelten nur im Heimnetz"),
        (("--netz", "heimnetz"), "braucht der Finanzmanager den Namen des Rechners"),
        (
            ("--netz", "heimnetz", "--rechnername", "finanzen_pc.fritz.box"),
            "Ungültiger Rechnername",
        ),
        (("--netz", "heimnetz", "--rechnername", "-finanzen.box"), "Ungültiger Rechnername"),
        (("--netz", "heimnetz", "--rechnername", "finanzen..box"), "Ungültiger Rechnername"),
        (("--netz", "heimnetz", "--rechnername", "a" * 64), "Ungültiger Rechnername"),
        (("--netz", "heimnetz", "--rechnername", IP), "die IP-Adresse gehört zu --ip"),
        (("--netz", "heimnetz", "--rechnername", "localhost"), "localhost ist kein Name"),
        (
            ("--netz", "heimnetz", "--rechnername", NAME, "--ip", "192.168.178.256"),
            "IPv4-Adresse erwartet",
        ),
        (("--netz", "heimnetz", "--rechnername", NAME, "--ip", "fd00::1"), "IPv4-Adresse erwartet"),
        (
            ("--netz", "heimnetz", "--rechnername", NAME, "--https-port", "0"),
            "Port zwischen 1 und 65535",
        ),
        (
            ("--netz", "heimnetz", "--rechnername", NAME, "--https-port", "65536"),
            "Port zwischen 1 und 65535",
        ),
        (
            ("--netz", "heimnetz", "--rechnername", NAME, "--https-port", "44 3"),
            "Port zwischen 1 und 65535",
        ),
        (
            ("--netz", "heimnetz", "--rechnername", NAME, "--https-port", "8080"),
            "belegt schon die Oberfläche",
        ),
        (("--netz",), "--netz braucht einen Wert"),
        (("--rechnername=",), "--rechnername braucht einen Wert"),
    ],
)
def test_ungueltige_angaben(inst: Installation, args: tuple[str, ...], meldung: str) -> None:
    lauf = heimnetz(inst, "--ohne-rueckfragen", *args)
    assert lauf.code == 1
    assert meldung in lauf.fehler
    assert inst.gestartet() == []
    if inst.env_datei.exists():
        assert "COMPOSE_PROFILES" not in inst.env_werte()


def test_hilfe_nennt_die_angaben_zum_heimnetz(inst: Installation) -> None:
    lauf = heimnetz(inst, "--help")
    assert lauf.code == 0
    for angabe in (
        "--netz lokal|heimnetz",
        "--rechnername",
        "--ip",
        "--https-port",
        "--zertifikat",
    ):
        assert angabe in lauf.aus


# --- Installer: eigene Zertifikatsdateien ------------------------------------------------------


def _schluessel() -> ec.EllipticCurvePrivateKey:
    return ec.generate_private_key(ec.SECP256R1())


def _zertifikat(
    schluessel: ec.EllipticCurvePrivateKey,
    namen: list[x509.GeneralName],
    *,
    ab: datetime.timedelta = datetime.timedelta(days=-1),
    bis: datetime.timedelta = datetime.timedelta(days=365),
) -> x509.Certificate:
    jetzt = datetime.datetime.now(datetime.UTC)
    inhaber = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "Testzertifikat")])
    bauer = (
        x509.CertificateBuilder()
        .subject_name(inhaber)
        .issuer_name(inhaber)
        .public_key(schluessel.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(jetzt + ab)
        .not_valid_after(jetzt + bis)
    )
    if namen:
        bauer = bauer.add_extension(x509.SubjectAlternativeName(namen), critical=False)
    return bauer.sign(schluessel, hashes.SHA256())


def lege_ab(
    ordner: Path,
    *,
    namen: list[x509.GeneralName] | None = None,
    bis: datetime.timedelta = datetime.timedelta(days=365),
    ab: datetime.timedelta = datetime.timedelta(days=-1),
    passwort: bytes | None = None,
    fremder_schluessel: bool = False,
    rechte: int = 0o600,
) -> Path:
    if namen is None:
        namen = [x509.DNSName(NAME), x509.IPAddress(ipaddress.IPv4Address(IP))]
    ordner.mkdir(parents=True, exist_ok=True)
    schluessel = _schluessel()
    zert = _zertifikat(_schluessel() if fremder_schluessel else schluessel, namen, ab=ab, bis=bis)
    (ordner / "zertifikat.pem").write_bytes(zert.public_bytes(serialization.Encoding.PEM))
    verschluesselung: serialization.KeySerializationEncryption = (
        serialization.BestAvailableEncryption(passwort)
        if passwort
        else serialization.NoEncryption()
    )
    pfad = ordner / "schluessel.pem"
    pfad.write_bytes(
        schluessel.private_bytes(
            serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, verschluesselung
        )
    )
    pfad.chmod(rechte)
    return ordner


def mit_dateien(inst: Installation, ordner: Path, *args: str) -> Lauf:
    return heimnetz(
        inst,
        "--ohne-rueckfragen",
        "--netz",
        "heimnetz",
        "--rechnername",
        NAME,
        "--zertifikat",
        str(ordner),
        *args,
    )


def test_eigene_zertifikatsdateien(inst: Installation, tmp_path: Path) -> None:
    ordner = lege_ab(tmp_path / "zert")
    lauf = mit_dateien(inst, ordner, "--ip", IP)
    assert lauf.code == 0, lauf.fehler
    werte = inst.env_werte()
    assert werte["FINANZMANAGER_ZERTIFIKAT"] == ["dateien"]
    assert werte["FINANZMANAGER_ZERTIFIKATSORDNER"] == [str(ordner)]
    aufrufe = inst.aufrufe()
    # Caddy liest die Dateien nur beim Start; ausgetauschte gelten erst nach dem Neustart.
    assert "docker compose restart https" in aufrufe
    assert (
        "docker run --rm -i --network finanzmanager_https --entrypoint python"
        f" ghcr.io/attrappe/backend@sha256:0 - {NAME} dateien"
    ) in aufrufe
    assert not any("https cat" in a for a in aufrufe)
    assert not (inst.ordner / STAMMZERTIFIKAT).exists()
    assert f"Zertifikat: deine Dateien aus {ordner}" in lauf.aus
    assert "HINWEIS: zertifikat.pem läuft" not in lauf.aus

    # Wiederholung ohne Angaben: der Ordner bleibt die Vorgabe.
    lauf = heimnetz(inst, "--ohne-rueckfragen")
    assert lauf.code == 0, lauf.fehler
    assert letzter(inst, "FINANZMANAGER_ZERTIFIKATSORDNER") == str(ordner)


def test_zertifikat_mit_platzhalter(inst: Installation, tmp_path: Path) -> None:
    ordner = lege_ab(tmp_path / "zert", namen=[x509.DNSName("*.fritz.box")])
    assert mit_dateien(inst, ordner).code == 0


def test_platzhalter_gilt_nur_fuer_eine_stufe(inst: Installation, tmp_path: Path) -> None:
    ordner = lege_ab(tmp_path / "zert", namen=[x509.DNSName("*.box")])
    lauf = mit_dateien(inst, ordner)
    assert lauf.code == 1
    assert f"zertifikat.pem gilt nicht für {NAME}. Es nennt: DNS:*.box" in lauf.fehler


def test_zertifikat_laeuft_bald_ab(inst: Installation, tmp_path: Path) -> None:
    ordner = lege_ab(tmp_path / "zert", bis=datetime.timedelta(days=10))
    lauf = mit_dateien(inst, ordner)
    assert lauf.code == 0, lauf.fehler
    assert "HINWEIS: zertifikat.pem läuft in weniger als 30 Tagen ab" in lauf.aus


def _ohne_zertifikat(ordner: Path) -> Path:
    lege_ab(ordner)
    (ordner / "zertifikat.pem").unlink()
    return ordner


def _ohne_schluessel(ordner: Path) -> Path:
    lege_ab(ordner)
    (ordner / "schluessel.pem").unlink()
    return ordner


def _kein_pem(ordner: Path) -> Path:
    lege_ab(ordner)
    (ordner / "zertifikat.pem").write_text("kein Zertifikat\n", encoding="utf-8")
    return ordner


Anlage = Callable[[Path], Path]
# Wie die Dateien falsch sind, zusätzliche Angaben, erwartete Meldung.
FALSCHE_DATEIEN: dict[str, tuple[Anlage, tuple[str, ...], str]] = {
    "ordner-fehlt": (lambda o: o, (), "Den Ordner mit den Zertifikatsdateien gibt es nicht"),
    "zertifikat-fehlt": (_ohne_zertifikat, (), "fehlt zertifikat.pem"),
    "schluessel-fehlt": (_ohne_schluessel, (), "fehlt schluessel.pem"),
    "gruppe-liest": (lambda o: lege_ab(o, rechte=0o640), (), "chmod 600"),
    "andere-lesen": (lambda o: lege_ab(o, rechte=0o604), (), "chmod 600"),
    "kein-pem": (_kein_pem, (), "kein Zertifikat im PEM-Format"),
    "mit-passwort": (lambda o: lege_ab(o, passwort=b"geheim"), (), "ohne Passwort"),
    "fremder-schluessel": (
        lambda o: lege_ab(o, fremder_schluessel=True),
        (),
        "gehören nicht zusammen",
    ),
    "abgelaufen": (
        lambda o: lege_ab(o, bis=datetime.timedelta(days=-1), ab=datetime.timedelta(days=-30)),
        (),
        "ist abgelaufen",
    ),
    "anderer-name": (
        lambda o: lege_ab(o, namen=[x509.DNSName("anderer.fritz.box")]),
        (),
        "gilt nicht für finanzen.fritz.box",
    ),
    "ohne-namen": (lambda o: lege_ab(o, namen=[]), (), "Es nennt: keinen Namen"),
    "ohne-ip": (
        lambda o: lege_ab(o, namen=[x509.DNSName(NAME)]),
        ("--ip", IP),
        "gilt nicht für die IP-Adresse",
    ),
}


@pytest.mark.parametrize("fall", FALSCHE_DATEIEN)
def test_ungueltige_zertifikatsdateien(inst: Installation, tmp_path: Path, fall: str) -> None:
    anlegen, args, meldung = FALSCHE_DATEIEN[fall]
    ordner = anlegen(tmp_path / "zert")
    lauf = mit_dateien(inst, ordner, *args)
    assert lauf.code == 1
    assert meldung in lauf.fehler
    assert inst.gestartet() == []
    assert "COMPOSE_PROFILES" not in inst.env_werte()


# --- docker-compose.yml und Caddyfile ----------------------------------------------------------


def _compose() -> dict[str, Any]:
    return cast(
        dict[str, Any], yaml.safe_load((REPO / "docker-compose.yml").read_text(encoding="utf-8"))
    )


def _caddyfile() -> str:
    text = (REPO / "betrieb" / "Caddyfile").read_text(encoding="utf-8")
    return "\n".join(zeile.split("#", 1)[0] for zeile in text.splitlines())


def test_backend_bekommt_cookie_secure() -> None:
    """Der Installer setzt FINANZMANAGER_COOKIE_SECURE=1; Compose reicht es an das Backend."""
    umgebung = _compose()["services"]["backend"]["environment"]
    assert umgebung["FINANZMANAGER_COOKIE_SECURE"] == "${FINANZMANAGER_COOKIE_SECURE:-}"


def test_nur_das_backend_bekommt_den_einmalcode() -> None:
    """install.sh und ausprobieren.sh legen FINANZMANAGER_EINMALCODE in der .env an; nur der
    Dienst, der die Einrichtung annimmt, kennt ihn (Fachkonzept 11.2)."""
    dienste = _compose()["services"]
    umgebung = dienste["backend"]["environment"]
    assert umgebung["FINANZMANAGER_EINMALCODE"] == "${FINANZMANAGER_EINMALCODE:-}"
    andere = [
        name
        for name, dienst in dienste.items()
        if name != "backend" and "EINMALCODE" in str(dienst.get("environment", ""))
    ]
    assert andere == []


def test_https_dienst_nur_im_profil_heimnetz() -> None:
    dienste = _compose()["services"]
    https = dienste["https"]
    assert https["profiles"] == ["heimnetz"]
    assert re.fullmatch(r"caddy:[0-9.]+-alpine@sha256:[0-9a-f]{64}", https["image"])
    assert https["ports"] == ["${FINANZMANAGER_HTTPS_PORT:-443}:443"]
    assert "./betrieb/Caddyfile:/etc/caddy/Caddyfile:ro" in https["volumes"]
    assert "zertifizierungsstelle:/data" in https["volumes"]
    assert "zertifizierungsstelle" in _compose()["volumes"]
    # Kein anderer Dienst gehört zum Profil: Ohne es läuft alles wie bisher.
    assert [n for n, d in dienste.items() if "heimnetz" in d.get("profiles", [])] == ["https"]


def test_nur_https_ist_von_aussen_erreichbar() -> None:
    """Alle anderen veröffentlichten Ports hängen an 127.0.0.1; HTTP nach außen gibt es nicht."""
    for name, dienst in _compose()["services"].items():
        for port in dienst.get("ports", []):
            if name == "https":
                assert not str(port).startswith("${FINANZMANAGER_HTTP_")
                assert str(port).endswith(":443")
            else:
                assert str(port).startswith("127.0.0.1:"), (name, port)


def test_caddyfile_upload_grenze_wie_nginx() -> None:
    nginx = (REPO / "betrieb" / "nginx.conf").read_text(encoding="utf-8")
    grenze_nginx = re.search(r"client_max_body_size\s+(\d+)m;", nginx)
    grenze_caddy = re.search(r"max_size\s+(\d+)MiB", _caddyfile())
    assert grenze_nginx is not None
    assert grenze_caddy is not None
    assert grenze_caddy.group(1) == grenze_nginx.group(1)


def test_caddyfile_ohne_eigene_zeitgrenzen() -> None:
    """Maßgeblich bleiben die Zeitgrenzen von nginx; Caddy setzt keine kürzeren."""
    assert "timeout" not in _caddyfile()


def test_caddyfile_hsts_tls_und_kein_http() -> None:
    caddy = _caddyfile()
    assert 'Strict-Transport-Security "max-age=31536000"' in caddy
    assert "includeSubDomains" not in caddy
    assert caddy.count("protocols tls1.2 tls1.3") == 2
    assert "disable_redirects" in caddy
    assert "admin off" in caddy
    assert "skip_install_trust" in caddy
    # Die übrigen Sicherheits-Header setzt nginx; Caddy setzt sie nicht ein zweites Mal.
    for kopf in (
        "Content-Security-Policy",
        "X-Frame-Options",
        "X-Content-Type-Options",
        "Referrer-Policy",
    ):
        assert kopf not in caddy
    assert "reverse_proxy frontend:80" in caddy


# Adresskette der Sperre je Gerät (Fachkonzept 11.1). Dass Caddy X-Forwarded-For überschreibt und
# nginx nur von Caddy übernimmt, belegt die CI mit den echten Images (Job „Adresskette“,
# .github/skripte/kette-pruefen.sh); hier nur, dass die Dateien zueinander passen.


def _nginx() -> str:
    text = (REPO / "betrieb" / "nginx.conf").read_text(encoding="utf-8")
    return "\n".join(zeile.split("#", 1)[0] for zeile in text.splitlines())


def test_nginx_laesst_nur_eigene_quellen_zu() -> None:
    """Content-Security-Policy (Fachkonzept 11.1); dass die Oberfläche damit läuft, prüft die CI."""
    (wert,) = re.findall(r'add_header Content-Security-Policy "([^"]+)" always;', _nginx())
    richtlinie = {
        name: set(quellen)
        for name, *quellen in (teil.split() for teil in wert.split(";") if teil.strip())
    }
    assert richtlinie["default-src"] == {"'none'"}
    assert richtlinie["object-src"] == {"'none'"}
    assert richtlinie["frame-ancestors"] == {"'none'"}
    for name in ("script-src", "style-src", "font-src", "connect-src"):
        assert richtlinie[name] == {"'self'"}, name
    # Nichts Fremdes, keine Platzhalter und nichts Eingebettetes, auch nicht in anderen Angaben.
    alle = set[str]().union(*richtlinie.values())
    assert alle <= {"'none'", "'self'", "blob:", "data:"}
    # add_header in einem location-Block verdrängte alle Kopfzeilen des Servers.
    assert _nginx().count("add_header") == 4


def _https_netz() -> tuple[ipaddress.IPv4Network, ipaddress.IPv4Network, ipaddress.IPv4Address]:
    compose = _compose()
    (ipam,) = compose["networks"]["https"]["ipam"]["config"]
    netz = ipaddress.IPv4Network(ipam["subnet"])
    bereich = ipaddress.IPv4Network(ipam["ip_range"])
    caddy = ipaddress.IPv4Address(compose["services"]["https"]["networks"]["https"]["ipv4_address"])
    return netz, bereich, caddy


def test_caddy_hat_feste_adresse_ausserhalb_des_dynamischen_bereichs() -> None:
    netz, bereich, caddy = _https_netz()
    assert netz.is_private
    assert bereich.subnet_of(netz)
    assert caddy in netz
    # Sonst bekäme die zuerst startende Oberfläche die Adresse von Caddy.
    assert caddy not in bereich
    assert caddy not in (netz.network_address, netz.broadcast_address, netz.network_address + 1)


def test_readme_nennt_das_feste_netz() -> None:
    """Die Fehlersuche im README nennt den Bereich aus docker-compose.yml und seine Adressen."""
    netz, _, _ = _https_netz()
    readme = (REPO / "README.md").read_text(encoding="utf-8")
    fehlersuche = readme.split("## Fehlersuche", 1)[1].split("\n## ", 1)[0]
    assert f"`{netz}`" in fehlersuche
    assert f"`{netz.network_address}` bis `{netz.broadcast_address}`" in fehlersuche
    assert "Pool overlaps with other one on this address space" in fehlersuche


def test_nur_oberflaeche_und_caddy_im_netz_https() -> None:
    dienste = _compose()["services"]
    assert list(dienste["https"]["networks"]) == ["https"]
    assert dienste["frontend"]["networks"] == ["default", "https"]
    im_netz = [
        name for name, dienst in dienste.items() if "https" in (dienst.get("networks") or [])
    ]
    assert sorted(im_netz) == ["frontend", "https"]


def test_nginx_uebernimmt_die_adresse_nur_von_caddy() -> None:
    _, _, caddy = _https_netz()
    nginx = _nginx()
    karte = re.search(r"map \$remote_addr \$finanzmanager_geraet \{([^}]*)\}", nginx)
    assert karte is not None
    eintraege = [e.split() for e in karte.group(1).split(";") if e.strip()]
    assert eintraege == [[str(caddy), "$http_x_forwarded_for"], ["default", '""']]
    assert "proxy_set_header X-Real-IP $finanzmanager_geraet;" in nginx
    assert 'proxy_set_header X-Forwarded-For "";' in nginx
    assert 'proxy_set_header Forwarded "";' in nginx
    # Ohne realip bleibt $remote_addr die Adresse von Caddy, auch in den Protokollen.
    assert "real_ip" not in nginx
    assert "set_real_ip_from" not in nginx


def test_nginx_protokolliert_keine_adresse_eines_geraets() -> None:
    nginx = _nginx()
    formate = re.findall(r"log_format\s+(\w+)\s+'([^']*)'", nginx)
    assert formate == [("finanzmanager", formate[0][1])]
    assert "http_x" not in formate[0][1]
    assert "realip" not in formate[0][1]
    assert re.findall(r"access_log\s+([^;]*);", nginx) == [
        "/var/log/nginx/access.log finanzmanager"
    ]


def test_caddy_vertraut_keinem_proxy() -> None:
    """Ohne trusted_proxies übernimmt Caddy keine Angabe des Clients zu seiner Adresse."""
    caddy = _caddyfile()
    assert "trusted_proxies" not in caddy
    assert "client_ip_headers" not in caddy
    assert "header_up" not in caddy


def test_ci_belegt_die_adresskette() -> None:
    ci = cast(
        dict[str, Any],
        yaml.safe_load((REPO / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")),
    )
    schritte = ci["jobs"]["kette"]["steps"]
    assert [s.get("run") for s in schritte][-1] == ".github/skripte/kette-pruefen.sh"
    assert all("if" not in s and "continue-on-error" not in s for s in schritte)
    skript = (REPO / ".github" / "skripte" / "kette-pruefen.sh").read_text(encoding="utf-8")
    # Dieselben Images und Dateien wie in Compose, keine eigenen.
    assert "docker-compose.yml" in skript
    assert "frontend/Dockerfile" in skript
    assert "betrieb/Caddyfile:/etc/caddy/Caddyfile:ro" in skript
    assert "betrieb/nginx.conf:/etc/nginx/conf.d/default.conf:ro" in skript


def test_caddy_protokolliert_keine_adressen() -> None:
    """Fehlerprotokoll ohne Adresse, Port und Header des Clients (CLAUDE.md, Protokolle)."""
    caddy = _caddyfile()
    protokoll = re.search(r"\n\tlog default \{\n(.*?)\n\t\}\n", caddy, re.S)
    assert protokoll is not None
    for feld in ("remote_ip", "remote_port", "client_ip", "headers"):
        assert f"request>{feld} delete" in protokoll.group(1)
    assert "level INFO" in protokoll.group(1)
    # Nur das eine Protokoll: keine Zugriffsprotokolle an der Site.
    assert caddy.count("log") == caddy.count("log default") + caddy.count("logger")
