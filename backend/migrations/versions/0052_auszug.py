# SPDX-License-Identifier: AGPL-3.0-or-later
"""Auszüge mit Vorlage im Depot (M9j).

Revision: 0052
Vorgänger: 0051

Umsetzung von Fachkonzept Kap. 4.5, 5.7 und 11.1 und E-74.

- auszug_kuerzel: Börsenkürzel eines Wertpapiers in den Auszügen einer Vorlage (verschlüsselt mit
  dem DEK, E-62).
- depot_vorgang: Merkmal, an dem das Programm eine schon übernommene Zeile wiedererkennt
  (verschlüsselt); leer bei allen anderen Vorgängen. Es teilt sich die Schlüsselversion mit der
  Notiz.

Rechte der Laufzeitrolle (E-19): Wertpapier, Vorlage und „angelegt am“ eines Kürzels ändern sich
nie. Merkmal und Kürzel ändert der Schlüsselwechsel (E-52).

Audit-Log (E-55): Ein Kürzel steht unter seinem Wertpapier, mit den Namen der Felder, nie mit
Werten.

Rückweg: Er bricht ab, solange es ein Kürzel oder ein Merkmal gibt.
"""

import sqlalchemy as sa
from alembic import op

revision: str = "0052"
down_revision: str | tuple[str, ...] | None = "0051"
branch_labels: str | tuple[str, ...] | None = None
depends_on: str | tuple[str, ...] | None = None

APP = "finanzmanager_app"
VERSION = "ck_depot_vorgang_texte_version"


def upgrade() -> None:
    op.create_table(
        "auszug_kuerzel",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("wertpapier_id", sa.Uuid(), nullable=False),
        sa.Column("vorlage", sa.Text(), nullable=False),
        sa.Column("kuerzel", sa.LargeBinary(), nullable=False),
        sa.Column("schluesselversion", sa.Integer(), nullable=False),
        sa.Column(
            "angelegt_am",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_auszug_kuerzel")),
        sa.ForeignKeyConstraint(
            ["wertpapier_id"],
            ["wertpapier.id"],
            name=op.f("fk_auszug_kuerzel_wertpapier_id_wertpapier"),
            ondelete="CASCADE",
        ),
        sa.CheckConstraint("vorlage IN ('revolut')", name=op.f("ck_auszug_kuerzel_vorlage")),
        sa.CheckConstraint(
            "schluesselversion >= 1", name=op.f("ck_auszug_kuerzel_schluesselversion")
        ),
    )
    op.create_index(op.f("ix_auszug_kuerzel_wertpapier_id"), "auszug_kuerzel", ["wertpapier_id"])
    op.add_column("depot_vorgang", sa.Column("merkmal", sa.LargeBinary(), nullable=True))
    op.drop_constraint(op.f(VERSION), "depot_vorgang")
    op.create_check_constraint(
        op.f(VERSION),
        "depot_vorgang",
        "(schluesselversion IS NULL) = (notiz IS NULL AND merkmal IS NULL)",
    )
    op.execute(f"GRANT SELECT, INSERT, DELETE ON public.auszug_kuerzel TO {APP}")
    op.execute(f"GRANT UPDATE (kuerzel, schluesselversion) ON public.auszug_kuerzel TO {APP}")
    op.execute(f"GRANT UPDATE (merkmal) ON public.depot_vorgang TO {APP}")
    op.execute(
        "CREATE CONSTRAINT TRIGGER audit_log AFTER INSERT OR UPDATE OR DELETE"
        " ON public.auszug_kuerzel DEFERRABLE INITIALLY DEFERRED FOR EACH ROW"
        " EXECUTE FUNCTION public.kern_audit('wertpapier_id')"
    )
    # ENABLE ALWAYS: Der Trigger feuert auch bei session_replication_role = replica.
    op.execute("ALTER TABLE public.auszug_kuerzel ENABLE ALWAYS TRIGGER audit_log")


def downgrade() -> None:
    op.execute("LOCK TABLE public.auszug_kuerzel, public.depot_vorgang IN ACCESS EXCLUSIVE MODE")
    op.execute(
        "DO $$ BEGIN"
        " IF EXISTS (SELECT 1 FROM public.auszug_kuerzel)"
        " OR EXISTS (SELECT 1 FROM public.depot_vorgang WHERE merkmal IS NOT NULL) THEN"
        " RAISE EXCEPTION USING"
        " MESSAGE = 'Rückweg von 0052 würde Kürzel oder Merkmale übernommener Auszüge löschen;"
        " abgebrochen.',"
        " ERRCODE = 'object_not_in_prerequisite_state';"
        " END IF;"
        " END $$"
    )
    op.drop_constraint(op.f(VERSION), "depot_vorgang")
    op.create_check_constraint(
        op.f(VERSION), "depot_vorgang", "(schluesselversion IS NULL) = (notiz IS NULL)"
    )
    op.drop_column("depot_vorgang", "merkmal")
    op.drop_table("auszug_kuerzel")
