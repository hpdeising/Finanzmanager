# SPDX-License-Identifier: AGPL-3.0-or-later
"""Auswertung der Prüfung auf bekannte Schwachstellen; aufgerufen von ``schwachstellen.sh``.

    schwachstellen.py bilder --compose docker-compose.yml [--env bilder.env]
    schwachstellen.py vor-release  --berichte ORDNER --ausnahmen DATEI
    schwachstellen.py woechentlich --berichte ORDNER --ausnahmen DATEI

``bilder`` nennt die zu prüfenden Images mit Digest. Die beiden anderen lesen die Berichte von
Grype und schreiben die Tabelle in die Zusammenfassung des Laufs (``GITHUB_STEP_SUMMARY``). Das
Release verhindert ein Fund der Stufe „hoch“ oder „kritisch“ mit korrigierter Fassung und ohne
gültige Ausnahme, in einem fremden Image aber nur, wenn es davon einen neuen Bau gibt: Die Registry
nennt für denselben Tag einen anderen Digest als den festgeschriebenen (Fachkonzept 11.2).

- ``vor-release``: Code 1, wenn etwas das Release verhindert.
- ``woechentlich``: Code 0; ob etwas ein Release verhindern würde und der Text des Issues stehen in
  ``GITHUB_OUTPUT``.

Code 2 heißt: Die Prüfung ist unvollständig oder eine Eingabe ist falsch. Nur Standardbibliothek.
"""

import argparse
import json
import os
import re
import secrets
import sys
import tomllib
from collections.abc import Iterable, Mapping, Sequence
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

# Zeichen je Tabelle. GitHub nimmt im Issue höchstens 65.536 Zeichen an, in der Zusammenfassung
# 1 MiB.
GRENZE_ISSUE_TABELLE = 28_000  # zwei Tabellen, dazu die Zeilen zu den fremden Images
GRENZE_ZUSAMMENFASSUNG = 400_000
# Mehr davon macht Log und Issue unlesbar; vollständig ist die Zusammenfassung des Laufs.
HOECHSTENS_IM_LOG = 50
HOECHSTENS_KENNUNGEN = 5

EIGENE = {"FINANZMANAGER_BACKEND_BILD": "Backend", "FINANZMANAGER_FRONTEND_BILD": "Oberfläche"}
IMAGE_ZEILE = re.compile(r"^\s+image:\s*(.*?)\s*$", re.M)
EIGENES_IMAGE = re.compile(r"\$\{(\w+):-[^}]*\}")
IMAGE_MIT_DIGEST = re.compile(r"([a-z0-9][a-z0-9._/:-]*)@sha256:[0-9a-f]{64}")
TAG = re.compile(r":[^:/]+$")
DIGEST = re.compile(r"sha256:[0-9a-f]{64}")


class PruefungError(Exception):
    """Die Prüfung ist unvollständig oder eine Eingabe ist falsch."""


# --- Images ------------------------------------------------------------------------------------


def fremde_images(compose: str) -> list[tuple[str, str]]:
    """Bezeichnung und Image der fremden Dienste; jedes Image braucht Tag und Digest."""
    images: dict[str, str] = {}
    for angabe in IMAGE_ZEILE.findall(compose):
        eigenes = EIGENES_IMAGE.fullmatch(angabe)
        if eigenes and eigenes[1] in EIGENE:
            continue
        treffer = IMAGE_MIT_DIGEST.fullmatch(angabe)
        if treffer is None:
            raise PruefungError(f"docker-compose.yml: Image ohne festen Digest: {angabe}")
        if not TAG.search(treffer[1]):
            raise PruefungError(f"docker-compose.yml: Image ohne Tag: {angabe}")
        images[angabe] = treffer[1]
    if not images:
        raise PruefungError("docker-compose.yml nennt keine fremden Images.")
    return [(name, image) for image, name in images.items()]


def nach_bereich(
    release: Sequence[tuple[str, str]], main: Sequence[tuple[str, str]] | None
) -> list[tuple[str, str, str]]:
    """Bereich, Bezeichnung und Image; was Release und main gemeinsam haben, steht einmal da."""
    if main is None:
        return [("release", name, image) for name, image in release]
    beide = [i for i in release if i in main]
    return [
        *(("release+main", name, image) for name, image in beide),
        *(
            ("release", f"{name} (Release)", image)
            for name, image in release
            if (name, image) not in beide
        ),
        *(("main", f"{name} (main)", image) for name, image in main if (name, image) not in beide),
    ]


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


def _fund(treffer: dict[str, Any], ort: str) -> Fund:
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
        orte=(ort,),
    )


