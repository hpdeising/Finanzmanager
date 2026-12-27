# SPDX-License-Identifier: AGPL-3.0-or-later
"""Zellen einer Excel-Datei lesen, in einem eigenen Prozess (Fachkonzept 11.1, E-79).

Diese Datei läuft als Skript, nicht als Teil des Backends: ``excel`` startet sie ohne
Umgebungsvariablen, gibt ihr die Bytes der Datei auf der Standardeingabe und liest von der
Standardausgabe je Zeile ein JSON-Objekt. Sie importiert nichts aus ``app``.

Bevor sie die Datei ansieht, setzt sie sich Grenzen, die sie nicht mehr lockern kann: Speicher,
Rechenzeit und keine weiteren Dateien oder Verbindungen (``RLIMIT_NOFILE`` 0). Eine Datei .xlsx
ist ein ZIP-Archiv mit XML. Gelesen werden nur Blätter, Texte und Zahlenformate. Eine
Dokumenttypdefinition lehnt sie ab; damit gibt es keine Entitäten.

Zahlen gibt sie als den Text weiter, der in der Datei steht. Ausgabe:

- ``{"blatt": [nummer, name]}`` vor den Zeilen jedes sichtbaren Blatts
- ``{"zeile": nummer, "zellen": [[spalte, art, wert], …]}`` ohne leere Zellen und Zeilen; ``art``
  siehe ``ARTEN``
- ``{"ende": ab_1904}`` oder ``{"fehler": grund}`` als Letztes
"""

import io
import json
import posixpath
import re
import resource
import sys
import zipfile
from collections.abc import Callable
from xml.parsers import expat

TEXT, ZAHL, UNKLAR, DATUM, FORMEL, ANDERES = ARTEN = "t", "z", "u", "d", "f", "x"
"""``UNKLAR`` ist eine Zahl, deren Format zeigt, dass Excel die Schreibweise umgedeutet hat."""

ZEILEN_VON_EXCEL = 1_048_576
_STUECK = 64 * 1024
_ROHWERT = re.compile(r"-?[0-9]+(\.[0-9]+)?([eE][+-]?[0-9]+)?")
_ORT = re.compile(r"([A-Z]{1,3})[0-9]+")
_ESCAPE = re.compile(r"_x([0-9A-Fa-f]{4})_")
# Eingebaute Zahlenformate (ECMA-376 Teil 1, 18.8.30); weitere sind Datumsangaben in anderen
# Sprachen.
_EINGEBAUT = {
    0: "General",
    1: "0",
    2: "0.00",
    3: "#,##0",
    4: "#,##0.00",
    9: "0%",
    10: "0.00%",
    11: "0.00E+00",
    12: "# ?/?",
    13: "# ??/??",
    37: "#,##0",
    38: "#,##0",
    39: "#,##0.00",
    40: "#,##0.00",
    41: "#,##0",
    42: "#,##0",
    43: "#,##0.00",
    44: "#,##0.00",
    48: "##0.0E+0",
    49: "@",
}
_EINGEBAUTE_TAGE = {*range(14, 23), *range(27, 37), *range(45, 48), *range(50, 59)}
# In einem Zahlenformat wörtlicher Text, Farben, Währung und Sprache; Zeitspannen wie [h] bleiben.
_WOERTLICH = re.compile(r'"[^"]*"|\\.|_.|\*.|\[(?!(?:h+|m+|s+)\])[^\]]*\]', re.IGNORECASE)


class LesenError(Exception):
    """Der Text ist der Grund, wie ihn ``excel`` kennt."""


def begrenze(speicher: int, sekunden: int) -> None:
    resource.setrlimit(resource.RLIMIT_AS, (speicher, speicher))
    resource.setrlimit(resource.RLIMIT_CPU, (sekunden, sekunden))
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    resource.setrlimit(resource.RLIMIT_NOFILE, (0, 0))


