# SPDX-License-Identifier: AGPL-3.0-or-later
"""Ausgehende Verbindungen des Chats, Sicherheitsprüfung S1 (Fachkonzept 11.1, E-66).

Kein neuer Port, ausgehend nur zur eingestellten Adresse: Dienste der eigenen Installation sind
gesperrt, der Name wird einmal aufgelöst und geprüft, Weiterleitungen werden nicht verfolgt. Der
Server ist nachgestellt; Adressen und Namen sind erfunden.
"""

import ast
import asyncio
import datetime
import ipaddress
import logging
import ssl
from collections.abc import Sequence
from contextlib import aclosing
from pathlib import Path
from typing import Any, Final

import pytest
import yaml
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import NameOID

from app.kern.sprachmodell import (
    ADAPTER,
    AnbieterError,
    Ausgang,
    Fehlerart,
    Grenzen,
    Netzregel,
    PersonText,
    TextStueck,
    Ziel,
    pruefe_adresse,
)
from app.kern.sprachmodell.netz import Netz, eigene_netze
from tests.kern.sprachmodell.anbieter import (
    SCHLUESSEL,
    Antwort,
    Server,
    als_strom,
    ausgang,
    frage,
    nachgestellter_anbieter,
    ziel,
)

APP: Final = Path(__file__).resolve().parents[3] / "app"
WURZEL: Final = APP.parents[1]
# Netze, an denen der Container im Beispiel hängt: „default“ und „pdf“ von Compose.
EIGENE: Final[frozenset[Netz]] = frozenset(
    {ipaddress.ip_network("172.18.0.0/16"), ipaddress.ip_network("172.19.0.0/16")}
)
STUECK: Final[dict[str, Any]] = {
    "choices": [{"delta": {"content": "Hallo"}, "finish_reason": None}]
}
SCHLUSS: Final[dict[str, Any]] = {"choices": [{"delta": {}, "finish_reason": "stop"}]}


def regel(*adressen: str) -> Netzregel:
    async def loese_auf(_name: str, _port: int) -> Sequence[str]:
        return adressen

    return Netzregel(loese_auf=loese_auf, netze=lambda: EIGENE)


def fehlerart(regel_: Netzregel, *, verschluesselt: bool = True) -> Fehlerart | None:
    try:
        asyncio.run(regel_.ziele("name.test", 443, verschluesselt=verschluesselt))
    except AnbieterError as fehler:
        return fehler.art
    return None


# --- Welche Adressen erlaubt sind ---------------------------------------------------------------


@pytest.mark.parametrize(
    "adresse",
    [
        "127.0.0.1",
        "127.8.8.8",
        "::1",
        "169.254.169.254",
        "fe80::1",
        "0.0.0.0",  # noqa: S104 - geprüfte Adresse, keine Bindung
        "::",
        "224.0.0.1",
        "ff02::1",
        "240.0.0.1",
        "255.255.255.255",
        "192.0.2.10",
        "::ffff:127.0.0.1",
        "::ffff:172.18.0.2",
        "64:ff9b::7f00:1",
        "2002:7f00:1::",
        "172.18.0.2",  # db oder frontend
        "172.19.0.3",  # gotenberg
        "10.207.52.242",  # https
        "fe80::1%eth0",
    ],
)
def test_gesperrte_adressen(adresse: str) -> None:
    for verschluesselt in (True, False):
        assert fehlerart(regel(adresse), verschluesselt=verschluesselt) is Fehlerart.ADRESSE


@pytest.mark.parametrize(
    ("adresse", "auch_http"),
    [
        ("8.8.8.8", False),
        ("2606:4700::1111", False),
        ("100.64.0.7", False),  # geteilter Adressraum: nicht privat, nur HTTPS
        ("192.168.178.20", True),
        ("10.0.0.5", True),
        ("172.17.0.1", True),  # host.docker.internal unter Linux
        ("fd12:3456::7", True),
    ],
)
def test_http_nur_fuer_private_adressen(adresse: str, auch_http: bool) -> None:
    assert fehlerart(regel(adresse)) is None
    erwartet = None if auch_http else Fehlerart.ADRESSE
    assert fehlerart(regel(adresse), verschluesselt=False) is erwartet