def lies_bericht(bericht: dict[str, Any], ort: str) -> list[Fund]:
    """Funde aus einem Bericht von Grype (``--output json``)."""
    try:
        return [_fund(treffer, ort) for treffer in bericht["matches"]]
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
                orte=tuple(dict.fromkeys(alt.orte + fund.orte)),
            )
        je_schluessel[schluessel] = fund
    return sorted(
        je_schluessel.values(),
        key=lambda f: (RANG[f.stufe], not f.korrigiert, f.paket, f.fassung, f.kennung),
    )


@dataclass(frozen=True, slots=True)
class Bestandteil:
    """Was in einem Schritt geprüft wurde: ein Image oder eine Lockdatei."""

    bereiche: frozenset[str]
    """``release``, ``main`` oder beide."""
    name: str
    pakete: int
    funde: tuple[Fund, ...]
    fremd: bool = False
    neuer_bau: str = ""
    """Digest, den die Registry für den Tag eines fremden Images nennt, wenn er neu ist."""


@dataclass(frozen=True, slots=True)
class Bewertung:
    """Die Funde eines Bestandteils, aufgeteilt nach der Regel für das Release."""

    bestandteil: Bestandteil
    verhindernd: tuple[Fund, ...]
    ausgenommen: tuple[tuple[Fund, Ausnahme], ...]
    uebrig: tuple[Fund, ...]


def _schwer_und_behebbar(fund: Fund) -> bool:
    return fund.schwer and fund.korrigiert


def bewerte_bestandteil(bestandteil: Bestandteil, gueltig: Mapping[str, Ausnahme]) -> Bewertung:
    """In ein fremdes Image können wir nichts einspielen; dort zählt nur, was ein neuer Bau hat."""
    zaehlt = not bestandteil.fremd or bool(bestandteil.neuer_bau)
    verhindernd: list[Fund] = []
    ausgenommen: list[tuple[Fund, Ausnahme]] = []
    uebrig: list[Fund] = []
    for fund in fasse_zusammen(bestandteil.funde):
        kennungen = [fund.kennung, *sorted(fund.weitere_kennungen)]
        ausnahme = next((gueltig[k.upper()] for k in kennungen if k.upper() in gueltig), None)
        if not (zaehlt and _schwer_und_behebbar(fund)):
            uebrig.append(fund)
        elif ausnahme is None:
            verhindernd.append(fund)
        else:
            ausgenommen.append((fund, ausnahme))
    return Bewertung(bestandteil, tuple(verhindernd), tuple(ausgenommen), tuple(uebrig))


@dataclass(frozen=True, slots=True)
class Ergebnis:
    bewertungen: tuple[Bewertung, ...]
    abgelaufen: tuple[Ausnahme, ...]

    @property
    def verhindert_release(self) -> bool:
        return any(b.verhindernd for b in self.bewertungen)

    @property
    def neue_bauten(self) -> list[Bewertung]:
        """Fremde Images, die das Release verhindern."""
        return [b for b in self.bewertungen if b.bestandteil.fremd and b.verhindernd]

    def eigene(self, bereich: str | None = None) -> list[Fund]:
        """Verhindernde Funde in eigenen Images und Lockdateien."""
        return fasse_zusammen(
            fund
            for b in self.bewertungen
            if not b.bestandteil.fremd and (bereich is None or bereich in b.bestandteil.bereiche)
            for fund in b.verhindernd
        )


def bewerte(
    bestandteile: Iterable[Bestandteil], ausnahmen: Iterable[Ausnahme], heute: date
) -> Ergebnis:
    ausnahmen = list(ausnahmen)
    gueltig = {a.kennung: a for a in ausnahmen if a.gilt(heute)}
    return Ergebnis(
        tuple(bewerte_bestandteil(b, gueltig) for b in bestandteile),
        tuple(a for a in ausnahmen if not a.gilt(heute)),
    )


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


def _anzahl(zahl: int) -> str:
    return f"{zahl} {'Fund' if zahl == 1 else 'Funde'} „hoch“ oder „kritisch“"


def _je_bestandteil(ergebnis: Ergebnis) -> list[str]:
    """Was geprüft wurde, mit der Zahl der behebbaren schweren Funde vor allen Ausnahmen."""
    zeilen: list[str] = []
    for bewertung in ergebnis.bewertungen:
        teil = bewertung.bestandteil
        zahl = sum(_schwer_und_behebbar(f) for f in fasse_zusammen(teil.funde))
        bau = ", neuer Bau verfügbar" if teil.neuer_bau else ", kein neuer Bau"
        zeilen.append(
            f"{teil.name}: {teil.pakete} Pakete, {_anzahl(zahl)} mit korrigierter Fassung"
            f"{bau if teil.fremd else ''}; "
            f"{'verhindert das Release' if bewertung.verhindernd else 'verhindert nichts'}"
        )
    return zeilen


