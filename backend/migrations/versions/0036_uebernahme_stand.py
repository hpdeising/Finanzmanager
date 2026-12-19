# SPDX-License-Identifier: AGPL-3.0-or-later
"""Übernahme mit Stand (Entscheidung vom 19.12.2026).

Revision: 0036
Vorgänger: 0035

Umsetzung von Fachkonzept Kap. 4.5 und 5.3 und E-65.

- bestandteil: neue Art ``nebenforderung_unaufgeteilt`` für Kosten und Zinsen, die nur als
  Summe vorliegen.
- akte: Eine individuelle Reihenfolge der Anrechnung darf die Gruppe ``nebenforderung``
  zusätzlich einreihen; Kosten, Zinsen und Hauptforderung nennt sie weiter genau einmal.
- titel: Stelle und Aktenzeichen sind optional. Fehlen sie, zeigt die Akte das an; die
  Rechtswirkung kommt allein aus Art und Ereignissen. Steht eine Angabe da, gilt die Form wie
  bisher (eine Zeile, 1 bis 300 Zeichen, ohne Steuerzeichen).

Die neuen Ereignistypen (``stand_uebernommen``, ``als_vollstaendig_markiert``,
``erledigt_uebernommen``, ``nebenforderung_aufgeteilt``) brauchen keine Migration: Die
Datenbank prüft den Typ nur im Format (Migration 0003).

Rückweg: Er bricht ab, solange es eine nicht aufgeteilte Nebenforderung, eine Reihenfolge mit
ihr oder einen Titel ohne Stelle oder Aktenzeichen gibt; diese Angaben gingen sonst verloren.
"""

import sqlalchemy as sa
from alembic import op

revision: str = "0036"
down_revision: str | tuple[str, ...] | None = "0035"
branch_labels: str | tuple[str, ...] | None = None
depends_on: str | tuple[str, ...] | None = None

BESTANDTEILART = (
    "hauptforderung",
    "zinsen",
    "kosten_vorgerichtlich",
    "kosten_verfahren",
    "kosten_vollstreckung",
)
NEU = "nebenforderung_unaufgeteilt"


def _in(spalte: str, werte: tuple[str, ...]) -> str:
    return f"{spalte} IN ({', '.join(repr(w) for w in werte)})"


def _reihenfolge(mit_nebenforderung: bool) -> str:
    if not mit_nebenforderung:
        return (
            "reihenfolge IS NULL OR (cardinality(reihenfolge) = 3"
            " AND reihenfolge @> ARRAY['kosten', 'zinsen', 'hauptforderung'])"
        )
    return (
        "reihenfolge IS NULL OR (reihenfolge @> ARRAY['kosten', 'zinsen', 'hauptforderung']"
        " AND reihenfolge <@ ARRAY['kosten', 'zinsen', 'hauptforderung', 'nebenforderung']"
        " AND cardinality(reihenfolge) IN (3, 4)"
        " AND cardinality(reihenfolge) = 3 + (reihenfolge @> ARRAY['nebenforderung'])::int)"
    )


def upgrade() -> None:
    op.drop_constraint(op.f("ck_bestandteil_art"), "bestandteil", type_="check")
    op.create_check_constraint(
        op.f("ck_bestandteil_art"), "bestandteil", _in("art", (*BESTANDTEILART, NEU))
    )
    op.drop_constraint(op.f("ck_akte_reihenfolge_gruppen"), "akte", type_="check")
    op.create_check_constraint(op.f("ck_akte_reihenfolge_gruppen"), "akte", _reihenfolge(True))
    op.alter_column("titel", "stelle", existing_type=sa.Text(), nullable=True)
    op.alter_column("titel", "aktenzeichen", existing_type=sa.Text(), nullable=True)


def downgrade() -> None:
    op.execute(
        "DO $$ BEGIN"
        " IF EXISTS (SELECT 1 FROM public.bestandteil WHERE art = 'nebenforderung_unaufgeteilt')"
        " OR EXISTS (SELECT 1 FROM public.akte WHERE cardinality(reihenfolge) = 4)"
        " OR EXISTS (SELECT 1 FROM public.titel WHERE stelle IS NULL OR aktenzeichen IS NULL)"
        " THEN RAISE EXCEPTION USING"
        " MESSAGE = 'Rückweg von 0036 nicht möglich: Angaben einer Übernahme mit Stand bestehen.',"
        " ERRCODE = 'object_not_in_prerequisite_state';"
        " END IF; END $$"
    )
    op.alter_column("titel", "aktenzeichen", existing_type=sa.Text(), nullable=False)
    op.alter_column("titel", "stelle", existing_type=sa.Text(), nullable=False)
    op.drop_constraint(op.f("ck_akte_reihenfolge_gruppen"), "akte", type_="check")
    op.create_check_constraint(op.f("ck_akte_reihenfolge_gruppen"), "akte", _reihenfolge(False))
    op.drop_constraint(op.f("ck_bestandteil_art"), "bestandteil", type_="check")
    op.create_check_constraint(
        op.f("ck_bestandteil_art"), "bestandteil", _in("art", BESTANDTEILART)
    )