def test_eine_gesperrte_adresse_sperrt_den_namen() -> None:
    assert fehlerart(regel("8.8.8.8", "172.18.0.2")) is Fehlerart.ADRESSE


def test_ohne_lesbare_netze_ist_alles_private_gesperrt() -> None:
    async def loese_auf(name: str, _port: int) -> Sequence[str]:
        return [{"privat.test": "192.168.178.20"}.get(name, "8.8.8.8")]

    unklar = Netzregel(loese_auf=loese_auf, netze=lambda: None)
    with pytest.raises(AnbieterError) as fehler:
        asyncio.run(unklar.ziele("privat.test", 443, verschluesselt=True))
    assert fehler.value.art is Fehlerart.ADRESSE
    assert asyncio.run(unklar.ziele("oeffentlich.test", 443, verschluesselt=True)) == ["8.8.8.8"]


def test_unbekannter_name() -> None:
    async def loese_auf(_name: str, _port: int) -> Sequence[str]:
        raise OSError

    assert fehlerart(Netzregel(loese_auf=loese_auf)) is Fehlerart.NICHT_ERREICHBAR


def test_eigene_netze_aus_dem_kern(tmp_path: Path) -> None:
    v4 = tmp_path / "route"
    v4.write_text(
        "Iface\tDestination\tGateway \tFlags\tRefCnt\tUse\tMetric\tMask\t\tMTU\tWindow\tIRTT\n"
        "eth0\t00000000\t010012AC\t0003\t0\t0\t0\t00000000\t0\t0\t0\n"
        "eth0\t000012AC\t00000000\t0001\t0\t0\t0\t0000FFFF\t0\t0\t0\n"
        "eth1\t000013AC\t00000000\t0001\t0\t0\t0\t0000FFFF\t0\t0\t0\n",
        encoding="ascii",
    )
    v6 = tmp_path / "ipv6_route"
    null = "0" * 32
    v6.write_text(
        f"fd000000000000010000000000000000 40 {null} 00 {null} 00000100 00000001 00000000"
        " 00000001     eth0\n"
        f"{null} 00 {null} 00 {null} ffffffff 00000001 00000000 00200200       lo\n",
        encoding="ascii",
    )
    assert eigene_netze(v4, v6) == EIGENE | {ipaddress.ip_network("fd00:0:0:1::/64")}
    assert eigene_netze(v4, tmp_path / "fehlt") == EIGENE
    assert eigene_netze(tmp_path / "fehlt", v6) is None
    v4.write_text("kaputt\nkaputt\n", encoding="ascii")
    assert eigene_netze(v4, v6) is None


def test_eigene_netze_dieses_rechners_sind_lesbar() -> None:
    """Das echte Format des Linux-Kerns, nicht nur das Beispiel oben."""
    netze = eigene_netze()
    assert netze is not None
    assert all(netz.prefixlen > 0 for netz in netze)


# --- Eingegebene Adresse ------------------------------------------------------------------------


def test_adresse_in_einheitlicher_form() -> None:
    assert pruefe_adresse(" http://host.docker.internal:11434/v1/ ") == (
        "http://host.docker.internal:11434/v1"
    )
    assert pruefe_adresse("https://ki.example") == "https://ki.example"


@pytest.mark.parametrize(
    "adresse",
    [
        "",
        "ki.example/v1",
        "ftp://ki.example",
        "file:///etc/passwd",
        "https://",
        "https://nutzer:geheim@ki.example",
        "https://ki.example/v1?key=geheim",
        "https://ki.example/v1#teil",
        "https://ki.example/ v1",
        "https://ki.example:99999",
        "https://ki.example/\nx",
        "https://ki.example/" + "a" * 500,
    ],
)
def test_ungueltige_adresse(adresse: str) -> None:
    with pytest.raises(ValueError, match="Adresse") as fehler:
        pruefe_adresse(adresse)
    assert "geheim" not in str(fehler.value)


