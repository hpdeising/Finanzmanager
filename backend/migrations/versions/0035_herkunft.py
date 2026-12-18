# SPDX-License-Identifier: AGPL-3.0-or-later
"""Herkunftsschlüssel der Übernahme aus anderen Programmen (M9b).

Revision: 0035
Vorgänger: 0034

Umsetzung von Fachkonzept Kap. 4.5 und 8 und E-63.

- herkunft: Haushalt, Art (``glaeubiger``, ``vertreter``, ``akte``), Herkunftsschlüssel
  (``^[A-Za-z0-9_-]{1,64}$``) und Ziel, die ID dessen, was die Übernahme angelegt hat. Je
  Haushalt, Art und Schlüssel höchstens eine Zeile. Das Ziel hat keinen Fremdschlüssel: Die
  Zeile bleibt, auch wenn Gläubiger, Vertreter oder Akte später gelöscht werden, damit ein
  zweiter Lauf desselben Pakets sie nicht erneut anlegt.

Rechte der Laufzeitrolle (E-19): ``herkunft`` nur lesen und anlegen; die Tabelle ist nur
anhängend (Kap. 4.5). Das Audit-Log (Migration 0019) protokolliert eine Zeile unter ihrer
eigenen ID.

Rückweg: Er bricht ab, sobald es einen Herkunftsschlüssel gibt; er ginge sonst verloren.
"""

import sqlalchemy as sa
from alembic import op

revision: str = "0035"
down_revision: str | tuple[str, ...] | None = "0034"
branch_labels: str | tuple[str, ...] | None = None
depends_on: str | tuple[str, ...] | None = None

APP = "finanzmanager_app"


def upgrade() -> None:
    op.create_table(
        "herkunft",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("haushalt_id", sa.Uuid(), nullable=False),
        sa.Column("art", sa.Text(), nullable=False),
        sa.Column("schluessel", sa.Text(), nullable=False),
        sa.Column("ziel", sa.Uuid(), nullable=False),
        sa.Column(
            "angelegt_am",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_herkunft")),
        sa.ForeignKeyConstraint(
            ["haushalt_id"], ["haushalt.id"], name=op.f("fk_herkunft_haushalt_id_haushalt")
        ),
        sa.UniqueConstraint(
            "haushalt_id", "art", "schluessel", name=op.f("uq_herkunft_haushalt_id")
        ),
        sa.CheckConstraint(
            "art IN ('glaeubiger', 'vertreter', 'akte')", name=op.f("ck_herkunft_art")
        ),
        sa.CheckConstraint(
            "schluessel ~ '^[A-Za-z0-9_-]{1,64}$'", name=op.f("ck_herkunft_schluessel")
        ),
    )
    op.create_index(op.f("ix_herkunft_haushalt_id"), "herkunft", ["haushalt_id"])

    op.execute(f"GRANT SELECT, INSERT ON public.herkunft TO {APP}")
    op.execute(
        "CREATE CONSTRAINT TRIGGER audit_log AFTER INSERT OR UPDATE OR DELETE"
        " ON public.herkunft DEFERRABLE INITIALLY DEFERRED FOR EACH ROW"
        " EXECUTE FUNCTION public.kern_audit('id')"
    )
    # ENABLE ALWAYS: Der Trigger feuert auch bei session_replication_role = replica.
    op.execute("ALTER TABLE public.herkunft ENABLE ALWAYS TRIGGER audit_log")


def downgrade() -> None:
    op.execute("LOCK TABLE public.herkunft IN ACCESS EXCLUSIVE MODE")
    op.execute(
        "DO $$ BEGIN"
        " IF EXISTS (SELECT 1 FROM public.herkunft) THEN"
        " RAISE EXCEPTION USING"
        " MESSAGE = 'Rückweg von 0035 würde Herkunftsschlüssel löschen; abgebrochen.',"
        " ERRCODE = 'object_not_in_prerequisite_state';"
        " END IF;"
        " END $$"
    )
    op.drop_table("herkunft")
