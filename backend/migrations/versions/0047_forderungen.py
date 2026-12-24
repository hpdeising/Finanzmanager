# SPDX-License-Identifier: AGPL-3.0-or-later
"""Eigene Forderungen (M9h).

Revision: 0047
Vorgänger: 0046

Umsetzung von Fachkonzept Kap. 4.2, 4.5 und 11.1 und E-70.

- schuldner, forderung: gehören dem, der sie anlegt; Texte verschlüsselt (E-62).
- forderung_konto, forderung_bestandteil, forderung_zinsregel, forderung_titel,
  forderung_ereignis: Inhalt der Forderung; Bestandteile und Zahlungen verweisen auf ihre Buchung.
- forderung_dokument, forderung_wiedervorlage: Dokumente und eingetragene Termine.

Rechte der Laufzeitrolle (E-19): Eigentümer, Haushalt und Zuordnung zur Forderung ändern sich nie.
Ein Bestandteil wird nur storniert, eine Zahlung nie geändert oder gelöscht. Das Audit-Log
protokolliert alle Tabellen.

Trigger: Ein Dokument gehört zu einer Akte, einem Gläubiger oder einer Forderung, nie zu zweien.
Dafür kennt ``verbindlichkeiten_dokument_einmal`` (Migration 0031) nun auch Forderungen. Konten,
Buchungen und Dokument einer Forderung gehören zu ihrem Haushalt.

Rückweg: Er bricht ab, sobald es einen Schuldner gibt, und stellt die Funktion aus 0031 wieder her.
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0047"
down_revision: str | tuple[str, ...] | None = "0046"
branch_labels: str | tuple[str, ...] | None = None
depends_on: str | tuple[str, ...] | None = None

APP = "finanzmanager_app"
# Tabelle: Spalte der Entität im Audit-Log, löschbar, änderbare Spalten.
TABELLEN = {
    "schuldner": ("id", True, "name, anschrift, kontakt, notiz, schluesselversion"),
    "forderung": (
        "id",
        False,
        "schuldner_id, bezeichnung, rechtsgrund, notiz, schluesselversion, anrechnung,"
        " reihenfolge, tageszaehlung, zinsbeginn, zahltag, teilung, p01, p02, p17,"
        " irrtuemlich_am",
    ),
    "forderung_konto": ("forderung_id", False, ""),
    "forderung_bestandteil": (
        "id",
        False,
        "bezeichnung, schluesselversion, faellig_am, kenntnis_am, storniert_am",
    ),
    "forderung_zinsregel": ("bestandteil_id", True, ""),
    "forderung_titel": (
        "forderung_id",
        True,
        "art, stelle, aktenzeichen, schluesselversion, land, erlassen_am",
    ),
    "forderung_ereignis": ("id", True, ""),
    "forderung_dokument": (
        "forderung_id",
        True,
        "bezeichnung, schluesselversion, datum_schreiben, versendet_am",
    ),
    "forderung_wiedervorlage": (
        "id",
        True,
        "betreff, notiz, schluesselversion, faellig_am, erledigt_am",
    ),
}

DOKUMENT_EINMAL_KOPF = """
CREATE OR REPLACE FUNCTION public.verbindlichkeiten_dokument_einmal() RETURNS trigger
LANGUAGE plpgsql SET search_path = pg_catalog, pg_temp AS $$
BEGIN
    PERFORM pg_advisory_xact_lock(
        hashtextextended('verbindlichkeiten.dokument/' || NEW.dokument_id::text, 0));
"""
DOKUMENT_EINMAL_BIS_0046 = """
    IF (TG_TABLE_NAME = 'akte_dokument' AND EXISTS (
            SELECT 1 FROM public.glaeubiger_dokument WHERE dokument_id = NEW.dokument_id))
       OR (TG_TABLE_NAME = 'glaeubiger_dokument' AND EXISTS (
            SELECT 1 FROM public.akte_dokument WHERE dokument_id = NEW.dokument_id)) THEN
        RAISE EXCEPTION USING
            MESSAGE = 'Ein Dokument gehört zu einer Akte oder zu einem Gläubiger, nie zu beiden'
                ' (Fachkonzept E-57).',
            ERRCODE = 'unique_violation',
            CONSTRAINT = 'dokument_akte_oder_glaeubiger', TABLE = TG_TABLE_NAME;
    END IF;
