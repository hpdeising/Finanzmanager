# SPDX-License-Identifier: AGPL-3.0-or-later
"""Was ein Modul löscht, wenn eine Person aus dem Haushalt entfernt wird (Fachkonzept E-52, E-66).

Die Zeile der Person bleibt, deshalb löscht keine Kaskade mit. Was nur ihr gehört und mit ihr
verschwinden soll, etwa der Verlauf ihrer Chats, meldet das Modul hier an, beim Import wie seine
Router und Texte; der Kern importiert dafür kein Modul. Es läuft in der Transaktion des
Entfernens, bevor der Schlüsselwechsel beginnt.
"""

import uuid
from collections.abc import Callable
from typing import Final

from sqlalchemy.orm import Session

Loescher = Callable[[Session, uuid.UUID], None]


class Entfernregister:
    """Angemeldete Löscher je Kennung; dieselbe Anmeldung zweimal ist harmlos."""

    def __init__(self) -> None:
        self._loescher: dict[str, Loescher] = {}

    def melde_an(self, kennung: str, loescher: Loescher) -> None:
        if self._loescher.setdefault(kennung, loescher) is not loescher:
            msg = f"{kennung} ist schon anders angemeldet."
            raise ValueError(msg)

    def loesche(self, session: Session, benutzer_id: uuid.UUID) -> None:
        """Alles Angemeldete für die Person ``benutzer_id`` löschen, ohne Commit."""
        for kennung in sorted(self._loescher):
            self._loescher[kennung](session, benutzer_id)


# Das Register des laufenden Prozesses; Module melden sich beim Import an.
REGISTER: Final = Entfernregister()