# --- Verbindung ---------------------------------------------------------------------------------


@pytest.mark.parametrize("name", ["db", "gotenberg"])
def test_dienste_der_installation_sind_gesperrt(name: str) -> None:
    dienste = {"db": "172.18.0.2", "gotenberg": "172.19.0.3"}

    async def loese_auf(gefragt: str, _port: int) -> Sequence[str]:
        return [dienste[gefragt]]

    ziel_ = Ziel(anbieter="anderer", adresse=f"http://{name}:3000/v1", modell="x")

    async def lauf() -> None:
        weg = Ausgang(regel=Netzregel(loese_auf=loese_auf, netze=lambda: EIGENE))
        async with weg.verbinde() as leitung:
            await ADAPTER["anderer"].modelle(leitung, ziel_)

    with pytest.raises(AnbieterError) as fehler:
        asyncio.run(lauf())
    assert fehler.value.art is Fehlerart.ADRESSE


@pytest.mark.parametrize("status", [301, 302, 307, 308])
def test_weiterleitung_wird_nicht_verfolgt(server: Server, status: int) -> None:
    """Auch nicht zu ``gotenberg``: Nur die eine Anfrage geht hinaus."""
    ort = {"Location": f"http://gotenberg.test:{server.port}/forms"}
    server.antwortet(Antwort([], status, ort), als_strom([STUECK, SCHLUSS]))
    with pytest.raises(AnbieterError) as fehler:
        frage(ziel(server))
    assert fehler.value.art is Fehlerart.WEITERLEITUNG
    assert len(server.anfragen) == 1


def test_name_loest_beim_verbinden_anders_auf(
    server: Server, monkeypatch: pytest.MonkeyPatch
) -> None:
    """DNS-Rebinding: Die zweite Auflösung nennt ``db``. Es gibt keine zweite; verbunden wird mit
    der geprüften Adresse, der Name steht nur noch im Kopf ``Host``."""
    gefragt: list[str] = []

    async def loese_auf(name: str, _port: int) -> Sequence[str]:
        gefragt.append(name)
        return ["127.0.0.1"] if len(gefragt) == 1 else ["172.18.0.2"]

    verbunden: list[object] = []
    urspruenglich = asyncio.BaseEventLoop.getaddrinfo

    async def merke(schleife: Any, host: Any, *args: Any, **kwargs: Any) -> Any:
        verbunden.append(host)
        return await urspruenglich(schleife, host, *args, **kwargs)

    monkeypatch.setattr(asyncio.BaseEventLoop, "getaddrinfo", merke)
    server.antwortet(als_strom([STUECK, SCHLUSS]))
    ziel_ = ziel(server)

    async def lauf() -> None:
        weg = Ausgang(regel=Netzregel(loopback=True, loese_auf=loese_auf))
        async with weg.verbinde() as leitung:
            antwort = ADAPTER["anderer"].antworte(
                leitung, ziel_, anweisung="A", beitraege=[PersonText("F")]
            )
            async with aclosing(antwort) as strom:
                async for _ in strom:
                    pass

    asyncio.run(lauf())
    assert gefragt == ["modell.test"]
    assert "modell.test" not in verbunden
    assert server.anfragen[0].kopf["host"] == f"modell.test:{server.port}"


