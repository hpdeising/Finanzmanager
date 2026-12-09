# SPDX-License-Identifier: AGPL-3.0-or-later
"""Aufträge an den Sicherungsdienst.

Revision: 0014
Vorgänger: 0013

Umsetzung von Fachkonzept Kap. 11.1 und E-44 (Entscheidung vom 08.12.2026, Variante C) für
Meilenstein M8.

Ändert sich, womit sich eine Sicherung öffnen lässt (Passwort geändert, Passwort mit dem
Wiederherstellungsschlüssel zurückgesetzt, neuer Wiederherstellungsschlüssel bestätigt),
legt die Anwendung in derselben Transaktion einen Auftrag an. Der Dienst ``sicherung``
erstellt daraufhin sofort eine neue Sicherung.

- sicherungsauftrag: Anlass, Status (offen, laeuft, fertig, fehlgeschlagen), Zeitpunkte,
  Dateiname der Sicherung oder Fehlermeldung. Die Meldung nennt keine Inhalte. Die Regel
  ``ck_sicherungsauftrag_ergebnis`` legt fest, welche Angaben zu welchem Status gehören.
- Ein Trigger meldet jeden neuen Auftrag mit ``NOTIFY sicherungsauftrag``; die Meldung kommt
  erst mit dem Commit an, also nur für Aufträge, die es wirklich gibt.

Rechte der Laufzeitrolle (E-19): lesen und anlegen, beim Anlegen nur ``haushalt_id`` und
``anlass``. Status, Zeitpunkte und Ergebnis setzt allein der Dienst mit der Eigentümerrolle.
Die Laufzeitrolle erhält keine weiteren Rechte und keinen Zugriff auf das Sicherungsziel.

Rückweg: Er löscht Tabelle, Trigger und Funktion.
"""

import sqlalchemy as sa
from alembic import op

revision: str = "0014"
down_revision: str | tuple[str, ...] | None = "0013"
branch_labels: str | tuple[str, ...] | None = None
depends_on: str | tuple[str, ...] | None = None

APP = "finanzmanager_app"

ERGEBNIS = """
    (status = 'offen' AND begonnen_am IS NULL AND beendet_am IS NULL
        AND datei IS NULL AND fehler IS NULL)
    OR (status = 'laeuft' AND begonnen_am IS NOT NULL AND beendet_am IS NULL
        AND datei IS NULL AND fehler IS NULL)
    OR (status = 'fertig' AND begonnen_am IS NOT NULL AND beendet_am IS NOT NULL
        AND datei IS NOT NULL AND fehler IS NULL)
    OR (status = 'fehlgeschlagen' AND begonnen_am IS NOT NULL AND beendet_am IS NOT NULL
        AND datei IS NULL AND fehler IS NOT NULL)
"""

MELDEN = """
CREATE FUNCTION public.sicherung_auftrag_melden() RETURNS trigger
LANGUAGE plpgsql SET search_path = pg_catalog, pg_temp AS $$
BEGIN
    PERFORM pg_notify('sicherungsauftrag', NEW.id::text);
    RETURN NULL;
END
$$
"""


def upgrade() -> None:
    op.create_table(
        "sicherungsauftrag",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("haushalt_id", sa.Uuid(), nullable=False),
        sa.Column("anlass", sa.Text(), nullable=False),
        sa.Column("status", sa.Text(), server_default=sa.text("'offen'"), nullable=False),
        sa.Column(
            "angelegt_am",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("begonnen_am", sa.DateTime(timezone=True), nullable=True),
        sa.Column("beendet_am", sa.DateTime(timezone=True), nullable=True),
        sa.Column("datei", sa.Text(), nullable=True),
        sa.Column("fehler", sa.Text(), nullable=True),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_sicherungsauftrag")),
        sa.ForeignKeyConstraint(
            ["haushalt_id"],
            ["haushalt.id"],
            name=op.f("fk_sicherungsauftrag_haushalt_id_haushalt"),
        ),
        sa.CheckConstraint(
            "anlass IN ('passwort_geaendert', 'passwort_zurueckgesetzt',"
            " 'wiederherstellungsschluessel_bestaetigt')",
            name=op.f("ck_sicherungsauftrag_anlass"),
        ),
        sa.CheckConstraint(ERGEBNIS, name=op.f("ck_sicherungsauftrag_ergebnis")),
    )
    op.execute(MELDEN)
    op.execute(
        "CREATE TRIGGER sicherungsauftrag_melden AFTER INSERT ON public.sicherungsauftrag"
        " FOR EACH ROW EXECUTE FUNCTION public.sicherung_auftrag_melden()"
    )
    op.execute(
        "ALTER TABLE public.sicherungsauftrag ENABLE ALWAYS TRIGGER sicherungsauftrag_melden"
    )
    op.execute(f"GRANT SELECT ON public.sicherungsauftrag TO {APP}")
    op.execute(f"GRANT INSERT (haushalt_id, anlass) ON public.sicherungsauftrag TO {APP}")


def downgrade() -> None:
    op.drop_table("sicherungsauftrag")
    op.execute("DROP FUNCTION public.sicherung_auftrag_melden()")
