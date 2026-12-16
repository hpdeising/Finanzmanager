# SPDX-License-Identifier: AGPL-3.0-or-later
"""Einträge am Gläubiger: Schriftverkehr ohne Akte und Dokumente am Gläubiger (M9b).

Revision: 0031
Vorgänger: 0030

Umsetzung von Fachkonzept Kap. 4.5 und 11.1 und E-57 (ergänzt E-43).

- ereignis: statt der Akte auch ein Gläubiger (``glaeubiger_id``), genau eines von beiden. Ohne
  Akte gibt es nur ``schriftverkehr``, ohne Titel. Ein Eintrag am Gläubiger gehört dem, der ihn
  anlegt (``eigentuemer_id``); die Spalte steht genau dann, wenn der Gläubiger steht, und der
  Eigentümer gehört zum Haushalt des Gläubigers. Zu welcher Akte, welchem Gläubiger und
  welchem Eigentümer ein Ereignis gehört, ändert sich nie; das prüft ein Trigger, weil die
  Laufzeitrolle ``ereignis`` ändern darf (Migration 0003).
- glaeubiger_dokument: Dokumente am Gläubiger, für Belege von Schriftverkehr am Gläubiger. Sie
  gehören wie die Einträge dem, der sie anlegt. Dokument, Gläubiger und Eigentümer gehören zum
  selben Haushalt. Ein Dokument steht in ``akte_dokument`` oder in ``glaeubiger_dokument``, nie
  in beiden; das prüfen Trigger an beiden Tabellen, nacheinander je Dokument.
- ereignis_beleg: Ereignis und Dokument gehören zur selben Akte oder zum selben Gläubiger. Das
  prüft ein Trigger statt der zusammengesetzten Fremdschlüssel aus Migration 0008; bei einem
  Beleg am Gläubiger ist ``akte_id`` leer. Mit dem Ereignis oder dem Dokument verschwindet die
  Zuordnung weiter (einfache Fremdschlüssel mit ON DELETE CASCADE). Die Zuordnung eines
  Dokuments zu Akte oder Gläubiger ändert die Laufzeitrolle nie, und die eines Ereignisses
  sperrt der Trigger an ``ereignis``; so bleibt geprüft, was beim Anlegen galt.

Die Sperre einer als irrtümlich angelegt geschlossenen Akte (E-46, Migrationen 0013 und 0030)
prüft ein Ereignis ohne Akte gegen keine Akte und lässt es durch.

Rechte der Laufzeitrolle (E-19): ``glaeubiger_dokument`` lesen und anlegen. Gelöscht wird eine
Zeile nur mit ihrem Dokument. Das Audit-Log (Migration 0019) protokolliert sie unter ihrem
Gläubiger.

Rückweg: Er bricht ab, sobald es einen Eintrag oder ein Dokument am Gläubiger gibt; beides ginge
sonst verloren.
"""

import sqlalchemy as sa
from alembic import op

revision: str = "0031"
down_revision: str | tuple[str, ...] | None = "0030"
branch_labels: str | tuple[str, ...] | None = None
depends_on: str | tuple[str, ...] | None = None

APP = "finanzmanager_app"

PRUEFUNGEN = (
    ("akte_oder_glaeubiger", "(akte_id IS NULL) <> (glaeubiger_id IS NULL)"),
    ("eigentuemer_am_glaeubiger", "(glaeubiger_id IS NULL) = (eigentuemer_id IS NULL)"),
    (
        "ohne_akte_nur_schriftverkehr",
        "akte_id IS NOT NULL OR (typ = 'schriftverkehr' AND titel_id IS NULL)",
    ),
)