def test_variablen_der_umgebung_zaehlen_nicht(
    server: Server, monkeypatch: pytest.MonkeyPatch
) -> None:
    for name in ("HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "http_proxy", "all_proxy"):
        monkeypatch.setenv(name, "http://127.0.0.1:9")
    monkeypatch.delenv("NO_PROXY", raising=False)
    monkeypatch.delenv("no_proxy", raising=False)
    server.antwortet(als_strom([STUECK, SCHLUSS]))
    assert frage(ziel(server))[0] == "Hallo"


def test_nicht_erreichbar(server: Server) -> None:
    tot = Ziel(anbieter="anderer", adresse="http://modell.test:9/v1", modell="x")
    with pytest.raises(AnbieterError) as fehler:
        frage(tot)
    assert fehler.value.art is Fehlerart.NICHT_ERREICHBAR


# --- Zertifikat ---------------------------------------------------------------------------------


def _zertifikat(ordner: Path, name: str) -> tuple[Path, ssl.SSLContext]:
    schluessel = ec.generate_private_key(ec.SECP256R1())
    subjekt = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "Test")])
    jetzt = datetime.datetime.now(datetime.UTC)
    zertifikat = (
        x509.CertificateBuilder()
        .subject_name(subjekt)
        .issuer_name(subjekt)
        .public_key(schluessel.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(jetzt - datetime.timedelta(days=1))
        .not_valid_after(jetzt + datetime.timedelta(days=1))
        .add_extension(x509.SubjectAlternativeName([x509.DNSName(name)]), critical=False)
        .add_extension(x509.BasicConstraints(ca=True, path_length=None), critical=True)
        .sign(schluessel, hashes.SHA256())
    )
    datei = ordner / "zertifikat.pem"
    datei.write_bytes(zertifikat.public_bytes(serialization.Encoding.PEM))
    geheim = ordner / "schluessel.pem"
    geheim.write_bytes(
        schluessel.private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.PKCS8,
            serialization.NoEncryption(),
        )
    )
    kontext = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    kontext.minimum_version = ssl.TLSVersion.TLSv1_2
    kontext.load_cert_chain(datei, geheim)
    return datei, kontext


@pytest.mark.parametrize(
    ("name", "vertraut", "erwartet"),
    [
        ("modell.test", True, None),
        ("anderer.test", True, Fehlerart.ZERTIFIKAT),  # gültig, aber für einen anderen Namen
        ("modell.test", False, Fehlerart.ZERTIFIKAT),  # selbst ausgestellt
    ],
)
def test_https_prueft_zertifikat_und_namen(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    name: str,
    vertraut: bool,
    erwartet: Fehlerart | None,
) -> None:
    """Das Zertifikat gilt für den Namen, obwohl mit der geprüften Adresse verbunden wird."""
    datei, kontext = _zertifikat(tmp_path, name)
    # Eine Variable der Umgebung darf keine weitere Zertifizierungsstelle einführen.
    monkeypatch.setenv("SSL_CERT_FILE", str(datei))
    if vertraut:
        pfade = ssl.get_default_verify_paths()._replace(openssl_cafile=str(datei))
        monkeypatch.setattr(ssl, "get_default_verify_paths", lambda: pfade)
    with nachgestellter_anbieter(kontext) as server:
        server.antwortet(als_strom([STUECK, SCHLUSS]))
        adresse = f"https://modell.test:{server.port}/v1"
        ziel_ = Ziel(anbieter="anderer", adresse=adresse, schluessel=SCHLUESSEL, modell="x")
        if erwartet is None:
            assert frage(ziel_)[0] == "Hallo"
            return
        with pytest.raises(AnbieterError) as fehler:
            frage(ziel_)
        assert fehler.value.art is erwartet
        assert server.anfragen == []  # der Schlüssel ging nicht hinaus


# --- Grenzen und Abbruch ------------------------------------------------------------------------


def test_zu_gross(server: Server) -> None:
    server.antwortet(als_strom([STUECK] * 50 + [SCHLUSS]))
    with pytest.raises(AnbieterError) as fehler:
        frage(ziel(server), grenzen=Grenzen(bytes_hoechstens=1000))
    assert fehler.value.art is Fehlerart.GROESSE


def test_zu_lange_auch_mit_lebenszeichen(server: Server) -> None:
    server.antwortet(als_strom([STUECK], haengt=True))
    with pytest.raises(AnbieterError) as fehler:
        frage(ziel(server), grenzen=Grenzen(gesamt=1))
    assert fehler.value.art is Fehlerart.ZEIT
    assert server.getrennt.wait(5)


