# SPDX-License-Identifier: AGPL-3.0-or-later
"""Akte ohne Buchungen löschen.

Revision: 0012
Vorgänger: 0011

Umsetzung von Fachkonzept 4.5 und E-45 (P-10, Entscheidung vom 08.12.2026) für Meilenstein M8.

Rechte der Laufzeitrolle (E-19), zusätzlich:

- DELETE auf akte, akte_konto und akte_dokument: eine Akte mit ihren Zuordnungen löschen.
- DELETE auf konto: die Konten einer gelöschten Akte. Ein Konto, auf das ein Posting oder eine
  Sperre verweist, schützen die Fremdschlüssel von posting und konto_sperre; die Laufzeitrolle
  kann sie nicht abschalten. TRUNCATE bekommt sie auf keiner der Tabellen.

Ein Trigger hält ein Konto mit Postings oder Sperre an seiner Akte: Die Zuordnung in
akte_konto lässt sich dann nicht löschen, und ohne das bleibt auch die Akte (Fremdschlüssel).
Eine Akte mit Buchungen ist so auch am Programm vorbei nicht löschbar, nur schließbar. Der
Trigger feuert immer, auch bei session_replication_role = replica.

Rückweg: Er nimmt Rechte und Trigger zurück.
"""

from alembic import op

revision: str = "0012"
down_revision: str | tuple[str, ...] | None = "0011"
branch_labels: str | tuple[str, ...] | None = None
depends_on: str | tuple[str, ...] | None = None

APP = "finanzmanager_app"

FUNKTION = """
CREATE FUNCTION public.verbindlichkeiten_akte_konto_vor_delete() RETURNS trigger
LANGUAGE plpgsql SET search_path = pg_catalog, pg_temp AS $$
BEGIN
    IF EXISTS (SELECT 1 FROM public.posting WHERE konto_id = OLD.konto_id)
       OR EXISTS (SELECT 1 FROM public.konto_sperre WHERE konto_id = OLD.konto_id) THEN
        RAISE EXCEPTION USING
            MESSAGE = 'Eine Akte mit Buchungen wird nicht gelöscht, nur geschlossen'
                ' (Fachkonzept E-45).',
            ERRCODE = 'restrict_violation',
            CONSTRAINT = 'akte_konto_gebucht', TABLE = 'akte_konto';
    END IF;
    RETURN OLD;
END
$$
"""

TRIGGER = (
    "CREATE TRIGGER akte_konto_vor_delete BEFORE DELETE ON public.akte_konto"
    " FOR EACH ROW EXECUTE FUNCTION public.verbindlichkeiten_akte_konto_vor_delete()"
)

TABELLEN = "public.akte, public.akte_konto, public.akte_dokument, public.konto"


def upgrade() -> None:
    op.execute(FUNKTION)
    op.execute(TRIGGER)
    op.execute("ALTER TABLE public.akte_konto ENABLE ALWAYS TRIGGER akte_konto_vor_delete")
    op.execute(f"GRANT DELETE ON {TABELLEN} TO {APP}")


def downgrade() -> None:
    op.execute(f"REVOKE DELETE ON {TABELLEN} FROM {APP}")
    op.execute("DROP TRIGGER akte_konto_vor_delete ON public.akte_konto")
    op.execute("DROP FUNCTION public.verbindlichkeiten_akte_konto_vor_delete()")
