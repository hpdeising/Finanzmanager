# SPDX-License-Identifier: AGPL-3.0-or-later
"""Mehrere eigene Namen von Hand (E-80, Fachkonzept 4.5, 8).

Revision ID: 0060
Revises: 0059
Create Date: 2026-12-28

Der eindeutige Index auf ``eigener_name`` erlaubte je Person nur einen Namen mit der Herkunft
``hand``; er entfällt. Wie viele es höchstens sind, prüft das Programm. Vorhandene Namen bleiben,
wie sie sind.

Rückweg: Er bricht ab, solange eine Person mehrere Namen angegeben hat. Welcher bleibt, kann nur
sie selbst sagen.
"""

import sqlalchemy as sa
from alembic import op

revision: str = "0060"
down_revision: str | tuple[str, ...] | None = "0059"
branch_labels: str | tuple[str, ...] | None = None
depends_on: str | tuple[str, ...] | None = None

INDEX = "uq_eigener_name_von_hand"


def upgrade() -> None:
    op.drop_index(INDEX, "eigener_name")


def downgrade() -> None:
    op.execute("LOCK TABLE public.eigener_name IN ACCESS EXCLUSIVE MODE")
    op.execute(
        "DO $$ BEGIN"
        " IF EXISTS (SELECT 1 FROM public.eigener_name WHERE herkunft = 'hand'"
        " GROUP BY eigentuemer_id HAVING count(*) > 1) THEN"
        " RAISE EXCEPTION USING"
        " MESSAGE = 'Rückweg von 0060 ist nicht möglich, solange eine Person mehrere eigene Namen"
        " angegeben hat; abgebrochen.',"
        " ERRCODE = 'object_not_in_prerequisite_state';"
        " END IF;"
        " END $$"
    )
    op.create_index(
        INDEX,
        "eigener_name",
        ["eigentuemer_id"],
        unique=True,
        postgresql_where=sa.text("herkunft = 'hand'"),
    )
