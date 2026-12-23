# SPDX-License-Identifier: AGPL-3.0-or-later
"""Lizenzhinweise der Python-Pakete, die der Server zur Laufzeit nutzt (Fachkonzept 11.3).

Ausgangspunkt sind die Abhängigkeiten des Pakets ``finanzmanager`` samt der installierten
Extras (im Image ``c``, E-48), rekursiv; Entwicklungswerkzeuge gehören nicht dazu. Ob die
Lizenzen erlaubt sind, prüft ``tests/test_lizenzen.py``; hier werden sie nur angezeigt.

Den Lizenztext liefert das Paket in seinen Metadaten. Was dort fehlt, ergänzt
``backend/lizenzen/<paket>/`` (Herkunft in der ``HERKUNFT.md`` daneben): den ganzen Text, wenn das
Paket keinen mitbringt, oder die Texte eingebauter nativer Bibliotheken. Dieselben Hinweise
schreibt ``lizenzdatei.py`` beim Bau des Images in ``THIRD-PARTY-LICENSES``. In den Ergänzungen
steht ``{{RELEASE}}`` für die Adresse des Releases der laufenden Fassung, an dem die Quelltexte der
Bibliotheken unter LGPL hängen.
"""

import re
from dataclasses import dataclass
from importlib.metadata import Distribution, PackageNotFoundError, distribution
from pathlib import Path
from typing import Final

WURZEL: Final = "finanzmanager"
ERGAENZUNGEN: Final = Path(__file__).resolve().parents[3] / "lizenzen"
"""Lizenztexte, die ein Paket nicht mitliefert, je Paket ein Ordner (normierter Name).

Sie kommen nach den Texten aus den Metadaten, etwa die der Rust-Crates in ``rpds-py``,
``pydantic-core`` und ``cryptography``.
"""
HERKUNFT: Final = "HERKUNFT.md"
GEMEINSAM: Final = ERGAENZUNGEN / "_gemeinsam"
"""Texte, die mehrere Pakete brauchen; ein Paketname kann nicht mit ``_`` beginnen."""
VERWEIS: Final = ".verweis"
RELEASE: Final = "{{RELEASE}}"
RELEASES: Final = "https://github.com/hpdeising/Finanzmanager/releases/tag"
_ANFORDERUNG = re.compile(r"^\s*([A-Za-z0-9][A-Za-z0-9._-]*)\s*(?:\[([^\]]*)\])?")
_EXTRA = re.compile(r"""extra\s*==\s*["']([^"']+)["']""")
_LIZENZDATEI = re.compile(r"(licen[cs]e|copying|notice)", re.IGNORECASE)


@dataclass(frozen=True, slots=True)
class Lizenzhinweis:
    name: str
    version: str
    lizenz: str
    text: str


def _normiert(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).lower()


def _lizenz(dist: Distribution) -> str:
    metadaten = dist.metadata
    if ausdruck := metadaten.get("License-Expression"):
        return str(ausdruck)
    klassen = [
        str(k).split(" :: ")[-1]
        for k in metadaten.get_all("Classifier", [])
        if str(k).startswith("License ::")
    ]
    if klassen:
        return "; ".join(klassen)
    freitext = str(metadaten.get("License") or "").strip()
    return freitext.splitlines()[0] if freitext else "keine Angabe"


def _text(dist: Distribution) -> str:
    texte: list[str] = []
    for datei in dist.files or []:
        if _LIZENZDATEI.search(datei.name) and ".dist-info" in str(datei):
            try:
                texte.append(datei.read_text(encoding="utf-8"))
            except (OSError, UnicodeDecodeError):
                continue
    texte.extend(_ergaenzung(str(dist.metadata["Name"])))
    return "\n\n".join(texte)


def _ergaenzung(name: str) -> list[str]:
    ordner = ERGAENZUNGEN / _normiert(name)
    if not ordner.is_dir():
        return []
    return [
        _inhalt(pfad).replace(RELEASE, f"{RELEASES}/v{distribution(WURZEL).version}")
        for pfad in sorted(ordner.iterdir())
        if pfad.is_file() and pfad.name != HERKUNFT
    ]


def _inhalt(pfad: Path) -> str:
    """Text einer Ergänzung; eine Datei ``*.verweis`` nennt eine Datei unter ``_gemeinsam/``.

    So liegt ein Text, den mehrere Pakete brauchen (etwa der Hinweis der Rust-Standardbibliothek
    einer Fassung), nur einmal im Repository und erscheint trotzdem bei jedem Paket vollständig.
    """
    if pfad.suffix != VERWEIS:
        return pfad.read_text(encoding="utf-8")
    ziel = (ERGAENZUNGEN / pfad.read_text(encoding="utf-8").strip()).resolve()
    if ziel.parent != GEMEINSAM.resolve():
        raise ValueError(f"Verweis zeigt nicht nach {GEMEINSAM.name}/: {pfad.name}")
    return ziel.read_text(encoding="utf-8")


def _abhaengigkeiten(dist: Distribution, extras: set[str]) -> list[tuple[str, set[str]]]:
    gefunden: list[tuple[str, set[str]]] = []
    for anforderung in dist.requires or []:
        teil, _, marker = anforderung.partition(";")
        extra = _EXTRA.search(marker)
        if extra is not None and extra.group(1) not in extras:
            continue
        treffer = _ANFORDERUNG.match(teil)
        if treffer is None:
            continue
        unter = {e.strip() for e in (treffer.group(2) or "").split(",") if e.strip()}
        gefunden.append((treffer.group(1), unter))
    return gefunden


def lizenzhinweise() -> list[Lizenzhinweis]:
    """Laufzeit-Abhängigkeiten des Servers mit Lizenz und Lizenztext, nach Namen sortiert.

    Pakete, deren Bedingung auf dieser Plattform nicht zutrifft, sind nicht installiert und
    fehlen deshalb.
    """
    try:
        wurzel = distribution(WURZEL)
    except PackageNotFoundError:
        return []
    besucht: dict[str, Lizenzhinweis] = {}
    # Welche Extras angefordert wurden, steht nirgends; ein Extra zählt, wenn seine Pakete
    # installiert sind. Fehlende überspringt die Schleife unten.
    extras = {str(e) for e in wurzel.metadata.get_all("Provides-Extra") or []}
    offen = _abhaengigkeiten(wurzel, extras)
    while offen:
        name, extras = offen.pop()
        try:
            dist = distribution(name)
        except PackageNotFoundError:
            continue
        schluessel = _normiert(dist.metadata["Name"])
        neu = schluessel not in besucht
        if neu:
            besucht[schluessel] = Lizenzhinweis(
                name=str(dist.metadata["Name"]),
                version=dist.version,
                lizenz=_lizenz(dist),
                text=_text(dist),
            )
        if neu or extras:
            offen.extend(_abhaengigkeiten(dist, extras))
    return sorted(besucht.values(), key=lambda h: h.name.lower())