EREIGNIS_ZUORDNUNG = """
CREATE FUNCTION public.verbindlichkeiten_ereignis_zuordnung() RETURNS trigger
LANGUAGE plpgsql SET search_path = pg_catalog, pg_temp AS $$
BEGIN
    IF TG_OP = 'UPDATE' AND (
        NEW.akte_id IS DISTINCT FROM OLD.akte_id
        OR NEW.glaeubiger_id IS DISTINCT FROM OLD.glaeubiger_id
        OR NEW.eigentuemer_id IS DISTINCT FROM OLD.eigentuemer_id
    ) THEN
        RAISE EXCEPTION USING
            MESSAGE = 'Akte, Gläubiger und Eigentümer eines Ereignisses ändern sich nie'
                ' (Fachkonzept E-57).',
            ERRCODE = 'restrict_violation',
            CONSTRAINT = 'ereignis_zuordnung_fest', TABLE = 'ereignis';
    END IF;
    IF TG_OP = 'INSERT' AND NEW.glaeubiger_id IS NOT NULL AND NEW.eigentuemer_id IS NOT NULL
       AND NOT EXISTS (
        SELECT 1
          FROM public.glaeubiger AS g
          JOIN public.benutzer AS b ON b.haushalt_id = g.haushalt_id
         WHERE g.id = NEW.glaeubiger_id AND b.id = NEW.eigentuemer_id
    ) THEN
        RAISE EXCEPTION USING
            MESSAGE = 'Der Eigentümer eines Eintrags am Gläubiger gehört zu dessen Haushalt'
                ' (Fachkonzept E-57).',
            ERRCODE = 'foreign_key_violation',
            CONSTRAINT = 'ereignis_eigentuemer_haushalt', TABLE = 'ereignis';
    END IF;
    RETURN NEW;
END
$$
"""

# Ein Dokument steht nie in beiden Tabellen (Kap. 4.5). Die Sperre je Dokument ordnet
# gleichzeitige Zuordnungen desselben Dokuments nacheinander; die zweite sieht die erste.
DOKUMENT_EINMAL = """
CREATE FUNCTION public.verbindlichkeiten_dokument_einmal() RETURNS trigger
LANGUAGE plpgsql SET search_path = pg_catalog, pg_temp AS $$
BEGIN
    PERFORM pg_advisory_xact_lock(
        hashtextextended('verbindlichkeiten.dokument/' || NEW.dokument_id::text, 0));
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

BELEG_ZUORDNUNG = """
CREATE FUNCTION public.verbindlichkeiten_beleg_zuordnung() RETURNS trigger
LANGUAGE plpgsql SET search_path = pg_catalog, pg_temp AS $$
DECLARE
    v_akte uuid;
    v_glaeubiger uuid;
BEGIN
    SELECT akte_id, glaeubiger_id INTO v_akte, v_glaeubiger
      FROM public.ereignis WHERE id = NEW.ereignis_id;
    IF NOT FOUND THEN
        RETURN NEW;  -- meldet der Fremdschlüssel
    END IF;
    IF (v_akte IS NOT NULL AND NEW.akte_id IS NOT DISTINCT FROM v_akte AND EXISTS (
            SELECT 1 FROM public.akte_dokument
             WHERE akte_id = v_akte AND dokument_id = NEW.dokument_id))
       OR (v_akte IS NULL AND NEW.akte_id IS NULL AND EXISTS (
            SELECT 1 FROM public.glaeubiger_dokument
             WHERE glaeubiger_id = v_glaeubiger AND dokument_id = NEW.dokument_id)) THEN
        RETURN NEW;
    END IF;
    RAISE EXCEPTION USING
        MESSAGE = 'Ereignis und Beleg gehören zur selben Akte oder zum selben Gläubiger'
            ' (Fachkonzept E-57).',
        ERRCODE = 'foreign_key_violation',
        CONSTRAINT = 'ereignis_beleg_zuordnung', TABLE = 'ereignis_beleg';
