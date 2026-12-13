# SPDX-License-Identifier: AGPL-3.0-or-later
"""Grundgerüst für mehrere Benutzer je Haushalt (M9a).

Revision: 0018
Vorgänger: 0017

Umsetzung von Fachkonzept Kap. 4.5 (M9a), E-53 und E-54. Diese Migration legt nur die
Struktur an; Einladung, Rechte, Entfernen und Schlüssel folgen mit eigenen Migrationen.

- benutzer: ``verwalter`` und ``deaktiviert_am``. Ein Trigger am Ende jeder Transaktion hält
  mindestens einen aktiven Verwalter je Haushalt mit aktiven Benutzern (E-53).
- akte: ``eigentuemer_id``, der Benutzer, der die Akte angelegt hat (E-54).
- glaeubiger: ``angelegt_von``; daraus folgt seine Sichtbarkeit in ``haushalt_getrennt``.
- import_lauf: ``benutzer_id``, wer den Import angelegt hat.
- akte_freigabe: Freigaben einer Akte mit Stufe ``lesen`` oder ``bearbeiten``, je Akte und
  Benutzer höchstens eine, nicht an den Eigentümer und nur im Haushalt der Akte.

Alle Verweise auf ``benutzer`` laufen über (Benutzer, Haushalt), damit kein Benutzer eines
anderen Haushalts eingetragen werden kann. Bestehende Akten, Gläubiger und Importe bekommt der
einzige Benutzer ihres Haushalts (E-41); er wird Verwalter. Fehlt einem Haushalt mit Daten der
Benutzer, bricht die Migration ab, statt die Daten niemandem zuzuordnen.

Rechte der Laufzeitrolle (E-19): am Benutzer zusätzlich ``verwalter`` und ``deaktiviert_am``
ändern; Freigaben lesen, anlegen, in der Stufe ändern und löschen. Löschen von Benutzern bleibt
ausgeschlossen.

Rückweg: Er entfernt Trigger und die neuen Spalten. Er bricht ab, sobald es Freigaben, einen
deaktivierten Benutzer oder einen Haushalt mit mehr als einem Benutzer gibt; das alte Schema
kann das nicht abbilden, und Daten werden nicht still verworfen.
"""

import sqlalchemy as sa
from alembic import op

revision: str = "0018"
down_revision: str | tuple[str, ...] | None = "0017"
branch_labels: str | tuple[str, ...] | None = None
depends_on: str | tuple[str, ...] | None = None

APP = "finanzmanager_app"

VERWALTER = """
CREATE FUNCTION public.kern_benutzer_verwalter() RETURNS trigger
LANGUAGE plpgsql SET search_path = pg_catalog, pg_temp AS $$
DECLARE
    v_haushalt uuid;
BEGIN
    IF TG_OP = 'DELETE' THEN
        v_haushalt := OLD.haushalt_id;
    ELSE
        v_haushalt := NEW.haushalt_id;
    END IF;
    IF EXISTS (
        SELECT 1 FROM public.benutzer
         WHERE haushalt_id = v_haushalt AND deaktiviert_am IS NULL
    ) AND NOT EXISTS (
        SELECT 1 FROM public.benutzer
         WHERE haushalt_id = v_haushalt AND deaktiviert_am IS NULL AND verwalter
    ) THEN
        RAISE EXCEPTION USING
            MESSAGE = 'Ein Haushalt behält mindestens einen aktiven Verwalter'
                ' (Fachkonzept E-53).',
            ERRCODE = 'restrict_violation',
            CONSTRAINT = 'benutzer_ein_verwalter', TABLE = 'benutzer';
    END IF;
    RETURN NULL;
END
$$
"""

FREIGABE = """
CREATE FUNCTION public.verbindlichkeiten_akte_freigabe_pruefen() RETURNS trigger
LANGUAGE plpgsql SET search_path = pg_catalog, pg_temp AS $$
DECLARE
    v_haushalt uuid;
    v_eigentuemer uuid;
BEGIN
    SELECT haushalt_id, eigentuemer_id INTO v_haushalt, v_eigentuemer
      FROM public.akte WHERE id = NEW.akte_id;
    IF NOT FOUND THEN
        RETURN NEW;  -- Den unbekannten Verweis weist der Fremdschlüssel ab.
    END IF;
    IF NEW.benutzer_id = v_eigentuemer THEN
        RAISE EXCEPTION USING
            MESSAGE = 'Der Eigentümer einer Akte braucht keine Freigabe (Fachkonzept E-54).',
            ERRCODE = 'check_violation',
            CONSTRAINT = 'akte_freigabe_nicht_eigentuemer', TABLE = 'akte_freigabe';
    END IF;
    IF NOT EXISTS (
        SELECT 1 FROM public.benutzer WHERE id = NEW.benutzer_id AND haushalt_id = v_haushalt
    ) THEN
        RAISE EXCEPTION USING
            MESSAGE = 'Freigegeben wird nur an Benutzer im Haushalt der Akte'
                ' (Fachkonzept E-54).',
            ERRCODE = 'check_violation',
            CONSTRAINT = 'akte_freigabe_haushalt', TABLE = 'akte_freigabe';
    END IF;
    RETURN NEW;
END
$$
"""

# Bestehende Daten bekommen den ältesten Benutzer ihres Haushalts; in M8 und M9 gibt es je
# Haushalt genau einen (E-41).
ERSTER_BENUTZER = """
    SELECT b.id FROM public.benutzer AS b
     WHERE b.haushalt_id = {tabelle}.haushalt_id
     ORDER BY b.angelegt_am, b.id
     LIMIT 1
"""