def art_des_formats(code: str) -> str:
    """Was ein Zahlenformat aus der Zahl macht."""
    kern = _WOERTLICH.sub("", code.split(";", 1)[0])
    if kern.strip().lower() == "general":
        return ZAHL
    if re.search("[dmyhs]", kern, re.IGNORECASE):
        return DATUM
    if re.search("[%/eE]", kern):
        return UNKLAR
    ganz, punkt, nachkomma = kern.partition(".")
    if "," in ganz and not (punkt and re.search("[0#?]", nachkomma)):
        return UNKLAR
    return ZAHL


class Archiv:
    """Teile des Archivs, mit gemeinsamer Grenze für alles, was entpackt wird."""

    def __init__(self, daten: bytes, eintraege: int, entpackt: int) -> None:
        self.zip = zipfile.ZipFile(io.BytesIO(daten))
        self.rest = entpackt
        self.namen = {i.filename: i for i in self.zip.infolist()}
        if len(self.zip.infolist()) > eintraege:
            raise LesenError("gross")

    def lies_xml(
        self,
        name: str,
        beginn: Callable[[str, dict[str, str]], None],
        ende: Callable[[str], None] | None = None,
        text: Callable[[str], None] | None = None,
    ) -> None:
        """XML-Teil lesen; Namen kommen ohne Namensraum an."""
        teil = self.namen.get(name)
        if teil is None or teil.flag_bits & 1:
            raise LesenError("unlesbar")
        if teil.compress_type not in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED):
            raise LesenError("unlesbar")
        leser = expat.ParserCreate()
        leser.buffer_text = True

        def lehne_ab(*_: object) -> None:
            raise LesenError("unlesbar")

        leser.StartDoctypeDeclHandler = lehne_ab
        leser.StartElementHandler = lambda n, a: beginn(n.rpartition(":")[2], a)
        if ende is not None:
            leser.EndElementHandler = lambda n: ende(n.rpartition(":")[2])
        if text is not None:
            leser.CharacterDataHandler = text
        with self.zip.open(teil) as datei:
            while stueck := datei.read(_STUECK):
                self.rest -= len(stueck)
                if self.rest < 0:
                    raise LesenError("gross")
                leser.Parse(stueck, False)
        leser.Parse(b"", True)


def beziehungen(archiv: Archiv, teil: str) -> dict[str, tuple[str, str]]:
    """Art und Ziel je Kennung; Verweise nach außen fehlen."""
    ordner, name = posixpath.split(teil)
    ergebnis: dict[str, tuple[str, str]] = {}

    def beginn(element: str, a: dict[str, str]) -> None:
        if element == "Relationship" and a.get("TargetMode") != "External":
            ziel = posixpath.normpath(posixpath.join("/", ordner, a["Target"])).lstrip("/")
            ergebnis[a["Id"]] = a["Type"].rpartition("/")[2], ziel

    archiv.lies_xml(posixpath.join(ordner, "_rels", f"{name}.rels"), beginn)
    return ergebnis


def finde_mappe(archiv: Archiv) -> str:
    """Name des Teils mit der Liste der Blätter."""
    if "[Content_Types].xml" not in archiv.namen or "_rels/.rels" not in archiv.namen:
        raise LesenError("keine_tabelle")
    typen: list[str] = []

    def beginn(element: str, a: dict[str, str]) -> None:
        if element in ("Override", "Default"):
            typen.append(a.get("ContentType", ""))

    archiv.lies_xml("[Content_Types].xml", beginn)
    if any("macroEnabled" in t for t in typen) or any(
        n.endswith("vbaProject.bin") for n in archiv.namen
    ):
        raise LesenError("makros")
    for art, ziel in beziehungen(archiv, "").values():
        if art == "officeDocument" and ziel.endswith(".xml"):
            return ziel
    raise LesenError("keine_tabelle")


def lies_liste(archiv: Archiv, mappe: str) -> tuple[list[tuple[int, str, str]], bool]:
    """Nummer, Name und Kennung der sichtbaren Blätter, und ob die Tage ab 1904 zählen."""
    blaetter: list[tuple[int, str, str]] = []
    wurzel: list[str] = []
    ab_1904 = False
    nummer = 0

    def beginn(element: str, a: dict[str, str]) -> None:
        nonlocal ab_1904, nummer
        if not wurzel:
            wurzel.append(element)
            if element != "workbook":
                raise LesenError("keine_tabelle")
        if element == "workbookPr":
            ab_1904 = a.get("date1904") in ("1", "true")
        elif element == "sheet":
            nummer += 1
            if a.get("state", "visible") == "visible":
                kennung = next(w for n, w in a.items() if n.rpartition(":")[2] == "id")
                blaetter.append((nummer, a.get("name", ""), kennung))

    archiv.lies_xml(mappe, beginn)
    return blaetter, ab_1904


