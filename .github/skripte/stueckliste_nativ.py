# SPDX-License-Identifier: AGPL-3.0-or-later
"""Native Bibliotheken im Backend-Image, für dessen Stückliste (Fachkonzept 11.3, E-20).

Läuft im Backend-Image selbst, über die Standardeingabe, damit nichts ins Image kommt::

    docker run --rm -i --network none --entrypoint python IMAGE - < stueckliste_nativ.py

Ausgabe ist JSON: je Bibliothek das Python-Paket, das sie mitbringt, und ein Baustein im Format
CycloneDX. Quellen, in dieser Reihenfolge:

- die Stücklisten, die Wheels selbst mitbringen (``*.dist-info/sboms/``, PEP 770),
- die Fassung von rustc in der Bibliothek, für die Rust-Standardbibliothek,
- für Pakete ohne eigene Stückliste ``OHNE_STUECKLISTE``; die Fassung nennt die Bibliothek selbst,
- ``pg_dump``, ``pg_restore`` und ihre libpq aus dem PostgreSQL-Image (E-48).

Enthält ein Paket nativen Code und steht nirgends, was darin steckt, bricht das Skript ab.
"""

import ctypes
import importlib
import json
import re
import subprocess
import sys
from collections.abc import Callable, Iterable
from importlib import metadata
from pathlib import Path
from typing import Any

Baustein = dict[str, Any]

POSTGRESQL = Path("/usr/lib/postgresql/18")
BIBLIOTHEK = re.compile(r"\.so(\.[0-9.]+)?$")
RUSTC = re.compile(rb"rustc version ([0-9]+\.[0-9]+\.[0-9]+)")


def _punkte(modul: str, name: str) -> str:
    return ".".join(str(teil) for teil in getattr(importlib.import_module(modul), name))


def _lxml_kopf(datei: str, makro: str) -> str:
    """Fassung aus den C-Kopfdateien, die lxml zu seinen Bibliotheken mitliefert."""
    pfad = Path(importlib.import_module("lxml").__path__[0]) / "includes" / datei
    treffer = re.search(rf'^#define {makro} "([^"]+)"', pfad.read_text(encoding="utf-8"), re.M)
    if treffer is None:
        sys.exit(f"{pfad} nennt {makro} nicht.")
    return treffer[1]


def _libexslt() -> str:
    return _lxml_kopf("libexslt/exsltconfig.h", "LIBEXSLT_DOTTED_VERSION")


def _libiconv() -> str:
    etree = importlib.import_module("lxml.etree")
    wert = ctypes.c_int.in_dll(ctypes.CDLL(etree.__file__), "_libiconv_version").value
    return f"{wert >> 8}.{wert & 0xFF}"


def _libyaml() -> str:
    return importlib.import_module("yaml._yaml").get_version_string()


# Pakete, die fremde Bibliotheken enthalten, aber keine Stückliste mitbringen: Name, Lizenz laut
# Ursprungsprojekt (E-20) und wie sich die Fassung erfragen lässt. Ein Text statt einer Funktion:
# Das Wheel nennt sie nirgends; sie ist in backend/lizenzen/<paket>/HERKUNFT.md belegt.
OHNE_STUECKLISTE: dict[str, list[tuple[str, str, Callable[[], str] | str]]] = {
    "argon2-cffi-bindings": [("libargon2", "CC0-1.0 OR Apache-2.0", "20190702-27-gf57e61e")],
    "cffi": [("libffi", "MIT", "3.4.6")],
    "lxml": [
        ("libxml2", "MIT", lambda: _punkte("lxml.etree", "LIBXML_VERSION")),
        ("libxslt", "MIT", lambda: _punkte("lxml.etree", "LIBXSLT_VERSION")),
        (
            "libexslt",
            "MIT",
            lambda: _lxml_kopf("libexslt/exsltconfig.h", "LIBEXSLT_DOTTED_VERSION"),
        ),
        ("zlib", "Zlib", lambda: _lxml_kopf("extlibs/zlib.h", "ZLIB_VERSION")),
        ("libiconv", "LGPL-2.1-or-later", _libiconv),
    ],
    "pyyaml": [("libyaml", "MIT", _libyaml)],
}

# Pakete, deren nativer Code nur ihr eigener ist. psycopg-c nutzt die libpq5 von Debian (E-48);
# sie steht unter den Paketen des Basis-Images.
NUR_EIGENER_CODE = frozenset({"markupsafe", "psycopg-c", "sqlalchemy"})


def normal(name: str) -> str:
    """Paketname nach PEP 503."""
    return re.sub(r"[-_.]+", "-", name).lower()


