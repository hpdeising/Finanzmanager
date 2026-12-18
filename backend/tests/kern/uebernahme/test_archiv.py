# SPDX-License-Identifier: AGPL-3.0-or-later
"""Grenzen des Archivs eines Übernahmepakets (Fachkonzept Kap. 8, E-43, E-63; Ergänzung D).

Jede Grenze hat einen eigenen Test. Alle Dateinamen und Inhalte sind erfunden.
"""

import io
import os
import stat
import struct
import sys
import tarfile
import warnings
import zipfile
from collections.abc import Generator
from contextlib import contextmanager
from pathlib import Path

import pytest

from app.kern.uebernahme import GRENZEN, Archiv, Grenzen, PaketAbgelehntError
from tests.kern.uebernahme.testmodul import PDF, PNG, archiv, paket_json

PAKET = paket_json(gruppen=[])


def oeffne(roh: bytes, grenzen: Grenzen = GRENZEN) -> Archiv:
    return Archiv.oeffne(io.BytesIO(roh), grenzen)


def abgelehnt(roh: bytes, grenzen: Grenzen = GRENZEN) -> str:
    with pytest.raises(PaketAbgelehntError) as fehler:
        oeffne(roh, grenzen)
    return str(fehler.value)


def mit_info(*eintraege: tuple[zipfile.ZipInfo, bytes]) -> bytes:
    """Archiv mit vorbereiteten Einträgen; ``paket.json`` steht immer vorne."""
    puffer = io.BytesIO()
    with zipfile.ZipFile(puffer, "w") as zip_:
        zip_.writestr("paket.json", b"{}")
        for info, inhalt in eintraege:
            zip_.writestr(info, inhalt)
    return puffer.getvalue()


# Schreibende Zugriffe auf das Dateisystem, solange ``_schreibzugriffe`` nicht None ist. Ein
# Audit-Hook lässt sich nicht wieder entfernen; außerhalb von ``beobachte_platte`` tut er nichts.
_schreibzugriffe: list[str] | None = None
_SCHREIBEND = os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_APPEND | os.O_TRUNC
_EREIGNISSE = {"os.mkdir", "os.rename", "os.symlink", "os.link", "os.chmod", "tempfile.mkstemp"}


def _hook(ereignis: str, argumente: tuple[object, ...]) -> None:
    if _schreibzugriffe is None:
        return
    if ereignis == "open" and len(argumente) >= 3:
        modus, flags = argumente[1], argumente[2]
        schreibt = (isinstance(modus, str) and any(z in modus for z in "wax+")) or (
            isinstance(flags, int) and flags & _SCHREIBEND
        )
        if schreibt:
            _schreibzugriffe.append(f"open {argumente[0]!r}")
    elif ereignis in _EREIGNISSE or ereignis.startswith("shutil."):
        _schreibzugriffe.append(ereignis)


sys.addaudithook(_hook)


@contextmanager
def beobachte_platte() -> Generator[list[str]]:
    global _schreibzugriffe
    _schreibzugriffe = []
    try:
        yield _schreibzugriffe
    finally:
        _schreibzugriffe = None


# --- erlaubter Inhalt ----------------------------------------------------------------------------


def test_gueltiges_archiv_liest_paket_und_prueft_dokumente() -> None:
    geoeffnet = oeffne(archiv(PAKET, {"dokumente/": b"", "dokumente/brief.pdf": PDF}))
    assert geoeffnet.paket.startswith(b"{")
    datei = geoeffnet.dokumente["dokumente/brief.pdf"]
    assert (datei.art.value, datei.groesse) == ("pdf", len(PDF))
    assert geoeffnet.lies("dokumente/brief.pdf") == PDF


def test_nichts_wird_auf_die_platte_entpackt(tmp_path: Path) -> None:
    """Gelesen wird aus der ZIP-Datei in den Speicher; geschrieben wird nichts, nirgends."""
    datei = tmp_path / "paket.zip"
    datei.write_bytes(archiv(PAKET, {"dokumente/brief.pdf": PDF, "dokumente/foto.png": PNG}))
    with beobachte_platte() as zugriffe, datei.open("rb") as quelle:
        geoeffnet = Archiv.oeffne(quelle, GRENZEN)
        assert geoeffnet.lies("dokumente/brief.pdf") == PDF
        assert geoeffnet.lies("dokumente/foto.png") == PNG
        geoeffnet.schliesse()
    assert zugriffe == []
    assert sorted(p.name for p in tmp_path.iterdir()) == ["paket.zip"]


def test_beobachtung_der_platte_erkennt_schreiben(tmp_path: Path) -> None:
    """Sonst bewiese der Test darüber nichts."""
    with beobachte_platte() as zugriffe:
        (tmp_path / "x").write_bytes(b"x")
        (tmp_path / "y").mkdir()
    assert len(zugriffe) == 2