def ohne_escape(text: str) -> str:
    """Excel schreibt Zeichen, die in XML nicht erlaubt sind, als ``_x000D_``."""

    def ersetze(treffer: re.Match[str]) -> str:
        code = int(treffer[1], 16)
        return treffer[0] if 0xD800 <= code <= 0xDFFF else chr(code)

    return _ESCAPE.sub(ersetze, text) if "_x" in text else text


def lies_texte(archiv: Archiv, name: str) -> list[str]:
    """Texte, auf die Zellen mit ihrer Nummer verweisen; ohne Lautschrift."""
    texte: list[str] = []
    teile: list[str] = []
    in_text = lautschrift = False

    def beginn(element: str, _: dict[str, str]) -> None:
        nonlocal in_text, lautschrift
        if element == "si":
            teile.clear()
        elif element == "rPh":
            lautschrift = True
        elif element == "t":
            in_text = not lautschrift

    def ende(element: str) -> None:
        nonlocal in_text, lautschrift
        if element == "si":
            texte.append(ohne_escape("".join(teile)))
        elif element == "rPh":
            lautschrift = False
        elif element == "t":
            in_text = False

    archiv.lies_xml(name, beginn, ende, lambda t: teile.append(t) if in_text else None)
    return texte


def lies_formate(archiv: Archiv, name: str) -> list[str]:
    """Art der Zahl je Format einer Zelle."""
    eigene: dict[int, str] = {}
    nummern: list[int] = []
    in_zellen = False

    def beginn(element: str, a: dict[str, str]) -> None:
        nonlocal in_zellen
        if element == "numFmt":
            eigene[int(a["numFmtId"])] = a["formatCode"]
        elif element == "cellXfs":
            in_zellen = True
        elif element == "xf" and in_zellen:
            nummern.append(int(a.get("numFmtId", "0")))

    def ende(element: str) -> None:
        nonlocal in_zellen
        if element == "cellXfs":
            in_zellen = False

    archiv.lies_xml(name, beginn, ende)

    def art(nummer: int) -> str:
        code = eigene.get(nummer) or _EINGEBAUT.get(nummer)
        if code is not None:
            return art_des_formats(code)
        return DATUM if nummer in _EINGEBAUTE_TAGE else UNKLAR

    return [art(n) for n in nummern]


def spaltennummer(ort: str) -> int:
    treffer = _ORT.fullmatch(ort)
    if treffer is None:
        raise LesenError("unlesbar")
    nummer = 0
    for zeichen in treffer[1]:
        nummer = nummer * 26 + ord(zeichen) - 64
    return nummer