"""
DOKUMENT_EINMAL_AB_0047 = """
    IF (TG_TABLE_NAME <> 'akte_dokument' AND EXISTS (
            SELECT 1 FROM public.akte_dokument WHERE dokument_id = NEW.dokument_id))
       OR (TG_TABLE_NAME <> 'glaeubiger_dokument' AND EXISTS (
            SELECT 1 FROM public.glaeubiger_dokument WHERE dokument_id = NEW.dokument_id))
       OR (TG_TABLE_NAME <> 'forderung_dokument' AND EXISTS (
            SELECT 1 FROM public.forderung_dokument WHERE dokument_id = NEW.dokument_id)) THEN
        RAISE EXCEPTION USING
            MESSAGE = 'Ein Dokument gehört zu einer Akte, zu einem Gläubiger oder zu einer'
                ' Forderung, nie zu zweien (Fachkonzept E-57, E-70).',
            ERRCODE = 'unique_violation',
            CONSTRAINT = 'dokument_akte_oder_glaeubiger', TABLE = TG_TABLE_NAME;
    END IF;
"""
DOKUMENT_EINMAL_REST = """
    -- Verschachtelt: akte_dokument hat die Spalten des Gläubigers nicht.
    IF TG_TABLE_NAME = 'glaeubiger_dokument' THEN
        IF NOT EXISTS (
            SELECT 1
              FROM public.glaeubiger AS g
              JOIN public.dokument AS d ON d.haushalt_id = g.haushalt_id
              JOIN public.benutzer AS b ON b.haushalt_id = g.haushalt_id
             WHERE g.id = NEW.glaeubiger_id AND d.id = NEW.dokument_id
               AND b.id = NEW.eigentuemer_id
        ) THEN
            RAISE EXCEPTION USING
                MESSAGE = 'Dokument, Gläubiger und Eigentümer gehören zum selben Haushalt'
                    ' (Fachkonzept E-57).',
                ERRCODE = 'foreign_key_violation',
                CONSTRAINT = 'glaeubiger_dokument_haushalt', TABLE = 'glaeubiger_dokument';
        END IF;
    END IF;
    RETURN NEW;
END
$$
"""

# Verweise auf Konto, Buchung und Dokument bleiben im Haushalt der Forderung.
HAUSHALT = """
CREATE FUNCTION public.forderungen_haushalt() RETURNS trigger
LANGUAGE plpgsql SET search_path = pg_catalog, pg_temp AS $$
DECLARE
    v_haushalt uuid;
    v_passt boolean := true;
BEGIN
    SELECT haushalt_id INTO v_haushalt FROM public.forderung WHERE id = NEW.forderung_id;
    IF NOT FOUND THEN
        RETURN NEW;  -- meldet der Fremdschlüssel
    END IF;
    IF TG_TABLE_NAME = 'forderung_konto' THEN
        v_passt := EXISTS (SELECT 1 FROM public.konto
            WHERE id = NEW.konto_id AND haushalt_id = v_haushalt);
    ELSIF TG_TABLE_NAME = 'forderung_bestandteil' THEN
        v_passt := EXISTS (SELECT 1 FROM public.forderung_konto
                WHERE konto_id = NEW.konto_id AND forderung_id = NEW.forderung_id)
            AND EXISTS (SELECT 1 FROM public.buchung
                WHERE id = NEW.buchung_id AND haushalt_id = v_haushalt);
    ELSIF TG_TABLE_NAME = 'forderung_ereignis' THEN
        v_passt := NEW.buchung_id IS NULL OR EXISTS (SELECT 1 FROM public.buchung
            WHERE id = NEW.buchung_id AND haushalt_id = v_haushalt);
    ELSIF TG_TABLE_NAME = 'forderung_dokument' THEN
        v_passt := EXISTS (SELECT 1 FROM public.dokument
            WHERE id = NEW.dokument_id AND haushalt_id = v_haushalt);
    END IF;
    IF NOT v_passt THEN
        RAISE EXCEPTION USING
            MESSAGE = 'Konto, Buchung und Dokument gehören zur Forderung und ihrem Haushalt'
                ' (Fachkonzept E-70).',
            ERRCODE = 'foreign_key_violation',
            CONSTRAINT = TG_TABLE_NAME || '_haushalt', TABLE = TG_TABLE_NAME;
    END IF;
    RETURN NEW;
