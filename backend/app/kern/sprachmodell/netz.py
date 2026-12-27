# SPDX-License-Identifier: AGPL-3.0-or-later
"""Ausgehende Verbindungen (Fachkonzept 11.1; E-66, E-73).

Nur der Chat, das Auslesen eines Schreibens und der Kursabruf im Depot bauen Verbindungen nach
außen auf, alle über diesen Weg und nur zur eingestellten Adresse:

- Der Name wird genau einmal aufgelöst. Jede gelieferte Adresse wird geprüft; ist eine davon
  gesperrt, gibt es keine Verbindung. Verbunden wird mit der geprüften Adresse selbst, der Name
  wird danach nicht noch einmal aufgelöst (DNS-Rebinding). Zertifikat und Host gelten weiter für
  den Namen.
- Gesperrt sind Loopback, Link-Local, Multicast, unbestimmte und reservierte Adressen, alle
  Netze, an denen der Container selbst hängt, und das Netz des Dienstes ``https``. Damit sind die
  Dienste der eigenen Compose-Installation gesperrt (``db``, ``gotenberg``, ``frontend``).
- HTTP nur zu privaten Adressen (RFC 1918, ``fc00::/7``), sonst HTTPS mit Prüfung des
  Zertifikats. Die Prüfung lässt sich nicht abschalten.
- Weiterleitungen werden nicht verfolgt, Proxy- und Zertifikatsvariablen der Umgebung nicht
  beachtet, Cookies nicht behalten.
- Grenzen für Zeit und Größe: ``Grenzen``.

Lassen sich die eigenen Netze nicht lesen, gelten alle privaten Adressen als gesperrt.
"""

import asyncio
import ipaddress
import logging
import socket
import ssl
from collections.abc import AsyncGenerator, AsyncIterator, Awaitable, Callable, Generator, Sequence
from contextlib import asynccontextmanager, contextmanager
from dataclasses import dataclass, field
from pathlib import Path
from typing import Final, override

import httpx2

from app.kern.sprachmodell.fehler import AnbieterError, Fehlerart

Adresse = ipaddress.IPv4Address | ipaddress.IPv6Address
Netz = ipaddress.IPv4Network | ipaddress.IPv6Network
Aufloesung = Callable[[str, int], Awaitable[Sequence[str]]]

# Die HTTP-Bibliothek protokolliert sonst Adressen und, bei DEBUG, Kopfzeilen mit dem Schlüssel.
for _name in ("httpx2", "httpcore2"):
    logging.getLogger(_name).setLevel(logging.WARNING)

HOECHSTLAENGE_ADRESSE: Final = 500
PRIVATE_NETZE: Final[tuple[Netz, ...]] = (
    ipaddress.ip_network("10.0.0.0/8"),
    ipaddress.ip_network("172.16.0.0/12"),
    ipaddress.ip_network("192.168.0.0/16"),
    ipaddress.ip_network("fc00::/7"),
)
# Netz des Dienstes „https“ (Caddy) aus docker-compose.yml. Das Backend hängt nicht daran.
NETZ_HTTPS: Final[Netz] = ipaddress.ip_network("10.207.52.240/29")
# Geteilter Adressraum (RFC 6598), etwa in privaten Overlay-Netzen: nicht privat, also nur HTTPS.
GETEILTES_NETZ: Final[Netz] = ipaddress.ip_network("100.64.0.0/10")
# Adressen, die eine IPv4-Adresse enthalten und an ihr zu prüfen sind (RFC 6052).
_NAT64: Final = ipaddress.ip_network("64:ff9b::/96")
_ROUTEN_V4: Final = Path("/proc/net/route")
_ROUTEN_V6: Final = Path("/proc/net/ipv6_route")


@dataclass(frozen=True, slots=True)
class Grenzen:
    """Produkteinstellungen aus Fachkonzept 11.1, keine Rechtsregeln. Zeiten in Sekunden."""

    aufbau: int = 10
    ohne_daten: int = 300
    gesamt: int = 900
    bytes_hoechstens: int = 16 * 1024 * 1024