class Blattleser:
    """Liest die Zellen eines Blatts und gibt jede Zeile gleich weiter."""

    def __init__(
        self,
        texte: list[str],
        formate: list[str],
        spalten: int,
        gib_aus: Callable[[int, list[tuple[int, str, str]]], None],
    ) -> None:
        self.texte = texte
        self.formate = formate
        self.spalten = spalten
        self.gib_aus = gib_aus
        self.zeile = 0
        self.spalte = 0
        self.zellen: list[tuple[int, str, str]] = []
        self.typ = ""
        self.format = 0
        self.formel = False
        self.sammelt = False
        self.lautschrift = False
        self.teile: list[str] = []

    def beginn(self, element: str, a: dict[str, str]) -> None:
        if element == "c":
            self.spalte = spaltennummer(a["r"]) if "r" in a else self.spalte + 1
            self.typ = a.get("t", "n")
            self.format = int(a.get("s", "0"))
            self.formel = False
            self.teile.clear()
        elif element == "v" or (element == "t" and not self.lautschrift):
            self.sammelt = True
        elif element == "f":
            self.formel = True
        elif element == "rPh":
            self.lautschrift = True
        elif element == "row":
            nummer = int(a["r"]) if "r" in a else self.zeile + 1
            if not self.zeile < nummer <= ZEILEN_VON_EXCEL:
                raise LesenError("unlesbar")
            self.zeile, self.spalte = nummer, 0
            self.zellen = []

    def text(self, text: str) -> None:
        if self.sammelt:
            self.teile.append(text)

    def ende(self, element: str) -> None:
        if element in ("v", "t"):
            self.sammelt = False
        elif element == "rPh":
            self.lautschrift = False
        elif element == "c":
            self.nimm_zelle("".join(self.teile))
        elif element == "row" and any(art != TEXT or w.strip() for _, art, w in self.zellen):
            self.gib_aus(self.zeile, self.zellen)

    def nimm_zelle(self, wert: str) -> None:
        if self.formel:
            art, wert = FORMEL, ""
        elif self.typ == "s":
            if not wert:
                return
            art, wert = TEXT, self.texte[int(wert)]
        elif self.typ in ("inlineStr", "str"):
            art, wert = TEXT, ohne_escape(wert)
        elif not wert:
            return
        elif self.typ == "n" and _ROHWERT.fullmatch(wert):
            art = self.formate[self.format] if self.formate else ZAHL
        else:
            art, wert = ANDERES, ""
        if art == TEXT and not wert:
            return
        if self.spalte > self.spalten:
            raise LesenError("gross")
        self.zellen.append((self.spalte, art, wert))


def lies(
    daten: bytes, *, eintraege: int, entpackt: int, zeilen: int, spalten: int, zeichen: int
) -> None:
    """Die ganze Datei ausgeben."""
    archiv = Archiv(daten, eintraege, entpackt)
    mappe = finde_mappe(archiv)
    blaetter, ab_1904 = lies_liste(archiv, mappe)
    ziele = beziehungen(archiv, mappe)
    arten = dict(ziele.values())
    texte = lies_texte(archiv, arten["sharedStrings"]) if "sharedStrings" in arten else []
    formate = lies_formate(archiv, arten["styles"]) if "styles" in arten else []

    def gib_aus(zeile: int, zellen: list[tuple[int, str, str]]) -> None:
        nonlocal zeilen, zeichen
        zeilen -= 1
        zeichen -= sum(len(w) for _, _, w in zellen)
        if zeilen < 0 or zeichen < 0:
            raise LesenError("gross")
        schreibe({"zeile": zeile, "zellen": zellen})

    for nummer, name, kennung in blaetter:
        art, ziel = ziele.get(kennung, ("", ""))
        if art == "chartsheet":
            continue
        if art != "worksheet":
            raise LesenError("unlesbar")
        schreibe({"blatt": [nummer, name]})
        leser = Blattleser(texte, formate, spalten, gib_aus)
        archiv.lies_xml(ziel, leser.beginn, leser.ende, leser.text)
    schreibe({"ende": ab_1904})


def schreibe(eintrag: dict[str, object]) -> None:
    sys.stdout.write(json.dumps(eintrag, ensure_ascii=False, separators=(",", ":")) + "\n")


def main() -> None:
    speicher, sekunden, eintraege, entpackt, zeilen, spalten, zeichen = map(int, sys.argv[1:])
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")  # type: ignore[union-attr]
    # zipfile und expat laden beim Lesen nichts nach, bis auf diese Kodierungen.
    for kodierung in ("cp437", "utf-16", "iso-8859-1"):
        "".encode(kodierung)
    begrenze(speicher, sekunden)
    try:
        lies(
            sys.stdin.buffer.read(),
            eintraege=eintraege,
            entpackt=entpackt,
            zeilen=zeilen,
            spalten=spalten,
            zeichen=zeichen,
        )
    except LesenError as fehler:
        schreibe({"fehler": str(fehler)})
    except MemoryError:
        schreibe({"fehler": "speicher"})
    except Exception:  # Eine kaputte Datei scheitert auf viele Arten.
        schreibe({"fehler": "unlesbar"})


if __name__ == "__main__":
    main()
