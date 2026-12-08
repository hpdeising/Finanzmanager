# SPDX-License-Identifier: AGPL-3.0-or-later
"""Anmeldung: Benutzer, serverseitige Sitzungen und ``buchung.erfasst_von``.

Revision: 0006
Vorgänger: 0005

Umsetzung von Fachkonzept Kap. 11.1 (Anmeldung) und Kap. 4.4/4.5 für Meilenstein M8, Teil 1.
Alle Tabellen sind Kern-Tabellen und verweisen nur auf Kern-Tabellen (E-17).

- benutzer: Anmeldename (je Haushalt ohne Unterschied der Groß- und Kleinschreibung eindeutig),
  Passwort-Hash (Argon2id), Zähler der Fehlversuche und Ende der Sperre. Das Schema trägt
  mehrere Benutzer je Haushalt; in M8 legt die Einrichtung genau einen an (Entscheidung vom
  08.12.2026). Der umschlossene Dokumentschlüssel folgt mit M8-2.
- sitzung: serverseitige Sitzung. Gespeichert ist nur der SHA-256 des Tokens, nie das Token
  selbst; dazu das CSRF-Token und die Zeitpunkte für den Ablauf.
- buchung.erfasst_von: Benutzer, der die Buchung erfasst hat (Kap. 4.4). Wie ``erfasst_am``
  setzt ihn ein Trigger, hier aus der Einstellung ``finanzmanager.benutzer`` der Transaktion;
  ein Wert vom Client wird ersetzt. Ohne Einstellung bleibt die Spalte leer, so wie bei allen
  Buchungen vor dieser Migration und bei Buchungen ohne Anmeldung (Beispielakte). Der
  Fremdschlüssel über (erfasst_von, haushalt_id) stellt sicher, dass der Benutzer zum Haushalt
  der Buchung gehört. Die Spalte kommt ohne Vorgabewert dazu; bestehende Buchungen werden
  dabei nicht geändert.

Rechte der Laufzeitrolle (E-19): Benutzer anlegen und lesen; ändern nur Passwort-Hash,
Fehlversuche und Sperre; nie löschen. Sitzungen anlegen, lesen, löschen; ändern nur den
Zeitpunkt der letzten Aktivität.

Rückweg: Er bricht ab, sobald es Benutzer gibt (wie bei 0002, 0004 und 0005).
"""

import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision: str = "0006"
down_revision: str | tuple[str, ...] | None = "0005"
branch_labels: str | tuple[str, ...] | None = None
depends_on: str | tuple[str, ...] | None = None

APP = "finanzmanager_app"
EINSTELLUNG = "finanzmanager.benutzer"

ERFASST_VON_FUNKTION = f"""
CREATE FUNCTION public.ledger_buchung_erfasst_von() RETURNS trigger
LANGUAGE plpgsql SET search_path = pg_catalog, pg_temp AS $$
BEGIN
    NEW.erfasst_von := CAST(NULLIF(current_setting('{EINSTELLUNG}', true), '') AS uuid);
    RETURN NEW;
END
$$
"""

ERFASST_VON_TRIGGER = """
CREATE TRIGGER buchung_erfasst_von BEFORE INSERT ON public.buchung
FOR EACH ROW EXECUTE FUNCTION public.ledger_buchung_erfasst_von()
"""


def _uuid_pk() -> sa.Column[uuid.UUID]:
    return sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False)


def _zeitstempel(name: str) -> sa.Column[datetime]:
    return sa.Column(
        name, sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False
    )


