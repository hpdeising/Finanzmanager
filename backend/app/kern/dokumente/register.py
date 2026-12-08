# SPDX-License-Identifier: AGPL-3.0-or-later
"""Anmeldung von Vorlagen beim Kern (CLAUDE.md, Modulgrenzen; Fachkonzept Kap. 9).

Ein Modul meldet seine Vorlagen an; die Dateien liegen unter ``vorlagen/<modul>/``. Der Kern
kennt keine Fachlogik: Welche Daten in eine Vorlage gehören, bestimmt das Modul.
"""

import re
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import Final

VORLAGEN_VERZEICHNIS: Final = Path(__file__).resolve().parents[4] / "vorlagen"
KENNUNG: Final = re.compile(r"[a-z_]+\.[a-z0-9_]+")


@dataclass(frozen=True, slots=True)
class Vorlage:
    """Eine Word-Vorlage: ``kennung`` ist ``<modul>.<name>`` (E-17), ``datei`` relativ zu
    ``vorlagen/``, im Ordner des Moduls."""

    kennung: str
    titel: str
    datei: str

    def __post_init__(self) -> None:
        if KENNUNG.fullmatch(self.kennung) is None:
            msg = "Kennung muss die Form <modul>.<name> haben (Kleinbuchstaben, Ziffern, _)."
            raise ValueError(msg)
        modul = self.kennung.split(".", 1)[0]
        teile = PurePosixPath(self.datei).parts
        if (
            PurePosixPath(self.datei).is_absolute()
            or len(teile) != 2
            or teile[0] != modul
            or not teile[1].endswith(".docx")
        ):
            msg = "Datei muss als <modul>/<name>.docx im Ordner des Moduls liegen."
            raise ValueError(msg)

    def pfad(self, verzeichnis: Path = VORLAGEN_VERZEICHNIS) -> Path:
        """Pfad der Vorlage unter ``verzeichnis``."""
        return verzeichnis.joinpath(*PurePosixPath(self.datei).parts)


class Vorlagenregister:
    """Angemeldete Vorlagen; dieselbe Anmeldung zweimal ist harmlos."""

    def __init__(self) -> None:
        self._vorlagen: dict[str, Vorlage] = {}

    def melde_an(self, vorlage: Vorlage) -> None:
        vorhanden = self._vorlagen.get(vorlage.kennung)
        if vorhanden is not None and vorhanden != vorlage:
            msg = f"Eine andere Vorlage ist unter {vorlage.kennung} schon angemeldet."
            raise ValueError(msg)
        self._vorlagen[vorlage.kennung] = vorlage

    def vorlage(self, kennung: str) -> Vorlage:
        try:
            return self._vorlagen[kennung]
        except KeyError:
            msg = f"Keine Vorlage {kennung} angemeldet."
            raise LookupError(msg) from None

    def vorlagen(self) -> tuple[Vorlage, ...]:
        return tuple(sorted(self._vorlagen.values(), key=lambda v: v.kennung))


REGISTER: Final = Vorlagenregister()
