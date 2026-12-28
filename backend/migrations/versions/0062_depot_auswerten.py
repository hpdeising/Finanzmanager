# SPDX-License-Identifier: AGPL-3.0-or-later
"""Ziel und Grenze je Depot (M9i).

Revision: 0062
Vorgänger: 0061

Umsetzung von Fachkonzept Kap. 4.5 und 5.7 und E-82.

- depot: Ausschüttungen im Monat, die sich die Person vornimmt, und ein Anteil in Prozent, ab dem
  sie es wissen will. Beide fehlen, bis sie jemand festlegt.

Rückweg: Er bricht ab, solange ein Depot ein Ziel oder eine Grenze hat.
"""

import sqlalchemy as sa
from alembic import op

revision: str = "0062"
down_revision: str | tuple[str, ...] | None = "0061"
branch_labels: str | tuple[str, ...] | None = None
depends_on: str | tuple[str, ...] | None = None

APP = "finanzmanager_app"


def upgrade() -> None:
    op.add_column("depot", sa.Column("ziel_monat", sa.Numeric(19, 4), nullable=True))
    op.add_column("depot", sa.Column("anteil_grenze", sa.Numeric(5, 2), nullable=True))
    op.create_check_constraint(op.f("ck_depot_ziel_monat"), "depot", "ziel_monat > 0")
    op.create_check_constraint(
        op.f("ck_depot_anteil_grenze"), "depot", "anteil_grenze > 0 AND anteil_grenze < 100"
    )
    op.execute(f"GRANT UPDATE (ziel_monat, anteil_grenze) ON public.depot TO {APP}")


def downgrade() -> None:
    op.execute("LOCK TABLE public.depot IN ACCESS EXCLUSIVE MODE")
    op.execute(
        "DO $$ BEGIN"
        " IF EXISTS (SELECT 1 FROM public.depot"
        " WHERE num_nonnulls(ziel_monat, anteil_grenze) > 0) THEN"
        " RAISE EXCEPTION USING"
        " MESSAGE = 'Rückweg von 0062 ist nicht möglich, solange ein Depot ein Ziel oder eine"
        " Grenze hat; abgebrochen.',"
        " ERRCODE = 'object_not_in_prerequisite_state';"
        " END IF;"
        " END $$"
    )
    op.drop_column("depot", "anteil_grenze")
    op.drop_column("depot", "ziel_monat")
