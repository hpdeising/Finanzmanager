# SPDX-License-Identifier: AGPL-3.0-or-later
"""Wer in einer Transaktion handelt (Fachkonzept 4.4, 4.5, E-55).

Die Anwendung setzt den Benutzer zu Beginn jeder Transaktion mit ``SET LOCAL``. Daraus füllt
die Datenbank ``buchung.erfasst_von`` und das Audit-Log; ohne ihn lehnen die Trigger des
Audit-Logs eine Änderung durch die Laufzeitrolle ab.
"""

import uuid
from typing import Final

from sqlalchemy import func, select
from sqlalchemy.orm import Session

BENUTZER_EINSTELLUNG: Final = "finanzmanager.benutzer"


def handle_als(session: Session, benutzer_id: uuid.UUID) -> None:
    """Benutzer für den Rest der Transaktion setzen (``set_config(…, true)``)."""
    session.execute(select(func.set_config(BENUTZER_EINSTELLUNG, str(benutzer_id), True)))
