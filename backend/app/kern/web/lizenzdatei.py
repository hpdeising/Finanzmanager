# SPDX-License-Identifier: AGPL-3.0-or-later
"""``THIRD-PARTY-LICENSES`` für das Backend-Image erzeugen (Fachkonzept 11.3, E-20, E-48).

Beim Bau des Images, nach der Installation der Abhängigkeiten::

    python -m app.kern.web.lizenzdatei ZIEL [--nativ "NAME=DATEI" ...]

Die Datei enthält dieselben Python-Pakete wie die Seite „Lizenzen“, je mit Lizenz und
vollständigem Text samt ``NOTICE``. Dazu kommen native Komponenten, die kein Python-Paket
mitbringt, etwa ``pg_dump`` und seine libpq aus dem PostgreSQL-Image. Für sie gilt der
Hinweistext des Ursprungs, den ``--nativ`` übergibt. Fehlt einem Paket der Lizenztext,
bricht der Bau ab, statt eine unvollständige Datei auszuliefern. Für das Betriebssystem
des Basis-Images gelten dessen eigene Hinweise unter ``/usr/share/doc`` (E-20).
"""

import argparse
import sys
from pathlib import Path
from typing import Final

from app.kern.web.lizenzen import lizenzhinweise

TRENNER: Final = "=" * 78
KOPF: Final = (
    "Lizenzhinweise Dritter im Backend des Finanzmanagers.\n"
    "Automatisch erzeugt beim Bau des Images (backend/app/kern/web/lizenzdatei.py);"
    " nicht von Hand ändern.\n"
    "Das Betriebssystem des Images (Debian) bringt seine Hinweise unter"
    " /usr/share/doc/*/copyright mit."
)


def _abschnitt(titel: str, text: str) -> str:
    return f"\n{TRENNER}\n{titel}\n{TRENNER}\n\n{text.rstrip()}\n"


def _nativ(angabe: str) -> tuple[str, str]:
    name, gleich, pfad = angabe.partition("=")
    if not gleich or not name.strip():
        msg = f"--nativ erwartet NAME=DATEI: {angabe}"
        raise SystemExit(msg)
    datei = Path(pfad)
    if not datei.is_file():
        msg = f"Hinweistext für {name.strip()} fehlt: {datei}"
        raise SystemExit(msg)
    return name.strip(), datei.read_text(encoding="utf-8")


def main(argumente: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m app.kern.web.lizenzdatei")
    parser.add_argument("ziel", type=Path)
    parser.add_argument("--nativ", action="append", default=[], metavar="NAME=DATEI")
    args = parser.parse_args(argumente)
    native = [_nativ(angabe) for angabe in args.nativ]
    hinweise = lizenzhinweise()
    ohne = [f"{h.name} {h.version}" for h in hinweise if not h.text.strip()]
    if ohne:
        msg = (
            f"Lizenztext fehlt: {', '.join(ohne)}. Ergänzung unter backend/lizenzen/<paket>/"
            " anlegen (Fachkonzept 11.3)."
        )
        raise SystemExit(msg)
    teile = [KOPF]
    teile.extend(_abschnitt(f"{h.name} {h.version} ({h.lizenz})", h.text) for h in hinweise)
    teile.extend(_abschnitt(name, text) for name, text in native)
    args.ziel.write_text("\n".join(teile), encoding="utf-8")
    sys.stdout.write(
        f"THIRD-PARTY-LICENSES: {len(hinweise)} Python-Pakete, {len(native)} native Komponenten.\n"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
