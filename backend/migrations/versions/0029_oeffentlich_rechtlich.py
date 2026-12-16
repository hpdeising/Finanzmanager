# SPDX-License-Identifier: AGPL-3.0-or-later
"""Kennzeichen öffentlich-rechtlich an der Akte (M9b).

Revision: 0029
Vorgänger: 0028

Umsetzung von Fachkonzept Kap. 4.5, 5.4 und 5.5, E-59 und P-26.

- akte.oeffentlich_rechtlich: Die Akte betrifft eine öffentlich-rechtliche Forderung. Für sie
  berechnet das Programm bis zur Klärung von P-26 weder Verjährung noch Fristen aus Kap. 5.4.
  Bestehende und neue Akten tragen das Kennzeichen nicht.

Die Laufzeitrolle darf ``akte`` schon ändern (Migration 0003). Der Trigger des Audit-Logs
(Migration 0019) nennt das geänderte Feld.

Rückweg: Er bricht ab, sobald eine Akte das Kennzeichen trägt; es ginge sonst verloren.
"""

import sqlalchemy as sa
from alembic import op

revision: str = "0029"
down_revision: str | tuple[str, ...] | None = "0028"
branch_labels: str | tuple[str, ...] | None = None
depends_on: str | tuple[str, ...] | None = None


def upgrade() -> None:
    op.add_column(
        "akte",
        sa.Column("oeffentlich_rechtlich", sa.Boolean(), nullable=False, server_default=sa.false()),
    )


def downgrade() -> None:
    op.execute("LOCK TABLE public.akte IN ACCESS EXCLUSIVE MODE")
    op.execute(
        "DO $$ BEGIN"
        " IF EXISTS (SELECT 1 FROM public.akte WHERE oeffentlich_rechtlich) THEN"
        " RAISE EXCEPTION USING"
        " MESSAGE = 'Rückweg von 0029 würde das Kennzeichen öffentlich-rechtlich löschen;"
        " abgebrochen.',"
        " ERRCODE = 'object_not_in_prerequisite_state';"
        " END IF;"
        " END $$"
    )
    op.drop_column("akte", "oeffentlich_rechtlich")
