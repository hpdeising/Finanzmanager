# SPDX-License-Identifier: AGPL-3.0-or-later
"""Lesefassungen der Vorlagen F-01 und F-02 für das Review, wie bei V-01 bis V-06.

Maßgeblich ist die Word-Datei. Nach einer Änderung in Word neu schreiben mit::

    uv run python -m tests.module.forderungen.lesefassung
"""

from pathlib import Path

from app.kern.dokumente import VORLAGEN_VERZEICHNIS
from tests.module.verbindlichkeiten.schreiben.lesefassung import text

ORDNER = VORLAGEN_VERZEICHNIS / "forderungen"
KOPF = (
    "# SPDX-License-Identifier: AGPL-3.0-or-later\n"
    "# Lesefassung von {name} für das Review; maßgeblich ist die Word-Datei.\n"
    "# Neu schreiben: uv run python -m tests.module.forderungen.lesefassung\n"
)


def lesefassung(vorlage: Path) -> str:
    return KOPF.format(name=vorlage.name) + "\n" + text(vorlage)


def main() -> None:
    for vorlage in sorted(ORDNER.glob("*.docx")):
        vorlage.with_suffix(".txt").write_text(lesefassung(vorlage), encoding="utf-8")


if __name__ == "__main__":
    main()
