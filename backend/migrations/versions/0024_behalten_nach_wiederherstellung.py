# SPDX-License-Identifier: AGPL-3.0-or-later
"""Behalten nach einer Wiederherstellung (M9a).

Revision: 0024
Vorgänger: 0023

Umsetzung von Fachkonzept Kap. 4.5 und 11.1 (Benutzer nach einer Wiederherstellung), E-56,
Entscheidung vom 15.12.2026.

- benutzer.behalten_am: Zeitpunkt, zu dem ein Verwalter eine Person, die eine Wiederherstellung
  nach ihrem Entfernen zurückgebracht hat, bewusst behalten hat. Zurückgekehrt ist eine aktive
  Person, solange ihr jüngster Eintrag ``wiederherstellen`` im Audit-Log jünger ist als dieser
  Zeitpunkt; bringt eine spätere Wiederherstellung sie wieder zurück, gilt sie wieder als
  zurückgekehrt.
- Die Laufzeitrolle darf nur diese Spalte zusätzlich ändern. Der Trigger des Audit-Logs auf
  ``benutzer`` (Migration 0019) hält die Änderung mit dem Feldnamen fest, ohne Wert (E-55).

Rückweg: Er bricht ab, sobald ein Verwalter jemanden behalten hat; die ältere Fassung würde die
Person sonst wieder als zurückgekehrt melden.
"""

import sqlalchemy as sa
from alembic import op

revision: str = "0024"
down_revision: str | tuple[str, ...] | None = "0023"
branch_labels: str | tuple[str, ...] | None = None
depends_on: str | tuple[str, ...] | None = None

APP = "finanzmanager_app"


def upgrade() -> None:
    op.add_column("benutzer", sa.Column("behalten_am", sa.DateTime(timezone=True), nullable=True))
    op.execute(f"GRANT UPDATE (behalten_am) ON public.benutzer TO {APP}")


def downgrade() -> None:
    op.execute("LOCK TABLE public.benutzer IN ACCESS EXCLUSIVE MODE")
    op.execute(
        "DO $$ BEGIN"
        " IF EXISTS (SELECT 1 FROM public.benutzer WHERE behalten_am IS NOT NULL) THEN"
        " RAISE EXCEPTION USING"
        " MESSAGE = 'Rückweg von 0024 würde die Entscheidung zum Behalten löschen; abgebrochen.',"
        " ERRCODE = 'object_not_in_prerequisite_state';"
        " END IF;"
        " END $$"
    )
    op.execute(f"REVOKE UPDATE (behalten_am) ON public.benutzer FROM {APP}")
    op.drop_column("benutzer", "behalten_am")
