# SPDX-License-Identifier: AGPL-3.0-or-later
"""Festschreibungen einer Akte speichern (M9b).

Revision: 0037
Vorgänger: 0036

Umsetzung von Fachkonzept Kap. 4.5 und 5.2 Schritt 7 und E-25 bis E-28.

- festschreibung: Akte, Stichtag und Zeitpunkt der Erfassung; nur anhängend. Die Stichtage
  einer Akte steigen streng: Vor dem Einfügen hält ein Trigger die Akte (``FOR NO KEY
  UPDATE``, bis zum Ende der Transaktion) und lehnt einen Stichtag ab, der nicht nach dem
  letzten der Akte liegt; ``erfasst_am`` setzt er auf ``now()``. Dass der Stichtag höchstens auf
  dem Vortag in der Zeitzone der Installation liegt (E-25), prüft das Modul; die Datenbank kennt
  diese Zeitzone nicht. Die Kontosperre der Festschreibung reicht ohnehin höchstens bis heute
  (E-29).
- festschreibung_buchung: Festschreibung, Buchung und korrigierter Zeitraum, ein Verweis auf die
  Festschreibung, deren Zeitraum die Buchung korrigiert, leer bei den Buchungen des eigenen
  Zeitraums. Eine Buchung gehört höchstens einer Festschreibung. Vor dem Einfügen prüft ein
  Trigger, dass die Buchung nicht stornierbar ist (E-28), Buchungsdatum und Wertstellung am
  Stichtag der Festschreibung hat (Kap. 5.2 Schritt 7) und dass ein korrigierter Zeitraum zu
  einer früheren Festschreibung derselben Akte gehört.
- UPDATE, DELETE und TRUNCATE auf beiden Tabellen lehnt ein Trigger je Anweisung ab, wie bei
  Buchungen (Migration 0001). Alle Trigger feuern immer (ENABLE ALWAYS).

Mit einer Festschreibung ist eine Akte nicht mehr löschbar: Die Festschreibung sperrt das
Zahlungskonto der Akte, und ein Konto mit Sperre hält seine Akte (E-45, Migration 0012). Der
Fremdschlüssel auf die Akte hat deshalb kein ``ON DELETE``.

Rechte der Laufzeitrolle (E-19): beide Tabellen lesen und anlegen. Das Audit-Log (Migration
0019) protokolliert eine Festschreibung unter ihrer Akte und jede ihrer Buchungen unter der
Festschreibung.

Die Funktionen sprechen Tabellen nur schemaqualifiziert an und haben einen festen search_path.
Die SQL-Texte enthalten weder Prozentzeichen noch Doppelpunkt-Namen, weil op.execute sie als
SQLAlchemy-Text verarbeitet.

Rückweg: Er bricht ab, sobald es eine Festschreibung gibt; sie ginge sonst verloren.
"""

import sqlalchemy as sa
from alembic import op

revision: str = "0037"
down_revision: str | tuple[str, ...] | None = "0036"
branch_labels: str | tuple[str, ...] | None = None
depends_on: str | tuple[str, ...] | None = None

APP = "finanzmanager_app"
TABELLEN = ("festschreibung", "festschreibung_buchung")

