# SPDX-License-Identifier: AGPL-3.0-or-later
"""Vorläufige Kurse im Depot (M9j).

Revision: 0053
Vorgänger: 0052

Umsetzung von Fachkonzept Kap. 4.5 und 5.7 und E-73.

- kurs.vorlaeufig: Der Kurs der Quelle wurde an dem Tag geholt, für den er gilt, und kann noch
  vom laufenden Handel stammen. Der nächste Abruf fragt den Tag noch einmal ab. Vorhandene Kurse
  gelten als endgültig, weil sich der Tag ihres Abrufs nicht mehr feststellen lässt.

Rechte der Laufzeitrolle (E-19): Sie darf das Kennzeichen ändern.

Rückweg: Er bricht ab, solange ein Kurs vorläufig ist.
"""

import sqlalchemy as sa
from alembic import op

revision: str = "0053"
down_revision: str | tuple[str, ...] | None = "0052"
branch_labels: str | tuple[str, ...] | None = None
depends_on: str | tuple[str, ...] | None = None

APP = "finanzmanager_app"


def upgrade() -> None:
    op.add_column(
        "kurs", sa.Column("vorlaeufig", sa.Boolean(), server_default=sa.false(), nullable=False)
    )
    op.create_check_constraint(
        op.f("ck_kurs_vorlaeufig"),
        "kurs",
        "NOT vorlaeufig OR abgerufen IS NOT NULL OR herkunft IS NOT DISTINCT FROM 'quelle'",
    )
    op.execute(f"GRANT UPDATE (vorlaeufig) ON public.kurs TO {APP}")


def downgrade() -> None:
    op.execute("LOCK TABLE public.kurs IN ACCESS EXCLUSIVE MODE")
    op.execute(
        "DO $$ BEGIN"
        " IF EXISTS (SELECT 1 FROM public.kurs WHERE vorlaeufig) THEN"
        " RAISE EXCEPTION USING"
        " MESSAGE = 'Rückweg von 0053 würde vorläufige Kurse zu endgültigen machen;"
        " abgebrochen.',"
        " ERRCODE = 'object_not_in_prerequisite_state';"
        " END IF;"
        " END $$"
    )
    op.drop_constraint(op.f("ck_kurs_vorlaeufig"), "kurs")
    op.drop_column("kurs", "vorlaeufig")