def test_art_nach_inhalt_nicht_nach_endung() -> None:
    geoeffnet = oeffne(archiv(PAKET, {"dokumente/scan.pdf": PNG}))
    assert geoeffnet.dokumente["dokumente/scan.pdf"].art.value == "png"


def test_andere_dateien_als_paket_und_dokumente_brechen_ab() -> None:
    assert "nur paket.json und Dateien unter dokumente/" in abgelehnt(
        archiv(PAKET, {"liesmich.txt": b"x"})
    )


def test_unterordner_unter_dokumente_brechen_ab() -> None:
    assert "keine Unterordner" in abgelehnt(archiv(PAKET, {"dokumente/2024/brief.pdf": PDF}))


def test_andere_ordner_brechen_ab() -> None:
    assert "nur paket.json und Dateien unter dokumente/" in abgelehnt(
        archiv(PAKET, {"anlagen/": b""})
    )


def test_ohne_paket_json_bricht_ab() -> None:
    assert "paket.json fehlt" in abgelehnt(archiv(None, {"dokumente/brief.pdf": PDF}))


def test_keine_zip_datei_bricht_ab() -> None:
    assert "kein ZIP-Archiv" in abgelehnt(b"%PDF-1.7 kein Archiv")


# --- verbotene Namen und Einträge ----------------------------------------------------------------


@pytest.mark.parametrize(
    ("name", "grund"),
    [
        ("/paket.json", "Absolute Pfade"),
        ("/dokumente/brief.pdf", "Absolute Pfade"),
        ("dokumente/../paket.json", ".."),
        ("../dokumente/brief.pdf", ".."),
        ("dokumente\\brief.pdf", "Backslash"),
        ("C:/dokumente/brief.pdf", "Laufwerksbuchstaben"),
        ("c:brief.pdf", "Laufwerksbuchstaben"),
        ("dokumente/brief\x01.pdf", "Steuerzeichen"),
    ],
)
def test_verbotene_namen_brechen_ab(name: str, grund: str) -> None:
    assert grund in abgelehnt(mit_info((zipfile.ZipInfo(name), PDF)))


def test_doppelte_namen_brechen_ab() -> None:
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", UserWarning)  # zipfile warnt vor dem doppelten Namen
        roh = archiv(PAKET, [("dokumente/brief.pdf", PDF), ("dokumente/brief.pdf", PNG)])
    assert "doppelt" in abgelehnt(roh)


def test_namen_die_sich_nur_in_der_schreibung_unterscheiden_brechen_ab() -> None:
    roh = archiv(PAKET, [("dokumente/Brief.pdf", PDF), ("dokumente/brief.pdf", PNG)])
    assert "doppelt" in abgelehnt(roh)


def test_symbolische_links_brechen_ab() -> None:
    info = zipfile.ZipInfo("dokumente/brief.pdf")
    info.create_system = 3
    info.external_attr = (stat.S_IFLNK | 0o777) << 16
    assert "Symbolische Links" in abgelehnt(mit_info((info, b"../../etc/passwd")))


def test_verschluesselte_eintraege_brechen_ab() -> None:
    """Das Kennzeichen setzt ``zipfile`` beim Schreiben zurück; deshalb nachträglich."""
    daten = bytearray(archiv(PAKET, {"dokumente/brief.pdf": PDF}))
    lokal = daten.rfind(b"PK\x03\x04")
    verzeichnis = daten.rfind(b"PK\x01\x02")
    daten[lokal + 6] |= 0x1
    daten[verzeichnis + 8] |= 0x1
    assert "Verschlüsselte" in abgelehnt(bytes(daten))


def test_andere_verfahren_als_stored_und_deflate_brechen_ab() -> None:
    assert "stored und deflate" in abgelehnt(
        archiv(PAKET, {"dokumente/brief.pdf": PDF}, verfahren=zipfile.ZIP_BZIP2)
    )


def test_befunde_nennen_die_nummer_nicht_den_namen() -> None:
    meldung = abgelehnt(archiv(PAKET, {"dokumente/Erika-Musterfrau.txt": b"erfunden"}))
    assert "Eintrag 2" in meldung
    assert "Erika" not in meldung


# --- Zahl und Größe ------------------------------------------------------------------------------


def test_hoechstens_zehntausend_eintraege() -> None:
    assert GRENZEN.eintraege == 10_000
    erlaubt = archiv(PAKET, {f"dokumente/{n}.png": PNG for n in range(9_999)})
    assert len(oeffne(erlaubt).dokumente) == 9_999
    zu_viele = archiv(PAKET, {f"dokumente/{n}.png": PNG for n in range(10_000)})
    assert "mehr als 10.000 Einträge" in abgelehnt(zu_viele)


