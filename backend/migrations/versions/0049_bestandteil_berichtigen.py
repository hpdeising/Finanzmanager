# SPDX-License-Identifier: AGPL-3.0-or-later
"""Bestandteil berichtigen: Recht auf den Ursprungsbetrag.

Revision: 0049
Vorgänger: 0048

Umsetzung von Fachkonzept Kap. 4.1 und 4.5. Wer einen falsch erfassten Bestandteil berichtigt,
storniert die Buchung seines Betrags und bucht neu; der Ursprungsbetrag am Bestandteil folgt der
neuen Buchung. Den alten Betrag zeigt die stornierte Buchung; das Audit-Log nennt nur, welche
Felder sich geändert haben. Buchungen und Postings bleiben unveränderlich.

Rückweg: nimmt nur das Recht zurück; Daten ändert er nicht.
"""

from alembic import op

revision: str = "0049"
down_revision: str | tuple[str, ...] | None = "0048"
branch_labels: str | tuple[str, ...] | None = None
depends_on: str | tuple[str, ...] | None = None

APP = "finanzmanager_app"


def upgrade() -> None:
    op.execute(f"GRANT UPDATE (ursprungsbetrag) ON public.bestandteil TO {APP}")


def downgrade() -> None:
    op.execute(f"REVOKE UPDATE (ursprungsbetrag) ON public.bestandteil FROM {APP}")