async def _loese_auf(name: str, port: int) -> Sequence[str]:
    eintraege = await asyncio.get_running_loop().getaddrinfo(name, port, type=socket.SOCK_STREAM)
    return [str(eintrag[4][0]) for eintrag in eintraege]


def _netze_v4(text: str) -> set[Netz]:
    """Direkt erreichbare Netze aus ``/proc/net/route``; die Vorgaberoute zählt nicht."""
    netze: set[Netz] = set()
    for zeile in text.splitlines()[1:]:
        spalten = zeile.split()
        ziel, maske = (int.from_bytes(bytes.fromhex(spalten[i]), "little") for i in (1, 7))
        if maske:
            praefix = maske.bit_count()
            netze.add(ipaddress.IPv4Network((ziel, praefix)))
    return netze


def _netze_v6(text: str) -> set[Netz]:
    netze: set[Netz] = set()
    for zeile in text.splitlines():
        spalten = zeile.split()
        praefix = int(spalten[1], 16)
        if praefix:
            netze.add(ipaddress.IPv6Network((int(spalten[0], 16), praefix)))
    return netze


def eigene_netze(
    routen_v4: Path = _ROUTEN_V4, routen_v6: Path = _ROUTEN_V6
) -> frozenset[Netz] | None:
    """Netze, an denen der Container hängt; ``None``, wenn sie sich nicht lesen lassen."""
    try:
        netze = _netze_v4(routen_v4.read_text(encoding="ascii"))
        if routen_v6.exists():  # fehlt, wenn IPv6 abgeschaltet ist
            netze |= _netze_v6(routen_v6.read_text(encoding="ascii"))
    except (OSError, ValueError, IndexError):
        return None
    return frozenset(netze) if netze else None


def _entpackt(adresse: Adresse) -> Adresse:
    """Die IPv4-Adresse in einer IPv6-Adresse, die eine enthält; sonst sie selbst."""
    if isinstance(adresse, ipaddress.IPv6Address):
        if adresse.ipv4_mapped is not None:
            return adresse.ipv4_mapped
        if adresse.sixtofour is not None:
            return adresse.sixtofour
        if adresse in _NAT64:
            return ipaddress.IPv4Address(int(adresse) & 0xFFFFFFFF)
    return adresse


def ist_privat(adresse: Adresse) -> bool:
    return any(adresse.version == n.version and adresse in n for n in PRIVATE_NETZE)


@dataclass(frozen=True, slots=True)
class Netzregel:
    """Welche Adressen erlaubt sind. ``loopback`` ist nur für Tests mit nachgestelltem Server."""

    loopback: bool = False
    loese_auf: Aufloesung = _loese_auf
    netze: Callable[[], frozenset[Netz] | None] = eigene_netze

    def pruefe(self, roh: str, *, verschluesselt: bool) -> str:
        """Adresse, mit der verbunden wird.

        Raises:
            AnbieterError: wenn die Adresse gesperrt ist.
        """
        try:
            adresse = ipaddress.ip_address(roh)
        except ValueError:  # etwa eine Adresse mit Zone (fe80::1%eth0)
            raise AnbieterError(Fehlerart.ADRESSE) from None
        gemeint = _entpackt(adresse)
        if self.loopback and gemeint.is_loopback:
            return str(adresse)
        privat = ist_privat(gemeint)
        geteilt = gemeint.version == 4 and gemeint in GETEILTES_NETZ
        if not (privat or geteilt or gemeint.is_global):
            raise AnbieterError(Fehlerart.ADRESSE)
        if gemeint.is_multicast or gemeint.is_reserved or gemeint.is_unspecified:
            raise AnbieterError(Fehlerart.ADRESSE)
        eigene = self.netze()
        if eigene is None and privat:
            raise AnbieterError(Fehlerart.ADRESSE)
        for netz in (NETZ_HTTPS, *(eigene or ())):
            if any(a.version == netz.version and a in netz for a in (adresse, gemeint)):
                raise AnbieterError(Fehlerart.ADRESSE)
        if not verschluesselt and not privat:
            raise AnbieterError(Fehlerart.ADRESSE)
        return str(adresse)

    async def ziele(self, name: str, port: int, *, verschluesselt: bool) -> list[str]:
        """Alle Adressen des Namens, geprüft, IPv4 zuerst; eine gesperrte sperrt den Namen."""
        try:
            gefunden = await self.loese_auf(name, port)
        except (OSError, UnicodeError):
            raise AnbieterError(Fehlerart.NICHT_ERREICHBAR) from None
        ziele = [self.pruefe(a, verschluesselt=verschluesselt) for a in dict.fromkeys(gefunden)]
        if not ziele:
            raise AnbieterError(Fehlerart.NICHT_ERREICHBAR)
        return sorted(ziele, key=lambda a: ":" in a)


