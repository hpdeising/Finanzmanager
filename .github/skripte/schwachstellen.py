# SPDX-License-Identifier: AGPL-3.0-or-later
"""Auswertung der Prüfung auf bekannte Schwachstellen; aufgerufen von ``schwachstellen.sh``.

    schwachstellen.py bilder --compose docker-compose.yml [--env bilder.env]
    schwachstellen.py vor-release  --berichte ORDNER --ausnahmen DATEI
    schwachstellen.py woechentlich --berichte ORDNER --ausnahmen DATEI

``bilder`` nennt die zu prüfenden Images mit Digest. Die beiden anderen lesen die Berichte von
Grype, schreiben die Tabelle in die Zusammenfassung des Laufs (``GITHUB_STEP_SUMMARY``) und
entscheiden:

- ``vor-release``: Code 1, wenn ein Fund der Stufe „hoch“ oder „kritisch“ eine korrigierte Fassung
  hat und keine gültige Ausnahme.
- ``woechentlich``: Code 0; ob es Funde der Stufe „hoch“ oder „kritisch“ gibt, mit und ohne
  korrigierte Fassung, und der Text des Issues stehen in ``GITHUB_OUTPUT``.

Code 2 heißt: Die Prüfung ist unvollständig oder eine Eingabe ist falsch. Nur Standardbibliothek.
"""

import argparse
import json
import os
import re
import secrets
import sys
import tomllib
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

# Stufen von Grype, die schwerste zuerst.
STUFEN = {
    "Critical": "kritisch",
    "High": "hoch",
    "Medium": "mittel",
    "Low": "niedrig",
    "Negligible": "vernachlässigbar",
    "Unknown": "unbekannt",
}
RANG = {stufe: rang for rang, stufe in enumerate(STUFEN.values())}
SCHWER = frozenset({"kritisch", "hoch"})
OHNE_FASSUNG = "verfügbar, Fassung nicht genannt"
ANGABEN = {"kennung", "begruendung", "ablaufdatum"}

# GitHub nimmt im Issue höchstens 65.536 Zeichen an, in der Zusammenfassung 1 MiB.
GRENZE_ISSUE = 60_000
GRENZE_ZUSAMMENFASSUNG = 400_000
# Mehr davon macht Log und Issue unlesbar; vollständig ist die Zusammenfassung des Laufs.
HOECHSTENS_IM_LOG = 50
HOECHSTENS_KENNUNGEN = 5

EIGENE = {"FINANZMANAGER_BACKEND_BILD": "Backend", "FINANZMANAGER_FRONTEND_BILD": "Oberfläche"}
IMAGE_ZEILE = re.compile(r"^\s+image:\s*(.*?)\s*$", re.M)
EIGENES_IMAGE = re.compile(r"\$\{(\w+):-[^}]*\}")
IMAGE_MIT_DIGEST = re.compile(r"([a-z0-9][a-z0-9._/:-]*)@sha256:[0-9a-f]{64}")


class PruefungError(Exception):
    """Die Prüfung ist unvollständig oder eine Eingabe ist falsch."""


# --- Images ------------------------------------------------------------------------------------


def fremde_images(compose: str) -> list[tuple[str, str]]:
    """Bezeichnung und Image der fremden Dienste; jedes Image braucht seinen Digest."""
    images: dict[str, str] = {}
    for angabe in IMAGE_ZEILE.findall(compose):
        eigenes = EIGENES_IMAGE.fullmatch(angabe)
        if eigenes and eigenes[1] in EIGENE:
            continue
        treffer = IMAGE_MIT_DIGEST.fullmatch(angabe)
        if treffer is None:
            raise PruefungError(f"docker-compose.yml: Image ohne festen Digest: {angabe}")
        images[angabe] = treffer[1]
    if not images:
        raise PruefungError("docker-compose.yml nennt keine fremden Images.")
    return [(name, image) for image, name in images.items()]


def eigene_images(bilder_env: str) -> list[tuple[str, str]]:
    """Backend und Oberfläche aus der bilder.env eines Releases."""
    werte = dict(z.split("=", 1) for z in bilder_env.splitlines() if re.match(r"\w+=", z))
    images: list[tuple[str, str]] = []
    for variable, name in EIGENE.items():
        image = werte.get(variable, "")
        if not IMAGE_MIT_DIGEST.fullmatch(image):
            raise PruefungError(f"bilder.env nennt {variable} nicht mit festem Digest.")
        images.append((name, image))
    return images


