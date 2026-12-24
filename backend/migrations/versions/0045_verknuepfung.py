# SPDX-License-Identifier: AGPL-3.0-or-later
"""Verknüpfte Zahlungen und Umbuchungen des Moduls Konten (M9f).

Revision: 0045
Vorgänger: 0044

Umsetzung von Fachkonzept Kap. 4.2, 4.5 und 8, E-68 und E-72.

- umsatz_verknuepfung: Buchungen eines anderen Moduls, zu denen ein Umsatz gehört; je Buchung
  höchstens ein Umsatz. ``quelle`` und ``ziel`` sind Kennungen des anderen Moduls, keine Namen.
- umbuchung: Abgang und Zugang auf zwei eigenen Konten, jeder Umsatz höchstens einmal.

Rechte der Laufzeitrolle (E-19): lesen, anlegen und löschen, nie ändern. Das Audit-Log
protokolliert beide Tabellen, die Verknüpfung unter dem Umsatz, die Umbuchung unter dem Abgang.

Rückweg: Er bricht ab, sobald es eine Verknüpfung oder Umbuchung gibt.
"""

import sqlalchemy as sa
from alembic import op

revision: str = "0045"
down_revision: str | tuple[str, ...] | None = "0044"
branch_labels: str | tuple[str, ...] | None = None
depends_on: str | tuple[str, ...] | None = None

APP = "finanzmanager_app"
# Tabelle: Spalte der Entität im Audit-Log.
TABELLEN = {"umsatz_verknuepfung": "umsatz_id", "umbuchung": "abgang_id"}


def upgrade() -> None:
    op.create_table(
        "umbuchung",
        sa.Column("abgang_id", sa.Uuid(), nullable=False),
        sa.Column("zugang_id", sa.Uuid(), nullable=False),
        sa.ForeignKeyConstraint(
            ["abgang_id"], ["umsatz.id"], name=op.f("fk_umbuchung_abgang_id_umsatz")
        ),
        sa.ForeignKeyConstraint(
            ["zugang_id"], ["umsatz.id"], name=op.f("fk_umbuchung_zugang_id_umsatz")
        ),
        sa.PrimaryKeyConstraint("abgang_id", name=op.f("pk_umbuchung")),
        sa.UniqueConstraint("zugang_id", name=op.f("uq_umbuchung_zugang_id")),
    )
    op.create_table(
        "umsatz_verknuepfung",
        sa.Column("umsatz_id", sa.Uuid(), nullable=False),
        sa.Column("buchung_id", sa.Uuid(), nullable=False),
        sa.Column("quelle", sa.Text(), nullable=False),
        sa.Column("ziel", sa.Text(), nullable=False),
        sa.ForeignKeyConstraint(
            ["buchung_id"], ["buchung.id"], name=op.f("fk_umsatz_verknuepfung_buchung_id_buchung")
        ),
        sa.ForeignKeyConstraint(
            ["umsatz_id"], ["umsatz.id"], name=op.f("fk_umsatz_verknuepfung_umsatz_id_umsatz")
        ),
        sa.PrimaryKeyConstraint("umsatz_id", "buchung_id", name=op.f("pk_umsatz_verknuepfung")),
        sa.UniqueConstraint("buchung_id", name=op.f("uq_umsatz_verknuepfung_buchung_id")),
    )

    for tabelle, entitaet in TABELLEN.items():
        op.execute(f"GRANT SELECT, INSERT, DELETE ON public.{tabelle} TO {APP}")
        op.execute(
            "CREATE CONSTRAINT TRIGGER audit_log AFTER INSERT OR UPDATE OR DELETE"
            f" ON public.{tabelle} DEFERRABLE INITIALLY DEFERRED FOR EACH ROW"
            f" EXECUTE FUNCTION public.kern_audit('{entitaet}')"
        )
        # ENABLE ALWAYS: Der Trigger feuert auch bei session_replication_role = replica.
        op.execute(f"ALTER TABLE public.{tabelle} ENABLE ALWAYS TRIGGER audit_log")


def downgrade() -> None:
    op.execute("LOCK TABLE public.umsatz_verknuepfung, public.umbuchung IN ACCESS EXCLUSIVE MODE")
    op.execute(
        "DO $$ BEGIN"
        " IF EXISTS (SELECT 1 FROM public.umsatz_verknuepfung)"
        " OR EXISTS (SELECT 1 FROM public.umbuchung) THEN"
        " RAISE EXCEPTION USING"
        " MESSAGE = 'Rückweg von 0045 würde Verknüpfungen löschen; abgebrochen.',"
        " ERRCODE = 'object_not_in_prerequisite_state';"
        " END IF;"
        " END $$"
    )
    for tabelle in reversed(TABELLEN):
        op.drop_table(tabelle)
