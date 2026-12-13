# SPDX-License-Identifier: AGPL-3.0-or-later
"""Startet einen Befehl an einem Pseudo-Terminal und beantwortet Fragen wie ein Mensch.

Für die CI (.github/skripte/update-pruefen.sh): Ein Skript, das unterwegs Docker mit
Standardeingabe aufruft (sichern.sh, docker compose exec), verbraucht vorab eingegebene Zeilen,
und getpass verwirft sie. Deshalb antwortet der Treiber erst, wenn die jeweilige Frage im
Terminal steht. Die Antwort kommt aus einer Datei, nicht von der Befehlszeile.

    python3 terminal.py --antwort "Frage: " datei [--antwort …] -- befehl [argument …]

Der Exit-Code ist der des Befehls; nach 15 Minuten ohne Ende bricht der Treiber ab (Code 124).
Jede Frage wird genau einmal beantwortet, in der angegebenen Reihenfolge.
"""

import argparse
import os
import pty
import select
import sys
import time
from pathlib import Path

FRIST = 900


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--antwort", nargs=2, action="append", default=[], metavar=("FRAGE", "DATEI")
    )
    parser.add_argument("befehl", nargs=argparse.REMAINDER)
    args = parser.parse_args()
    befehl = args.befehl[1:] if args.befehl[:1] == ["--"] else args.befehl
    if not befehl:
        parser.error("Befehl fehlt")
    antworten = [
        (frage.encode(), Path(datei).read_bytes().strip() + b"\n") for frage, datei in args.antwort
    ]

    pid, fd = pty.fork()
    if pid == 0:
        os.execvp(befehl[0], befehl)  # noqa: S606 - Befehl aus dem CI-Skript, ohne Shell
    ausgabe, ende = b"", time.monotonic() + FRIST
    while time.monotonic() < ende:
        if antworten and (stelle := ausgabe.find(antworten[0][0])) >= 0:
            ausgabe = ausgabe[stelle + len(antworten[0][0]) :]
            os.write(fd, antworten.pop(0)[1])
        if select.select([fd], [], [], 1)[0]:
            try:
                teil = os.read(fd, 4096)
            except OSError:
                break
            if not teil:
                break
            # PowerShell fragt unter Unix vor jeder Eingabe die Cursorposition ab (ESC [6n)
            # und wartet auf die Antwort eines Terminals; der Treiber gibt sie wie eines.
            for _ in range(teil.count(b"\x1b[6n")):
                os.write(fd, b"\x1b[1;1R")
            ausgabe += teil
            sys.stdout.buffer.write(teil)
            sys.stdout.flush()
    else:
        os.kill(pid, 9)
        os.waitpid(pid, 0)
        sys.stderr.write(f"\nAbgebrochen nach {FRIST} Sekunden: {befehl[0]}\n")
        return 124
    status = os.waitstatus_to_exitcode(os.waitpid(pid, 0)[1])
    if antworten:
        sys.stderr.write(f"\nNicht gestellt: {antworten[0][0].decode()!r}\n")
    return status


if __name__ == "__main__":
    sys.exit(main())
