# SPDX-License-Identifier: AGPL-3.0-or-later
"""Archiv eines Übernahmepakets lesen und seine Grenzen prüfen (Fachkonzept Kap. 8, E-43, E-63).

Ein Übernahmepaket ist ein ZIP-Archiv mit ``paket.json`` und den Dokumenten unter
``dokumente/``. Nichts wird auf die Platte entpackt: ``Archiv.oeffne`` liest jeden Eintrag
einmal in Stücken, zählt dabei die tatsächlich entpackten Bytes, nicht die Angaben im Kopf des
Archivs, und merkt sich je Dokument SHA-256, Art und Größe. Den Inhalt eines Dokuments liest
``Archiv.lies`` erst, wenn ein Modul es ablegt, und prüft ihn dabei erneut gegen SHA-256. So
liegt höchstens ein Dokument zugleich im Speicher, bis es verschlüsselt ist.

Grenzen (Fachkonzept Kap. 8; Ergänzung D vom 15.12.2026):

- Erlaubt sind nur ``paket.json`` und Dateien direkt unter ``dokumente/``; der Verweis in
  ``paket.json`` kennt keinen Unterordner.
- Verboten sind absolute Pfade, ``..``, Backslash, Laufwerksbuchstaben, Steuerzeichen, doppelte
  Namen (auch solche, die sich nur in Groß- und Kleinschreibung unterscheiden), symbolische
  Links, verschlüsselte Einträge und Archive über mehrere Teile.
- Höchstens 10.000 Einträge; entpackt höchstens das Hundertfache der Größe des Archivs.
- Je Dokument höchstens 20 MiB (E-43); die Art bestimmt der Inhalt, erlaubt sind PDF, JPEG
  und PNG. Ein Archiv im Archiv wird abgelehnt.
- Annahmen dieser Umsetzung: ``paket.json`` höchstens 32 MiB, alles zusammen entpackt
  höchstens 2 GiB, das Verzeichnis des Archivs höchstens 8 MiB, nur die Verfahren „stored“
  und „deflate“.

Befunde nennen Einträge über ihre Nummer im Archiv, nie über ihren Namen (Kap. 8, Bericht).
"""

import hashlib
import stat
import struct
import unicodedata
import zipfile
from collections.abc import Iterator
from dataclasses import dataclass
from typing import IO, Final

from app.kern.dokumente import HOECHSTGROESSE, Dateiart, erkenne_dateiart
from app.kern.uebernahme.bericht import Befund, PaketAbgelehntError

PAKET: Final = "paket.json"
DOKUMENTE: Final = "dokumente/"
ARCHIV: Final = "Archiv"
_STUECK: Final = 64 * 1024


@dataclass(frozen=True, slots=True)
class Grenzen:
    """Obergrenzen beim Lesen; die Tests setzen kleinere, um den Mechanismus zu prüfen."""

    eintraege: int = 10_000
    verhaeltnis: int = 100
    dokument: int = HOECHSTGROESSE
    paket: int = 32 * 1024 * 1024
    gesamt: int = 2 * 1024 * 1024 * 1024
    verzeichnis: int = 8 * 1024 * 1024


GRENZEN: Final = Grenzen()

# Kennungen am Dateianfang, an denen ein Archiv im Archiv auffällt: ZIP, gzip, bzip2, xz, 7z,
# RAR, zstd; tar trägt ``ustar`` an Stelle 257.
_ARCHIVE: Final = (
    b"PK\x03\x04",
    b"PK\x05\x06",
    b"PK\x07\x08",
    b"\x1f\x8b",
    b"BZh",
    b"\xfd7zXZ\x00",
    b"7z\xbc\xaf\x27\x1c",
    b"Rar!\x1a\x07",
    b"\x28\xb5\x2f\xfd",
)
_TAR: Final = (257, b"ustar")

_ENDE: Final = struct.Struct("<4s4H2LH")
_ENDE_KENNUNG: Final = b"PK\x05\x06"
_ZIP64_ZEIGER: Final = struct.Struct("<4sLQL")
_ZIP64_ZEIGER_KENNUNG: Final = b"PK\x06\x07"
_ZIP64_ENDE: Final = struct.Struct("<4sQ2H2L4Q")
_ZIP64_ENDE_KENNUNG: Final = b"PK\x06\x06"
_VERFAHREN: Final = frozenset({zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED})
_VERSCHLUESSELT: Final = 0x1 | 0x40