END
$$
"""

# Eine Zahlung verschwindet nie; korrigiert wird durch Storno ihrer Buchung (E-26).
ZAHLUNG_BLEIBT = """
CREATE FUNCTION public.forderungen_zahlung_bleibt() RETURNS trigger
LANGUAGE plpgsql SET search_path = pg_catalog, pg_temp AS $$
BEGIN
    IF OLD.buchung_id IS NOT NULL THEN
        RAISE EXCEPTION USING
            MESSAGE = 'Eine Zahlung wird nicht gelöscht, sondern storniert (Fachkonzept E-26).',
            ERRCODE = 'restrict_violation',
            CONSTRAINT = 'forderung_ereignis_zahlung_bleibt', TABLE = 'forderung_ereignis';
    END IF;
    RETURN OLD;
END
$$
"""
MIT_HAUSHALT = (
    "forderung_konto",
    "forderung_bestandteil",
    "forderung_ereignis",
    "forderung_dokument",
)


def _trigger(tabelle: str, name: str, wann: str, funktion: str) -> None:
    op.execute(
        f"CREATE TRIGGER {name} BEFORE {wann} ON public.{tabelle}"
        f" FOR EACH ROW EXECUTE FUNCTION public.{funktion}()"
    )
    # ENABLE ALWAYS: Der Trigger feuert auch bei session_replication_role = replica.
    op.execute(f"ALTER TABLE public.{tabelle} ENABLE ALWAYS TRIGGER {name}")


def upgrade() -> None:
    op.create_table(
        "schuldner",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("haushalt_id", sa.Uuid(), nullable=False),
        sa.Column("eigentuemer_id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.LargeBinary(), nullable=False),
        sa.Column("anschrift", sa.LargeBinary(), nullable=True),
        sa.Column("kontakt", sa.LargeBinary(), nullable=True),
        sa.Column("notiz", sa.LargeBinary(), nullable=True),
        sa.Column("schluesselversion", sa.Integer(), nullable=False),
        sa.Column(
            "angelegt_am",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint("schluesselversion >= 1", name=op.f("ck_schuldner_schluesselversion")),
        sa.ForeignKeyConstraint(
            ["eigentuemer_id", "haushalt_id"],
            ["benutzer.id", "benutzer.haushalt_id"],
            name=op.f("fk_schuldner_eigentuemer_id_benutzer"),
        ),
        sa.ForeignKeyConstraint(
            ["haushalt_id"], ["haushalt.id"], name=op.f("fk_schuldner_haushalt_id_haushalt")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_schuldner")),
        sa.UniqueConstraint("id", "eigentuemer_id", name=op.f("uq_schuldner_id")),
    )
    op.create_index(op.f("ix_schuldner_eigentuemer_id"), "schuldner", ["eigentuemer_id"])
    op.create_index(op.f("ix_schuldner_haushalt_id"), "schuldner", ["haushalt_id"])
    op.create_table(
        "forderung",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("haushalt_id", sa.Uuid(), nullable=False),
        sa.Column("eigentuemer_id", sa.Uuid(), nullable=False),
        sa.Column("schuldner_id", sa.Uuid(), nullable=False),
        sa.Column("bezeichnung", sa.LargeBinary(), nullable=False),
        sa.Column("rechtsgrund", sa.LargeBinary(), nullable=True),
        sa.Column("notiz", sa.LargeBinary(), nullable=True),
        sa.Column("schluesselversion", sa.Integer(), nullable=False),
        sa.Column("anrechnung", sa.Text(), nullable=False),
        sa.Column("reihenfolge", sa.ARRAY(sa.Text()), nullable=True),
        sa.Column("tageszaehlung", sa.Text(), nullable=False),
        sa.Column("zinsbeginn", sa.Text(), nullable=False),
        sa.Column("zahltag", sa.Text(), nullable=False),
        sa.Column("teilung", sa.Text(), nullable=False),
        sa.Column("p01", sa.Text(), nullable=False),
        sa.Column("p02", sa.Text(), nullable=False),
        sa.Column("p17", sa.Text(), nullable=False),
        sa.Column("eroeffnet_am", sa.Date(), nullable=False),
        sa.Column("irrtuemlich_am", sa.Date(), nullable=True),
        sa.Column(
            "angelegt_am",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "(anrechnung = 'individuell') = (reihenfolge IS NOT NULL)",
            name=op.f("ck_forderung_reihenfolge_individuell"),
        ),
        sa.CheckConstraint(
            "anrechnung IN ('bgb_367', 'individuell')", name=op.f("ck_forderung_anrechnung")
        ),
        sa.CheckConstraint(
            "p01 IN ('frueheres_ende', 'verschieben', 'nicht_verschieben')",
            name=op.f("ck_forderung_p01"),
        ),
        sa.CheckConstraint(
            "p02 IN ('frueheres_ende', 'alle', 'angerechnete')", name=op.f("ck_forderung_p02")
        ),
        sa.CheckConstraint(
            "p17 IN ('frueheres_ende', 'neubeginn', 'kein_neubeginn')",
            name=op.f("ck_forderung_p17"),
        ),
        sa.CheckConstraint(
            "reihenfolge IS NULL OR (cardinality(reihenfolge) = 3 AND reihenfolge @> "
            "ARRAY['kosten', 'zinsen', 'hauptforderung'])",
            name=op.f("ck_forderung_reihenfolge_gruppen"),
        ),
        sa.CheckConstraint(
            "tageszaehlung IN ('act_365', 'act_act', 'act_360', '30_360')",
            name=op.f("ck_forderung_tageszaehlung"),
        ),
        sa.CheckConstraint(
            "teilung IN ('kalender', 'satzwechsel')", name=op.f("ck_forderung_teilung")
        ),
        sa.CheckConstraint(
            "zahltag IN ('alter_betrag', 'verminderter_betrag')", name=op.f("ck_forderung_zahltag")
        ),
        sa.CheckConstraint(
            "zinsbeginn IN ('genannter_tag', 'folgetag')", name=op.f("ck_forderung_zinsbeginn")
        ),
        sa.CheckConstraint("schluesselversion >= 1", name=op.f("ck_forderung_schluesselversion")),
        sa.ForeignKeyConstraint(
            ["eigentuemer_id", "haushalt_id"],
            ["benutzer.id", "benutzer.haushalt_id"],
            name=op.f("fk_forderung_eigentuemer_id_benutzer"),
        ),
        sa.ForeignKeyConstraint(
            ["haushalt_id"], ["haushalt.id"], name=op.f("fk_forderung_haushalt_id_haushalt")
        ),
        sa.ForeignKeyConstraint(
            ["schuldner_id", "eigentuemer_id"],
            ["schuldner.id", "schuldner.eigentuemer_id"],
            name=op.f("fk_forderung_schuldner_id_schuldner"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_forderung")),
        sa.UniqueConstraint("id", "haushalt_id", name=op.f("uq_forderung_id")),
    )
    op.create_index(op.f("ix_forderung_eigentuemer_id"), "forderung", ["eigentuemer_id"])
    op.create_index(op.f("ix_forderung_haushalt_id"), "forderung", ["haushalt_id"])
    op.create_index(op.f("ix_forderung_schuldner_id"), "forderung", ["schuldner_id"])
    op.create_table(
        "forderung_bestandteil",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("forderung_id", sa.Uuid(), nullable=False),
        sa.Column("kennung", sa.Text(), nullable=False),
        sa.Column("bezeichnung", sa.LargeBinary(), nullable=True),
        sa.Column("schluesselversion", sa.Integer(), nullable=True),
        sa.Column("art", sa.Text(), nullable=False),
        sa.Column("konto_id", sa.Uuid(), nullable=False),
        sa.Column("buchung_id", sa.Uuid(), nullable=False),
        sa.Column("ursprungsbetrag", sa.Numeric(19, 4), nullable=False),
        sa.Column("entstanden_am", sa.Date(), nullable=True),
        sa.Column("faellig_am", sa.Date(), nullable=True),
        sa.Column("kenntnis_am", sa.Date(), nullable=True),
        sa.Column("storniert_am", sa.Date(), nullable=True),
        sa.Column("laufnummer", sa.BigInteger(), sa.Identity(always=True), nullable=False),
        sa.CheckConstraint(
            "art IN ('hauptforderung', 'zinsen', 'kosten_vorgerichtlich', "
            "'kosten_verfahren', 'kosten_vollstreckung')",
            name=op.f("ck_forderung_bestandteil_art"),
        ),
        sa.CheckConstraint(
            "kennung <> ''", name=op.f("ck_forderung_bestandteil_kennung_nicht_leer")
        ),
        sa.CheckConstraint(
            "(schluesselversion IS NULL) = (bezeichnung IS NULL)",
            name=op.f("ck_forderung_bestandteil_texte_version"),
        ),
        sa.CheckConstraint(
            "schluesselversion >= 1", name=op.f("ck_forderung_bestandteil_schluesselversion")
        ),
        sa.CheckConstraint(
            "ursprungsbetrag > 0", name=op.f("ck_forderung_bestandteil_ursprungsbetrag_positiv")
        ),
        sa.ForeignKeyConstraint(
            ["buchung_id"], ["buchung.id"], name=op.f("fk_forderung_bestandteil_buchung_id_buchung")
        ),
        sa.ForeignKeyConstraint(
            ["forderung_id"],
            ["forderung.id"],
            name=op.f("fk_forderung_bestandteil_forderung_id_forderung"),
        ),
        sa.ForeignKeyConstraint(
            ["konto_id"], ["konto.id"], name=op.f("fk_forderung_bestandteil_konto_id_konto")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_forderung_bestandteil")),
        sa.UniqueConstraint("buchung_id", name=op.f("uq_forderung_bestandteil_buchung_id")),
        sa.UniqueConstraint(
            "forderung_id", "kennung", name=op.f("uq_forderung_bestandteil_forderung_id")
        ),
        sa.UniqueConstraint("konto_id", name=op.f("uq_forderung_bestandteil_konto_id")),
    )
    op.create_index(
        op.f("ix_forderung_bestandteil_forderung_id"), "forderung_bestandteil", ["forderung_id"]
    )
    op.create_table(
        "forderung_dokument",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("forderung_id", sa.Uuid(), nullable=False),
        sa.Column("dokument_id", sa.Uuid(), nullable=False),
        sa.Column("bezeichnung", sa.LargeBinary(), nullable=True),
        sa.Column("schluesselversion", sa.Integer(), nullable=True),
        sa.Column("datum_schreiben", sa.Date(), nullable=True),
        sa.Column("versendet_am", sa.Date(), nullable=True),
        sa.Column("entwurf", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.CheckConstraint(
            "(schluesselversion IS NULL) = (bezeichnung IS NULL)",
            name=op.f("ck_forderung_dokument_texte_version"),
        ),
        sa.CheckConstraint(
            "schluesselversion >= 1", name=op.f("ck_forderung_dokument_schluesselversion")
        ),
        sa.ForeignKeyConstraint(
            ["dokument_id"],
            ["dokument.id"],
            name=op.f("fk_forderung_dokument_dokument_id_dokument"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["forderung_id"],
            ["forderung.id"],
            name=op.f("fk_forderung_dokument_forderung_id_forderung"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_forderung_dokument")),
        sa.UniqueConstraint("dokument_id", name=op.f("uq_forderung_dokument_dokument_id")),
    )
    op.create_index(
        op.f("ix_forderung_dokument_forderung_id"), "forderung_dokument", ["forderung_id"]
    )
    op.create_table(
        "forderung_konto",
        sa.Column("forderung_id", sa.Uuid(), nullable=False),
        sa.Column("konto_id", sa.Uuid(), nullable=False),
        sa.ForeignKeyConstraint(
            ["forderung_id"],
            ["forderung.id"],
            name=op.f("fk_forderung_konto_forderung_id_forderung"),
        ),
        sa.ForeignKeyConstraint(
            ["konto_id"], ["konto.id"], name=op.f("fk_forderung_konto_konto_id_konto")
        ),
        sa.PrimaryKeyConstraint("forderung_id", "konto_id", name=op.f("pk_forderung_konto")),
        sa.UniqueConstraint("konto_id", name=op.f("uq_forderung_konto_konto_id")),
    )
    op.create_table(
        "forderung_titel",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("forderung_id", sa.Uuid(), nullable=False),
        sa.Column("art", sa.Text(), nullable=False),
        sa.Column("stelle", sa.LargeBinary(), nullable=True),
        sa.Column("aktenzeichen", sa.LargeBinary(), nullable=True),
        sa.Column("schluesselversion", sa.Integer(), nullable=True),
        sa.Column("land", sa.Text(), nullable=True),
        sa.Column("erlassen_am", sa.Date(), nullable=True),
        sa.Column(
            "angelegt_am",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("laufnummer", sa.BigInteger(), sa.Identity(always=True), nullable=False),
        sa.CheckConstraint(
            "art IN ('vollstreckungsbescheid', 'urteil', 'versaeumnisurteil', "
            "'kostenfestsetzungsbeschluss', 'vergleich_gerichtlich', "
            "'vollstreckbare_urkunde', 'sonstiger')",
            name=op.f("ck_forderung_titel_art"),
        ),
        sa.CheckConstraint("land ~ '^[A-Z]{2}$'", name=op.f("ck_forderung_titel_land")),
        sa.CheckConstraint(
            "(schluesselversion IS NULL) = (stelle IS NULL AND aktenzeichen IS NULL)",
            name=op.f("ck_forderung_titel_texte_version"),
        ),
        sa.CheckConstraint(
            "schluesselversion >= 1", name=op.f("ck_forderung_titel_schluesselversion")
        ),
        sa.ForeignKeyConstraint(
            ["forderung_id"],
            ["forderung.id"],
            name=op.f("fk_forderung_titel_forderung_id_forderung"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_forderung_titel")),
        sa.UniqueConstraint("forderung_id", "id", name=op.f("uq_forderung_titel_forderung_id")),
    )
    op.create_index(op.f("ix_forderung_titel_forderung_id"), "forderung_titel", ["forderung_id"])
    op.create_table(
        "forderung_wiedervorlage",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("forderung_id", sa.Uuid(), nullable=False),
        sa.Column("betreff", sa.LargeBinary(), nullable=False),
        sa.Column("notiz", sa.LargeBinary(), nullable=True),
        sa.Column("schluesselversion", sa.Integer(), nullable=False),
        sa.Column("faellig_am", sa.Date(), nullable=False),
        sa.Column("erledigt_am", sa.Date(), nullable=True),
        sa.Column(
            "angelegt_am",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "schluesselversion >= 1", name=op.f("ck_forderung_wiedervorlage_schluesselversion")
        ),
        sa.ForeignKeyConstraint(
            ["forderung_id"],
            ["forderung.id"],
            name=op.f("fk_forderung_wiedervorlage_forderung_id_forderung"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_forderung_wiedervorlage")),
    )
    op.create_index(
        op.f("ix_forderung_wiedervorlage_forderung_id"), "forderung_wiedervorlage", ["forderung_id"]
    )
    op.create_table(
        "forderung_ereignis",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("forderung_id", sa.Uuid(), nullable=False),
        sa.Column("typ", sa.Text(), nullable=False),
        sa.Column("datum", sa.Date(), nullable=False),
        sa.Column(
            "details",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column("buchung_id", sa.Uuid(), nullable=True),
        sa.Column("titel_id", sa.Uuid(), nullable=True),
        sa.Column(
            "erfasst_am",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "(typ = 'zahlung') = (buchung_id IS NOT NULL)",
            name=op.f("ck_forderung_ereignis_buchung_bei_zahlung"),
        ),
        sa.CheckConstraint(
            "jsonb_typeof(details) = 'object'", name=op.f("ck_forderung_ereignis_details_objekt")
        ),
        sa.CheckConstraint(
            "typ IN ('zahlung', 'zahlung_zurueckgegeben', 'erlass', "
            "'ratenplan_vereinbart', 'ratenplan_beendet', 'anerkenntnis', "
            "'vollstreckungsantrag', 'vollstreckungshandlung', 'zustellung_mahnbescheid', "
            "'mahnverfahren_ohne_titel_beendet', 'letzte_verfahrenshandlung', "
            "'zustellung_vollstreckungsbescheid', 'einspruch', 'zustellung_urteil', "
            "'zustellung_kostenfestsetzungsbeschluss', 'sofortige_beschwerde', "
            "'erinnerung', 'rechtskraft', 'errichtung_titel')",
            name=op.f("ck_forderung_ereignis_typ"),
        ),
        sa.ForeignKeyConstraint(
            ["buchung_id"], ["buchung.id"], name=op.f("fk_forderung_ereignis_buchung_id_buchung")
        ),
        sa.ForeignKeyConstraint(
            ["forderung_id", "titel_id"],
            ["forderung_titel.forderung_id", "forderung_titel.id"],
            name=op.f("fk_forderung_ereignis_forderung_id_forderung_titel"),
        ),
        sa.ForeignKeyConstraint(
            ["forderung_id"],
            ["forderung.id"],
            name=op.f("fk_forderung_ereignis_forderung_id_forderung"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_forderung_ereignis")),
        sa.UniqueConstraint("buchung_id", name=op.f("uq_forderung_ereignis_buchung_id")),
    )
    op.create_index(
        op.f("ix_forderung_ereignis_forderung_id"), "forderung_ereignis", ["forderung_id"]
    )
    op.create_index(op.f("ix_forderung_ereignis_titel_id"), "forderung_ereignis", ["titel_id"])
    op.create_table(
        "forderung_zinsregel",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("bestandteil_id", sa.Uuid(), nullable=False),
        sa.Column("typ", sa.Text(), nullable=False),
        sa.Column("aufschlag", sa.Numeric(), nullable=True),
        sa.Column("satz", sa.Numeric(), nullable=True),
        sa.Column("ab", sa.Date(), nullable=True),
        sa.Column("bis", sa.Date(), nullable=True),
        sa.CheckConstraint(
            "(typ = 'basiszins_plus') = (aufschlag IS NOT NULL)",
            name=op.f("ck_forderung_zinsregel_aufschlag"),
        ),
        sa.CheckConstraint(
            "(typ = 'fest') = (satz IS NOT NULL)", name=op.f("ck_forderung_zinsregel_satz")
        ),
        sa.CheckConstraint(
            "typ <> 'keine' OR bis IS NULL", name=op.f("ck_forderung_zinsregel_bis_nicht_bei_keine")
        ),
        sa.CheckConstraint(
            "typ = 'keine' OR ab IS NOT NULL", name=op.f("ck_forderung_zinsregel_ab_verzinslich")
        ),
        sa.CheckConstraint(
            "typ IN ('gesetzlich_288_1', 'gesetzlich_288_2', 'kostenfestsetzung', "
            "'basiszins_plus', 'fest', 'keine')",
            name=op.f("ck_forderung_zinsregel_typ"),
        ),
        sa.CheckConstraint(
            "bis IS NULL OR ab IS NULL OR bis >= ab",
            name=op.f("ck_forderung_zinsregel_bis_nicht_vor_ab"),
        ),
        sa.ForeignKeyConstraint(
            ["bestandteil_id"],
            ["forderung_bestandteil.id"],
            name=op.f("fk_forderung_zinsregel_bestandteil_id_forderung_bestandteil"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_forderung_zinsregel")),
    )
    op.create_index(
        op.f("ix_forderung_zinsregel_bestandteil_id"), "forderung_zinsregel", ["bestandteil_id"]
    )

    for tabelle, (entitaet, loeschbar, spalten) in TABELLEN.items():
        rechte = "SELECT, INSERT, DELETE" if loeschbar else "SELECT, INSERT"
        op.execute(f"GRANT {rechte} ON public.{tabelle} TO {APP}")
        if spalten:
            op.execute(f"GRANT UPDATE ({spalten}) ON public.{tabelle} TO {APP}")
        op.execute(
            "CREATE CONSTRAINT TRIGGER audit_log AFTER INSERT OR UPDATE OR DELETE"
            f" ON public.{tabelle} DEFERRABLE INITIALLY DEFERRED FOR EACH ROW"
            f" EXECUTE FUNCTION public.kern_audit('{entitaet}')"
        )
        op.execute(f"ALTER TABLE public.{tabelle} ENABLE ALWAYS TRIGGER audit_log")

    op.execute(DOKUMENT_EINMAL_KOPF + DOKUMENT_EINMAL_AB_0047 + DOKUMENT_EINMAL_REST)
    op.execute(HAUSHALT)
    op.execute(ZAHLUNG_BLEIBT)
    for funktion in ("forderungen_haushalt", "forderungen_zahlung_bleibt"):
        op.execute(f"REVOKE ALL ON FUNCTION public.{funktion}() FROM PUBLIC")
    _trigger(
        "forderung_dokument",
        "dokument_einmal",
        "INSERT OR UPDATE",
        "verbindlichkeiten_dokument_einmal",
    )
    for tabelle in MIT_HAUSHALT:
        _trigger(tabelle, "haushalt", "INSERT OR UPDATE", "forderungen_haushalt")
    _trigger("forderung_ereignis", "zahlung_bleibt", "DELETE", "forderungen_zahlung_bleibt")


def downgrade() -> None:
    op.execute("LOCK TABLE public.schuldner, public.forderung IN ACCESS EXCLUSIVE MODE")
    op.execute(
        "DO $$ BEGIN"
        " IF EXISTS (SELECT 1 FROM public.schuldner) THEN"
        " RAISE EXCEPTION USING"
        " MESSAGE = 'Rückweg von 0047 würde eigene Forderungen löschen; abgebrochen.',"
        " ERRCODE = 'object_not_in_prerequisite_state';"
        " END IF;"
        " END $$"
    )
    for tabelle in (
        "forderung_wiedervorlage",
        "forderung_dokument",
        "forderung_ereignis",
        "forderung_titel",
        "forderung_zinsregel",
        "forderung_bestandteil",
        "forderung_konto",
        "forderung",
        "schuldner",
    ):
        op.drop_table(tabelle)
    op.execute("DROP FUNCTION public.forderungen_zahlung_bleibt()")
    op.execute("DROP FUNCTION public.forderungen_haushalt()")
    op.execute(DOKUMENT_EINMAL_KOPF + DOKUMENT_EINMAL_BIS_0046 + DOKUMENT_EINMAL_REST)
