# SPDX-License-Identifier: AGPL-3.0-or-later
"""Umsatz, dem eine Dublette gleicht (M9f).

Revision: 0050
Vorgänger: 0049

Umsetzung von Fachkonzept Kap. 4.5 und 8, E-68: ``umsatz.gleicht_id`` nennt den Umsatz, dem eine
mögliche oder bestätigte Dublette gleicht. Er steht nie an einem gebuchten Umsatz. Bestehende
Dubletten bleiben ohne Verweis; über sie entscheidet die Person weiter einzeln.

Rechte der Laufzeitrolle (E-19): Sie darf die Spalte ändern. Das Audit-Log protokolliert sie wie
die übrigen Spalten der Tabelle.

Rückweg: entfernt die Spalte. Jeder Stand bleibt, verloren geht nur der Verweis.
"""

import sqlalchemy as sa
from alembic import op

revision: str = "0050"
down_revision: str | tuple[str, ...] | None = "0049"
branch_labels: str | tuple[str, ...] | None = None
depends_on: str | tuple[str, ...] | None = None

APP = "finanzmanager_app"


def upgrade() -> None:
    op.add_column("umsatz", sa.Column("gleicht_id", sa.Uuid(), nullable=True))
    op.create_foreign_key(
        op.f("fk_umsatz_gleicht_id_umsatz"), "umsatz", "umsatz", ["gleicht_id"], ["id"]
    )
    op.create_check_constraint(
        op.f("ck_umsatz_gleicht_stand"), "umsatz", "gleicht_id IS NULL OR stand <> 'gebucht'"
    )
    op.create_check_constraint(op.f("ck_umsatz_gleicht_anderem"), "umsatz", "gleicht_id <> id")
    op.create_index(op.f("ix_umsatz_gleicht_id"), "umsatz", ["gleicht_id"])
    op.execute(f"GRANT UPDATE (gleicht_id) ON public.umsatz TO {APP}")


def downgrade() -> None:
    op.drop_column("umsatz", "gleicht_id")
