# SPDX-License-Identifier: AGPL-3.0-or-later
"""Bausteine der Modelle, die der Kern in jedem Abschnitt erkennt (Fachkonzept Kap. 8, E-63).

Ein Dokument im Paket verweist auf eine Datei im Archiv. Die Modelle der Module erben den
Verweis von ``Archivdatei``; so findet der Kern jeden Verweis in jedem Abschnitt, ohne den
Abschnitt zu kennen, und prüft vor dem ersten Schreiben: Verweis ohne Datei, Datei ohne
Verweis und SHA-256.
"""

from typing import Annotated, Final

from pydantic import BaseModel, ConfigDict, StringConstraints

DATEI_MUSTER: Final = r"^dokumente/[^/]{1,255}$"
SHA256_MUSTER: Final = r"^[0-9a-f]{64}$"


class Archivdatei(BaseModel):
    """Verweis auf eine Datei unter ``dokumente/`` im Archiv, mit SHA-256 ihres Inhalts."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    datei: Annotated[str, StringConstraints(pattern=DATEI_MUSTER)]
    sha256: Annotated[str, StringConstraints(pattern=SHA256_MUSTER)]
