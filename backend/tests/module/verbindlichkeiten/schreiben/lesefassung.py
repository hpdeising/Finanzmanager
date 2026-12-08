# SPDX-License-Identifier: AGPL-3.0-or-later
"""Lesefassungen der Vorlagen für das Review: Text jeder Word-Vorlage als ``.txt`` daneben.

Maßgeblich ist die Word-Datei; ein Test prüft, dass die Lesefassung zu ihr passt. Nach einer
Änderung in Word neu schreiben mit::

    uv run python -m tests.module.verbindlichkeiten.schreiben.lesefassung
"""

from pathlib import Path

from docx import Document

from app.kern.dokumente import VORLAGEN_VERZEICHNIS

ORDNER = VORLAGEN_VERZEICHNIS / "verbindlichkeiten"
KOPF = (
    "# SPDX-License-Identifier: AGPL-3.0-or-later\n"
    "# Lesefassung von {name} für das Review; maßgeblich ist die Word-Datei.\n"
    "# Neu schreiben: uv run python -m tests.module.verbindlichkeiten.schreiben.lesefassung\n"
)


def text(vorlage: Path) -> str:
    """Absätze der Vorlage, je Zeile einer; ein Seitenumbruch erscheint als ``----``."""
    zeilen: list[str] = []
    for absatz in Document(str(vorlage)).paragraphs:
        if 'w:type="page"' in absatz._p.xml:  # pyright: ignore[reportPrivateUsage]
            zeilen.append("----")
        zeilen.append(absatz.text)
    return "\n".join(zeilen) + "\n"


def lesefassung(vorlage: Path) -> str:
    return KOPF.format(name=vorlage.name) + "\n" + text(vorlage)


def main() -> None:
    for vorlage in sorted(ORDNER.glob("*.docx")):
        vorlage.with_suffix(".txt").write_text(lesefassung(vorlage), encoding="utf-8")


if __name__ == "__main__":
    main()