# --- Ausnahmen ---------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Ausnahme:
    kennung: str
    begruendung: str
    ablaufdatum: date

    def gilt(self, heute: date) -> bool:
        """Bis einschließlich Ablaufdatum."""
        return heute <= self.ablaufdatum


def lies_ausnahmen(inhalt: str) -> list[Ausnahme]:
    try:
        daten = tomllib.loads(inhalt)
    except tomllib.TOMLDecodeError as fehler:
        raise PruefungError(f"Ausnahmen: {fehler}") from fehler
    if set(daten) - {"ausnahme"}:
        raise PruefungError("Ausnahmen: Erlaubt sind nur Einträge [[ausnahme]].")
    ausnahmen: dict[str, Ausnahme] = {}
    for nummer, eintrag in enumerate(daten.get("ausnahme", []), start=1):
        if set(eintrag) != ANGABEN:
            raise PruefungError(
                f"Ausnahme {nummer}: Verlangt sind genau kennung, begruendung und ablaufdatum."
            )
        kennung, begruendung = eintrag["kennung"], eintrag["begruendung"]
        ablauf = eintrag["ablaufdatum"]
        if not (isinstance(kennung, str) and kennung.strip()):
            raise PruefungError(f"Ausnahme {nummer}: Die Kennung fehlt.")
        if not (isinstance(begruendung, str) and begruendung.strip()):
            raise PruefungError(f"Ausnahme {nummer}: Die Begründung fehlt.")
        # datetime ist eine Unterklasse von date, hier aber kein Ablaufdatum.
        if type(ablauf) is not date:
            raise PruefungError(f"Ausnahme {nummer}: ablaufdatum ist kein Datum wie 2027-01-31.")
        schluessel = kennung.strip().upper()
        if schluessel in ausnahmen:
            raise PruefungError(f"Ausnahme {nummer}: {kennung} steht doppelt da.")
        ausnahmen[schluessel] = Ausnahme(schluessel, begruendung.strip(), ablauf)
    return list(ausnahmen.values())


# --- Funde -------------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Fund:
    paket: str
    fassung: str
    kennung: str
    stufe: str
    korrigiert: bool
    """Ob es eine korrigierte Fassung gibt."""
    korrekturen: tuple[str, ...]
    weitere_kennungen: frozenset[str]
    """Andere Kennungen desselben Funds, etwa die CVE zu einer GHSA."""
    bereiche: frozenset[str]
    """``release``, ``main`` oder beide."""
    orte: tuple[str, ...]
    """Geprüfte Bestandteile, in denen das Paket steckt."""

    @property
    def schwer(self) -> bool:
        return self.stufe in SCHWER

    @property
    def korrektur(self) -> str:
        if not self.korrigiert:
            return "keine"
        return ", ".join(self.korrekturen) or OHNE_FASSUNG


def _fund(treffer: dict[str, Any], bereich: str, ort: str) -> Fund:
    schwachstelle, paket = treffer["vulnerability"], treffer["artifact"]
    stufe = schwachstelle.get("severity") or "Unknown"
    if stufe not in STUFEN:
        raise PruefungError(f"{schwachstelle['id']}: unbekannte Stufe {stufe}.")
    korrektur = schwachstelle["fix"]
    return Fund(
        paket=paket["name"],
        fassung=paket["version"],
        kennung=schwachstelle["id"],
        stufe=STUFEN[stufe],
        korrigiert=korrektur["state"] == "fixed",
        korrekturen=tuple(korrektur.get("versions") or ()),
        weitere_kennungen=frozenset(
            verwandt["id"] for verwandt in treffer.get("relatedVulnerabilities") or ()
        ),
        bereiche=frozenset({bereich}),
        orte=(ort,),
    )


def lies_bericht(bericht: dict[str, Any], bereich: str, ort: str) -> list[Fund]:
    """Funde aus einem Bericht von Grype (``--output json``)."""
    try:
        return [_fund(treffer, bereich, ort) for treffer in bericht["matches"]]
    except (KeyError, TypeError, AttributeError) as fehler:
        raise PruefungError(f"{ort}: Bericht von Grype nicht lesbar ({fehler!r}).") from fehler


def zahl_der_pakete(stueckliste: dict[str, Any]) -> int:
    """Erkannte Pakete laut CycloneDX; einzelne Dateien haben keine Paket-URL."""
    return sum(1 for baustein in stueckliste.get("components") or () if baustein.get("purl"))


