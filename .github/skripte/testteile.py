# SPDX-License-Identifier: AGPL-3.0-or-later
"""Testdateien eines Teils der Backend-Tests ausgeben, eine je Zeile.

Aufruf in der CI: ``testteile.py <teil>``. Die Aufteilung steht in ``testteile.toml``. Bevor etwas
ausgegeben wird, prüft das Skript alle Teile: Jede Testdatei gehört zu genau einem, und jedes
Muster passt auf mindestens eine Datei. Sonst bricht es ab, damit kein Test unbemerkt wegfällt.
"""

import sys
import tomllib
from collections.abc import Mapping, Sequence
from fnmatch import fnmatchcase
from pathlib import Path

LISTE = Path(__file__).with_name("testteile.toml")
BACKEND = Path(__file__).resolve().parents[2] / "backend"
DATEINAMEN = ("test_*.py", "*_test.py")
"""Vorgabe von pytest für ``python_files``."""


class TeileError(Exception):
    """Die Aufteilung passt nicht zu den Testdateien."""


def verteile(backend: Path, muster: Mapping[str, Sequence[str]]) -> dict[str, list[str]]:
    """Testdateien je Teil, relativ zu ``backend``."""
    dateien = sorted(
        {
            datei.relative_to(backend).as_posix()
            for name in DATEINAMEN
            for datei in (backend / "tests").rglob(name)
        }
    )
    teile: dict[str, list[str]] = {teil: [] for teil in muster}
    fehler: list[str] = []
    for datei in dateien:
        treffer = [t for t, liste in muster.items() if any(fnmatchcase(datei, m) for m in liste)]
        if len(treffer) == 1:
            teile[treffer[0]].append(datei)
        elif treffer:
            fehler.append(f"{datei}: in Teil {', '.join(treffer)}")
        else:
            fehler.append(f"{datei}: in keinem Teil")
    fehler += [
        f"{m}: passt auf keine Testdatei"
        for liste in muster.values()
        for m in liste
        if not any(fnmatchcase(datei, m) for datei in dateien)
    ]
    if fehler:
        raise TeileError("\n".join(fehler))
    return teile


def main(argumente: Sequence[str]) -> int:
    muster: dict[str, list[str]] = tomllib.loads(LISTE.read_text(encoding="utf-8"))["teile"]
    if len(argumente) != 1 or argumente[0] not in muster:
        print(f"Aufruf: testteile.py <{'|'.join(muster)}>", file=sys.stderr)
        return 2
    try:
        teile = verteile(BACKEND, muster)
    except TeileError as fehler:
        print(f"testteile.toml passt nicht zu backend/tests:\n{fehler}", file=sys.stderr)
        return 1
    print("\n".join(teile[argumente[0]]))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
