# SPDX-License-Identifier: AGPL-3.0-or-later
"""Quellarchive für das Release: Fassungen vergleichen, laden, prüfen (Fachkonzept 11.3).

Aufruf durch ``quellarchive.sh``. Die Liste steht in ``quellarchive.toml``, was im Image steckt,
nennt das Image selbst. Jede Abweichung bricht ab, bevor etwas geladen wird. Was die Lizenzen
verlangen, entscheidet dieses Skript nicht: Es besteht nur darauf, dass jede Bibliothek unter LGPL
oder GPL ohne andere Wahl in der Liste steht.
"""

import argparse
import hashlib
import json
import re
import subprocess
import sys
import tomllib
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from pathlib import Path

LISTE = Path(__file__).with_name("quellarchive.toml")
GPL = re.compile(r"GPL|General Public License")

Teil = tuple[str, str]
"""Python-Paket und native Bibliothek darin; leer, wenn das Paket selbst gemeint ist."""


class QuellarchivError(Exception):
    """Ein Archiv passt nicht zum Image oder ließ sich nicht laden."""


@dataclass(frozen=True, slots=True)
class Archiv:
    datei: str
    paket: str
    fassung: str
    sha256: str
    quellen: tuple[str, ...]
    bibliothek: str = ""

    @property
    def teil(self) -> Teil:
        return self.paket, self.bibliothek


@dataclass(frozen=True, slots=True)
class Enthalten:
    """Ein Paket oder eine eingebaute Bibliothek im Image."""

    teil: Teil
    fassung: str
    lizenz: str


def normal(name: str) -> str:
    """Paketname nach PEP 503."""
    return re.sub(r"[-_.]+", "-", name).lower()


def lies_liste(pfad: Path = LISTE) -> list[Archiv]:
    eintraege = tomllib.loads(pfad.read_text(encoding="utf-8"))["archiv"]
    return [Archiv(**{**e, "quellen": tuple(e["quellen"])}) for e in eintraege]


def lies_image(nativ: Path, pakete: Path) -> list[Enthalten]:
    """Angaben des Images: ``stueckliste_nativ.py`` und die Pakete der Seite „Lizenzen“."""
    gefunden = [
        Enthalten((normal(name), ""), fassung, lizenz)
        for name, fassung, lizenz in json.loads(pakete.read_text(encoding="utf-8"))
    ]
    for eintrag in json.loads(nativ.read_text(encoding="utf-8")):
        baustein = eintrag["baustein"]
        gefunden.append(
            Enthalten(
                (eintrag["paket"], baustein["name"]),
                str(baustein.get("version", "")),
                lizenz_aus(baustein.get("licenses", [])),
            )
        )
    return gefunden


def lizenz_aus(angaben: list[dict[str, object]]) -> str:
    """Lizenzangabe eines Bausteins (CycloneDX) als ein Ausdruck."""
    teile: list[str] = []
    for angabe in angaben:
        if "expression" in angabe:
            teile.append(str(angabe["expression"]))
        elif isinstance(lizenz := angabe.get("license"), dict):
            teile.append(str(lizenz.get("id") or lizenz.get("name") or ""))
    return " AND ".join(teile)


def braucht_quelltext(lizenz: str) -> bool:
    """LGPL oder GPL, ohne dass eine andere Lizenz zur Wahl steht (``MIT OR LGPL-2.1``)."""
    if "(" in lizenz or " AND " in lizenz:
        # Zusammengesetzt: lieber einmal zu viel nachfragen als eine Pflicht übersehen.
        return GPL.search(lizenz) is not None
    return all(GPL.search(wahl) for wahl in lizenz.split(" OR "))


def pruefe_fassungen(archive: Iterable[Archiv], image: Iterable[Enthalten]) -> None:
    """Jedes Archiv in der Fassung des Images, und jede Bibliothek unter LGPL oder GPL dabei."""
    enthalten = list(image)
    fassungen: dict[Teil, set[str]] = {}
    for eintrag in enthalten:
        fassungen.setdefault(eintrag.teil, set()).add(eintrag.fassung)
    fehler: list[str] = []
    gelistet: set[Teil] = set()
    for archiv in archive:
        gelistet.add(archiv.teil)
        name = " in ".join(filter(None, (archiv.bibliothek, archiv.paket)))
        im_image = fassungen.get(archiv.teil)
        if im_image is None:
            fehler.append(f"{archiv.datei}: {name} steckt nicht im Image")
        elif im_image != {archiv.fassung}:
            fehler.append(
                f"{archiv.datei}: Liste {archiv.fassung}, im Image {', '.join(sorted(im_image))}"
            )
    fehler += [
        f"{' in '.join(filter(None, (e.teil[1], e.teil[0])))} {e.fassung} ({e.lizenz}): kein Archiv"
        for e in enthalten
        if e.teil not in gelistet and braucht_quelltext(e.lizenz)
    ]
    if fehler:
        raise QuellarchivError(
            f"Quellarchive passen nicht zum Image: {'; '.join(fehler)}."
            " .github/skripte/quellarchive.toml anpassen (Fachkonzept 11.3)."
        )


def mit_curl(url: str, ziel: Path) -> bool:
    befehl = ["curl", "--fail", "--silent", "--show-error", "--location", "--proto", "=https"]
    befehl += ["--retry", "4", "--retry-all-errors", "--connect-timeout", "20", "--max-time", "300"]
    ergebnis = subprocess.run(  # noqa: S603 - feste Adressen aus quellarchive.toml
        [*befehl, "--output", str(ziel), url],
        check=False,
    )
    return ergebnis.returncode == 0


def lade(archiv: Archiv, ziel: Path, hole: Callable[[str, Path], bool] = mit_curl) -> str:
    """Archiv nach ``ziel`` laden; gibt die Quelle zurück. Ohne passende Prüfsumme bleibt nichts."""
    teilstueck = ziel / f".{archiv.datei}.teil"
    try:
        for url in archiv.quellen:
            teilstueck.unlink(missing_ok=True)
            if not hole(url, teilstueck):
                sys.stderr.write(f"{archiv.datei}: nicht geladen von {url}\n")
                continue
            summe = hashlib.sha256(teilstueck.read_bytes()).hexdigest()
            if summe == archiv.sha256:
                teilstueck.replace(ziel / archiv.datei)
                return url
            sys.stderr.write(f"{archiv.datei}: falsche Prüfsumme {summe} von {url}\n")
    finally:
        teilstueck.unlink(missing_ok=True)
    raise QuellarchivError(
        f"{archiv.datei}: keine Quelle liefert das Archiv mit der Prüfsumme {archiv.sha256}."
    )


def main() -> None:
    parser = argparse.ArgumentParser(description="Quellarchive für das Release laden und prüfen.")
    parser.add_argument("--nativ", type=Path, required=True)
    parser.add_argument("--pakete", type=Path, required=True)
    parser.add_argument("--ziel", type=Path, required=True)
    args = parser.parse_args()
    try:
        archive = lies_liste()
        pruefe_fassungen(archive, lies_image(args.nativ, args.pakete))
        args.ziel.mkdir(parents=True, exist_ok=True)
        for archiv in archive:
            quelle = lade(archiv, args.ziel)
            sys.stdout.write(f"{archiv.sha256}  {archiv.datei}  ({quelle})\n")
    except QuellarchivError as fehler:
        sys.exit(str(fehler))
    sys.stdout.write(f"{len(archive)} Quellarchive geladen und geprüft.\n")


if __name__ == "__main__":
    main()