def fasse_zusammen(funde: Iterable[Fund]) -> list[Fund]:
    """Ein Eintrag je Paket, Fassung und Kennung; die schwersten zuerst, dann die behebbaren."""
    je_schluessel: dict[tuple[str, str, str], Fund] = {}
    for fund in funde:
        schluessel = (fund.paket, fund.fassung, fund.kennung)
        alt = je_schluessel.get(schluessel)
        if alt is not None:
            fund = Fund(
                *schluessel,
                stufe=min(alt.stufe, fund.stufe, key=RANG.__getitem__),
                korrigiert=alt.korrigiert or fund.korrigiert,
                korrekturen=tuple(dict.fromkeys(alt.korrekturen + fund.korrekturen)),
                weitere_kennungen=alt.weitere_kennungen | fund.weitere_kennungen,
                bereiche=alt.bereiche | fund.bereiche,
                orte=tuple(dict.fromkeys(alt.orte + fund.orte)),
            )
        je_schluessel[schluessel] = fund
    return sorted(
        je_schluessel.values(),
        key=lambda f: (RANG[f.stufe], not f.korrigiert, f.paket, f.fassung, f.kennung),
    )


@dataclass(frozen=True, slots=True)
class Ergebnis:
    offen: tuple[Fund, ...]
    ausgenommen: tuple[tuple[Fund, Ausnahme], ...]
    abgelaufen: tuple[Ausnahme, ...]

    @property
    def verhindernd(self) -> list[Fund]:
        """„hoch“ oder „kritisch“ mit korrigierter Fassung: Damit entsteht kein Release."""
        return [f for f in self.offen if f.schwer and f.korrigiert]

    @property
    def schwere(self) -> list[Fund]:
        """„hoch“ oder „kritisch“, auch ohne korrigierte Fassung: Damit gibt es ein Issue."""
        return [f for f in self.offen if f.schwer]


def bewerte(funde: Iterable[Fund], ausnahmen: Iterable[Ausnahme], heute: date) -> Ergebnis:
    ausnahmen = list(ausnahmen)
    gueltig = {a.kennung: a for a in ausnahmen if a.gilt(heute)}
    offen: list[Fund] = []
    ausgenommen: list[tuple[Fund, Ausnahme]] = []
    for fund in fasse_zusammen(funde):
        kennungen = [fund.kennung, *sorted(fund.weitere_kennungen)]
        ausnahme = next((gueltig[k.upper()] for k in kennungen if k.upper() in gueltig), None)
        if ausnahme is None:
            offen.append(fund)
        else:
            ausgenommen.append((fund, ausnahme))
    abgelaufen = tuple(a for a in ausnahmen if not a.gilt(heute))
    return Ergebnis(tuple(offen), tuple(ausgenommen), abgelaufen)


# --- Texte -------------------------------------------------------------------------------------


def _zelle(text: str) -> str:
    """Fremder Text als Code: keine Erwähnung (``@kern-ux``), kein Verweis, keine neue Spalte."""
    return "`" + re.sub(r"\s+", " ", text).replace("`", "'").replace("|", "\\|") + "`"


def _angaben(fund: Fund) -> list[str]:
    korrektur = _zelle(fund.korrektur) if fund.korrigiert else fund.korrektur
    return [_zelle(fund.paket), _zelle(fund.fassung), _zelle(fund.kennung), fund.stufe, korrektur]


SPALTEN = ("Paket", "Fassung", "Kennung", "Stufe", "Korrigierte Fassung")


def tabelle(spalten: Sequence[str], zeilen: Sequence[Sequence[str]], grenze: int) -> str:
    """Tabelle in Markdown, höchstens ``grenze`` Zeichen; was fehlt, nennt der letzte Satz."""
    kopf = [f"| {' | '.join(spalten)} |", "|" + "---|" * len(spalten)]
    text = "\n".join(kopf)
    for nummer, zeile in enumerate(zeilen):
        neu = f"\n| {' | '.join(zeile)} |"
        if len(text) + len(neu) > grenze:
            return f"{text}\n\nGekürzt: {len(zeilen) - nummer} weitere Zeilen stehen hier nicht.\n"
        text += neu
    return text + "\n"


