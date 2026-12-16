# SPDX-License-Identifier: AGPL-3.0-or-later
"""Schriftverkehr an der Akte: Uhrzeit und verschlüsselter Text am Ereignis (M9b).

Revision: 0030
Vorgänger: 0029

Umsetzung von Fachkonzept Kap. 4.5 und 11.1, E-57 und E-62.

- ereignis.uhrzeit: optional, ohne Zeitzone, so wie eingegeben (Freigabe vom 15.12.2026), auf
  die Minute genau. Sie ordnet die Ereignisse eines Tages in der Chronik und wirkt auf nichts
  sonst.
- ereignis.text: Text eines Schriftverkehrs, verschlüsselt mit dem DEK des Haushalts
  (AES-256-GCM: Nonce, Chiffrat und Tag, E-62), bis 10.000 Zeichen; in UTF-8 höchstens 4 Byte
  je Zeichen, dazu 28 Byte für Nonce und Tag. Nur ``schriftverkehr`` hat einen Text, und jeder
  Schriftverkehr hat einen.
- ereignis.schluesselversion: Version des DEK für den Text; ``NULL`` genau dann, wenn es keinen
  Text gibt.
- Ein Schriftverkehr hat ein Datum und in den Details eine Richtung (``eingehend``,
  ``ausgehend``, ``intern``); die optionale Art steht lesbar in den Details (E-62).

Die Laufzeitrolle darf ``ereignis`` schon ändern und löschen (Migration 0003); ein Ereignis mit
Buchung bleibt unveränderlich. Der Trigger des Audit-Logs (Migration 0019) nennt geänderte
Felder ohne Wert (E-55).

Eine als irrtümlich angelegt geschlossene Akte nimmt keine Ereignisse mehr an (E-46, Migration
0013). Der Schlüsselwechsel (E-52) muss den Text eines Schriftverkehrs aber auch dort neu
verschlüsseln. Die Sperre lässt deshalb eine Änderung durch, die nur Text und Schlüsselversion
betrifft; alles andere bleibt gesperrt.

Rückweg: Er bricht ab, sobald es einen Schriftverkehr oder eine Uhrzeit gibt; beides ginge
sonst verloren.
"""

import sqlalchemy as sa
from alembic import op

revision: str = "0030"
down_revision: str | tuple[str, ...] | None = "0029"
branch_labels: str | tuple[str, ...] | None = None
depends_on: str | tuple[str, ...] | None = None

UEBERHANG = 28  # Nonce (12 Byte) und Tag (16 Byte)
ZEICHEN = 10_000
RICHTUNGEN = ("eingehend", "ausgehend", "intern")

PRUEFUNGEN = (
    ("uhrzeit_minute", "extract(second FROM uhrzeit) = 0"),
    ("text_laenge", f"octet_length(text) BETWEEN {UEBERHANG + 1} AND {UEBERHANG + 4 * ZEICHEN}"),
    ("schluesselversion", "schluesselversion >= 1"),
    ("text_version", "(schluesselversion IS NULL) = (text IS NULL)"),
    ("text_bei_schriftverkehr", "(typ = 'schriftverkehr') = (text IS NOT NULL)"),
    (
        "schriftverkehr_angaben",
        "typ <> 'schriftverkehr' OR (datum IS NOT NULL AND buchung_id IS NULL"
        # coalesce: ohne Richtung ergäbe IN sonst NULL, und NULL besteht jede Prüfung.
        " AND coalesce(details ->> 'richtung' IN ("
        + ", ".join(f"'{r}'" for r in RICHTUNGEN)
        + "), false))",
    ),
)

