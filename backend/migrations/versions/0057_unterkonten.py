# SPDX-License-Identifier: AGPL-3.0-or-later
"""Unterkonten, Töpfe, Umschichtung und Vorlage „Revolut“ für Kontoauszüge (M9f).

Revision: 0057
Vorgänger: 0056

Umsetzung von Fachkonzept Kap. 4.5, 5.10, 8 und 11.1 und E-78:

- bankkonto: Hauptkonto desselben Eigentümers und ob das Konto ein Topf ist. Vorhandene Konten
  bleiben Hauptkonten.
- konto_merkmal: Angaben einer Datei zu einem Konto und das Konto, das die Person dazu gewählt hat.
- umsatz_import: Format der Vorlage und eine gemeinsame Kennung der Datei, wenn sie mehrere Konten
  enthält. Jeder vorhandene Import ist seine eigene Datei.
- umsatz: Merkmal der Zeile, Tag des Beginns, enthaltene Gebühr, Umschichtung. Ein Umsatz darf in
  einem anderen Konto stehen als sein Import, weil er in einen Topf wandern kann.
- kategorie_regel: Ohne Kategorie ist es eine Regel für Umschichtungen.
- csv_profil: Spalte mit dem eigenen Konto.

Rechte der Laufzeitrolle (E-19): Hauptkonto, Merkmal, Beginn, Gebühr und Umschichtung ändert sie;
ob ein Konto ein Topf ist, steht nach dem Anlegen fest.

Audit-Log (E-55): ``konto_merkmal`` steht darin, ohne Werte.

Rückweg: Er bricht ab, solange es Unterkonten, Umschichtungen, Regeln dafür, Importe mit Vorlage
oder Umsätze in einem anderen Konto als ihr Import gibt. Gemerkte Zuordnungen gehen verloren.
"""

import sqlalchemy as sa
from alembic import op

revision: str = "0057"
down_revision: str | tuple[str, ...] | None = "0056"
branch_labels: str | tuple[str, ...] | None = None
depends_on: str | tuple[str, ...] | None = None

APP = "finanzmanager_app"


def _pruefe_anstehendes() -> None:
    """Aufgeschobene Prüfungen jetzt ausführen; sonst ließen sich die Tabellen in derselben
    Transaktion nicht weiter ändern (siehe 0055)."""
    op.execute("SET CONSTRAINTS ALL IMMEDIATE")
    op.execute("SET CONSTRAINTS ALL DEFERRED")


def _texte(spalten: str) -> None:
    op.create_check_constraint(
        op.f("ck_umsatz_texte_version"),
        "umsatz",
        f"(schluesselversion IS NULL) = (num_nonnulls({spalten}) = 0)",
    )