def _meldung_neuer_bau(bewertung: Bewertung) -> str:
    teil = bewertung.bestandteil
    return (
        f"{teil.name}: Ein neuer Bau ist verfügbar; der Digest in docker-compose.yml muss "
        f"aktualisiert werden, auf {teil.neuer_bau}. Das festgeschriebene Image hat "
        f"{_anzahl(len(bewertung.verhindernd))} mit korrigierter Fassung."
    )


def _liste(zeilen: Iterable[str]) -> str:
    return "".join(f"- {zeile}\n" for zeile in zeilen)


def zusammenfassung(ergebnis: Ergebnis) -> str:
    """Text für die Zusammenfassung des Laufs, mit allen Funden."""
    verhindernd = fasse_zusammen(f for b in ergebnis.bewertungen for f in b.verhindernd)
    uebrig = fasse_zusammen(f for b in ergebnis.bewertungen for f in b.uebrig)
    teile = ["## Bekannte Schwachstellen\n", "Geprüft:\n", _liste(_je_bestandteil(ergebnis))]
    teile.append("### Verhindert das Release\n")
    if ergebnis.neue_bauten:
        teile.append(_liste(map(_meldung_neuer_bau, ergebnis.neue_bauten)))
    teile.append(_fundtabelle(verhindernd) if verhindernd else "Nichts.\n")
    teile.append("### Übrige Funde\n")
    teile.append(_fundtabelle(uebrig) if uebrig else "Keine.\n")
    ausgenommen = [
        [*_angaben(f), ", ".join(f.orte), _zelle(a.begruendung), f"{a.ablaufdatum:%d.%m.%Y}"]
        for b in ergebnis.bewertungen
        for f, a in b.ausgenommen
    ]
    if ausgenommen:
        teile.append("### Ausgenommen\n")
        spalten = (*SPALTEN, "Gefunden in", "Begründung", "Gilt bis")
        teile.append(tabelle(spalten, ausgenommen, GRENZE_ZUSAMMENFASSUNG // 4))
    if ergebnis.abgelaufen:
        namen = ", ".join(
            f"{_zelle(a.kennung)} ({a.ablaufdatum:%d.%m.%Y})" for a in ergebnis.abgelaufen
        )
        teile.append(f"Abgelaufene Ausnahmen, sie gelten nicht mehr: {namen}\n")
    return "\n".join(teile)


def _issue_zeilen(funde: Iterable[Fund]) -> list[list[str]]:
    """Eine Zeile je Paket, Fassung, Stufe und Korrektur.

    Manche Pakete bringen Dutzende Kennungen mit; einzeln verdrängten sie die anderen Pakete aus
    dem Issue.
    """
    gruppen: dict[tuple[str, ...], list[str]] = {}
    for fund in funde:
        paket, fassung, kennung, stufe, korrektur = _angaben(fund)
        gruppen.setdefault((paket, fassung, stufe, korrektur), []).append(kennung)
    zeilen: list[list[str]] = []
    for (paket, fassung, stufe, korrektur), kennungen in gruppen.items():
        text = ", ".join(kennungen[:HOECHSTENS_KENNUNGEN])
        if (rest := len(kennungen) - HOECHSTENS_KENNUNGEN) > 0:
            text += f" und {rest} weitere"
        zeilen.append([paket, fassung, text, stufe, korrektur])
    return zeilen


def issue_text(ergebnis: Ergebnis, heute: date) -> str:
    """Text des Issues; leer, wenn nichts ein Release verhindern würde."""
    if not ergebnis.verhindert_release:
        return ""
    teile = [
        "Das würde heute ein Release verhindern, "
        f"Stand der wöchentlichen Prüfung vom {heute:%d.%m.%Y}.\n"
    ]
    for bereich, name in (("release", "Release"), ("main", "main")):
        teile.append(f"### {name}\n")
        neue_bauten = [b for b in ergebnis.neue_bauten if bereich in b.bestandteil.bereiche]
        eigene = ergebnis.eigene(bereich)
        if neue_bauten:
            teile.append(_liste(map(_meldung_neuer_bau, neue_bauten)))
        if eigene:
            teile.append(tabelle(SPALTEN, _issue_zeilen(eigene), GRENZE_ISSUE_TABELLE))
        if not neue_bauten and not eigene:
            teile.append("Nichts.\n")
        elif bereich == "release":
            teile.append(
                "Ein veröffentlichtes Release ändert sich nicht; das behebt die nächste Fassung.\n"
            )
    teile.append("### Übrige Funde in fremden Images\n")
    teile.append("Sie verhindern kein Release.\n")
    teile.append(
        _liste(
            f"{b.bestandteil.name}: {_anzahl(sum(f.schwer for f in b.uebrig))}"
            for b in ergebnis.bewertungen
            if b.bestandteil.fremd
        )
    )
    return "\n".join(teile)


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


def _neuer_bau(ort: str, fest: str, aktuell: str) -> str:
    """Digest des neuen Baus, leer ohne neuen Bau; ohne lesbaren Digest ist nichts geprüft."""
    for digest in (fest, aktuell):
        if not DIGEST.fullmatch(digest):
            raise PruefungError(f"{ort}: Der Digest des Tags ist unbekannt ({digest or 'leer'}).")
    return aktuell if aktuell != fest else ""


def lies_berichte(ordner: Path) -> list[Bestandteil]:
    """Alle Berichte laut ``liste.tsv``; fremde Images stehen dort mit ihren beiden Digests."""
    bestandteile: list[Bestandteil] = []
    for zeile in (ordner / "liste.tsv").read_text(encoding="utf-8").splitlines():
        bereiche, ort, nummer, *digests = zeile.split("\t")
        bericht, stueckliste = (
            json.loads((ordner / f"{nummer}{endung}").read_text(encoding="utf-8"))
            for endung in (".json", ".pakete.json")
        )
        zahl = zahl_der_pakete(stueckliste)
        if zahl == 0:
            raise PruefungError(f"{ort}: Grype hat keine Pakete erkannt; geprüft ist damit nichts.")
        bestandteile.append(
            Bestandteil(
                frozenset(bereiche.split("+")),
                ort,
                zahl,
                tuple(lies_bericht(bericht, ort)),
                fremd=bool(digests),
                neuer_bau=_neuer_bau(ort, *digests) if digests else "",
            )
        )
    if not bestandteile:
        raise PruefungError("Es gibt keine Berichte.")
    return bestandteile


def _werte_aus(modus: str, berichte: Path, ausnahmen: Path, heute: date) -> int:
    liste = lies_ausnahmen(ausnahmen.read_text(encoding="utf-8"))
    ergebnis = bewerte(lies_berichte(berichte), liste, heute)
    _anhaengen("GITHUB_STEP_SUMMARY", zusammenfassung(ergebnis))
    sys.stdout.write("".join(f"{zeile}\n" for zeile in _je_bestandteil(ergebnis)))
    sys.stdout.flush()  # sonst steht im Log der Fehler vor dem Überblick
    if modus == "woechentlich":
        text = issue_text(ergebnis, heute)
        _anhaengen("GITHUB_OUTPUT", f"funde={'ja' if text else 'nein'}\n" + _ausgabe("text", text))
        return 0
    if not ergebnis.verhindert_release:
        return 0
    sys.stderr.write("So entsteht kein Release:\n")
    for bewertung in ergebnis.neue_bauten:
        sys.stderr.write(f"  {_meldung_neuer_bau(bewertung)}\n")
    eigene = ergebnis.eigene()
    for fund in eigene[:HOECHSTENS_IM_LOG]:
        sys.stderr.write(
            f"  {fund.paket} {fund.fassung}: {fund.kennung} ({fund.stufe}), "
            f"korrigiert: {fund.korrektur}; in {', '.join(fund.orte)}\n"
        )
    if (rest := len(eigene) - HOECHSTENS_IM_LOG) > 0:
        sys.stderr.write(f"  und {rest} weitere; alle stehen in der Zusammenfassung des Laufs.\n")
    return 1


def main(argumente: Sequence[str] | None = None, heute: date | None = None) -> int:
    parser = argparse.ArgumentParser(prog="schwachstellen.py")
    befehle = parser.add_subparsers(dest="befehl", required=True)
    bilder = befehle.add_parser("bilder")
    bilder.add_argument("--compose", type=Path, required=True)
    bilder.add_argument("--env", type=Path, help="bilder.env mit den eigenen Images")
    bilder.add_argument("--main", type=Path, help="docker-compose.yml von main")
    for modus in ("vor-release", "woechentlich"):
        auswertung = befehle.add_parser(modus)
        auswertung.add_argument("--berichte", type=Path, required=True)
        auswertung.add_argument("--ausnahmen", type=Path, required=True)
    args = parser.parse_args(argumente)
    try:
        if args.befehl == "bilder":
            eigene = eigene_images(args.env.read_text(encoding="utf-8")) if args.env else []
            fremde = fremde_images(args.compose.read_text(encoding="utf-8"))
            main = fremde_images(args.main.read_text(encoding="utf-8")) if args.main else None
            for art, images in (
                ("eigen", nach_bereich(eigene, None)),
                ("fremd", nach_bereich(fremde, main)),
            ):
                sys.stdout.write("".join(f"{art}\t{b}\t{n}\t{i}\n" for b, n, i in images))
            return 0
        heute = heute or datetime.now(UTC).date()
        return _werte_aus(args.befehl, args.berichte, args.ausnahmen, heute)
    except PruefungError as fehler:
        sys.stderr.write(f"Prüfung auf Schwachstellen: {fehler}\n")
        return 2


if __name__ == "__main__":
    sys.exit(main())
