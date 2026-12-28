# SPDX-License-Identifier: AGPL-3.0-or-later
"""Eigener Wechselkurs im Depot (M9j).

Revision: 0061
Vorgänger: 0060

Umsetzung von Fachkonzept Kap. 4.5 und 5.7 und E-81.

- kurs: ob ``referenzkurs`` ein eigener Kurs der Person ist statt einem der EZB. Ein eigener darf
  älter sein als sieben Tage. Alle vorhandenen Umrechnungen stammen von der EZB.

Rückweg: Er bricht ab, solange es Kurse gibt, die zu einem eigenen Kurs umgerechnet sind.
"""

import sqlalchemy as sa
from alembic import op

revision: str = "0061"
down_revision: str | tuple[str, ...] | None = "0060"
branch_labels: str | tuple[str, ...] | None = None
depends_on: str | tuple[str, ...] | None = None

APP = "finanzmanager_app"
UMRECHNUNG = "ck_kurs_umrechnung"
WERTE = "ck_kurs_umrechnung_werte"


def _setze_regeln(ohne_umrechnung: str, alter: str) -> None:
    for name in (UMRECHNUNG, WERTE):
        op.drop_constraint(op.f(name), "kurs")
    op.create_check_constraint(
        op.f(UMRECHNUNG),
        "kurs",
        "num_nulls(quelle_kurs, quelle_waehrung, referenzkurs, referenz_tag) IN (0, 4)"
        " AND (quelle_kurs IS NULL OR abgerufen IS NOT NULL"
        " OR herkunft IS NOT DISTINCT FROM 'quelle')"
        f" AND (quelle_kurs IS NOT NULL OR NOT {ohne_umrechnung})",
    )
    op.create_check_constraint(
        op.f(WERTE),
        "kurs",
        "quelle_kurs > 0 AND referenzkurs > 0"
        " AND quelle_waehrung ~ '^[A-Z]{3}$' AND quelle_waehrung <> 'EUR'"
        f" AND {alter}",
    )


def upgrade() -> None:
    op.add_column(
        "kurs",
        sa.Column("eigener_kurs", sa.Boolean(), server_default=sa.false(), nullable=False),
    )
    _setze_regeln(
        "(umrechnung_vorlaeufig OR eigener_kurs)",
        "referenz_tag <= tag AND (eigener_kurs OR referenz_tag >= tag - 7)",
    )
    op.execute(f"GRANT UPDATE (eigener_kurs) ON public.kurs TO {APP}")


def downgrade() -> None:
    op.execute("LOCK TABLE public.kurs IN ACCESS EXCLUSIVE MODE")
    op.execute(
        "DO $$ BEGIN"
        " IF EXISTS (SELECT 1 FROM public.kurs WHERE eigener_kurs) THEN"
        " RAISE EXCEPTION USING"
        " MESSAGE = 'Rückweg von 0061 ist nicht möglich, solange es Kurse gibt, die zu einem"
        " eigenen Wechselkurs umgerechnet sind; abgebrochen.',"
        " ERRCODE = 'object_not_in_prerequisite_state';"
        " END IF;"
        " END $$"
    )
    _setze_regeln("umrechnung_vorlaeufig", "referenz_tag BETWEEN tag - 7 AND tag")
    op.drop_column("kurs", "eigener_kurs")