def upgrade() -> None:
    op.add_column("bankkonto", sa.Column("hauptkonto_id", sa.Uuid(), nullable=True))
    op.add_column(
        "bankkonto",
        sa.Column("topf", sa.Boolean(), server_default=sa.text("false"), nullable=False),
    )
    op.create_unique_constraint(
        op.f("uq_bankkonto_id_eigentuemer_id"), "bankkonto", ["id", "eigentuemer_id"]
    )
    op.create_foreign_key(
        op.f("fk_bankkonto_hauptkonto_id_bankkonto"),
        "bankkonto",
        "bankkonto",
        ["hauptkonto_id", "eigentuemer_id"],
        ["id", "eigentuemer_id"],
    )
    op.create_index(op.f("ix_bankkonto_hauptkonto_id"), "bankkonto", ["hauptkonto_id"])
    op.create_check_constraint(op.f("ck_bankkonto_hauptkonto"), "bankkonto", "hauptkonto_id <> id")
    op.create_check_constraint(
        op.f("ck_bankkonto_topf"),
        "bankkonto",
        "NOT topf OR (hauptkonto_id IS NOT NULL AND iban IS NULL AND art <> 'kreditkarte')",
    )
    op.execute(f"GRANT UPDATE (hauptkonto_id) ON public.bankkonto TO {APP}")

    op.create_table(
        "konto_merkmal",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("haushalt_id", sa.Uuid(), nullable=False),
        sa.Column("eigentuemer_id", sa.Uuid(), nullable=False),
        sa.Column("bankkonto_id", sa.Uuid(), nullable=True),
        sa.Column("merkmal", sa.LargeBinary(), nullable=False),
        sa.Column("schluesselversion", sa.Integer(), nullable=False),
        sa.CheckConstraint(
            "schluesselversion >= 1", name=op.f("ck_konto_merkmal_schluesselversion")
        ),
        sa.ForeignKeyConstraint(
            ["haushalt_id"], ["haushalt.id"], name=op.f("fk_konto_merkmal_haushalt_id_haushalt")
        ),
        sa.ForeignKeyConstraint(
            ["eigentuemer_id", "haushalt_id"],
            ["benutzer.id", "benutzer.haushalt_id"],
            name=op.f("fk_konto_merkmal_eigentuemer_id_benutzer"),
        ),
        sa.ForeignKeyConstraint(
            ["bankkonto_id", "eigentuemer_id"],
            ["bankkonto.id", "bankkonto.eigentuemer_id"],
            name=op.f("fk_konto_merkmal_bankkonto_id_bankkonto"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_konto_merkmal")),
    )
    for spalte in ("haushalt_id", "eigentuemer_id", "bankkonto_id"):
        op.create_index(op.f(f"ix_konto_merkmal_{spalte}"), "konto_merkmal", [spalte])
    op.execute(f"GRANT SELECT, INSERT ON public.konto_merkmal TO {APP}")
    op.execute(
        f"GRANT UPDATE (merkmal, schluesselversion, bankkonto_id) ON public.konto_merkmal TO {APP}"
    )
    op.execute(
        "CREATE CONSTRAINT TRIGGER audit_log AFTER INSERT OR UPDATE OR DELETE"
        " ON public.konto_merkmal DEFERRABLE INITIALLY DEFERRED FOR EACH ROW"
        " EXECUTE FUNCTION public.kern_audit('id')"
    )
    # ENABLE ALWAYS: Der Trigger feuert auch bei session_replication_role = replica.
    op.execute("ALTER TABLE public.konto_merkmal ENABLE ALWAYS TRIGGER audit_log")

    op.drop_constraint(op.f("ck_umsatz_import_format"), "umsatz_import")
    op.create_check_constraint(
        op.f("ck_umsatz_import_format"), "umsatz_import", "format IN ('csv', 'camt053', 'revolut')"
    )
    op.add_column("umsatz_import", sa.Column("datei_id", sa.Uuid(), nullable=True))
    op.execute("UPDATE public.umsatz_import SET datei_id = id")
    _pruefe_anstehendes()
    op.alter_column("umsatz_import", "datei_id", nullable=False)
    op.create_index(op.f("ix_umsatz_import_datei_id"), "umsatz_import", ["datei_id"])
    op.drop_constraint(op.f("fk_umsatz_import_id_umsatz_import"), "umsatz")
    op.drop_constraint(op.f("uq_umsatz_import_id"), "umsatz_import")
    op.create_unique_constraint(op.f("uq_umsatz_import_id"), "umsatz_import", ["id", "haushalt_id"])
    op.create_foreign_key(
        op.f("fk_umsatz_import_id_umsatz_import"),
        "umsatz",
        "umsatz_import",
        ["import_id", "haushalt_id"],
        ["id", "haushalt_id"],
    )

    op.add_column("umsatz", sa.Column("merkmal", sa.LargeBinary(), nullable=True))
    op.add_column("umsatz", sa.Column("begonnen_am", sa.Date(), nullable=True))
    op.add_column("umsatz", sa.Column("gebuehr", sa.Numeric(19, 4), nullable=True))
    op.add_column(
        "umsatz",
        sa.Column("umgeschichtet", sa.Boolean(), server_default=sa.text("false"), nullable=False),
    )
    op.drop_constraint(op.f("ck_umsatz_texte_version"), "umsatz")
    _texte("gegenueber, gegen_iban, verwendungszweck, notiz, merkmal")
    op.create_check_constraint(op.f("ck_umsatz_gebuehr"), "umsatz", "gebuehr <> 0")
    op.create_check_constraint(
        op.f("ck_umsatz_umgeschichtet"), "umsatz", "NOT umgeschichtet OR stand = 'gebucht'"
    )
    op.execute(
        f"GRANT UPDATE (merkmal, begonnen_am, gebuehr, umgeschichtet) ON public.umsatz TO {APP}"
    )

    op.alter_column("kategorie_regel", "kategorie_id", nullable=True)
    op.add_column("csv_profil", sa.Column("spalte_konto", sa.Text(), nullable=True))


def downgrade() -> None:
    op.execute("LOCK TABLE public.bankkonto, public.umsatz IN ACCESS EXCLUSIVE MODE")
    op.execute(
        "DO $$ BEGIN"
        " IF EXISTS (SELECT 1 FROM public.bankkonto WHERE hauptkonto_id IS NOT NULL)"
        " OR EXISTS (SELECT 1 FROM public.umsatz WHERE umgeschichtet)"
        " OR EXISTS (SELECT 1 FROM public.umsatz WHERE merkmal IS NOT NULL)"
        " OR EXISTS (SELECT 1 FROM public.kategorie_regel WHERE kategorie_id IS NULL)"
        " OR EXISTS (SELECT 1 FROM public.umsatz_import WHERE format = 'revolut')"
        " OR EXISTS (SELECT 1 FROM public.umsatz AS u JOIN public.umsatz_import AS i"
        " ON i.id = u.import_id WHERE i.bankkonto_id <> u.bankkonto_id) THEN"
        " RAISE EXCEPTION USING"
        " MESSAGE = 'Rückweg von 0057 ist mit Unterkonten, Umschichtungen oder Importen mit"
        " Vorlage nicht möglich; abgebrochen.',"
        " ERRCODE = 'object_not_in_prerequisite_state';"
        " END IF;"
        " END $$"
    )
    op.drop_column("csv_profil", "spalte_konto")
    op.alter_column("kategorie_regel", "kategorie_id", nullable=False)
    op.drop_constraint(op.f("ck_umsatz_umgeschichtet"), "umsatz")
    op.drop_constraint(op.f("ck_umsatz_gebuehr"), "umsatz")
    op.drop_constraint(op.f("ck_umsatz_texte_version"), "umsatz")
    for spalte in ("umgeschichtet", "gebuehr", "begonnen_am", "merkmal"):
        op.drop_column("umsatz", spalte)
    _texte("gegenueber, gegen_iban, verwendungszweck, notiz")

    op.drop_constraint(op.f("fk_umsatz_import_id_umsatz_import"), "umsatz")
    op.drop_constraint(op.f("uq_umsatz_import_id"), "umsatz_import")
    op.create_unique_constraint(
        op.f("uq_umsatz_import_id"), "umsatz_import", ["id", "bankkonto_id"]
    )
    op.create_foreign_key(
        op.f("fk_umsatz_import_id_umsatz_import"),
        "umsatz",
        "umsatz_import",
        ["import_id", "bankkonto_id"],
        ["id", "bankkonto_id"],
    )
    op.drop_index(op.f("ix_umsatz_import_datei_id"), "umsatz_import")
    op.drop_column("umsatz_import", "datei_id")
    op.drop_constraint(op.f("ck_umsatz_import_format"), "umsatz_import")
    op.create_check_constraint(
        op.f("ck_umsatz_import_format"), "umsatz_import", "format IN ('csv', 'camt053')"
    )

    op.drop_table("konto_merkmal")
    op.drop_constraint(op.f("ck_bankkonto_topf"), "bankkonto")
    op.drop_constraint(op.f("ck_bankkonto_hauptkonto"), "bankkonto")
    op.drop_index(op.f("ix_bankkonto_hauptkonto_id"), "bankkonto")
    op.drop_constraint(op.f("fk_bankkonto_hauptkonto_id_bankkonto"), "bankkonto")
    op.drop_constraint(op.f("uq_bankkonto_id_eigentuemer_id"), "bankkonto")
    op.drop_column("bankkonto", "topf")
    op.drop_column("bankkonto", "hauptkonto_id")
