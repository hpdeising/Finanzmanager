# SPDX-License-Identifier: AGPL-3.0-or-later
"""Kategorien, Regeln und Budgets des Moduls Konten (M9f).

Revision: 0044
Vorgänger: 0043

Umsetzung von Fachkonzept Kap. 4.5 und 11.1 und E-68.

- kategorie: Kategorie einer Person für Einnahmen oder Ausgaben, Name verschlüsselt (E-62).
- umsatz_kategorie: Teil eines Umsatzes in einer Kategorie. Hat ein Umsatz Teile, ergeben sie
  zusammen seinen Betrag; das prüft ``konten_pruefe_kategorien`` am Ende der Transaktion.
- kategorie_regel: Regel für den Vorschlag einer Kategorie, Suchtext verschlüsselt.
- budget: Monatsbetrag einer Kategorie ab einem Monat; ohne Betrag endet es dort.

Rechte der Laufzeitrolle (E-19): lesen, anlegen und löschen; Eigentümer, Haushalt und Richtung
einer Kategorie ändern sich nie, ein Teil wird ersetzt statt geändert. Das Audit-Log protokolliert
alle Tabellen, ``umsatz_kategorie`` unter dem Umsatz.

Rückweg: Er bricht ab, sobald es eine Kategorie gibt.
"""

import sqlalchemy as sa
from alembic import op

revision: str = "0044"
down_revision: str | tuple[str, ...] | None = "0043"
branch_labels: str | tuple[str, ...] | None = None
depends_on: str | tuple[str, ...] | None = None

APP = "finanzmanager_app"
# Tabelle: Spalte der Entität im Audit-Log, änderbare Spalten.
TABELLEN = {
    "kategorie": ("id", "name, schluesselversion, ausgeblendet"),
    "umsatz_kategorie": ("umsatz_id", None),
    "kategorie_regel": ("id", "kategorie_id, suchtext, schluesselversion, sucht_in, reihenfolge"),
    "budget": ("id", "monatsbetrag"),
}
PRUEFUNG = """
CREATE FUNCTION public.konten_pruefe_kategorien() RETURNS trigger
LANGUAGE plpgsql SET search_path = pg_catalog, pg_temp AS $$
DECLARE
    v_umsatz_id uuid := CASE WHEN TG_OP = 'DELETE' THEN OLD.umsatz_id ELSE NEW.umsatz_id END;
    v_summe numeric;
    v_betrag numeric;
BEGIN
    SELECT sum(k.betrag) INTO v_summe
      FROM public.umsatz_kategorie AS k WHERE k.umsatz_id = v_umsatz_id;
    SELECT u.betrag INTO v_betrag FROM public.umsatz AS u WHERE u.id = v_umsatz_id;
    IF v_summe IS NOT NULL AND v_summe IS DISTINCT FROM v_betrag THEN
        RAISE EXCEPTION USING
            MESSAGE = 'Die Kategorien des Umsatzes ' || v_umsatz_id
                || ' ergeben nicht seinen Betrag.',
            ERRCODE = 'check_violation',
            CONSTRAINT = 'umsatz_kategorie_summe', TABLE = 'umsatz_kategorie';
    END IF;
    RETURN NULL;
END;
$$
"""


