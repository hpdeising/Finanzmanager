# SPDX-License-Identifier: AGPL-3.0-or-later
"""Gerät eines Anmeldeversuchs, für die Sperre je Gerät (Fachkonzept 11.1, Sperre).

Als Gerät gilt die Adresse des Aufrufers, IPv6 zusammengefasst je /64. Die Adresse stammt nur aus
der eigenen Kette: Im Heimnetz-Betrieb setzt der Dienst „https“ (Caddy) ``X-Forwarded-For`` und
überschreibt Angaben des Clients. nginx in der Oberfläche übernimmt die Adresse nur von der festen
Adresse dieses Dienstes und gibt sie dem Backend im Header ``X-Real-IP``; jede andere Anfrage
bekommt keinen solchen Header, auch wenn der Client einen mitschickt (``betrieb/nginx.conf``).
Ohne den Header kommt die Anfrage also vom Rechner der Installation (``127.0.0.1``). Er ist ein
eigenes Gerät und von der Sperre des Heimnetzes ausgenommen.

Gespeichert wird nur ein HMAC-SHA-256 der Adresse. Der Schlüssel entsteht beim Start des Backends
zufällig und liegt nur im Speicher. Weder die Datenbank noch eine Sicherung erlauben so den
Rückschluss auf eine Adresse, auch nicht durch Durchprobieren aller IPv4-Adressen. Mit einem
Neustart des Backends beginnt die Zählung je Gerät neu. Keine Funktion hier schreibt eine
Adresse in Logs oder Meldungen (CLAUDE.md, Sicherheit und Datenschutz).
"""

import hashlib
import hmac
import ipaddress
import secrets
from dataclasses import dataclass
from typing import Final

ADRESS_HEADER: Final = "X-Real-IP"
LOKAL: Final = "lokal"
IPV6_PRAEFIX: Final = 64


@dataclass(frozen=True, slots=True)
class Geraet:
    """Kennung eines Geräts: HMAC der Adresse oder ``lokal``; nie die Adresse selbst."""

    kennung: str
    heimnetz: bool
    """Kommt über den Dienst „https“; nur solche Geräte sperrt die Sperre des Heimnetzes."""


LOKALES_GERAET: Final = Geraet(kennung=LOKAL, heimnetz=False)


def _zusammengefasst(adresse: str) -> str:
    """IPv4 wie sie ist, IPv6 als Netz je /64; eine IPv4 in IPv6 zählt als IPv4."""
    try:
        ip = ipaddress.ip_address(adresse)
    except ValueError:
        # Kommt nur bei einer kaputten Kette vor; das Gerät gilt dann trotzdem als Heimnetz.
        return adresse
    if isinstance(ip, ipaddress.IPv6Address):
        if ip.ipv4_mapped is not None:
            return str(ip.ipv4_mapped)
        return str(ipaddress.IPv6Network((ip, IPV6_PRAEFIX), strict=False))
    return str(ip)


class Geraetekennung:
    """Bildet aus der Adresse im Header die Kennung des Geräts, mit einem Schlüssel im Speicher."""

    __slots__ = ("_schluessel",)

    def __init__(self, schluessel: bytes | None = None) -> None:
        self._schluessel = secrets.token_bytes(32) if schluessel is None else schluessel

    def __repr__(self) -> str:
        return "Geraetekennung()"

    def geraet(self, adresse: str | None) -> Geraet:
        """Gerät zum Wert von ``X-Real-IP``; ohne Wert der Rechner der Installation."""
        wert = (adresse or "").strip()
        if not wert:
            return LOKALES_GERAET
        kennung = hmac.new(
            self._schluessel, _zusammengefasst(wert).encode(), hashlib.sha256
        ).hexdigest()
        return Geraet(kennung=kennung, heimnetz=True)