# Wie Migration 0013; neu ist nur die Ausnahme für den Schlüsselwechsel.
SPERRE_NEU = """
CREATE OR REPLACE FUNCTION public.verbindlichkeiten_ereignis_akte_irrtuemlich() RETURNS trigger
LANGUAGE plpgsql SET search_path = pg_catalog, pg_temp AS $$
BEGIN
    -- Nur Text und Schlüsselversion ändern sich: der Schlüsselwechsel (E-52, E-62).
    IF TG_OP = 'UPDATE'
       AND (to_jsonb(NEW) - 'text' - 'schluesselversion')
           = (to_jsonb(OLD) - 'text' - 'schluesselversion') THEN
        RETURN NEW;
    END IF;
    IF TG_OP IN ('UPDATE', 'DELETE') THEN
        PERFORM public.verbindlichkeiten_akte_irrtuemlich_sperre(OLD.akte_id, 'ereignis');
    END IF;
    IF TG_OP IN ('INSERT', 'UPDATE') THEN
        PERFORM public.verbindlichkeiten_akte_irrtuemlich_sperre(NEW.akte_id, 'ereignis');
        IF NEW.typ = 'akte_irrtuemlich' AND EXISTS (
            SELECT 1
              FROM public.akte_konto AS ak
              JOIN public.posting AS p ON p.konto_id = ak.konto_id
              JOIN public.buchung AS b ON b.id = p.buchung_id
             WHERE ak.akte_id = NEW.akte_id
               AND b.storno_von IS NULL
               AND NOT EXISTS (SELECT 1 FROM public.buchung AS s WHERE s.storno_von = b.id)
        ) THEN
            RAISE EXCEPTION USING
                MESSAGE = 'Als irrtümlich angelegt wird eine Akte erst geschlossen, wenn alle'
                    ' ihre Buchungen storniert sind (Fachkonzept E-46).',
                ERRCODE = 'restrict_violation',
                CONSTRAINT = 'akte_irrtuemlich_offene_buchungen', TABLE = 'ereignis';
        END IF;
        RETURN NEW;
    END IF;
    RETURN OLD;
END
$$
"""

# Stand von Migration 0013, für den Rückweg.
SPERRE_ALT = """
CREATE OR REPLACE FUNCTION public.verbindlichkeiten_ereignis_akte_irrtuemlich() RETURNS trigger
LANGUAGE plpgsql SET search_path = pg_catalog, pg_temp AS $$
BEGIN
    IF TG_OP IN ('UPDATE', 'DELETE') THEN
        PERFORM public.verbindlichkeiten_akte_irrtuemlich_sperre(OLD.akte_id, 'ereignis');
    END IF;
    IF TG_OP IN ('INSERT', 'UPDATE') THEN
        PERFORM public.verbindlichkeiten_akte_irrtuemlich_sperre(NEW.akte_id, 'ereignis');
        IF NEW.typ = 'akte_irrtuemlich' AND EXISTS (
            SELECT 1
              FROM public.akte_konto AS ak
              JOIN public.posting AS p ON p.konto_id = ak.konto_id
              JOIN public.buchung AS b ON b.id = p.buchung_id
             WHERE ak.akte_id = NEW.akte_id
               AND b.storno_von IS NULL
               AND NOT EXISTS (SELECT 1 FROM public.buchung AS s WHERE s.storno_von = b.id)
        ) THEN
            RAISE EXCEPTION USING
                MESSAGE = 'Als irrtümlich angelegt wird eine Akte erst geschlossen, wenn alle'
                    ' ihre Buchungen storniert sind (Fachkonzept E-46).',
                ERRCODE = 'restrict_violation',
                CONSTRAINT = 'akte_irrtuemlich_offene_buchungen', TABLE = 'ereignis';
        END IF;
        RETURN NEW;
    END IF;
    RETURN OLD;
END
$$
"""


def upgrade() -> None:
    op.add_column("ereignis", sa.Column("uhrzeit", sa.Time(), nullable=True))
    op.add_column("ereignis", sa.Column("text", sa.LargeBinary(), nullable=True))
    op.add_column("ereignis", sa.Column("schluesselversion", sa.Integer(), nullable=True))
    for name, bedingung in PRUEFUNGEN:
        op.create_check_constraint(op.f(f"ck_ereignis_{name}"), "ereignis", bedingung)
    op.execute(SPERRE_NEU)


def downgrade() -> None:
    op.execute("LOCK TABLE public.ereignis IN ACCESS EXCLUSIVE MODE")
    op.execute(
        "DO $$ BEGIN"
        " IF EXISTS (SELECT 1 FROM public.ereignis"
        " WHERE typ = 'schriftverkehr' OR uhrzeit IS NOT NULL) THEN"
        " RAISE EXCEPTION USING"
        " MESSAGE = 'Rückweg von 0030 würde Schriftverkehr oder Uhrzeiten löschen;"
        " abgebrochen.',"
        " ERRCODE = 'object_not_in_prerequisite_state';"
        " END IF;"
        " END $$"
    )
    op.execute(SPERRE_ALT)
    for name, _ in reversed(PRUEFUNGEN):
        op.drop_constraint(op.f(f"ck_ereignis_{name}"), "ereignis", type_="check")
    op.drop_column("ereignis", "schluesselversion")
    op.drop_column("ereignis", "text")
    op.drop_column("ereignis", "uhrzeit")