FUNKTIONEN = [
    # Vor dem Einfügen einer Festschreibung: Akte halten, Stichtag steigt streng, erfasst_am.
    """
CREATE FUNCTION public.verbindlichkeiten_festschreibung_vor_insert() RETURNS trigger
LANGUAGE plpgsql SET search_path = pg_catalog, pg_temp AS $$
DECLARE
    v_letzter date;
BEGIN
    NEW.erfasst_am := now();
    PERFORM 1 FROM public.akte AS a WHERE a.id = NEW.akte_id FOR NO KEY UPDATE;
    SELECT max(f.stichtag) INTO v_letzter
      FROM public.festschreibung AS f WHERE f.akte_id = NEW.akte_id;
    IF NEW.stichtag <= v_letzter THEN
        RAISE EXCEPTION USING
            MESSAGE = 'Der Stichtag einer Festschreibung liegt nach dem der vorigen ('
                || v_letzter || ').',
            ERRCODE = 'check_violation',
            CONSTRAINT = 'festschreibung_stichtag_steigt', TABLE = 'festschreibung';
    END IF;
    RETURN NEW;
END
$$
""",
    # Vor dem Einfügen einer Buchung der Festschreibung: nicht stornierbar, am Stichtag, und ein
    # korrigierter Zeitraum gehört zu einer früheren Festschreibung derselben Akte.
    """
CREATE FUNCTION public.verbindlichkeiten_festschreibung_buchung_vor_insert() RETURNS trigger
LANGUAGE plpgsql SET search_path = pg_catalog, pg_temp AS $$
DECLARE
    v_akte uuid;
    v_stichtag date;
BEGIN
    SELECT f.akte_id, f.stichtag INTO v_akte, v_stichtag
      FROM public.festschreibung AS f WHERE f.id = NEW.festschreibung_id;
    IF NOT EXISTS (
        SELECT 1 FROM public.buchung AS b
         WHERE b.id = NEW.buchung_id AND NOT b.stornierbar
           AND b.buchungsdatum = v_stichtag AND b.wertstellung = v_stichtag
    ) THEN
        RAISE EXCEPTION USING
            MESSAGE = 'Eine Buchung der Festschreibung ist nicht stornierbar und hat'
                || ' Buchungsdatum und Wertstellung an ihrem Stichtag.',
            ERRCODE = 'check_violation',
            CONSTRAINT = 'festschreibung_buchung_art', TABLE = 'festschreibung_buchung';
    END IF;
    IF NEW.korrigiert IS NOT NULL AND NOT EXISTS (
        SELECT 1 FROM public.festschreibung AS k
         WHERE k.id = NEW.korrigiert AND k.akte_id = v_akte AND k.stichtag < v_stichtag
    ) THEN
        RAISE EXCEPTION USING
            MESSAGE = 'Eine Korrekturbuchung korrigiert eine frühere Festschreibung derselben'
                || ' Akte.',
            ERRCODE = 'check_violation',
            CONSTRAINT = 'festschreibung_buchung_korrigiert', TABLE = 'festschreibung_buchung';
    END IF;
    RETURN NEW;
END
$$
""",
    # UPDATE, DELETE und TRUNCATE auf beiden Tabellen; je Anweisung.
    """
CREATE FUNCTION public.verbindlichkeiten_festschreibung_unveraenderlich() RETURNS trigger
LANGUAGE plpgsql SET search_path = pg_catalog, pg_temp AS $$
BEGIN
    RAISE EXCEPTION USING
        MESSAGE = TG_OP || ' auf ' || TG_TABLE_NAME
            || ' ist verboten; eine Festschreibung bleibt stehen.',
        ERRCODE = 'restrict_violation',
        CONSTRAINT = TG_TABLE_NAME || '_unveraenderlich', TABLE = TG_TABLE_NAME;
END
$$
""",
]

TRIGGER = [
    "CREATE TRIGGER festschreibung_vor_insert BEFORE INSERT ON public.festschreibung"
    " FOR EACH ROW EXECUTE FUNCTION public.verbindlichkeiten_festschreibung_vor_insert()",
    "CREATE TRIGGER festschreibung_buchung_vor_insert BEFORE INSERT"
    " ON public.festschreibung_buchung FOR EACH ROW"
    " EXECUTE FUNCTION public.verbindlichkeiten_festschreibung_buchung_vor_insert()",
    *(
        f"CREATE TRIGGER {tabelle}_unveraenderlich"
        f" BEFORE UPDATE OR DELETE OR TRUNCATE ON public.{tabelle}"
        " FOR EACH STATEMENT"
        " EXECUTE FUNCTION public.verbindlichkeiten_festschreibung_unveraenderlich()"
        for tabelle in TABELLEN
    ),
    # Audit-Log (Migration 0019): die Festschreibung unter ihrer Akte, ihre Buchungen unter ihr.
    "CREATE CONSTRAINT TRIGGER audit_log AFTER INSERT OR UPDATE OR DELETE"
    " ON public.festschreibung DEFERRABLE INITIALLY DEFERRED FOR EACH ROW"
    " EXECUTE FUNCTION public.kern_audit('akte_id')",
    "CREATE CONSTRAINT TRIGGER audit_log AFTER INSERT OR UPDATE OR DELETE"
    " ON public.festschreibung_buchung DEFERRABLE INITIALLY DEFERRED FOR EACH ROW"
    " EXECUTE FUNCTION public.kern_audit('festschreibung_id')",
]

