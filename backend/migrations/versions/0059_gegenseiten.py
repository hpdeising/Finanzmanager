# SPDX-License-Identifier: AGPL-3.0-or-later
"""Eigene Konten vorschlagen, die nur als Gegenseite vorkommen (E-80, Fachkonzept 4.5, 5.10, 8).

Revision ID: 0059
Revises: 0058
Create Date: 2026-12-28

- ``gegenseite``: die Antwort der Person zu einem Konto, das nur als Gegenseite vorkommt; Kennung
  und Text verschlüsselt.
- ``gegenseite_vorher``: Kategorie oder Zahlung, die ein mitgenommener Umsatz vorher hatte.
- ``eigener_name``: Namen, auf die Konten der Person laufen, verschlüsselt.
- ``umsatz``: nach welcher Antwort er eingeordnet ist und ob er vorher schon Umschichtung war.

Rechte: Die drei Tabellen gehören zu keiner Buchung; ihre Zeilen darf die Laufzeitrolle löschen.
Dazu ``bankkonto`` und ``konto_merkmal``: Wer „Konto anlegen“ rückgängig macht, soll das leere
Konto loswerden. Ein Konto mit Umsätzen, Importen oder Unterkonten schützen die Fremdschlüssel,
eines mit gebuchtem Anfangsbestand der Trigger ``bankkonto_vor_delete``.

Audit-Log (E-55): Die neuen Tabellen stehen darin, ohne Werte.

Rückweg: Er bricht ab, solange ein Umsatz nach einer Antwort eingeordnet ist. Namen und Antworten
ohne Umsätze gehen verloren.
"""

import sqlalchemy as sa
from alembic import op

revision: str = "0059"
down_revision: str | tuple[str, ...] | None = "0058"
branch_labels: str | tuple[str, ...] | None = None
depends_on: str | tuple[str, ...] | None = None

APP = "finanzmanager_app"


def _gehoert_person(tabelle: str) -> tuple[sa.ForeignKeyConstraint, ...]:
    return (
        sa.ForeignKeyConstraint(
            ["haushalt_id"], ["haushalt.id"], name=op.f(f"fk_{tabelle}_haushalt_id_haushalt")
        ),
        sa.ForeignKeyConstraint(
            ["eigentuemer_id", "haushalt_id"],
            ["benutzer.id", "benutzer.haushalt_id"],
            name=op.f(f"fk_{tabelle}_eigentuemer_id_benutzer"),
        ),
    )


def _kennung() -> sa.Column[object]:
    return sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False)


