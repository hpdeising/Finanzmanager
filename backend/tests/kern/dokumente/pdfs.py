# SPDX-License-Identifier: AGPL-3.0-or-later
"""Kleine PDFs für Tests, von Hand gebaut. Alle Texte sind erfunden."""

import zlib


def _objekte(teile: list[bytes]) -> bytes:
    """PDF aus nummerierten Objekten; das erste ist der Katalog."""
    ausgabe = bytearray(b"%PDF-1.7\n")
    stellen: list[int] = []
    for nummer, teil in enumerate(teile, start=1):
        stellen.append(len(ausgabe))
        ausgabe += b"%d 0 obj\n%b\nendobj\n" % (nummer, teil)
    start = len(ausgabe)
    ausgabe += b"xref\n0 %d\n0000000000 65535 f \n" % (len(teile) + 1)
    for stelle in stellen:
        ausgabe += b"%010d 00000 n \n" % stelle
    ausgabe += b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (
        len(teile) + 1,
        start,
    )
    return bytes(ausgabe)


def _strom(inhalt: bytes, *, gepackt: bool = False) -> bytes:
    filter_ = b" /Filter /FlateDecode" if gepackt else b""
    return b"<< /Length %d%b >>\nstream\n%b\nendstream" % (len(inhalt), filter_, inhalt)


def _dokument(inhalte: list[bytes]) -> bytes:
    """Ein PDF mit einem fertigen Inhaltsstrom je Seite."""
    anzahl = len(inhalte)
    kinder = b" ".join(b"%d 0 R" % (4 + 2 * i) for i in range(anzahl))
    teile = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Count %d /Kids [%b] >>" % (anzahl, kinder),
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>",
    ]
    for i, inhalt in enumerate(inhalte):
        teile.append(
            b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842]"
            b" /Resources << /Font << /F1 3 0 R >> >> /Contents %d 0 R >>" % (5 + 2 * i)
        )
        teile.append(inhalt)
    return _objekte(teile)


def pdf_mit_text(*seiten: str) -> bytes:
    """Je Angabe eine Seite, jede Zeile eine Textzeile; ein leerer Text ist eine Seite ohne Text."""
    inhalte: list[bytes] = []
    for seite in seiten:
        zeilen: list[bytes] = []
        for nummer, zeile in enumerate(seite.splitlines()):
            roh = zeile.encode("cp1252").replace(b"\\", b"\\\\")
            roh = roh.replace(b"(", b"\\(").replace(b")", b"\\)")
            zeilen.append(b"BT /F1 11 Tf 60 %d Td (%b) Tj ET" % (780 - 16 * nummer, roh))
        inhalte.append(_strom(b"\n".join(zeilen)))
    return _dokument(inhalte)


def pdf_das_sich_aufblaeht(byte: int) -> bytes:
    """Ein kleines PDF, dessen Inhaltsstrom entpackt ``byte`` Byte groß ist."""
    packer = zlib.compressobj(9)
    stueck = b" " * (1024 * 1024)
    gepackt = b"".join(packer.compress(stueck) for _ in range(byte // len(stueck)))
    return _dokument([_strom(gepackt + packer.flush(), gepackt=True)])