def _abgelehnt(stelle: str, grund: str) -> PaketAbgelehntError:
    return PaketAbgelehntError([Befund(stelle, grund)])


def _eintrag(nummer: int) -> str:
    return f"{ARCHIV}, Eintrag {nummer}"


@dataclass(frozen=True, slots=True)
class Datei:
    """Ein Dokument im Archiv, wie es beim Öffnen gelesen wurde."""

    nummer: int
    sha256: str
    art: Dateiart
    groesse: int


def _verzeichnis(datei: IO[bytes], groesse: int, grenzen: Grenzen) -> None:
    """Zahl der Einträge und Größe des Verzeichnisses prüfen, bevor ``zipfile`` es einliest.

    ``zipfile`` legt für jeden Eintrag im Verzeichnis ein Objekt an; ein Archiv mit Millionen
    Einträgen fiele erst danach auf. Deshalb liest diese Prüfung zuerst den Abschluss des
    Archivs (End of Central Directory, bei ZIP64 auch dessen Erweiterung).
    """
    laenge = min(groesse, _ENDE.size + 0xFFFF)
    datei.seek(groesse - laenge)
    schluss = datei.read(laenge)
    stelle = schluss.rfind(_ENDE_KENNUNG)
    if stelle < 0 or stelle + _ENDE.size > len(schluss):
        raise _abgelehnt(ARCHIV, "Die Datei ist kein ZIP-Archiv.")
    _, teil, teil_verzeichnis, hier, eintraege, umfang, beginn, _ = _ENDE.unpack_from(
        schluss, stelle
    )
    if teil or teil_verzeichnis or hier != eintraege:
        raise _abgelehnt(ARCHIV, "Archive aus mehreren Teilen sind nicht erlaubt.")
    if eintraege == 0xFFFF or 0xFFFFFFFF in (umfang, beginn):
        zeiger_stelle = groesse - laenge + stelle - _ZIP64_ZEIGER.size
        if zeiger_stelle < 0:
            raise _abgelehnt(ARCHIV, "Das Archiv ist beschädigt.")
        datei.seek(zeiger_stelle)
        kennung, _, ende64, _ = _ZIP64_ZEIGER.unpack(datei.read(_ZIP64_ZEIGER.size))
        if kennung != _ZIP64_ZEIGER_KENNUNG or ende64 + _ZIP64_ENDE.size > groesse:
            raise _abgelehnt(ARCHIV, "Das Archiv ist beschädigt.")
        datei.seek(ende64)
        werte = _ZIP64_ENDE.unpack(datei.read(_ZIP64_ENDE.size))
        if werte[0] != _ZIP64_ENDE_KENNUNG:
            raise _abgelehnt(ARCHIV, "Das Archiv ist beschädigt.")
        if werte[4] or werte[5] or werte[6] != werte[7]:
            raise _abgelehnt(ARCHIV, "Archive aus mehreren Teilen sind nicht erlaubt.")
        eintraege, umfang = werte[7], werte[8]
    if eintraege > grenzen.eintraege:
        raise _abgelehnt(
            ARCHIV, f"Das Archiv hat mehr als {grenzen.eintraege:,} Einträge.".replace(",", ".")
        )
    if umfang > grenzen.verzeichnis:
        raise _abgelehnt(ARCHIV, "Das Verzeichnis des Archivs ist zu groß.")