def _fundtabelle(funde: Iterable[Fund]) -> str:
    zeilen = [[*_angaben(f), ", ".join(f.orte)] for f in funde]
    return tabelle((*SPALTEN, "Gefunden in"), zeilen, GRENZE_ZUSAMMENFASSUNG)


def _je_bestandteil(ergebnis: Ergebnis, geprueft: Sequence[tuple[str, int]]) -> list[str]:
    """Was geprüft wurde und wie viele Funde je Bestandteil das Release verhindern."""
    return [
        f"{ort}: {zahl} Pakete, {sum(ort in f.orte for f in ergebnis.verhindernd)} Funde „hoch“ "
        "oder „kritisch“ mit korrigierter Fassung"
        for ort, zahl in geprueft
    ]


def zusammenfassung(ergebnis: Ergebnis, geprueft: Sequence[tuple[str, int]]) -> str:
    """Text für die Zusammenfassung des Laufs, mit allen Funden."""
    schwer = ergebnis.verhindernd
    uebrig = [f for f in ergebnis.offen if not (f.schwer and f.korrigiert)]
    teile = ["## Bekannte Schwachstellen\n", "Geprüft:\n"]
    teile.append("".join(f"- {zeile}\n" for zeile in _je_bestandteil(ergebnis, geprueft)))
    teile.append("### „hoch“ oder „kritisch“ mit korrigierter Fassung\n")
    teile.append(_fundtabelle(schwer) if schwer else "Keine.\n")
    teile.append("### Übrige Funde\n")
    teile.append(_fundtabelle(uebrig) if uebrig else "Keine.\n")
    if ergebnis.ausgenommen:
        teile.append("### Ausgenommen\n")
        zeilen = [
            [*_angaben(f), _zelle(a.begruendung), f"{a.ablaufdatum:%d.%m.%Y}"]
            for f, a in ergebnis.ausgenommen
        ]
        spalten = (*SPALTEN, "Begründung", "Gilt bis")
        teile.append(tabelle(spalten, zeilen, GRENZE_ZUSAMMENFASSUNG // 4))
    if ergebnis.abgelaufen:
        namen = ", ".join(
            f"{_zelle(a.kennung)} ({a.ablaufdatum:%d.%m.%Y})" for a in ergebnis.abgelaufen
        )
        teile.append(f"Abgelaufene Ausnahmen, sie gelten nicht mehr: {namen}\n")
    return "\n".join(teile)


def _issue_zeilen(funde: Iterable[Fund]) -> list[list[str]]:
    """Eine Zeile je Paket, Fassung, Stufe, Korrektur und Betroffenheit.

    Ein Paket wie Chromium bringt Hunderte Kennungen mit; einzeln verdrängten sie alle anderen
    Pakete aus dem Issue.
    """
    namen = {"release": "Release", "main": "main"}
    gruppen: dict[tuple[str, ...], list[str]] = {}
    for fund in funde:
        paket, fassung, kennung, stufe, korrektur = _angaben(fund)
        betroffen = " und ".join(name for b, name in namen.items() if b in fund.bereiche)
        gruppen.setdefault((paket, fassung, stufe, korrektur, betroffen), []).append(kennung)
    zeilen: list[list[str]] = []
    for (paket, fassung, stufe, korrektur, betroffen), kennungen in gruppen.items():
        text = ", ".join(kennungen[:HOECHSTENS_KENNUNGEN])
        if (rest := len(kennungen) - HOECHSTENS_KENNUNGEN) > 0:
            text += f" und {rest} weitere"
        zeilen.append([paket, fassung, text, stufe, korrektur, betroffen])
    return zeilen


def issue_text(ergebnis: Ergebnis, heute: date) -> str:
    """Text des Issues; leer, wenn es keinen Fund der Stufe „hoch“ oder „kritisch“ gibt."""
    if not ergebnis.schwere:
        return ""
    return (
        "Bekannte Schwachstellen der Stufe „hoch“ oder „kritisch“, "
        f"Stand der wöchentlichen Prüfung vom {heute:%d.%m.%Y}:\n\n"
        + tabelle((*SPALTEN, "Betroffen"), _issue_zeilen(ergebnis.schwere), GRENZE_ISSUE)
    )


# --- Aufruf ------------------------------------------------------------------------------------


def _anhaengen(variable: str, text: str) -> None:
    """An eine Datei des Workflows anhängen; außerhalb von GitHub auf die Standardausgabe."""
    if pfad := os.environ.get(variable):
        with Path(pfad).open("a", encoding="utf-8") as datei:
            datei.write(text)
    else:
        sys.stdout.write(text)


def _ausgabe(name: str, wert: str) -> str:
    """Mehrzeilige Ausgabe eines Schritts; das zufällige Ende kann in ``wert`` nicht vorkommen."""
    ende = f"ENDE-{secrets.token_hex(16)}"
    return f"{name}<<{ende}\n{wert}\n{ende}\n"


def lies_berichte(ordner: Path) -> tuple[list[Fund], list[tuple[str, int]]]:
    """Alle Berichte laut ``liste.tsv`` und die Zahl der Pakete je geprüftem Bestandteil."""
    funde: list[Fund] = []
    geprueft: list[tuple[str, int]] = []
    for zeile in (ordner / "liste.tsv").read_text(encoding="utf-8").splitlines():
        bereich, ort, nummer = zeile.split("\t")
        bericht, stueckliste = (
            json.loads((ordner / f"{nummer}{endung}").read_text(encoding="utf-8"))
            for endung in (".json", ".pakete.json")
        )
        zahl = zahl_der_pakete(stueckliste)
        if zahl == 0:
            raise PruefungError(f"{ort}: Grype hat keine Pakete erkannt; geprüft ist damit nichts.")
        geprueft.append((ort, zahl))
        funde += lies_bericht(bericht, bereich, ort)
    if not geprueft:
        raise PruefungError("Es gibt keine Berichte.")
    return funde, geprueft


def _werte_aus(modus: str, berichte: Path, ausnahmen: Path, heute: date) -> int:
    funde, geprueft = lies_berichte(berichte)
    ergebnis = bewerte(funde, lies_ausnahmen(ausnahmen.read_text(encoding="utf-8")), heute)
    _anhaengen("GITHUB_STEP_SUMMARY", zusammenfassung(ergebnis, geprueft))
    sys.stdout.write("".join(f"{zeile}\n" for zeile in _je_bestandteil(ergebnis, geprueft)))
    if modus == "woechentlich":
        text = issue_text(ergebnis, heute)
        _anhaengen("GITHUB_OUTPUT", f"funde={'ja' if text else 'nein'}\n" + _ausgabe("text", text))
        return 0
    verhindernd = ergebnis.verhindernd
    if not verhindernd:
        sys.stdout.write("Kein Fund „hoch“ oder „kritisch“ mit korrigierter Fassung.\n")
        return 0
    sys.stderr.write("„hoch“ oder „kritisch“ mit korrigierter Fassung; so entsteht kein Release:\n")
    for fund in verhindernd[:HOECHSTENS_IM_LOG]:
        sys.stderr.write(
            f"  {fund.paket} {fund.fassung}: {fund.kennung} ({fund.stufe}), "
            f"korrigiert: {fund.korrektur}; in {', '.join(fund.orte)}\n"
        )
    if (rest := len(verhindernd) - HOECHSTENS_IM_LOG) > 0:
        sys.stderr.write(f"  und {rest} weitere; alle stehen in der Zusammenfassung des Laufs.\n")
    return 1


def main(argumente: Sequence[str] | None = None, heute: date | None = None) -> int:
    parser = argparse.ArgumentParser(prog="schwachstellen.py")
    befehle = parser.add_subparsers(dest="befehl", required=True)
    bilder = befehle.add_parser("bilder")
    bilder.add_argument("--compose", type=Path, required=True)
    bilder.add_argument("--env", type=Path)
    for modus in ("vor-release", "woechentlich"):
        auswertung = befehle.add_parser(modus)
        auswertung.add_argument("--berichte", type=Path, required=True)
        auswertung.add_argument("--ausnahmen", type=Path, required=True)
    args = parser.parse_args(argumente)
    try:
        if args.befehl == "bilder":
            images = eigene_images(args.env.read_text(encoding="utf-8")) if args.env else []
            images += fremde_images(args.compose.read_text(encoding="utf-8"))
            sys.stdout.write("".join(f"{name}\t{image}\n" for name, image in images))
            return 0
        heute = heute or datetime.now(UTC).date()
        return _werte_aus(args.befehl, args.berichte, args.ausnahmen, heute)
    except PruefungError as fehler:
        sys.stderr.write(f"Prüfung auf Schwachstellen: {fehler}\n")
        return 2


if __name__ == "__main__":
    sys.exit(main())
