# SPDX-License-Identifier: AGPL-3.0-or-later
"""Eine nicht vertrauenswürdige Datei in einem eigenen Prozess lesen (Fachkonzept 11.1; E-67,
E-79).

Das Skript läuft ohne Umgebungsvariablen und Schlüssel des Backends, bekommt nur die Bytes der
Datei und setzt sich seine Grenzen selbst, bevor es sie ansieht. Was es an Fehlern ausgibt, wird
verworfen.
"""

import subprocess
import sys
import threading
from collections.abc import Sequence
from enum import Enum, auto
from pathlib import Path


class Abbruch(Enum):
    ZEIT = auto()
    SPEICHER = auto()
    AUSGABE = auto()
    """Mehr Ausgabe als erlaubt."""


class LeseprozessError(Exception):
    """Der Prozess hat eine Grenze erreicht."""

    def __init__(self, abbruch: Abbruch) -> None:
        super().__init__(abbruch.name)
        self.abbruch = abbruch


def lies_im_prozess(
    skript: Path,
    daten: bytes,
    *,
    argumente: Sequence[int],
    sekunden: int,
    ausgabe_hoechstens: int,
) -> bytes:
    """Skript starten, mit ``daten`` füttern und seine Ausgabe lesen.

    Raises:
        LeseprozessError: wenn der Prozess zu lange braucht, zu viel schreibt oder abbricht.
    """
    # -I: Der Prozess beachtet weder PYTHON*-Variablen noch das Arbeitsverzeichnis.
    prozess = subprocess.Popen(  # noqa: S603 - fester Aufruf, keine Eingabe der Person
        [sys.executable, "-I", str(skript), *map(str, argumente)],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        env={},
        cwd="/",
        close_fds=True,
    )
    abgelaufen = threading.Event()

    def brich_ab() -> None:
        abgelaufen.set()
        prozess.kill()

    wecker = threading.Timer(sekunden, brich_ab)
    wecker.start()
    assert prozess.stdin is not None  # noqa: S101 - PIPE
    assert prozess.stdout is not None  # noqa: S101 - PIPE
    try:
        # Der Prozess liest erst alles und schreibt dann; beides blockiert sich nicht.
        try:
            prozess.stdin.write(daten)
            prozess.stdin.close()
        except BrokenPipeError:
            pass
        ausgabe = prozess.stdout.read(ausgabe_hoechstens + 1)
        if len(ausgabe) > ausgabe_hoechstens:
            raise LeseprozessError(Abbruch.AUSGABE)
        code = prozess.wait()
    finally:
        wecker.cancel()
        prozess.kill()
        prozess.wait()
        prozess.stdout.close()
    if abgelaufen.is_set():
        raise LeseprozessError(Abbruch.ZEIT)
    if code != 0:
        # SIGXCPU: Rechenzeit aufgebraucht; sonst meist Speicher, den Python nicht mehr melden kann.
        raise LeseprozessError(Abbruch.ZEIT if code in {-24, -9} else Abbruch.SPEICHER)
    return ausgabe