def test_zip64_mit_zu_vielen_eintraegen_bricht_vor_dem_einlesen_ab() -> None:
    """Ab 65.536 Einträgen steht die Zahl im ZIP64-Abschluss; auch der wird gelesen."""
    puffer = io.BytesIO()
    with zipfile.ZipFile(puffer, "w", zipfile.ZIP_STORED) as zip_:
        for nummer in range(0x10000):
            zip_.writestr(f"dokumente/{nummer}", b"")
    roh = puffer.getvalue()
    assert b"PK\x06\x06" in roh
    assert "mehr als 10.000 Einträge" in abgelehnt(roh)


def test_zu_grosses_verzeichnis_bricht_ab() -> None:
    roh = archiv(PAKET, {"dokumente/brief.pdf": PDF})
    assert "Verzeichnis des Archivs" in abgelehnt(roh, Grenzen(verzeichnis=50))


def test_verhaeltnis_von_entpackt_zu_gepackt_hoechstens_hundert() -> None:
    assert GRENZEN.verhaeltnis == 100
    roh = archiv(PAKET, {"dokumente/brief.pdf": PDF + b"\0" * (5 * 1024 * 1024)})
    assert len(roh) * 100 < 5 * 1024 * 1024
    assert "Verhältnis" in abgelehnt(roh)


def test_dokument_hoechstens_20_mib() -> None:
    grenze = 20 * 1024 * 1024
    assert GRENZEN.dokument == grenze
    zufall = os.urandom(grenze - len(PDF))
    erlaubt = archiv(PAKET, {"dokumente/a.pdf": PDF + zufall}, verfahren=zipfile.ZIP_STORED)
    assert oeffne(erlaubt).dokumente["dokumente/a.pdf"].groesse == grenze
    zu_gross = archiv(PAKET, {"dokumente/a.pdf": PDF + zufall + b"x"}, verfahren=zipfile.ZIP_STORED)
    assert "größer als 20 MiB" in abgelehnt(zu_gross)


def test_paket_json_hat_eine_obergrenze() -> None:
    assert GRENZEN.paket == 32 * 1024 * 1024
    roh = archiv(b'{"x": "' + b"a" * 2000 + b'"}', verfahren=zipfile.ZIP_STORED)
    assert "paket.json ist größer" in abgelehnt(roh, Grenzen(paket=1024))


def test_entpackte_gesamtgroesse_hat_eine_obergrenze() -> None:
    assert GRENZEN.gesamt == 2 * 1024 * 1024 * 1024
    dateien = {f"dokumente/{n}.pdf": PDF + os.urandom(4000) for n in range(3)}
    roh = archiv(PAKET, dateien, verfahren=zipfile.ZIP_STORED)
    assert len(oeffne(roh, Grenzen(gesamt=13_000)).dokumente) == 3
    assert "größer als erlaubt" in abgelehnt(roh, Grenzen(gesamt=10_000))


def _setze_groesse(roh: bytes, groesse: int) -> bytes:
    """Größe des letzten Eintrags im lokalen Kopf und im Verzeichnis überschreiben."""
    daten = bytearray(roh)
    lokal = daten.rfind(b"PK\x03\x04")
    verzeichnis = daten.rfind(b"PK\x01\x02")
    struct.pack_into("<L", daten, lokal + 22, groesse)
    struct.pack_into("<L", daten, verzeichnis + 24, groesse)
    return bytes(daten)


@pytest.mark.parametrize("kopf", ["kleiner", "groesser"])
def test_groesse_zaehlt_die_entpackten_bytes_nicht_den_kopf(kopf: str) -> None:
    inhalt = PDF + os.urandom(10_000)
    angabe = len(inhalt) // 2 if kopf == "kleiner" else len(inhalt) * 1000
    roh = _setze_groesse(archiv(PAKET, {"dokumente/a.pdf": inhalt}), angabe)
    assert "beschädigt" in abgelehnt(roh)


# --- Art der Dokumente ---------------------------------------------------------------------------


def test_nur_pdf_jpeg_und_png() -> None:
    assert "nur PDF, JPEG und PNG" in abgelehnt(archiv(PAKET, {"dokumente/a.pdf": b"Hallo"}))


def test_leere_datei_bricht_ab() -> None:
    assert "leer" in abgelehnt(archiv(PAKET, {"dokumente/a.pdf": b""}))


def _tar() -> bytes:
    puffer = io.BytesIO()
    with tarfile.open(fileobj=puffer, mode="w") as tar:
        info = tarfile.TarInfo("brief.pdf")
        info.size = len(PDF)
        tar.addfile(info, io.BytesIO(PDF))
    return puffer.getvalue()


@pytest.mark.parametrize(
    "inhalt",
    [
        archiv(PAKET, {"dokumente/a.pdf": PDF}),
        b"\x1f\x8b\x08\x00" + b"\0" * 20,
        _tar(),
    ],
    ids=["zip", "gzip", "tar"],
)
def test_archiv_im_archiv_bricht_ab(inhalt: bytes) -> None:
    assert "Archiv im Archiv" in abgelehnt(archiv(PAKET, {"dokumente/a.pdf": inhalt}))