def _pruefe_name(name: str, nummer: int) -> None:
    """Nur ``paket.json``, der Ordner ``dokumente/`` und Dateien direkt darin."""
    stelle = _eintrag(nummer)
    if "\\" in name:
        raise _abgelehnt(stelle, "Der Name enthält einen Backslash.")
    if any(ord(zeichen) < 32 or 127 <= ord(zeichen) < 160 for zeichen in name):
        raise _abgelehnt(stelle, "Der Name enthält Steuerzeichen.")
    if name.startswith("/"):
        raise _abgelehnt(stelle, "Absolute Pfade sind nicht erlaubt.")
    if len(name) >= 2 and name[1] == ":" and name[0].isascii() and name[0].isalpha():
        raise _abgelehnt(stelle, "Laufwerksbuchstaben sind nicht erlaubt.")
    if any(teil in {".", ".."} for teil in name.split("/")):
        raise _abgelehnt(stelle, "Pfade mit . oder .. sind nicht erlaubt.")
    if name in {PAKET, DOKUMENTE}:
        return
    rest = name.removeprefix(DOKUMENTE)
    if rest == name:
        raise _abgelehnt(stelle, "Erlaubt sind nur paket.json und Dateien unter dokumente/.")
    if "/" in rest:
        raise _abgelehnt(stelle, "Unter dokumente/ sind keine Unterordner erlaubt.")
    if len(rest) > 255:
        raise _abgelehnt(stelle, "Der Dateiname ist länger als 255 Zeichen.")


def _pruefe_eintrag(info: zipfile.ZipInfo, nummer: int) -> None:
    stelle = _eintrag(nummer)
    if stat.S_ISLNK(info.external_attr >> 16):
        raise _abgelehnt(stelle, "Symbolische Links sind nicht erlaubt.")
    if info.flag_bits & _VERSCHLUESSELT:
        raise _abgelehnt(stelle, "Verschlüsselte Einträge sind nicht erlaubt.")
    if info.compress_type not in _VERFAHREN:
        raise _abgelehnt(stelle, "Erlaubt sind nur die Verfahren stored und deflate.")


def _vergleichsname(name: str) -> str:
    return unicodedata.normalize("NFC", name).casefold()


@dataclass(slots=True)
class _Zaehlung:
    """Entpackte Bytes aller Einträge beim Öffnen, gegen Gesamtgrenze und Verhältnis."""

    grenze: int
    bytes: int = 0

    def zaehle(self, anzahl: int, nummer: int) -> None:
        self.bytes += anzahl
        if self.bytes > self.grenze:
            raise _abgelehnt(
                _eintrag(nummer),
                "Entpackt wäre das Archiv größer als erlaubt (Gesamtgröße oder Verhältnis von"
                " entpackter zu gepackter Größe).",
            )


class Archiv:
    """Ein geöffnetes, geprüftes Übernahmepaket; die Datei bleibt bis zum Ende des Laufs offen."""

    def __init__(
        self,
        zip_: zipfile.ZipFile,
        paket: bytes,
        dokumente: dict[str, Datei],
        grenzen: Grenzen,
    ) -> None:
        self._zip = zip_
        self.paket = paket
        """Inhalt von ``paket.json`` als Bytes."""
        self.dokumente = dokumente
        """Dokumente nach Name im Archiv (``dokumente/…``)."""
        self._grenzen = grenzen

    @classmethod
    def oeffne(cls, datei: IO[bytes], grenzen: Grenzen = GRENZEN) -> "Archiv":
        """Archiv prüfen und lesen; Dokumente nur zur Prüfung, nicht in den Speicher.

        Raises:
            PaketAbgelehntError: wenn das Archiv eine Grenze verletzt.
        """
        groesse = datei.seek(0, 2)
        _verzeichnis(datei, groesse, grenzen)
        datei.seek(0)
        try:
            zip_ = zipfile.ZipFile(datei)
        except (zipfile.BadZipFile, zipfile.LargeZipFile, EOFError, OSError):
            raise _abgelehnt(ARCHIV, "Das Archiv ist beschädigt.") from None
        eintraege = zip_.infolist()
        if len(eintraege) > grenzen.eintraege:
            raise _abgelehnt(ARCHIV, "Das Archiv hat mehr Einträge, als es angibt.")
        gesehen: set[str] = set()
        for nummer, info in enumerate(eintraege, start=1):
            _pruefe_name(info.filename, nummer)
            _pruefe_eintrag(info, nummer)
            vergleich = _vergleichsname(info.filename)
            if vergleich in gesehen:
                raise _abgelehnt(_eintrag(nummer), "Der Name kommt im Archiv doppelt vor.")
            gesehen.add(vergleich)
        zaehlung = _Zaehlung(min(grenzen.gesamt, grenzen.verhaeltnis * max(groesse, 1)))
        paket: bytes | None = None
        dokumente: dict[str, Datei] = {}
        for nummer, info in enumerate(eintraege, start=1):
            if info.is_dir():
                continue
            if info.filename == PAKET:
                paket = b"".join(_stuecke(zip_, info, nummer, grenzen.paket, zaehlung))
                continue
            dokumente[info.filename] = _pruefe_dokument(zip_, info, nummer, grenzen, zaehlung)
        if paket is None:
            raise _abgelehnt(ARCHIV, "paket.json fehlt.")
        return cls(zip_, paket, dokumente, grenzen)

    def lies(self, name: str) -> bytes:
        """Inhalt eines Dokuments, erneut gegen SHA-256 geprüft.

        Raises:
            PaketAbgelehntError: wenn sich die Datei seit dem Öffnen geändert hat.
        """
        angabe = self.dokumente[name]
        info = self._zip.getinfo(name)
        inhalt = b"".join(_stuecke(self._zip, info, angabe.nummer, self._grenzen.dokument, None))
        if hashlib.sha256(inhalt).hexdigest() != angabe.sha256:
            raise _abgelehnt(
                _eintrag(angabe.nummer), "Die Datei hat sich seit dem Öffnen geändert."
            )
        return inhalt

    def schliesse(self) -> None:
        self._zip.close()