def _generisch(name: str, fassung: str, lizenz: str, quelle: str) -> Baustein:
    return {
        "type": "library",
        "name": name,
        "version": fassung,
        "purl": f"pkg:generic/{name}@{fassung}",
        "licenses": [{"expression": lizenz}],
        "properties": [{"name": "finanzmanager:quelle", "value": quelle}],
    }


def _aus_stueckliste(datei: Path) -> list[Baustein]:
    inhalt = json.loads(datei.read_text(encoding="utf-8"))
    if inhalt.get("bomFormat") != "CycloneDX":
        sys.exit(f"{datei} ist keine Stückliste im Format CycloneDX.")
    bausteine: list[Baustein] = []
    for eintrag in inhalt.get("components", []):
        if str(eintrag.get("purl", "")).startswith("pkg:pypi/"):
            continue  # das Python-Paket selbst; Syft führt es schon
        felder = ("type", "name", "version", "purl", "licenses", "hashes")
        baustein = {feld: eintrag[feld] for feld in felder if eintrag.get(feld)}
        baustein["properties"] = [
            {"name": "finanzmanager:quelle", "value": f"Stückliste im Wheel: {datei.name}"}
        ]
        bausteine.append(baustein)
    return bausteine


def aus_paketen(pakete: Iterable[metadata.Distribution]) -> list[tuple[str, Baustein]]:
    """Bibliotheken je Python-Paket; bricht ab, wenn ein Paket mit nativem Code unbekannt ist."""
    gefunden: list[tuple[str, Baustein]] = []
    unbekannt: list[str] = []
    for paket in pakete:
        name = normal(paket.metadata["Name"])
        dateien = [(str(datei), Path(str(paket.locate_file(datei)))) for datei in paket.files or []]
        native = [pfad for text, pfad in dateien if BIBLIOTHEK.search(text)]
        listen = [pfad for text, pfad in dateien if ".dist-info/sboms/" in text]
        if not native:
            continue
        for liste in sorted(listen):
            gefunden += [(name, baustein) for baustein in _aus_stueckliste(liste)]
        for lib, lizenz, fassung in OHNE_STUECKLISTE.get(name, []):
            if isinstance(fassung, str):
                quelle = f"Fassung laut backend/lizenzen/{name}/HERKUNFT.md"
                gefunden.append((name, _generisch(lib, fassung, lizenz, quelle)))
            else:
                gefunden.append((name, _generisch(lib, fassung(), lizenz, "Angabe der Bibliothek")))
        rustc = {m[1].decode() for pfad in native for m in RUSTC.finditer(pfad.read_bytes())}
        gefunden += [
            (name, _generisch("rust-std", wert, "MIT OR Apache-2.0", "rustc in der Bibliothek"))
            for wert in sorted(rustc)
        ]
        if not listen and name not in OHNE_STUECKLISTE and name not in NUR_EIGENER_CODE:
            unbekannt.append(f"{name} {paket.version}")
    if unbekannt:
        sys.exit(
            f"Nativer Code ohne Angabe, was darin steckt: {', '.join(sorted(unbekannt))}. Eintrag"
            " in .github/skripte/stueckliste_nativ.py ergänzen (Fachkonzept 11.3)."
        )
    return sorted(gefunden, key=lambda g: (g[0], g[1]["name"], g[1].get("version", "")))


def aus_postgresql(ordner: Path) -> list[tuple[str, Baustein]]:
    quelle = "aus dem PostgreSQL-Image (E-48)"
    gefunden: list[tuple[str, Baustein]] = []
    for werkzeug in ("pg_dump", "pg_restore"):
        ausgabe = subprocess.run(  # noqa: S603 - feste Werkzeuge des Images
            [f"/usr/local/bin/{werkzeug}", "--version"], capture_output=True, text=True, check=True
        ).stdout
        treffer = re.search(r"\(PostgreSQL\) ([0-9.]+)", ausgabe)
        if treffer is None:
            sys.exit(f"{werkzeug} nennt keine Fassung: {ausgabe.strip()}")
        gefunden.append(("", _generisch(werkzeug, treffer[1], "PostgreSQL", quelle)))
    nummer = ctypes.CDLL(str(ordner / "lib" / "libpq.so.5")).PQlibVersion()
    fassung = f"{nummer // 10000}.{nummer % 10000}"
    gefunden.append(("", _generisch("libpq", fassung, "PostgreSQL", quelle)))
    return gefunden


if __name__ == "__main__":
    alle = aus_paketen(metadata.distributions()) + aus_postgresql(POSTGRESQL)
    json.dump([{"paket": paket, "baustein": baustein} for paket, baustein in alle], sys.stdout)
