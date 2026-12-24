# SPDX-License-Identifier: AGPL-3.0-or-later
"""Text eines PDF lesen, in einem eigenen Prozess (Fachkonzept 11.1, E-67).

Diese Datei läuft als Skript, nicht als Teil des Backends: ``pdftext`` startet sie ohne
Umgebungsvariablen, gibt ihr die Bytes des Dokuments auf der Standardeingabe und liest je Seite
Text als JSON von der Standardausgabe. Sie importiert nichts aus ``app``.

Bevor sie das Dokument ansieht, setzt sie sich Grenzen, die sie nicht mehr lockern kann: Speicher,
Rechenzeit und keine weiteren Dateien oder Verbindungen (``RLIMIT_NOFILE`` 0). Alles, was
``pypdf`` erst beim Lesen nachladen würde, lädt sie deshalb vorher.
"""

import codecs
import contextlib
import encodings
import encodings.aliases
import importlib
import io
import json
import logging
import pkgutil
import resource
import sys


def lade_alles() -> None:
    import pypdf

    for modul in pkgutil.walk_packages(pypdf.__path__, "pypdf."):
        # Teile für Zusatzpakete, die hier fehlen, braucht das Lesen von Text nicht.
        with contextlib.suppress(ImportError):
            importlib.import_module(modul.name)
    for name in {*encodings.aliases.aliases.values(), "utf_8_sig", "utf_16_be", "utf_16_le"}:
        with contextlib.suppress(LookupError, ImportError):
            codecs.lookup(name)


def begrenze(speicher: int, sekunden: int) -> None:
    resource.setrlimit(resource.RLIMIT_AS, (speicher, speicher))
    resource.setrlimit(resource.RLIMIT_CPU, (sekunden, sekunden))
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    resource.setrlimit(resource.RLIMIT_NOFILE, (0, 0))


def lies(daten: bytes, seiten_hoechstens: int, zeichen_hoechstens: int) -> dict[str, object]:
    from pypdf import PasswordType, PdfReader

    try:
        pdf = PdfReader(io.BytesIO(daten))
        if pdf.is_encrypted and pdf.decrypt("") is PasswordType.NOT_DECRYPTED:
            return {"fehler": "verschluesselt"}
        if len(pdf.pages) > seiten_hoechstens:
            return {"fehler": "seiten"}
        seiten: list[str] = []
        zeichen = 0
        for seite in pdf.pages:
            text = seite.extract_text()
            zeichen += len(text)
            if zeichen > zeichen_hoechstens:
                return {"fehler": "zeichen"}
            seiten.append(text)
    except MemoryError:
        return {"fehler": "speicher"}
    except Exception:  # Ein kaputtes PDF scheitert auf viele Arten.
        return {"fehler": "unlesbar"}
    return {"seiten": seiten}


def main() -> None:
    speicher, sekunden, seiten, zeichen = map(int, sys.argv[1:])
    logging.disable(logging.CRITICAL)
    lade_alles()
    begrenze(speicher, sekunden)
    try:
        ergebnis = lies(sys.stdin.buffer.read(), seiten, zeichen)
        ausgabe = json.dumps(ergebnis)
    except MemoryError:
        ausgabe = '{"fehler": "speicher"}'
    sys.stdout.write(ausgabe)


if __name__ == "__main__":
    main()
