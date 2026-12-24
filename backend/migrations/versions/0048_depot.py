# SPDX-License-Identifier: AGPL-3.0-or-later
"""Depot (M9i).

Revision: 0048
Vorgänger: 0047

Umsetzung von Fachkonzept Kap. 4.2, 4.5, 5.7 und 11.1 und E-71.

- depot, wertpapier: gehören dem, der sie anlegt; Texte verschlüsselt (E-62).
- depot_vorgang: Käufe, Verkäufe und die übrigen Vorgänge; er verweist auf seine Buchung.
- kurs, sparplan: Kurse mit Datum und regelmäßige Käufe; beide ohne Buchung.

Rechte der Laufzeitrolle (E-19): Eigentümer, Haushalt und Konto ändern sich nie. Ein Vorgang wird
nur storniert, nie geändert oder gelöscht. Das Audit-Log protokolliert alle Tabellen.

Trigger: Depot, Wertpapier, Konto und Buchung gehören zusammen (derselbe Eigentümer, derselbe
Haushalt). Ein stornierter Vorgang bleibt storniert.

Rückweg: Er bricht ab, sobald es ein Depot oder ein Wertpapier gibt.
"""

import sqlalchemy as sa
from alembic import op

revision: str = "0048"
down_revision: str | tuple[str, ...] | None = "0047"
branch_labels: str | tuple[str, ...] | None = None
depends_on: str | tuple[str, ...] | None = None

APP = "finanzmanager_app"
# Tabelle: Spalte der Entität im Audit-Log, löschbar, änderbare Spalten.
TABELLEN = {
    "depot": ("id", False, "name, bank, schluesselversion, geschlossen_am"),
    "wertpapier": ("id", True, "isin, name, art, schluesselversion"),
    "depot_vorgang": ("id", False, "notiz, schluesselversion, buchung_id, storniert_am"),
    "kurs": ("wertpapier_id", True, "kurs"),
    "sparplan": ("id", True, "wertpapier_id, betrag, rhythmus, beginn, ende"),
}

ZUGEHOERIG = """
CREATE FUNCTION public.depot_zugehoerig() RETURNS trigger
LANGUAGE plpgsql SET search_path = pg_catalog, pg_temp AS $$
DECLARE
    v_haushalt uuid;
    v_eigentuemer uuid;
    v_passt boolean := true;
BEGIN
    IF TG_TABLE_NAME = 'depot' THEN
        v_passt := EXISTS (SELECT 1 FROM public.konto
            WHERE id = NEW.konto_id AND haushalt_id = NEW.haushalt_id);
    ELSE
        SELECT haushalt_id, eigentuemer_id INTO v_haushalt, v_eigentuemer
          FROM public.depot WHERE id = NEW.depot_id;
        IF NOT FOUND THEN
            RETURN NEW;  -- meldet der Fremdschlüssel
        END IF;
        v_passt := NEW.wertpapier_id IS NULL OR EXISTS (SELECT 1 FROM public.wertpapier
            WHERE id = NEW.wertpapier_id AND eigentuemer_id = v_eigentuemer);
        -- Verschachtelt: sparplan hat keine Buchung.
        IF TG_TABLE_NAME = 'depot_vorgang' THEN
            v_passt := v_passt AND (NEW.buchung_id IS NULL OR EXISTS (
                SELECT 1 FROM public.buchung
                 WHERE id = NEW.buchung_id AND haushalt_id = v_haushalt));
        END IF;
    END IF;
    IF NOT v_passt THEN
        RAISE EXCEPTION USING
            MESSAGE = 'Konto, Wertpapier und Buchung gehören zum Depot, seinem Eigentümer und'
                ' seinem Haushalt (Fachkonzept E-71).',
            ERRCODE = 'foreign_key_violation',
            CONSTRAINT = TG_TABLE_NAME || '_zugehoerig', TABLE = TG_TABLE_NAME;
    END IF;
    RETURN NEW;
END
$$
"""

STORNO_BLEIBT = """
CREATE FUNCTION public.depot_storno_bleibt() RETURNS trigger
LANGUAGE plpgsql SET search_path = pg_catalog, pg_temp AS $$
BEGIN
    IF OLD.storniert_am IS NOT NULL
       AND (NEW.storniert_am IS DISTINCT FROM OLD.storniert_am OR NEW.buchung_id IS NOT NULL) THEN
        RAISE EXCEPTION USING
            MESSAGE = 'Ein stornierter Vorgang bleibt storniert (Fachkonzept E-71).',
            ERRCODE = 'restrict_violation',
            CONSTRAINT = 'depot_vorgang_storno_bleibt', TABLE = 'depot_vorgang';
    END IF;
    RETURN NEW;
END
$$
"""