def test_zu_lange_ohne_daten(server: Server) -> None:
    server.antwortet(Antwort([f"data: {STUECK}\n"], schweigt=True))
    with pytest.raises(AnbieterError) as fehler:
        frage(ziel(server), grenzen=Grenzen(ohne_daten=1))
    assert fehler.value.art is Fehlerart.ZEIT


@pytest.mark.parametrize("weg", ["schliessen", "abbrechen"])
def test_abbruch_beendet_die_anfrage_beim_anbieter(server: Server, weg: str) -> None:
    server.antwortet(als_strom([STUECK], haengt=True))
    ziel_ = ziel(server)
    angekommen: list[str] = []

    async def lies(ein_stueck: bool) -> None:
        async with ausgang().verbinde() as leitung:
            antwort = ADAPTER["anderer"].antworte(
                leitung, ziel_, anweisung="A", beitraege=[PersonText("F")]
            )
            async with aclosing(antwort) as strom:
                async for ereignis in strom:
                    assert isinstance(ereignis, TextStueck)
                    angekommen.append(ereignis.text)
                    if ein_stueck:
                        return

    async def lauf() -> None:
        if weg == "schliessen":
            await lies(ein_stueck=True)
            return
        aufgabe = asyncio.create_task(lies(ein_stueck=False))
        while not angekommen:
            await asyncio.sleep(0.01)
        aufgabe.cancel()
        with pytest.raises(asyncio.CancelledError):
            await aufgabe

    asyncio.run(lauf())
    assert angekommen == ["Hallo"]  # das erste Stück kam an, bevor die Antwort fertig war
    assert server.getrennt.wait(5)


# --- Protokolle und Reichweite ------------------------------------------------------------------


def test_protokoll_nennt_weder_schluessel_noch_adresse(
    server: Server, caplog: pytest.LogCaptureFixture
) -> None:
    server.antwortet(als_strom([STUECK, SCHLUSS]), als_strom([STUECK], haengt=True))
    with caplog.at_level(logging.DEBUG):
        frage(ziel(server))
        with pytest.raises(AnbieterError) as fehler:
            frage(ziel(server), grenzen=Grenzen(gesamt=1))
    alles = caplog.text + repr(fehler.value) + repr(ziel(server))
    for geheim in (SCHLUESSEL, "modell.test", "Hallo", "Frage", "chat/completions"):
        assert geheim not in alles
    assert fehler.value.__cause__ is None
    assert fehler.value.__suppress_context__  # eine Ablaufverfolgung nennt die Ursache nicht


def test_nur_das_netzmodul_baut_verbindungen_auf() -> None:
    """Im ganzen Backend nutzt nur ``netz`` die HTTP-Bibliothek des Chats (S1)."""
    benutzt: set[str] = set()
    for datei in APP.rglob("*.py"):
        for knoten in ast.walk(ast.parse(datei.read_text(encoding="utf-8"))):
            namen: list[str] = []
            if isinstance(knoten, ast.Import):
                namen = [alias.name for alias in knoten.names]
            elif isinstance(knoten, ast.ImportFrom):
                namen = [knoten.module or ""]
            if any(n.split(".")[0] in {"httpx", "httpx2", "httpcore", "httpcore2"} for n in namen):
                benutzt.add(datei.relative_to(APP).as_posix())
    assert benutzt == {"kern/sprachmodell/netz.py"}


def test_compose_nennt_nur_den_eigenen_rechner() -> None:
    """``host.docker.internal`` zeigt unter Linux auf den Rechner der Installation; sonst bekommt
    das Backend keinen Namen, kein Netz und keinen Port dazu."""
    compose = yaml.safe_load((WURZEL / "docker-compose.yml").read_text(encoding="utf-8"))
    backend = compose["services"]["backend"]
    assert backend["extra_hosts"] == ["host.docker.internal:host-gateway"]
    assert "ports" not in backend
    assert backend["networks"] == ["default", "pdf"]
    assert compose["networks"]["https"]["ipam"]["config"][0]["subnet"] == "10.207.52.240/29"