class GepruefterTransport(httpx2.AsyncBaseTransport):
    """Verbindet nur mit der geprüften Adresse; der Name bleibt für Host und Zertifikat."""

    def __init__(self, regel: Netzregel) -> None:
        self._regel = regel
        self._innen = httpx2.AsyncHTTPTransport(verify=True, trust_env=False, retries=0)

    @override
    async def handle_async_request(self, request: httpx2.Request) -> httpx2.Response:
        url = request.url
        verschluesselt = url.scheme == "https"
        port = url.port or (443 if verschluesselt else 80)
        ziele = await self._regel.ziele(url.host, port, verschluesselt=verschluesselt)
        letzter: Exception | None = None
        for ziel in ziele:
            anfrage = httpx2.Request(
                request.method,
                url.copy_with(host=ziel),
                headers=request.headers,  # „Host“ nennt weiter den Namen
                stream=request.stream,
                extensions={**request.extensions, "sni_hostname": url.host},
            )
            try:
                return await self._innen.handle_async_request(anfrage)
            except (httpx2.ConnectError, httpx2.ConnectTimeout) as fehler:
                letzter = fehler  # noch nichts gesendet; die nächste geprüfte Adresse
        assert letzter is not None  # noqa: S101 - ziele ist nie leer
        raise letzter

    @override
    async def aclose(self) -> None:
        await self._innen.aclose()


def pruefe_adresse(eingabe: str) -> str:
    """Eingegebene Adresse in einheitlicher Form, ohne Schrägstrich am Ende.

    Erlaubt sind ``http`` und ``https`` mit Name oder Adresse, Port und Pfad; keine Zugangsdaten,
    kein Query, kein Fragment. Ob das Ziel erlaubt ist, entscheidet erst die Verbindung.

    Raises:
        ValueError: mit einer Meldung für die Oberfläche.
    """
    text = eingabe.strip()
    if not text or len(text) > HOECHSTLAENGE_ADRESSE or not text.isprintable() or " " in text:
        msg = f"Bitte eine Adresse mit höchstens {HOECHSTLAENGE_ADRESSE} Zeichen angeben."
        raise ValueError(msg)
    try:
        url = httpx2.URL(text)
    except (httpx2.InvalidURL, ValueError):
        msg = "Die Adresse ist ungültig."
        raise ValueError(msg) from None
    if url.scheme not in {"http", "https"} or not url.host:
        msg = "Die Adresse muss mit https:// oder http:// beginnen."
        raise ValueError(msg)
    if url.port is not None and not 1 <= url.port <= 65535:
        msg = "Der Port der Adresse ist ungültig."
        raise ValueError(msg)
    if url.userinfo or "?" in text or "#" in text:
        msg = "Die Adresse darf keine Zugangsdaten, kein ? und kein # enthalten."
        raise ValueError(msg)
    return str(url).rstrip("/")