# ENABLE ALWAYS: Die Trigger feuern auch bei session_replication_role = replica.
IMMER = [
    "ALTER TABLE public.festschreibung ENABLE ALWAYS TRIGGER festschreibung_vor_insert",
    "ALTER TABLE public.festschreibung_buchung"
    " ENABLE ALWAYS TRIGGER festschreibung_buchung_vor_insert",
    *(f"ALTER TABLE public.{t} ENABLE ALWAYS TRIGGER {t}_unveraenderlich" for t in TABELLEN),
    *(f"ALTER TABLE public.{t} ENABLE ALWAYS TRIGGER audit_log" for t in TABELLEN),
]


def upgrade() -> None:
    op.create_table(
        "festschreibung",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("akte_id", sa.Uuid(), nullable=False),
        sa.Column("stichtag", sa.Date(), nullable=False),
        sa.Column(
            "erfasst_am",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_festschreibung")),
        sa.ForeignKeyConstraint(
            ["akte_id"], ["akte.id"], name=op.f("fk_festschreibung_akte_id_akte")
        ),
        sa.UniqueConstraint("akte_id", "stichtag", name=op.f("uq_festschreibung_akte_id")),
    )
    op.create_table(
        "festschreibung_buchung",
        sa.Column("festschreibung_id", sa.Uuid(), nullable=False),
        sa.Column("buchung_id", sa.Uuid(), nullable=False),
        sa.Column("korrigiert", sa.Uuid(), nullable=True),
        sa.PrimaryKeyConstraint("buchung_id", name=op.f("pk_festschreibung_buchung")),
        sa.ForeignKeyConstraint(
            ["festschreibung_id"],
            ["festschreibung.id"],
            name=op.f("fk_festschreibung_buchung_festschreibung_id_festschreibung"),
        ),
        sa.ForeignKeyConstraint(
            ["buchung_id"],
            ["buchung.id"],
            name=op.f("fk_festschreibung_buchung_buchung_id_buchung"),
        ),
        sa.ForeignKeyConstraint(
            ["korrigiert"],
            ["festschreibung.id"],
            name=op.f("fk_festschreibung_buchung_korrigiert_festschreibung"),
        ),
    )
    op.create_index(
        op.f("ix_festschreibung_buchung_festschreibung_id"),
        "festschreibung_buchung",
        ["festschreibung_id"],
    )
    op.create_index(
        op.f("ix_festschreibung_buchung_korrigiert"), "festschreibung_buchung", ["korrigiert"]
    )
    for sql in (*FUNKTIONEN, *TRIGGER, *IMMER):
        op.execute(sql)
    for tabelle in TABELLEN:
        op.execute(f"GRANT SELECT, INSERT ON public.{tabelle} TO {APP}")


def downgrade() -> None:
    op.execute("LOCK TABLE public.festschreibung IN ACCESS EXCLUSIVE MODE")
    op.execute(
        "DO $$ BEGIN"
        " IF EXISTS (SELECT 1 FROM public.festschreibung) THEN"
        " RAISE EXCEPTION USING"
        " MESSAGE = 'Rückweg von 0037 würde Festschreibungen löschen; abgebrochen.',"
        " ERRCODE = 'object_not_in_prerequisite_state';"
        " END IF;"
        " END $$"
    )
    # DROP TABLE ist weder DELETE noch TRUNCATE; die Trigger halten es nicht auf.
    op.drop_table("festschreibung_buchung")
    op.drop_table("festschreibung")
    for funktion in (
        "verbindlichkeiten_festschreibung_unveraenderlich",
        "verbindlichkeiten_festschreibung_buchung_vor_insert",
        "verbindlichkeiten_festschreibung_vor_insert",
    ):
        op.execute(f"DROP FUNCTION public.{funktion}()")
