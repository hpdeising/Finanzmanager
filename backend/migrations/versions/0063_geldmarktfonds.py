# SPDX-License-Identifier: AGPL-3.0-or-later
"""Geldmarktfonds als Konto (M9f).

Revision: 0063
Vorgänger: 0062

Umsetzung von Fachkonzept Kap. 4.5, 5.11, 8 und 11.1 und E-84:

- bankkonto: Kontoart „geldmarktfonds“.
- umsatz_import: Format „revolut_geldmarkt“.
- fonds_zeile: Zeilen eines Auszugs, aus denen kein Umsatz wird, weil sie den Stand nicht ändern.
  Das Programm braucht sie für den nächsten Auszug. Sie gehen mit dem Import, aus dem sie stammen.

Rechte der Laufzeitrolle (E-19): Sie legt gemerkte Zeilen an und löscht sie; ändern kann sie nur
den verschlüsselten Text, beim Wechsel des Schlüssels.

Audit-Log (E-55): ``fonds_zeile`` steht darin, ohne Werte.

Rückweg: Er bricht ab, solange es Geldmarktfonds oder Importe daraus gibt.
"""

import sqlalchemy as sa
from alembic import op

revision: str = "0063"
down_revision: str | tuple[str, ...] | None = "0062"
branch_labels: str | tuple[str, ...] | None = None
depends_on: str | tuple[str, ...] | None = None

APP = "finanzmanager_app"
ARTEN = "'giro', 'sparen', 'bargeld', 'kreditkarte'"
FORMATE = "'csv', 'camt053', 'revolut'"


def _regeln(arten: str, formate: str) -> None:
    op.drop_constraint(op.f("ck_bankkonto_art"), "bankkonto")
    op.create_check_constraint(op.f("ck_bankkonto_art"), "bankkonto", f"art IN ({arten})")
    op.drop_constraint(op.f("ck_umsatz_import_format"), "umsatz_import")
    op.create_check_constraint(
        op.f("ck_umsatz_import_format"), "umsatz_import", f"format IN ({formate})"
    )


def upgrade() -> None:
    _regeln(f"{ARTEN}, 'geldmarktfonds'", f"{FORMATE}, 'revolut_geldmarkt'")
    op.create_table(
        "fonds_zeile",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("haushalt_id", sa.Uuid(), nullable=False),
        sa.Column("bankkonto_id", sa.Uuid(), nullable=False),
        sa.Column("datei_id", sa.Uuid(), nullable=False),
        sa.Column("merkmal", sa.LargeBinary(), nullable=False),
        sa.Column("schluesselversion", sa.Integer(), nullable=False),
        sa.CheckConstraint("schluesselversion >= 1", name=op.f("ck_fonds_zeile_schluesselversion")),
        sa.ForeignKeyConstraint(
            ["haushalt_id"], ["haushalt.id"], name=op.f("fk_fonds_zeile_haushalt_id_haushalt")
        ),
        sa.ForeignKeyConstraint(
            ["bankkonto_id", "haushalt_id"],
            ["bankkonto.id", "bankkonto.haushalt_id"],
            name=op.f("fk_fonds_zeile_bankkonto_id_bankkonto"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_fonds_zeile")),
    )
    for spalte in ("haushalt_id", "bankkonto_id", "datei_id"):
        op.create_index(op.f(f"ix_fonds_zeile_{spalte}"), "fonds_zeile", [spalte])
    op.execute(f"GRANT SELECT, INSERT, DELETE ON public.fonds_zeile TO {APP}")
    op.execute(f"GRANT UPDATE (merkmal, schluesselversion) ON public.fonds_zeile TO {APP}")
    op.execute(
        "CREATE CONSTRAINT TRIGGER audit_log AFTER INSERT OR UPDATE OR DELETE"
        " ON public.fonds_zeile DEFERRABLE INITIALLY DEFERRED FOR EACH ROW"
        " EXECUTE FUNCTION public.kern_audit('id')"
    )
    # ENABLE ALWAYS: Der Trigger feuert auch bei session_replication_role = replica.
    op.execute("ALTER TABLE public.fonds_zeile ENABLE ALWAYS TRIGGER audit_log")


def downgrade() -> None:
    op.execute("LOCK TABLE public.bankkonto, public.umsatz_import IN ACCESS EXCLUSIVE MODE")
    op.execute(
        "DO $$ BEGIN"
        " IF EXISTS (SELECT 1 FROM public.bankkonto WHERE art = 'geldmarktfonds')"
        " OR EXISTS (SELECT 1 FROM public.umsatz_import WHERE format = 'revolut_geldmarkt') THEN"
        " RAISE EXCEPTION USING"
        " MESSAGE = 'Rückweg von 0063 ist mit Geldmarktfonds nicht möglich; abgebrochen.',"
        " ERRCODE = 'object_not_in_prerequisite_state';"
        " END IF;"
        " END $$"
    )
    op.drop_table("fonds_zeile")
    _regeln(ARTEN, FORMATE)