OHNE_BENUTZER = """
DO $$
BEGIN
    IF EXISTS (
        SELECT 1 FROM (
            SELECT haushalt_id FROM public.akte
            UNION SELECT haushalt_id FROM public.glaeubiger
            UNION SELECT haushalt_id FROM public.import_lauf
        ) AS daten
         WHERE NOT EXISTS (
            SELECT 1 FROM public.benutzer AS b WHERE b.haushalt_id = daten.haushalt_id
         )
    ) THEN
        RAISE EXCEPTION 'Ein Haushalt hat Akten, Gläubiger oder Importe, aber keinen Benutzer. '
            'Bitte zuerst den Haushalt einrichten (Fachkonzept E-41).';
    END IF;
END
$$
"""


def _benutzer_spalte(tabelle: str, spalte: str) -> None:
    """Pflichtspalte mit dem Benutzer, der den Datensatz angelegt hat oder besitzt.

    Tabellen- und Spaltennamen sind feste Werte dieser Migration, keine Eingaben.
    """
    op.add_column(tabelle, sa.Column(spalte, sa.Uuid(), nullable=True))
    op.execute(
        f"UPDATE public.{tabelle} SET {spalte} = ({ERSTER_BENUTZER.format(tabelle=tabelle)})"  # noqa: S608
    )
    op.alter_column(tabelle, spalte, nullable=False)
    op.create_foreign_key(
        op.f(f"fk_{tabelle}_{spalte}_benutzer"),
        tabelle,
        "benutzer",
        [spalte, "haushalt_id"],
        ["id", "haushalt_id"],
    )
    op.create_index(op.f(f"ix_{tabelle}_{spalte}"), tabelle, [spalte])


def upgrade() -> None:
    op.add_column(
        "benutzer",
        sa.Column("verwalter", sa.Boolean(), server_default=sa.text("false"), nullable=False),
    )
    op.add_column("benutzer", sa.Column("deaktiviert_am", sa.DateTime(timezone=True)))
    op.execute("UPDATE public.benutzer SET verwalter = true")
    op.execute(f"GRANT UPDATE (verwalter, deaktiviert_am) ON public.benutzer TO {APP}")
    op.execute(VERWALTER)
    op.execute(
        "CREATE CONSTRAINT TRIGGER benutzer_ein_verwalter"
        " AFTER INSERT OR UPDATE OR DELETE ON public.benutzer"
        " DEFERRABLE INITIALLY DEFERRED FOR EACH ROW"
        " EXECUTE FUNCTION public.kern_benutzer_verwalter()"
    )

    op.execute(OHNE_BENUTZER)
    _benutzer_spalte("akte", "eigentuemer_id")
    _benutzer_spalte("glaeubiger", "angelegt_von")
    _benutzer_spalte("import_lauf", "benutzer_id")

    op.create_table(
        "akte_freigabe",
        sa.Column("akte_id", sa.Uuid(), nullable=False),
        sa.Column("benutzer_id", sa.Uuid(), nullable=False),
        sa.Column("stufe", sa.Text(), nullable=False),
        sa.Column(
            "angelegt_am",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("akte_id", "benutzer_id", name=op.f("pk_akte_freigabe")),
        sa.ForeignKeyConstraint(
            ["akte_id"],
            ["akte.id"],
            name=op.f("fk_akte_freigabe_akte_id_akte"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["benutzer_id"], ["benutzer.id"], name=op.f("fk_akte_freigabe_benutzer_id_benutzer")
        ),
        sa.CheckConstraint("stufe IN ('lesen', 'bearbeiten')", name=op.f("ck_akte_freigabe_stufe")),
    )
    op.create_index(op.f("ix_akte_freigabe_benutzer_id"), "akte_freigabe", ["benutzer_id"])
    op.execute(FREIGABE)
    op.execute(
        "CREATE TRIGGER akte_freigabe_pruefen BEFORE INSERT OR UPDATE ON public.akte_freigabe"
        " FOR EACH ROW EXECUTE FUNCTION public.verbindlichkeiten_akte_freigabe_pruefen()"
    )
    op.execute(f"GRANT SELECT, INSERT, DELETE ON public.akte_freigabe TO {APP}")
    op.execute(f"GRANT UPDATE (stufe) ON public.akte_freigabe TO {APP}")


RUECKWEG_PRUEFEN = """
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM public.akte_freigabe)
       OR EXISTS (SELECT 1 FROM public.benutzer WHERE deaktiviert_am IS NOT NULL)
       OR EXISTS (
           SELECT 1 FROM public.benutzer GROUP BY haushalt_id HAVING count(*) > 1
       ) THEN
        RAISE EXCEPTION USING
            MESSAGE = 'Rückweg von 0018 würde Freigaben, deaktivierte Benutzer oder die'
                ' Zuordnung zu mehreren Benutzern verwerfen; abgebrochen.',
            ERRCODE = 'object_not_in_prerequisite_state';
    END IF;
END
$$
"""


def downgrade() -> None:
    op.execute("LOCK TABLE public.benutzer, public.akte_freigabe IN ACCESS EXCLUSIVE MODE")
    op.execute(RUECKWEG_PRUEFEN)
    op.drop_table("akte_freigabe")
    op.execute("DROP FUNCTION public.verbindlichkeiten_akte_freigabe_pruefen()")
    for tabelle, spalte in (
        ("import_lauf", "benutzer_id"),
        ("glaeubiger", "angelegt_von"),
        ("akte", "eigentuemer_id"),
    ):
        op.drop_column(tabelle, spalte)
    op.execute("DROP TRIGGER benutzer_ein_verwalter ON public.benutzer")
    op.execute("DROP FUNCTION public.kern_benutzer_verwalter()")
    op.drop_column("benutzer", "deaktiviert_am")
    op.drop_column("benutzer", "verwalter")