END
$$
"""

TRIGGER = (
    ("ereignis", "ereignis_zuordnung", "INSERT OR UPDATE", "verbindlichkeiten_ereignis_zuordnung"),
    ("akte_dokument", "dokument_einmal", "INSERT OR UPDATE", "verbindlichkeiten_dokument_einmal"),
    (
        "glaeubiger_dokument",
        "dokument_einmal",
        "INSERT OR UPDATE",
        "verbindlichkeiten_dokument_einmal",
    ),
    ("ereignis_beleg", "beleg_zuordnung", "INSERT OR UPDATE", "verbindlichkeiten_beleg_zuordnung"),
)
FUNKTIONEN = (
    "verbindlichkeiten_ereignis_zuordnung",
    "verbindlichkeiten_dokument_einmal",
    "verbindlichkeiten_beleg_zuordnung",
)


def upgrade() -> None:
    op.alter_column("ereignis", "akte_id", nullable=True)
    op.add_column("ereignis", sa.Column("glaeubiger_id", sa.Uuid(), nullable=True))
    op.add_column("ereignis", sa.Column("eigentuemer_id", sa.Uuid(), nullable=True))
    op.create_foreign_key(
        op.f("fk_ereignis_glaeubiger_id_glaeubiger"),
        "ereignis",
        "glaeubiger",
        ["glaeubiger_id"],
        ["id"],
    )
    op.create_foreign_key(
        op.f("fk_ereignis_eigentuemer_id_benutzer"),
        "ereignis",
        "benutzer",
        ["eigentuemer_id"],
        ["id"],
    )
    op.create_index(op.f("ix_ereignis_glaeubiger_id"), "ereignis", ["glaeubiger_id"])
    op.create_index(op.f("ix_ereignis_eigentuemer_id"), "ereignis", ["eigentuemer_id"])
    for name, bedingung in PRUEFUNGEN:
        op.create_check_constraint(op.f(f"ck_ereignis_{name}"), "ereignis", bedingung)

    op.create_table(
        "glaeubiger_dokument",
        sa.Column("glaeubiger_id", sa.Uuid(), nullable=False),
        sa.Column("dokument_id", sa.Uuid(), nullable=False),
        sa.Column("eigentuemer_id", sa.Uuid(), nullable=False),
        sa.PrimaryKeyConstraint(
            "glaeubiger_id", "dokument_id", name=op.f("pk_glaeubiger_dokument")
        ),
        sa.ForeignKeyConstraint(
            ["glaeubiger_id"],
            ["glaeubiger.id"],
            name=op.f("fk_glaeubiger_dokument_glaeubiger_id_glaeubiger"),
        ),
        sa.ForeignKeyConstraint(
            ["dokument_id"],
            ["dokument.id"],
            name=op.f("fk_glaeubiger_dokument_dokument_id_dokument"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["eigentuemer_id"],
            ["benutzer.id"],
            name=op.f("fk_glaeubiger_dokument_eigentuemer_id_benutzer"),
        ),
        sa.UniqueConstraint("dokument_id", name=op.f("uq_glaeubiger_dokument_dokument_id")),
    )
    op.create_index(
        op.f("ix_glaeubiger_dokument_eigentuemer_id"), "glaeubiger_dokument", ["eigentuemer_id"]
    )

    op.drop_constraint(
        op.f("fk_ereignis_beleg_akte_id_ereignis"), "ereignis_beleg", type_="foreignkey"
    )
    op.drop_constraint(
        op.f("fk_ereignis_beleg_akte_id_akte_dokument"), "ereignis_beleg", type_="foreignkey"
    )
    op.alter_column("ereignis_beleg", "akte_id", nullable=True)
    op.create_foreign_key(
        op.f("fk_ereignis_beleg_ereignis_id_ereignis"),
        "ereignis_beleg",
        "ereignis",
        ["ereignis_id"],
        ["id"],
        ondelete="CASCADE",
    )
    op.create_foreign_key(
        op.f("fk_ereignis_beleg_dokument_id_dokument"),
        "ereignis_beleg",
        "dokument",
        ["dokument_id"],
        ["id"],
        ondelete="CASCADE",
    )

    op.execute(EREIGNIS_ZUORDNUNG)
    op.execute(DOKUMENT_EINMAL)
    op.execute(BELEG_ZUORDNUNG)
    for tabelle, name, ereignisse, funktion in TRIGGER:
        op.execute(
            f"CREATE TRIGGER {name} BEFORE {ereignisse} ON public.{tabelle}"
            f" FOR EACH ROW EXECUTE FUNCTION public.{funktion}()"
        )
        op.execute(f"ALTER TABLE public.{tabelle} ENABLE ALWAYS TRIGGER {name}")

    op.execute(f"GRANT SELECT, INSERT ON public.glaeubiger_dokument TO {APP}")
    op.execute(
        "CREATE CONSTRAINT TRIGGER audit_log AFTER INSERT OR UPDATE OR DELETE"
        " ON public.glaeubiger_dokument DEFERRABLE INITIALLY DEFERRED FOR EACH ROW"
        " EXECUTE FUNCTION public.kern_audit('glaeubiger_id')"
    )
    # ENABLE ALWAYS: Der Trigger feuert auch bei session_replication_role = replica.
    op.execute("ALTER TABLE public.glaeubiger_dokument ENABLE ALWAYS TRIGGER audit_log")


def downgrade() -> None:
    op.execute(
        "LOCK TABLE public.ereignis, public.ereignis_beleg, public.glaeubiger_dokument"
        " IN ACCESS EXCLUSIVE MODE"
    )
    op.execute(
        "DO $$ BEGIN"
        " IF EXISTS (SELECT 1 FROM public.ereignis WHERE akte_id IS NULL)"
        " OR EXISTS (SELECT 1 FROM public.glaeubiger_dokument) THEN"
        " RAISE EXCEPTION USING"
        " MESSAGE = 'Rückweg von 0031 würde Einträge oder Dokumente am Gläubiger löschen;"
        " abgebrochen.',"
        " ERRCODE = 'object_not_in_prerequisite_state';"
        " END IF;"
        " END $$"
    )
    for tabelle, name, _, _ in reversed(TRIGGER):
        op.execute(f"DROP TRIGGER {name} ON public.{tabelle}")
    for funktion in reversed(FUNKTIONEN):
        op.execute(f"DROP FUNCTION public.{funktion}()")

    op.drop_constraint(
        op.f("fk_ereignis_beleg_dokument_id_dokument"), "ereignis_beleg", type_="foreignkey"
    )
    op.drop_constraint(
        op.f("fk_ereignis_beleg_ereignis_id_ereignis"), "ereignis_beleg", type_="foreignkey"
    )
    op.alter_column("ereignis_beleg", "akte_id", nullable=False)
    op.create_foreign_key(
        op.f("fk_ereignis_beleg_akte_id_ereignis"),
        "ereignis_beleg",
        "ereignis",
        ["akte_id", "ereignis_id"],
        ["akte_id", "id"],
        ondelete="CASCADE",
    )
    op.create_foreign_key(
        op.f("fk_ereignis_beleg_akte_id_akte_dokument"),
        "ereignis_beleg",
        "akte_dokument",
        ["akte_id", "dokument_id"],
        ["akte_id", "dokument_id"],
        ondelete="CASCADE",
    )

    op.drop_table("glaeubiger_dokument")

    for name, _ in reversed(PRUEFUNGEN):
        op.drop_constraint(op.f(f"ck_ereignis_{name}"), "ereignis", type_="check")
    op.drop_index(op.f("ix_ereignis_eigentuemer_id"), table_name="ereignis")
    op.drop_index(op.f("ix_ereignis_glaeubiger_id"), table_name="ereignis")
    op.drop_constraint(op.f("fk_ereignis_eigentuemer_id_benutzer"), "ereignis", type_="foreignkey")
    op.drop_constraint(op.f("fk_ereignis_glaeubiger_id_glaeubiger"), "ereignis", type_="foreignkey")
    op.drop_column("ereignis", "eigentuemer_id")
    op.drop_column("ereignis", "glaeubiger_id")
    op.alter_column("ereignis", "akte_id", nullable=False)