def upgrade() -> None:
    op.create_table(
        "gegenseite",
        _kennung(),
        sa.Column("haushalt_id", sa.Uuid(), nullable=False),
        sa.Column("eigentuemer_id", sa.Uuid(), nullable=False),
        sa.Column("kennung", sa.LargeBinary(), nullable=False),
        sa.Column("text", sa.LargeBinary(), nullable=False),
        sa.Column("schluesselversion", sa.Integer(), nullable=False),
        sa.Column("antwort", sa.Text(), nullable=False),
        sa.Column("bankkonto_id", sa.Uuid(), nullable=True),
        sa.Column("konto_neu", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column(
            "angelegt_am",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "antwort IN ('konto', 'umschichtung', 'fremd')", name=op.f("ck_gegenseite_antwort")
        ),
        sa.CheckConstraint(
            "(antwort = 'konto') = (bankkonto_id IS NOT NULL)", name=op.f("ck_gegenseite_bankkonto")
        ),
        sa.CheckConstraint(
            "NOT konto_neu OR antwort = 'konto'", name=op.f("ck_gegenseite_konto_neu")
        ),
        sa.CheckConstraint("schluesselversion >= 1", name=op.f("ck_gegenseite_schluesselversion")),
        *_gehoert_person("gegenseite"),
        sa.ForeignKeyConstraint(
            ["bankkonto_id", "eigentuemer_id"],
            ["bankkonto.id", "bankkonto.eigentuemer_id"],
            name=op.f("fk_gegenseite_bankkonto_id_bankkonto"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_gegenseite")),
        sa.UniqueConstraint("id", "haushalt_id", name=op.f("uq_gegenseite_id")),
    )
    op.create_table(
        "gegenseite_vorher",
        _kennung(),
        sa.Column("umsatz_id", sa.Uuid(), nullable=False),
        sa.Column("kategorie_id", sa.Uuid(), nullable=True),
        sa.Column("betrag", sa.Numeric(19, 4), nullable=True),
        sa.Column("buchung_id", sa.Uuid(), nullable=True),
        sa.Column("quelle", sa.Text(), nullable=True),
        sa.Column("ziel", sa.Text(), nullable=True),
        sa.Column("euro_betrag", sa.Numeric(19, 4), nullable=True),
        sa.CheckConstraint(
            "num_nonnulls(kategorie_id, buchung_id) = 1"
            " AND (kategorie_id IS NULL) = (betrag IS NULL)"
            " AND (buchung_id IS NULL) = (quelle IS NULL)"
            " AND (buchung_id IS NULL) = (ziel IS NULL)"
            " AND (euro_betrag IS NULL OR buchung_id IS NOT NULL)",
            name=op.f("ck_gegenseite_vorher_art"),
        ),
        sa.ForeignKeyConstraint(
            ["umsatz_id"], ["umsatz.id"], name=op.f("fk_gegenseite_vorher_umsatz_id_umsatz")
        ),
        sa.ForeignKeyConstraint(
            ["kategorie_id"],
            ["kategorie.id"],
            name=op.f("fk_gegenseite_vorher_kategorie_id_kategorie"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["buchung_id"], ["buchung.id"], name=op.f("fk_gegenseite_vorher_buchung_id_buchung")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_gegenseite_vorher")),
    )
    op.create_table(
        "eigener_name",
        _kennung(),
        sa.Column("haushalt_id", sa.Uuid(), nullable=False),
        sa.Column("eigentuemer_id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.LargeBinary(), nullable=False),
        sa.Column("schluesselversion", sa.Integer(), nullable=False),
        sa.Column("herkunft", sa.Text(), nullable=False),
        sa.CheckConstraint("herkunft IN ('hand', 'auszug')", name=op.f("ck_eigener_name_herkunft")),
        sa.CheckConstraint(
            "schluesselversion >= 1", name=op.f("ck_eigener_name_schluesselversion")
        ),
        *_gehoert_person("eigener_name"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_eigener_name")),
    )
    for tabelle, spalten in {
        "gegenseite": ("haushalt_id", "eigentuemer_id", "bankkonto_id"),
        "gegenseite_vorher": ("umsatz_id", "kategorie_id"),
        "eigener_name": ("haushalt_id", "eigentuemer_id"),
    }.items():
        for spalte in spalten:
            op.create_index(op.f(f"ix_{tabelle}_{spalte}"), tabelle, [spalte])
        op.execute(f"GRANT SELECT, INSERT, DELETE ON public.{tabelle} TO {APP}")
    op.create_index(
        "uq_eigener_name_von_hand",
        "eigener_name",
        ["eigentuemer_id"],
        unique=True,
        postgresql_where=sa.text("herkunft = 'hand'"),
    )
    op.execute(f"GRANT UPDATE (kennung, text, schluesselversion) ON public.gegenseite TO {APP}")
    op.execute(f"GRANT UPDATE (name, schluesselversion) ON public.eigener_name TO {APP}")
    op.execute(f"GRANT UPDATE (umsatz_id) ON public.gegenseite_vorher TO {APP}")
    op.execute(f"GRANT DELETE ON public.bankkonto, public.konto_merkmal TO {APP}")
    for tabelle, spalte in (
        ("gegenseite", "id"),
        ("gegenseite_vorher", "umsatz_id"),
        ("eigener_name", "id"),
    ):
        op.execute(
            "CREATE CONSTRAINT TRIGGER audit_log AFTER INSERT OR UPDATE OR DELETE"
            f" ON public.{tabelle} DEFERRABLE INITIALLY DEFERRED FOR EACH ROW"
            f" EXECUTE FUNCTION public.kern_audit('{spalte}')"
        )
        # ENABLE ALWAYS: Der Trigger feuert auch bei session_replication_role = replica.
        op.execute(f"ALTER TABLE public.{tabelle} ENABLE ALWAYS TRIGGER audit_log")

    op.execute(
        "CREATE FUNCTION public.konten_bankkonto_vor_delete() RETURNS trigger"
        " LANGUAGE plpgsql SET search_path = pg_catalog, pg_temp AS $$ BEGIN"
        " IF OLD.anfang_buchung_id IS NOT NULL OR OLD.bekannt_am IS NOT NULL THEN"
        " RAISE EXCEPTION USING"
        " MESSAGE = 'Ein Konto mit bekanntem Stand oder Anfangsbestand wird nicht gelöscht.',"
        " ERRCODE = 'restrict_violation';"
        " END IF;"
        " RETURN OLD;"
        " END $$"
    )
    op.execute(
        "CREATE TRIGGER bankkonto_vor_delete BEFORE DELETE ON public.bankkonto"
        " FOR EACH ROW EXECUTE FUNCTION public.konten_bankkonto_vor_delete()"
    )
    op.execute("ALTER TABLE public.bankkonto ENABLE ALWAYS TRIGGER bankkonto_vor_delete")

    op.add_column("umsatz", sa.Column("gegenseite_id", sa.Uuid(), nullable=True))
    op.add_column(
        "umsatz",
        sa.Column(
            "war_umgeschichtet", sa.Boolean(), server_default=sa.text("false"), nullable=False
        ),
    )
    op.create_foreign_key(
        op.f("fk_umsatz_gegenseite_id_gegenseite"),
        "umsatz",
        "gegenseite",
        ["gegenseite_id", "haushalt_id"],
        ["id", "haushalt_id"],
    )
    op.create_index(op.f("ix_umsatz_gegenseite_id"), "umsatz", ["gegenseite_id"])
    op.create_check_constraint(
        op.f("ck_umsatz_gegenseite"), "umsatz", "gegenseite_id IS NULL OR stand = 'gebucht'"
    )
    op.create_check_constraint(
        op.f("ck_umsatz_war_umgeschichtet"),
        "umsatz",
        "NOT war_umgeschichtet OR gegenseite_id IS NOT NULL",
    )
    op.execute(f"GRANT UPDATE (gegenseite_id, war_umgeschichtet) ON public.umsatz TO {APP}")


def downgrade() -> None:
    op.execute("LOCK TABLE public.umsatz IN ACCESS EXCLUSIVE MODE")
    op.execute(
        "DO $$ BEGIN"
        " IF EXISTS (SELECT 1 FROM public.umsatz WHERE gegenseite_id IS NOT NULL) THEN"
        " RAISE EXCEPTION USING"
        " MESSAGE = 'Rückweg von 0059 ist nicht möglich, solange Umsätze zu eigenen Konten als"
        " Gegenseite gehören; abgebrochen.',"
        " ERRCODE = 'object_not_in_prerequisite_state';"
        " END IF;"
        " END $$"
    )
    op.drop_constraint(op.f("ck_umsatz_war_umgeschichtet"), "umsatz")
    op.drop_constraint(op.f("ck_umsatz_gegenseite"), "umsatz")
    op.drop_index(op.f("ix_umsatz_gegenseite_id"), "umsatz")
    op.drop_constraint(op.f("fk_umsatz_gegenseite_id_gegenseite"), "umsatz")
    op.drop_column("umsatz", "war_umgeschichtet")
    op.drop_column("umsatz", "gegenseite_id")
    op.execute("DROP TRIGGER bankkonto_vor_delete ON public.bankkonto")
    op.execute("DROP FUNCTION public.konten_bankkonto_vor_delete()")
    op.execute(f"REVOKE DELETE ON public.bankkonto, public.konto_merkmal FROM {APP}")
    for tabelle in ("eigener_name", "gegenseite_vorher", "gegenseite"):
        op.drop_table(tabelle)