def _trigger(tabelle: str, name: str, wann: str, funktion: str) -> None:
    op.execute(
        f"CREATE TRIGGER {name} BEFORE {wann} ON public.{tabelle}"
        f" FOR EACH ROW EXECUTE FUNCTION public.{funktion}()"
    )
    # ENABLE ALWAYS: Der Trigger feuert auch bei session_replication_role = replica.
    op.execute(f"ALTER TABLE public.{tabelle} ENABLE ALWAYS TRIGGER {name}")


def upgrade() -> None:
    op.create_table(
        "depot",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("haushalt_id", sa.Uuid(), nullable=False),
        sa.Column("eigentuemer_id", sa.Uuid(), nullable=False),
        sa.Column("konto_id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.LargeBinary(), nullable=False),
        sa.Column("bank", sa.LargeBinary(), nullable=True),
        sa.Column("schluesselversion", sa.Integer(), nullable=False),
        sa.Column("geschlossen_am", sa.Date(), nullable=True),
        sa.Column(
            "angelegt_am",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint("schluesselversion >= 1", name=op.f("ck_depot_schluesselversion")),
        sa.ForeignKeyConstraint(
            ["eigentuemer_id", "haushalt_id"],
            ["benutzer.id", "benutzer.haushalt_id"],
            name=op.f("fk_depot_eigentuemer_id_benutzer"),
        ),
        sa.ForeignKeyConstraint(
            ["haushalt_id"], ["haushalt.id"], name=op.f("fk_depot_haushalt_id_haushalt")
        ),
        sa.ForeignKeyConstraint(["konto_id"], ["konto.id"], name=op.f("fk_depot_konto_id_konto")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_depot")),
        sa.UniqueConstraint("id", "eigentuemer_id", name=op.f("uq_depot_id")),
        sa.UniqueConstraint("konto_id", name=op.f("uq_depot_konto_id")),
    )
    op.create_index(op.f("ix_depot_eigentuemer_id"), "depot", ["eigentuemer_id"])
    op.create_index(op.f("ix_depot_haushalt_id"), "depot", ["haushalt_id"])
    op.create_table(
        "wertpapier",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("haushalt_id", sa.Uuid(), nullable=False),
        sa.Column("eigentuemer_id", sa.Uuid(), nullable=False),
        sa.Column("isin", sa.Text(), nullable=False),
        sa.Column("name", sa.LargeBinary(), nullable=False),
        sa.Column("schluesselversion", sa.Integer(), nullable=False),
        sa.Column("art", sa.Text(), nullable=False),
        sa.Column(
            "angelegt_am",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "art IN ('etf', 'fonds', 'aktie', 'anleihe', 'sonstiges')",
            name=op.f("ck_wertpapier_art"),
        ),
        sa.CheckConstraint("isin ~ '^[A-Z]{2}[A-Z0-9]{9}[0-9]$'", name=op.f("ck_wertpapier_isin")),
        sa.CheckConstraint("schluesselversion >= 1", name=op.f("ck_wertpapier_schluesselversion")),
        sa.ForeignKeyConstraint(
            ["eigentuemer_id", "haushalt_id"],
            ["benutzer.id", "benutzer.haushalt_id"],
            name=op.f("fk_wertpapier_eigentuemer_id_benutzer"),
        ),
        sa.ForeignKeyConstraint(
            ["haushalt_id"], ["haushalt.id"], name=op.f("fk_wertpapier_haushalt_id_haushalt")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_wertpapier")),
        sa.UniqueConstraint("eigentuemer_id", "isin", name=op.f("uq_wertpapier_eigentuemer_id")),
        sa.UniqueConstraint("id", "eigentuemer_id", name=op.f("uq_wertpapier_id")),
    )
    op.create_index(op.f("ix_wertpapier_haushalt_id"), "wertpapier", ["haushalt_id"])
    op.create_table(
        "depot_vorgang",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("depot_id", sa.Uuid(), nullable=False),
        sa.Column("wertpapier_id", sa.Uuid(), nullable=True),
        sa.Column("art", sa.Text(), nullable=False),
        sa.Column("tag", sa.Date(), nullable=False),
        sa.Column("laufnummer", sa.Integer(), nullable=False),
        sa.Column("stueck", sa.Numeric(19, 8), nullable=True),
        sa.Column("betrag", sa.Numeric(19, 4), nullable=True),
        sa.Column("gebuehr", sa.Numeric(19, 4), nullable=False),
        sa.Column("steuer", sa.Numeric(19, 4), nullable=False),
        sa.Column("verhaeltnis_neu", sa.Numeric(19, 8), nullable=True),
        sa.Column("verhaeltnis_alt", sa.Numeric(19, 8), nullable=True),
        sa.Column("einstand", sa.Numeric(19, 4), nullable=True),
        sa.Column("angeschafft_am", sa.Date(), nullable=True),
        sa.Column("fremdwaehrung", sa.Text(), nullable=True),
        sa.Column("umrechnungskurs", sa.Numeric(19, 8), nullable=True),
        sa.Column("notiz", sa.LargeBinary(), nullable=True),
        sa.Column("schluesselversion", sa.Integer(), nullable=True),
        sa.Column("buchung_id", sa.Uuid(), nullable=True),
        sa.Column("storniert_am", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "angelegt_am",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "(art = 'teilung') = (verhaeltnis_neu IS NOT NULL) AND (verhaeltnis_neu IS "
            "NULL) = (verhaeltnis_alt IS NULL) AND (verhaeltnis_neu IS NULL OR "
            "(verhaeltnis_neu > 0 AND verhaeltnis_alt > 0))",
            name=op.f("ck_depot_vorgang_verhaeltnis"),
        ),
        sa.CheckConstraint(
            "(art IN ('kauf', 'verkauf', 'ausschuettung')) = (betrag IS NOT NULL) AND "
            "(betrag IS NULL OR betrag > 0)",
            name=op.f("ck_depot_vorgang_betrag"),
        ),
        sa.CheckConstraint(
            "(art IN ('kauf', 'verkauf', 'einbuchung', 'ausbuchung')) = (stueck IS NOT "
            "NULL) AND (stueck IS NULL OR stueck > 0)",
            name=op.f("ck_depot_vorgang_stueck"),
        ),
        sa.CheckConstraint(
            "(fremdwaehrung IS NULL OR fremdwaehrung ~ '^[A-Z]{3}$') AND (umrechnungskurs "
            "IS NULL OR (umrechnungskurs > 0 AND fremdwaehrung IS NOT NULL))",
            name=op.f("ck_depot_vorgang_fremdwaehrung"),
        ),
        sa.CheckConstraint(
            "(steuer = 0 OR art IN ('kauf', 'verkauf', 'ausschuettung', 'steuer')) AND "
            "(art <> 'steuer' OR steuer <> 0)",
            name=op.f("ck_depot_vorgang_steuer"),
        ),
        sa.CheckConstraint(
            "art = 'einbuchung' OR (einstand IS NULL AND angeschafft_am IS NULL)",
            name=op.f("ck_depot_vorgang_nur_einbuchung"),
        ),
        sa.CheckConstraint(
            "art IN ('kauf', 'verkauf', 'ausschuettung', 'gebuehr', 'steuer', "
            "'einbuchung', 'ausbuchung', 'teilung')",
            name=op.f("ck_depot_vorgang_art"),
        ),
        sa.CheckConstraint(
            "gebuehr >= 0 AND (gebuehr = 0 OR art IN ('kauf', 'verkauf', 'ausschuettung', "
            "'gebuehr')) AND (art <> 'gebuehr' OR gebuehr > 0)",
            name=op.f("ck_depot_vorgang_gebuehr"),
        ),
        sa.CheckConstraint(
            "wertpapier_id IS NOT NULL OR art IN ('gebuehr', 'steuer')",
            name=op.f("ck_depot_vorgang_wertpapier"),
        ),
        sa.CheckConstraint(
            "(schluesselversion IS NULL) = (notiz IS NULL)",
            name=op.f("ck_depot_vorgang_texte_version"),
        ),
        sa.CheckConstraint(
            "angeschafft_am IS NULL OR angeschafft_am <= tag",
            name=op.f("ck_depot_vorgang_angeschafft_am"),
        ),
        sa.CheckConstraint(
            "einstand IS NULL OR einstand >= 0", name=op.f("ck_depot_vorgang_einstand")
        ),
        sa.CheckConstraint(
            "schluesselversion >= 1", name=op.f("ck_depot_vorgang_schluesselversion")
        ),
        sa.CheckConstraint(
            "storniert_am IS NULL OR buchung_id IS NULL",
            name=op.f("ck_depot_vorgang_geltende_buchung"),
        ),
        sa.ForeignKeyConstraint(
            ["buchung_id"], ["buchung.id"], name=op.f("fk_depot_vorgang_buchung_id_buchung")
        ),
        sa.ForeignKeyConstraint(
            ["depot_id"], ["depot.id"], name=op.f("fk_depot_vorgang_depot_id_depot")
        ),
        sa.ForeignKeyConstraint(
            ["wertpapier_id"],
            ["wertpapier.id"],
            name=op.f("fk_depot_vorgang_wertpapier_id_wertpapier"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_depot_vorgang")),
        sa.UniqueConstraint("buchung_id", name=op.f("uq_depot_vorgang_buchung_id")),
    )
    op.create_index(op.f("ix_depot_vorgang_depot_id"), "depot_vorgang", ["depot_id"])
    op.create_index(op.f("ix_depot_vorgang_wertpapier_id"), "depot_vorgang", ["wertpapier_id"])
    op.create_index(
        "uq_depot_vorgang_laufnummer",
        "depot_vorgang",
        ["depot_id", "laufnummer"],
        unique=True,
        postgresql_where=sa.text("storniert_am IS NULL"),
    )
    op.create_table(
        "kurs",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("wertpapier_id", sa.Uuid(), nullable=False),
        sa.Column("tag", sa.Date(), nullable=False),
        sa.Column("kurs", sa.Numeric(19, 8), nullable=False),
        sa.CheckConstraint("kurs >= 0", name=op.f("ck_kurs_kurs")),
        sa.ForeignKeyConstraint(
            ["wertpapier_id"],
            ["wertpapier.id"],
            name=op.f("fk_kurs_wertpapier_id_wertpapier"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_kurs")),
        sa.UniqueConstraint("wertpapier_id", "tag", name=op.f("uq_kurs_wertpapier_id")),
    )
    op.create_table(
        "sparplan",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("depot_id", sa.Uuid(), nullable=False),
        sa.Column("wertpapier_id", sa.Uuid(), nullable=False),
        sa.Column("betrag", sa.Numeric(19, 4), nullable=False),
        sa.Column("rhythmus", sa.Text(), nullable=False),
        sa.Column("beginn", sa.Date(), nullable=False),
        sa.Column("ende", sa.Date(), nullable=True),
        sa.Column(
            "angelegt_am",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "rhythmus IN ('monatlich', 'vierteljaehrlich', 'halbjaehrlich', 'jaehrlich', "
            "'einmalig')",
            name=op.f("ck_sparplan_rhythmus"),
        ),
        sa.CheckConstraint("betrag > 0", name=op.f("ck_sparplan_betrag")),
        sa.CheckConstraint("ende IS NULL OR ende >= beginn", name=op.f("ck_sparplan_zeitraum")),
        sa.ForeignKeyConstraint(
            ["depot_id"], ["depot.id"], name=op.f("fk_sparplan_depot_id_depot")
        ),
        sa.ForeignKeyConstraint(
            ["wertpapier_id"], ["wertpapier.id"], name=op.f("fk_sparplan_wertpapier_id_wertpapier")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_sparplan")),
    )
    op.create_index(op.f("ix_sparplan_depot_id"), "sparplan", ["depot_id"])
    op.create_index(op.f("ix_sparplan_wertpapier_id"), "sparplan", ["wertpapier_id"])

    for tabelle, (entitaet, loeschbar, spalten) in TABELLEN.items():
        rechte = "SELECT, INSERT, DELETE" if loeschbar else "SELECT, INSERT"
        op.execute(f"GRANT {rechte} ON public.{tabelle} TO {APP}")
        op.execute(f"GRANT UPDATE ({spalten}) ON public.{tabelle} TO {APP}")
        op.execute(
            "CREATE CONSTRAINT TRIGGER audit_log AFTER INSERT OR UPDATE OR DELETE"
            f" ON public.{tabelle} DEFERRABLE INITIALLY DEFERRED FOR EACH ROW"
            f" EXECUTE FUNCTION public.kern_audit('{entitaet}')"
        )
        op.execute(f"ALTER TABLE public.{tabelle} ENABLE ALWAYS TRIGGER audit_log")

    op.execute(ZUGEHOERIG)
    op.execute(STORNO_BLEIBT)
    for funktion in ("depot_zugehoerig", "depot_storno_bleibt"):
        op.execute(f"REVOKE ALL ON FUNCTION public.{funktion}() FROM PUBLIC")
    for tabelle in ("depot", "depot_vorgang", "sparplan"):
        _trigger(tabelle, "zugehoerig", "INSERT OR UPDATE", "depot_zugehoerig")
    _trigger("depot_vorgang", "storno_bleibt", "UPDATE", "depot_storno_bleibt")


def downgrade() -> None:
    op.execute("LOCK TABLE public.depot, public.wertpapier IN ACCESS EXCLUSIVE MODE")
    op.execute(
        "DO $$ BEGIN"
        " IF EXISTS (SELECT 1 FROM public.depot) OR EXISTS (SELECT 1 FROM public.wertpapier) THEN"
        " RAISE EXCEPTION USING"
        " MESSAGE = 'Rückweg von 0048 würde Depots und Wertpapiere löschen; abgebrochen.',"
        " ERRCODE = 'object_not_in_prerequisite_state';"
        " END IF;"
        " END $$"
    )
    for tabelle in ("sparplan", "kurs", "depot_vorgang", "wertpapier", "depot"):
        op.drop_table(tabelle)
    op.execute("DROP FUNCTION public.depot_storno_bleibt()")
    op.execute("DROP FUNCTION public.depot_zugehoerig()")