def upgrade() -> None:
    op.create_table(
        "kategorie",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("haushalt_id", sa.Uuid(), nullable=False),
        sa.Column("eigentuemer_id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.LargeBinary(), nullable=False),
        sa.Column("schluesselversion", sa.Integer(), nullable=False),
        sa.Column("richtung", sa.Text(), nullable=False),
        sa.Column("ausgeblendet", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column(
            "angelegt_am",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "richtung IN ('einnahme', 'ausgabe')", name=op.f("ck_kategorie_richtung")
        ),
        sa.CheckConstraint("schluesselversion >= 1", name=op.f("ck_kategorie_schluesselversion")),
        sa.ForeignKeyConstraint(
            ["eigentuemer_id", "haushalt_id"],
            ["benutzer.id", "benutzer.haushalt_id"],
            name=op.f("fk_kategorie_eigentuemer_id_benutzer"),
        ),
        sa.ForeignKeyConstraint(
            ["haushalt_id"], ["haushalt.id"], name=op.f("fk_kategorie_haushalt_id_haushalt")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_kategorie")),
    )
    op.create_index(op.f("ix_kategorie_eigentuemer_id"), "kategorie", ["eigentuemer_id"])
    op.create_index(op.f("ix_kategorie_haushalt_id"), "kategorie", ["haushalt_id"])
    op.create_table(
        "budget",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("kategorie_id", sa.Uuid(), nullable=False),
        sa.Column("monatsbetrag", sa.Numeric(19, 4), nullable=True),
        sa.Column("gilt_ab", sa.Date(), nullable=False),
        sa.CheckConstraint("EXTRACT(day FROM gilt_ab) = 1", name=op.f("ck_budget_gilt_ab")),
        sa.CheckConstraint("monatsbetrag > 0", name=op.f("ck_budget_monatsbetrag")),
        sa.ForeignKeyConstraint(
            ["kategorie_id"],
            ["kategorie.id"],
            name=op.f("fk_budget_kategorie_id_kategorie"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_budget")),
        sa.UniqueConstraint("kategorie_id", "gilt_ab", name=op.f("uq_budget_kategorie_id")),
    )
    op.create_table(
        "kategorie_regel",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("haushalt_id", sa.Uuid(), nullable=False),
        sa.Column("eigentuemer_id", sa.Uuid(), nullable=False),
        sa.Column("kategorie_id", sa.Uuid(), nullable=False),
        sa.Column("suchtext", sa.LargeBinary(), nullable=False),
        sa.Column("schluesselversion", sa.Integer(), nullable=False),
        sa.Column("sucht_in", sa.Text(), nullable=False),
        sa.Column("reihenfolge", sa.Integer(), nullable=False),
        sa.CheckConstraint(
            "sucht_in IN ('gegenueber', 'zweck', 'beides')",
            name=op.f("ck_kategorie_regel_sucht_in"),
        ),
        sa.CheckConstraint(
            "schluesselversion >= 1", name=op.f("ck_kategorie_regel_schluesselversion")
        ),
        sa.ForeignKeyConstraint(
            ["eigentuemer_id", "haushalt_id"],
            ["benutzer.id", "benutzer.haushalt_id"],
            name=op.f("fk_kategorie_regel_eigentuemer_id_benutzer"),
        ),
        sa.ForeignKeyConstraint(
            ["haushalt_id"], ["haushalt.id"], name=op.f("fk_kategorie_regel_haushalt_id_haushalt")
        ),
        sa.ForeignKeyConstraint(
            ["kategorie_id"],
            ["kategorie.id"],
            name=op.f("fk_kategorie_regel_kategorie_id_kategorie"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_kategorie_regel")),
    )
    op.create_index(
        op.f("ix_kategorie_regel_eigentuemer_id"), "kategorie_regel", ["eigentuemer_id"]
    )
    op.create_index(op.f("ix_kategorie_regel_haushalt_id"), "kategorie_regel", ["haushalt_id"])
    op.create_index(op.f("ix_kategorie_regel_kategorie_id"), "kategorie_regel", ["kategorie_id"])
    op.create_table(
        "umsatz_kategorie",
        sa.Column("umsatz_id", sa.Uuid(), nullable=False),
        sa.Column("kategorie_id", sa.Uuid(), nullable=False),
        sa.Column("betrag", sa.Numeric(19, 4), nullable=False),
        sa.CheckConstraint("betrag <> 0", name=op.f("ck_umsatz_kategorie_betrag")),
        sa.ForeignKeyConstraint(
            ["kategorie_id"],
            ["kategorie.id"],
            name=op.f("fk_umsatz_kategorie_kategorie_id_kategorie"),
        ),
        sa.ForeignKeyConstraint(
            ["umsatz_id"], ["umsatz.id"], name=op.f("fk_umsatz_kategorie_umsatz_id_umsatz")
        ),
        sa.PrimaryKeyConstraint("umsatz_id", "kategorie_id", name=op.f("pk_umsatz_kategorie")),
    )
    op.create_index(op.f("ix_umsatz_kategorie_kategorie_id"), "umsatz_kategorie", ["kategorie_id"])

    for tabelle, (entitaet, spalten) in TABELLEN.items():
        op.execute(f"GRANT SELECT, INSERT, DELETE ON public.{tabelle} TO {APP}")
        if spalten is not None:
            op.execute(f"GRANT UPDATE ({spalten}) ON public.{tabelle} TO {APP}")
        op.execute(
            "CREATE CONSTRAINT TRIGGER audit_log AFTER INSERT OR UPDATE OR DELETE"
            f" ON public.{tabelle} DEFERRABLE INITIALLY DEFERRED FOR EACH ROW"
            f" EXECUTE FUNCTION public.kern_audit('{entitaet}')"
        )
        # ENABLE ALWAYS: Der Trigger feuert auch bei session_replication_role = replica.
        op.execute(f"ALTER TABLE public.{tabelle} ENABLE ALWAYS TRIGGER audit_log")
    op.execute(PRUEFUNG)
    op.execute("REVOKE ALL ON FUNCTION public.konten_pruefe_kategorien() FROM PUBLIC")
    op.execute(
        "CREATE CONSTRAINT TRIGGER pruefe_summe AFTER INSERT OR UPDATE OR DELETE"
        " ON public.umsatz_kategorie DEFERRABLE INITIALLY DEFERRED FOR EACH ROW"
        " EXECUTE FUNCTION public.konten_pruefe_kategorien()"
    )
    op.execute("ALTER TABLE public.umsatz_kategorie ENABLE ALWAYS TRIGGER pruefe_summe")


def downgrade() -> None:
    op.execute("LOCK TABLE public.kategorie IN ACCESS EXCLUSIVE MODE")
    op.execute(
        "DO $$ BEGIN"
        " IF EXISTS (SELECT 1 FROM public.kategorie) THEN"
        " RAISE EXCEPTION USING"
        " MESSAGE = 'Rückweg von 0044 würde Kategorien löschen; abgebrochen.',"
        " ERRCODE = 'object_not_in_prerequisite_state';"
        " END IF;"
        " END $$"
    )
    for tabelle in reversed(TABELLEN):
        op.drop_table(tabelle)
    op.execute("DROP FUNCTION public.konten_pruefe_kategorien()")