@dataclass(frozen=True, slots=True)
class Ausgang:
    """Der einzige Weg nach außen: Regel und Grenzen; die Anwendung hält genau einen."""

    regel: Netzregel = field(default_factory=Netzregel)
    grenzen: Grenzen = field(default_factory=Grenzen)

    @asynccontextmanager
    async def verbinde(self, grenzen: Grenzen | None = None) -> AsyncGenerator["Leitung"]:
        """Verbindung für eine Handlung der Person; danach ist sie geschlossen."""
        g = grenzen or self.grenzen
        async with httpx2.AsyncClient(
            transport=GepruefterTransport(self.regel),
            timeout=httpx2.Timeout(g.ohne_daten, connect=g.aufbau),
            follow_redirects=False,
            trust_env=False,
        ) as client:
            yield Leitung(client, g)


def _netzfehler(fehler: Exception) -> Fehlerart:
    if isinstance(fehler, httpx2.ConnectTimeout):
        return Fehlerart.NICHT_ERREICHBAR
    if isinstance(fehler, (httpx2.TimeoutException, TimeoutError)):
        return Fehlerart.ZEIT
    if not isinstance(fehler, httpx2.TransportError):
        return Fehlerart.ANTWORT  # etwa eine kaputte Kompression
    ursache: BaseException | None = fehler
    while ursache is not None:
        if isinstance(ursache, ssl.SSLCertVerificationError):
            return Fehlerart.ZERTIFIKAT
        ursache = ursache.__cause__ or ursache.__context__
    return Fehlerart.NICHT_ERREICHBAR


@contextmanager
def _nur_fehlerart() -> Generator[None]:
    """Fehler der HTTP-Bibliothek können Adresse und Kopfzeilen nennen; hinaus geht nur die Art."""
    try:
        yield
    except (httpx2.HTTPError, httpx2.StreamError, TimeoutError) as fehler:
        art = _netzfehler(fehler)
    else:
        return
    raise AnbieterError(art) from None


class Leitung:
    """Anfragen einer Handlung mit einer gemeinsamen Frist; Fehler nur als ``Fehlerart``."""

    def __init__(self, client: httpx2.AsyncClient, grenzen: Grenzen) -> None:
        self._client = client
        self._grenzen = grenzen
        self._frist = asyncio.get_running_loop().time() + grenzen.gesamt

    @asynccontextmanager
    async def sende(
        self,
        methode: str,
        url: str,
        *,
        kopf: dict[str, str],
        koerper: object | None = None,
    ) -> AsyncGenerator[tuple[int, AsyncIterator[bytes]]]:
        """Status und Inhalt in Stücken. Verlässt der Aufrufer den Block, etwa bei einem Abbruch,
        endet die Verbindung zum Anbieter.

        Raises:
            AnbieterError: wenn keine Verbindung zustande kommt, sie abreißt, weiterleitet oder
                eine Grenze überschreitet.
        """
        anfrage = self._client.build_request(methode, url, headers=kopf, json=koerper)
        with _nur_fehlerart():
            async with asyncio.timeout_at(self._frist):
                antwort = await self._client.send(anfrage, stream=True)
        try:
            if antwort.is_redirect:
                raise AnbieterError(Fehlerart.WEITERLEITUNG)
            yield antwort.status_code, self._stuecke(antwort)
        finally:
            await antwort.aclose()

    async def _stuecke(self, antwort: httpx2.Response) -> AsyncIterator[bytes]:
        """Die Frist gilt nur beim Warten auf den Anbieter, nicht über ``yield`` hinweg: Sonst
        träfe ihr Abbruch den Aufrufer."""
        groesse = 0
        stuecke = antwort.aiter_bytes()
        while True:
            with _nur_fehlerart():
                async with asyncio.timeout_at(self._frist):
                    stueck = await anext(stuecke, None)
            if stueck is None:
                return
            groesse += len(stueck)
            if groesse > self._grenzen.bytes_hoechstens:
                raise AnbieterError(Fehlerart.GROESSE)
            yield stueck