def _stuecke(
    zip_: zipfile.ZipFile,
    info: zipfile.ZipInfo,
    nummer: int,
    grenze: int,
    zaehlung: _Zaehlung | None,
) -> Iterator[bytes]:
    """Eintrag in Stücken entpacken; die Grenzen gelten für die tatsächlich gelesenen Bytes."""
    gelesen = 0
    try:
        with zip_.open(info) as quelle:
            while stueck := quelle.read(_STUECK):
                gelesen += len(stueck)
                if gelesen > grenze:
                    raise _abgelehnt(_eintrag(nummer), _zu_gross(info.filename, grenze))
                if zaehlung is not None:
                    zaehlung.zaehle(len(stueck), nummer)
                yield stueck
    except (zipfile.BadZipFile, EOFError, OSError, ValueError) as fehler:
        if isinstance(fehler, PaketAbgelehntError):
            raise
        raise _abgelehnt(_eintrag(nummer), "Der Eintrag ist beschädigt.") from None
    if gelesen != info.file_size:
        raise _abgelehnt(_eintrag(nummer), "Der Eintrag ist beschädigt.")


def _zu_gross(name: str, grenze: int) -> str:
    if name == PAKET:
        return f"paket.json ist größer als {grenze // (1024 * 1024)} MiB."
    return f"Die Datei ist größer als {grenze // (1024 * 1024)} MiB."


def _ist_archiv(kopf: bytes) -> bool:
    stelle, kennung = _TAR
    return kopf.startswith(_ARCHIVE) or kopf[stelle : stelle + len(kennung)] == kennung


def _pruefe_dokument(
    zip_: zipfile.ZipFile,
    info: zipfile.ZipInfo,
    nummer: int,
    grenzen: Grenzen,
    zaehlung: _Zaehlung,
) -> Datei:
    """SHA-256, Art nach dem Inhalt und Größe eines Dokuments (E-43)."""
    pruefsumme = hashlib.sha256()
    kopf = b""
    groesse = 0
    for stueck in _stuecke(zip_, info, nummer, grenzen.dokument, zaehlung):
        if len(kopf) < 512:
            kopf += stueck[: 512 - len(kopf)]
        pruefsumme.update(stueck)
        groesse += len(stueck)
    stelle = _eintrag(nummer)
    if groesse == 0:
        raise _abgelehnt(stelle, "Die Datei ist leer.")
    if _ist_archiv(kopf):
        raise _abgelehnt(stelle, "Ein Archiv im Archiv ist nicht erlaubt.")
    art = erkenne_dateiart(kopf)
    if art is None:
        raise _abgelehnt(stelle, "Erlaubt sind nur PDF, JPEG und PNG.")
    return Datei(nummer=nummer, sha256=pruefsumme.hexdigest(), art=art, groesse=groesse)
