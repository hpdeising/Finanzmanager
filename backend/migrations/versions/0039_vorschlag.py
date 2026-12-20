# SPDX-License-Identifier: AGPL-3.0-or-later
"""Vorschläge eines Sprachmodells (M9c).

Revision: 0039
Vorgänger: 0038

Umsetzung von Fachkonzept Kap. 4.5 und 11.1 („Sprachmodelle (M9c, E-64)“, Vorschläge).

- vorschlag: Haushalt, Benutzer, Akte (optional; Pflicht bei Zahlung, Ereignis und
  Bestandteil), Art, Inhalt (verschlüsselt mit dem DEK, E-62), Schlüsselversion, Status
  (``offen``, ``uebernommen``, ``verworfen``), angelegt am, entschieden am. Benutzer und Akte
  gehören zum Haushalt der Zeile (zusammengesetzte Fremdschlüssel); mit der Akte verschwinden
  ihre Vorschläge.
- Ein entschiedener Vorschlag bleibt entschieden: Ein Trigger lehnt jede Änderung des Status
  ab, die nicht von ``offen`` ausgeht.

Rechte der Laufzeitrolle (E-19): lesen und anlegen; ändern nur Inhalt und Schlüsselversion
(Schlüsselwechsel, E-52) sowie Status und „entschieden am“. Löschen nicht.

Audit-Log (E-55): protokolliert wird jede Änderung, also Übernehmen, Verwerfen und der
Schlüsselwechsel, mit dem Zugang der Sitzung. Das Anlegen schreibt der MCP-Server selbst, mit
Zugang ``sprachmodell`` und Aktion ``anlegen`` (Kap. 11.1); der Trigger der Datenbank kennt nur
den Zugang ``anmeldung``.

Rückweg: Er bricht ab, solange es einen Vorschlag gibt.
"""

import sqlalchemy as sa
from alembic import op

revision: str = "0039"
down_revision: str | tuple[str, ...] | None = "0038"
branch_labels: str | tuple[str, ...] | None = None
depends_on: str | tuple[str, ...] | None = None

APP = "finanzmanager_app"
ARTEN = "'zahlung', 'ereignis', 'bestandteil', 'wiedervorlage', 'schriftverkehr'"
MIT_AKTE = "'zahlung', 'ereignis', 'bestandteil'"
STATUS = "'offen', 'uebernommen', 'verworfen'"
# Nonce (12 Byte) und Tag (16 Byte) von AES-256-GCM; Höchstlänge des Inhalts in Byte.
UEBERHANG = 28
INHALT = 262_144
INDIZES = ("haushalt_id", "benutzer_id", "akte_id")

ENTSCHIEDEN = """
CREATE FUNCTION public.verbindlichkeiten_vorschlag_entschieden() RETURNS trigger
LANGUAGE plpgsql SET search_path = pg_catalog, pg_temp AS $$
BEGIN
    IF OLD.status <> 'offen' AND NEW.status IS DISTINCT FROM OLD.status THEN
        RAISE EXCEPTION USING
            MESSAGE = 'Ein entschiedener Vorschlag bleibt entschieden (Fachkonzept 11.1).',
            ERRCODE = 'check_violation',
            CONSTRAINT = 'vorschlag_entschieden', TABLE = TG_TABLE_NAME;
    END IF;
    RETURN NEW;
END
$$
"""


def upgrade() -> None:
    op.create_table(
        "vorschlag",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("haushalt_id", sa.Uuid(), nullable=False),
        sa.Column("benutzer_id", sa.Uuid(), nullable=False),
        sa.Column("akte_id", sa.Uuid(), nullable=True),
        sa.Column("art", sa.Text(), nullable=False),
        sa.Column("inhalt", sa.LargeBinary(), nullable=False),
        sa.Column("schluesselversion", sa.Integer(), nullable=False),
        sa.Column("status", sa.Text(), server_default=sa.text("'offen'"), nullable=False),
        sa.Column(
            "angelegt_am",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("entschieden_am", sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_vorschlag")),
        sa.ForeignKeyConstraint(
            ["haushalt_id"], ["haushalt.id"], name=op.f("fk_vorschlag_haushalt_id_haushalt")
        ),
        sa.ForeignKeyConstraint(
            ["haushalt_id", "akte_id"],
            ["akte.haushalt_id", "akte.id"],
            name=op.f("fk_vorschlag_haushalt_id_akte"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["benutzer_id", "haushalt_id"],
            ["benutzer.id", "benutzer.haushalt_id"],
            name=op.f("fk_vorschlag_benutzer_id_benutzer"),
        ),
        sa.CheckConstraint(f"art IN ({ARTEN})", name=op.f("ck_vorschlag_art")),
        sa.CheckConstraint(f"status IN ({STATUS})", name=op.f("ck_vorschlag_status")),
        sa.CheckConstraint(
            f"NOT (art IN ({MIT_AKTE})) OR akte_id IS NOT NULL",
            name=op.f("ck_vorschlag_akte_pflicht"),
        ),
        sa.CheckConstraint(
            f"octet_length(inhalt) BETWEEN {UEBERHANG + 1} AND {INHALT}",
            name=op.f("ck_vorschlag_inhalt_laenge"),
        ),
        sa.CheckConstraint("schluesselversion >= 1", name=op.f("ck_vorschlag_schluesselversion")),
        sa.CheckConstraint(
            "(status = 'offen') = (entschieden_am IS NULL)",
            name=op.f("ck_vorschlag_entschieden"),
        ),
    )
    for spalte in INDIZES:
        op.create_index(op.f(f"ix_vorschlag_{spalte}"), "vorschlag", [spalte])

    op.execute(ENTSCHIEDEN)
    op.execute(
        "CREATE TRIGGER vorschlag_entschieden BEFORE UPDATE OF status ON public.vorschlag"
        " FOR EACH ROW EXECUTE FUNCTION public.verbindlichkeiten_vorschlag_entschieden()"
    )
    op.execute("ALTER TABLE public.vorschlag ENABLE ALWAYS TRIGGER vorschlag_entschieden")

    op.execute(f"GRANT SELECT, INSERT ON public.vorschlag TO {APP}")
    op.execute(
        "GRANT UPDATE (inhalt, schluesselversion, status, entschieden_am)"
        f" ON public.vorschlag TO {APP}"
    )
    # Audit-Log (Migration 0019): nur Änderungen; das Anlegen schreibt der MCP-Server.
    op.execute(
        "CREATE CONSTRAINT TRIGGER audit_log AFTER UPDATE"
        " ON public.vorschlag DEFERRABLE INITIALLY DEFERRED FOR EACH ROW"
        " EXECUTE FUNCTION public.kern_audit('id')"
    )
    # ENABLE ALWAYS: Der Trigger feuert auch bei session_replication_role = replica.
    op.execute("ALTER TABLE public.vorschlag ENABLE ALWAYS TRIGGER audit_log")


def downgrade() -> None:
    op.execute("LOCK TABLE public.vorschlag IN ACCESS EXCLUSIVE MODE")
    op.execute(
        "DO $$ BEGIN"
        " IF EXISTS (SELECT 1 FROM public.vorschlag) THEN"
        " RAISE EXCEPTION USING"
        " MESSAGE = 'Rückweg von 0039 würde Vorschläge löschen; abgebrochen.',"
        " ERRCODE = 'object_not_in_prerequisite_state';"
        " END IF;"
        " END $$"
    )
    op.drop_table("vorschlag")
    op.execute("DROP FUNCTION public.verbindlichkeiten_vorschlag_entschieden()")
