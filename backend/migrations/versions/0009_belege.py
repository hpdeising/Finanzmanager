# SPDX-License-Identifier: AGPL-3.0-or-later
"""Mehrere Belege je Ereignis (Fachkonzept 4.5, E-43, Entscheidung vom 08.12.2026).

Mehrseitige Briefe kommen oft als mehrere Fotos, eine Seite je Datei. Deshalb darf ein
Ereignis mehrere Belege haben; dasselbe Dokument belegt dasselbe Ereignis höchstens einmal.
Der Primärschlüssel von ereignis_beleg wird (ereignis_id, dokument_id); die
zusammengesetzten Fremdschlüssel aus 0008 bleiben, ebenso die Rechte der Laufzeitrolle.

Rückweg: Er bricht ab, sobald ein Ereignis mehr als einen Beleg hat; sonst ginge ein Beleg
stillschweigend verloren.
"""

from alembic import op

revision: str = "0009"
down_revision: str | tuple[str, ...] | None = "0008"
branch_labels: str | tuple[str, ...] | None = None
depends_on: str | tuple[str, ...] | None = None


def upgrade() -> None:
    op.drop_constraint(op.f("pk_ereignis_beleg"), "ereignis_beleg", type_="primary")
    op.create_primary_key(
        op.f("pk_ereignis_beleg"), "ereignis_beleg", ["ereignis_id", "dokument_id"]
    )


def downgrade() -> None:
    op.execute("LOCK TABLE public.ereignis_beleg IN ACCESS EXCLUSIVE MODE")
    op.execute(
        "DO $$ BEGIN"
        " IF EXISTS (SELECT 1 FROM public.ereignis_beleg"
        " GROUP BY ereignis_id HAVING count(*) > 1) THEN"
        " RAISE EXCEPTION USING"
        " MESSAGE = 'Rückweg von 0009: Ein Ereignis hat mehrere Belege; abgebrochen.',"
        " ERRCODE = 'object_not_in_prerequisite_state';"
        " END IF;"
        " END $$"
    )
    op.drop_constraint(op.f("pk_ereignis_beleg"), "ereignis_beleg", type_="primary")
    op.create_primary_key(op.f("pk_ereignis_beleg"), "ereignis_beleg", ["ereignis_id"])
