# SPDX-License-Identifier: AGPL-3.0-or-later
"""Tägliche und wöchentliche Zahlungen (M9g, M9i).

Revision: 0058
Vorgänger: 0057

Umsetzung von Fachkonzept Kap. 4.5 und 5.6 und E-69 und E-71: ``sparplan.rhythmus`` und
``liquiditaet_posten.rhythmus`` erlauben zusätzlich ``taeglich`` und ``woechentlich``. Vorhandene
Zeilen bleiben, wie sie sind.

Rückweg: Er bricht ab, solange ein Sparplan oder Posten einen der neuen Werte hat. Einen anderen
Rhythmus kann nur die Person selbst wählen.
"""

from alembic import op

revision: str = "0058"
down_revision: str | tuple[str, ...] | None = "0057"
branch_labels: str | tuple[str, ...] | None = None
depends_on: str | tuple[str, ...] | None = None

TABELLEN = ("sparplan", "liquiditaet_posten")
BISHER = "'monatlich', 'vierteljaehrlich', 'halbjaehrlich', 'jaehrlich', 'einmalig'"


def _erlaube(werte: str) -> None:
    for tabelle in TABELLEN:
        name = op.f(f"ck_{tabelle}_rhythmus")
        op.drop_constraint(name, tabelle)
        op.create_check_constraint(name, tabelle, f"rhythmus IN ({werte})")


def upgrade() -> None:
    _erlaube(f"'taeglich', 'woechentlich', {BISHER}")


def downgrade() -> None:
    op.execute("LOCK TABLE public.sparplan, public.liquiditaet_posten IN ACCESS EXCLUSIVE MODE")
    op.execute(
        "DO $$ BEGIN"
        " IF EXISTS (SELECT 1 FROM public.sparplan"
        " WHERE rhythmus IN ('taeglich', 'woechentlich'))"
        " OR EXISTS (SELECT 1 FROM public.liquiditaet_posten"
        " WHERE rhythmus IN ('taeglich', 'woechentlich')) THEN"
        " RAISE EXCEPTION USING"
        " MESSAGE = 'Rückweg von 0058 ist mit täglichen oder wöchentlichen Zahlungen nicht"
        " möglich; abgebrochen.',"
        " ERRCODE = 'object_not_in_prerequisite_state';"
        " END IF;"
        " END $$"
    )
    _erlaube(BISHER)