def upgrade() -> None:
    op.create_table(
        "benutzer",
        _uuid_pk(),
        sa.Column("haushalt_id", sa.Uuid(), nullable=False),
        sa.Column("anmeldename", sa.Text(), nullable=False),
        sa.Column("passwort_hash", sa.Text(), nullable=False),
        sa.Column("fehlversuche", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("gesperrt_bis", sa.DateTime(timezone=True), nullable=True),
        _zeitstempel("angelegt_am"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_benutzer")),
        sa.ForeignKeyConstraint(
            ["haushalt_id"], ["haushalt.id"], name=op.f("fk_benutzer_haushalt_id_haushalt")
        ),
        sa.UniqueConstraint("id", "haushalt_id", name=op.f("uq_benutzer_id")),
        sa.CheckConstraint(
            "char_length(anmeldename) BETWEEN 1 AND 100"
            " AND anmeldename = btrim(anmeldename)"
            " AND anmeldename !~ '[[:cntrl:]]'",
            name=op.f("ck_benutzer_anmeldename_format"),
        ),
        sa.CheckConstraint(
            "passwort_hash LIKE '$argon2id$%'", name=op.f("ck_benutzer_passwort_argon2id")
        ),
        sa.CheckConstraint(
            "fehlversuche >= 0", name=op.f("ck_benutzer_fehlversuche_nicht_negativ")
        ),
    )
    op.execute(
        "CREATE UNIQUE INDEX uq_benutzer_anmeldename"
        " ON public.benutzer (haushalt_id, lower(anmeldename))"
    )

    op.create_table(
        "sitzung",
        sa.Column("token_hash", sa.Text(), nullable=False),
        sa.Column("benutzer_id", sa.Uuid(), nullable=False),
        sa.Column("csrf_token", sa.Text(), nullable=False),
        _zeitstempel("angelegt_am"),
        _zeitstempel("zuletzt_aktiv"),
        sa.PrimaryKeyConstraint("token_hash", name=op.f("pk_sitzung")),
        sa.ForeignKeyConstraint(
            ["benutzer_id"], ["benutzer.id"], name=op.f("fk_sitzung_benutzer_id_benutzer")
        ),
        sa.CheckConstraint(
            "token_hash ~ '^[0-9a-f]{64}$'", name=op.f("ck_sitzung_token_hash_format")
        ),
        sa.CheckConstraint(
            "csrf_token ~ '^[0-9a-f]{64}$'", name=op.f("ck_sitzung_csrf_token_format")
        ),
        sa.CheckConstraint(
            "zuletzt_aktiv >= angelegt_am", name=op.f("ck_sitzung_aktiv_nach_beginn")
        ),
    )
    op.create_index(op.f("ix_sitzung_benutzer_id"), "sitzung", ["benutzer_id"])

    op.add_column("buchung", sa.Column("erfasst_von", sa.Uuid(), nullable=True))
    op.create_foreign_key(
        op.f("fk_buchung_erfasst_von_benutzer"),
        "buchung",
        "benutzer",
        ["erfasst_von", "haushalt_id"],
        ["id", "haushalt_id"],
    )
    op.execute(ERFASST_VON_FUNKTION)
    op.execute(ERFASST_VON_TRIGGER)
    # ENABLE ALWAYS: Der Trigger feuert auch bei session_replication_role = replica (Kap. 4.4).
    op.execute("ALTER TABLE public.buchung ENABLE ALWAYS TRIGGER buchung_erfasst_von")

    op.execute(f"GRANT SELECT, INSERT ON public.benutzer TO {APP}")
    op.execute(
        f"GRANT UPDATE (passwort_hash, fehlversuche, gesperrt_bis) ON public.benutzer TO {APP}"
    )
    op.execute(f"GRANT SELECT, INSERT, DELETE ON public.sitzung TO {APP}")
    op.execute(f"GRANT UPDATE (zuletzt_aktiv) ON public.sitzung TO {APP}")


def downgrade() -> None:
    op.execute("LOCK TABLE public.benutzer IN ACCESS EXCLUSIVE MODE")
    op.execute(
        "DO $$ BEGIN"
        " IF EXISTS (SELECT 1 FROM public.benutzer) THEN"
        " RAISE EXCEPTION USING"
        " MESSAGE = 'Rückweg von 0006 würde Benutzer löschen; abgebrochen.',"
        " ERRCODE = 'object_not_in_prerequisite_state';"
        " END IF;"
        " END $$"
    )
    op.execute("DROP TRIGGER buchung_erfasst_von ON public.buchung")
    op.execute("DROP FUNCTION public.ledger_buchung_erfasst_von()")
    op.drop_constraint(op.f("fk_buchung_erfasst_von_benutzer"), "buchung", type_="foreignkey")
    op.drop_column("buchung", "erfasst_von")
    op.drop_table("sitzung")
    op.drop_table("benutzer")
