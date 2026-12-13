# SPDX-License-Identifier: AGPL-3.0-or-later
"""Audit-Log (M9a).

Revision: 0019
Vorgänger: 0018

Umsetzung von Fachkonzept Kap. 4.5 und 11.1 (Audit-Log) und E-55.

- audit_log: Haushalt, Benutzer, Art des Zugangs, Zeitpunkt, Entität (``entitaet_typ``,
  ``entitaet_id``, ohne Fremdschlüssel, E-17), Aktion und bei einer Änderung die Namen der
  geänderten Felder, nie Werte.
- Ein Trigger je protokollierter Tabelle schreibt den Eintrag. Er ist zurückgestellt
  (DEFERRABLE INITIALLY DEFERRED) und liest den Benutzer erst am Ende der Transaktion aus der
  Einstellung ``finanzmanager.benutzer``; so kann die Einrichtung den Benutzer anlegen und ihn
  danach als Handelnden setzen. Fehlt der Benutzer, lehnt der Trigger die Änderung der
  Laufzeitrolle ab. Änderungen anderer Rollen (Migrationen, Wiederherstellung, Dienst der
  Sicherung) schreiben nichts hinein. Eine Änderung nur von Spalten, die die Tabelle
  ausnimmt, ist kein Eintrag: am Benutzer die Sperre nach Fehlversuchen, weil Anmeldungen
  nicht im Audit-Log stehen (P-24).
- Bei Verknüpfungstabellen ist die Entität die Seite, zu der die Verknüpfung gehört.
- Alle diese Trigger feuern immer (ENABLE ALWAYS), wie die des Buchungskerns; das holt diese
  Migration auch für die beiden Trigger aus 0018 nach.

Welche Tabellen protokolliert werden, melden Kern und Module an
(``app.kern.audit.REGISTER``); ein Test prüft, dass diese Migration dieselben anlegt.
Buchungen, Postings und Konten stehen nicht darin: Buchungen ändern sich nie, und wer sie
wann erfasst hat, steht schon an der Buchung (``erfasst_von``, ``erfasst_am``).

Rechte der Laufzeitrolle (E-19): lesen und anhängen; nicht ändern, nicht löschen.

Rückweg: Er bricht ab, sobald das Audit-Log Einträge hat (wie bei 0006).
"""

import sqlalchemy as sa
from alembic import op

revision: str = "0019"
down_revision: str | tuple[str, ...] | None = "0018"
branch_labels: str | tuple[str, ...] | None = None
depends_on: str | tuple[str, ...] | None = None

APP = "finanzmanager_app"
EINSTELLUNG = "finanzmanager.benutzer"

# Tabelle, Spalte der Entität, ausgenommene Spalten. Gleich dem Register in app.kern.audit
# und den Anmeldungen der Module zum Zeitpunkt dieser Migration. Am Haushalt nur Änderungen
# (NUR_AENDERUNGEN): Er entsteht einmal bei der Einrichtung; protokolliert wird etwa ein
# Wechsel der Betriebsart.
NUR_AENDERUNGEN = frozenset({"haushalt"})
TABELLEN: tuple[tuple[str, str, tuple[str, ...]], ...] = (
    # Kern
    ("haushalt", "id", ()),
    ("benutzer", "id", ("heimnetz_gesperrt_bis",)),
    ("schluessel_umschlag", "benutzer_id", ()),
    ("dokument", "id", ()),
    ("csv_profil", "id", ()),
    ("import_lauf", "id", ()),
    ("import_zeile", "id", ()),
    ("import_zeile_buchung", "zeile_id", ()),
    # Modul Verbindlichkeiten
    ("glaeubiger", "id", ()),
    ("akte", "id", ()),
    ("akte_konto", "akte_id", ()),
    ("akte_teilungstag", "akte_id", ()),
    ("akte_freigabe", "akte_id", ()),
    ("akte_dokument", "akte_id", ()),
    ("bestandteil", "id", ()),
    ("zinsregel", "id", ()),
    ("ereignis", "id", ()),
    ("ereignis_beleg", "ereignis_id", ()),
    ("absender", "benutzer_id", ()),
)

PROTOKOLL = f"""
CREATE FUNCTION public.kern_audit() RETURNS trigger
LANGUAGE plpgsql SET search_path = pg_catalog, pg_temp AS $$
DECLARE
    v_zeile jsonb;
    v_alt jsonb;
    v_aktion text;
    v_felder text[];
    v_benutzer uuid;
    v_haushalt uuid;
BEGIN
    -- Nur die Laufzeitrolle handelt für einen Benutzer; Migrationen, Wiederherstellung und
    -- der Dienst der Sicherung laufen als Eigentümerrolle und schreiben nichts (Kap. 11.1).
    IF current_user <> '{APP}' THEN
        RETURN NULL;
    END IF;
    IF TG_OP = 'INSERT' THEN
        v_aktion := 'anlegen';
        v_zeile := to_jsonb(NEW);
    ELSIF TG_OP = 'DELETE' THEN
        v_aktion := 'loeschen';
        v_zeile := to_jsonb(OLD);
    ELSE
        v_aktion := 'aendern';
        v_zeile := to_jsonb(NEW);
        v_alt := to_jsonb(OLD);
        -- Nur die Namen der Felder, nie Werte (E-55).
        SELECT array_agg(neu.key ORDER BY neu.key) INTO v_felder
          FROM jsonb_each(v_zeile) AS neu
         WHERE neu.value IS DISTINCT FROM v_alt -> neu.key
           AND neu.key <> ALL (TG_ARGV[1:]);
        IF v_felder IS NULL THEN
            RETURN NULL;
        END IF;
    END IF;
    v_benutzer := CAST(NULLIF(current_setting('{EINSTELLUNG}', true), '') AS uuid);
    SELECT haushalt_id INTO v_haushalt FROM public.benutzer WHERE id = v_benutzer;
    IF v_haushalt IS NULL THEN
        RAISE EXCEPTION USING
            MESSAGE = 'Änderung ohne handelnden Benutzer; das Audit-Log braucht ihn'
                ' (Fachkonzept E-55).',
            ERRCODE = 'insufficient_privilege',
            CONSTRAINT = 'audit_log_benutzer', TABLE = TG_TABLE_NAME;
    END IF;
    INSERT INTO public.audit_log
        (haushalt_id, benutzer_id, entitaet_typ, entitaet_id, aktion, felder)
    VALUES
        (v_haushalt, v_benutzer, TG_TABLE_NAME, CAST(v_zeile ->> TG_ARGV[0] AS uuid),
         v_aktion, v_felder);
    RETURN NULL;
END
$$
"""  # noqa: S608


TRIGGER_0018 = (
    ("benutzer", "benutzer_ein_verwalter"),
    ("akte_freigabe", "akte_freigabe_pruefen"),
)


def _argumente(entitaet: str, ohne: tuple[str, ...]) -> str:
    return ", ".join(f"'{name}'" for name in (entitaet, *ohne))


def upgrade() -> None:
    op.create_table(
        "audit_log",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=True), nullable=False),
        sa.Column("haushalt_id", sa.Uuid(), nullable=False),
        sa.Column("benutzer_id", sa.Uuid(), nullable=False),
        sa.Column("zugang", sa.Text(), server_default=sa.text("'anmeldung'"), nullable=False),
        sa.Column(
            "zeitpunkt",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("entitaet_typ", sa.Text(), nullable=False),
        sa.Column("entitaet_id", sa.Uuid(), nullable=False),
        sa.Column("aktion", sa.Text(), nullable=False),
        sa.Column("felder", sa.ARRAY(sa.Text()), nullable=True),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_audit_log")),
        sa.ForeignKeyConstraint(
            ["haushalt_id"], ["haushalt.id"], name=op.f("fk_audit_log_haushalt_id_haushalt")
        ),
        sa.ForeignKeyConstraint(
            ["benutzer_id", "haushalt_id"],
            ["benutzer.id", "benutzer.haushalt_id"],
            name=op.f("fk_audit_log_benutzer_id_benutzer"),
        ),
        sa.CheckConstraint(
            "aktion IN ('anlegen', 'aendern', 'loeschen')", name=op.f("ck_audit_log_aktion")
        ),
        sa.CheckConstraint("zugang IN ('anmeldung')", name=op.f("ck_audit_log_zugang")),
        sa.CheckConstraint(
            "(aktion = 'aendern') = (felder IS NOT NULL)"
            " AND (felder IS NULL OR cardinality(felder) > 0)",
            name=op.f("ck_audit_log_felder_nur_bei_aenderung"),
        ),
    )
    op.create_index(op.f("ix_audit_log_haushalt_id"), "audit_log", ["haushalt_id"])
    op.create_index(op.f("ix_audit_log_benutzer_id"), "audit_log", ["benutzer_id"])
    op.execute(f"GRANT SELECT, INSERT ON public.audit_log TO {APP}")

    op.execute(PROTOKOLL)
    for tabelle, entitaet, ohne in TABELLEN:
        ereignisse = "UPDATE" if tabelle in NUR_AENDERUNGEN else "INSERT OR UPDATE OR DELETE"
        op.execute(
            f"CREATE CONSTRAINT TRIGGER audit_log AFTER {ereignisse}"
            f" ON public.{tabelle} DEFERRABLE INITIALLY DEFERRED FOR EACH ROW"
            f" EXECUTE FUNCTION public.kern_audit({_argumente(entitaet, ohne)})"
        )
        # ENABLE ALWAYS: Der Trigger feuert auch bei session_replication_role = replica.
        op.execute(f"ALTER TABLE public.{tabelle} ENABLE ALWAYS TRIGGER audit_log")
    # Ebenso die Trigger aus 0018, die dort ohne ENABLE ALWAYS angelegt wurden.
    for tabelle, trigger in TRIGGER_0018:
        op.execute(f"ALTER TABLE public.{tabelle} ENABLE ALWAYS TRIGGER {trigger}")


def downgrade() -> None:
    op.execute("LOCK TABLE public.audit_log IN ACCESS EXCLUSIVE MODE")
    op.execute(
        "DO $$ BEGIN"
        " IF EXISTS (SELECT 1 FROM public.audit_log) THEN"
        " RAISE EXCEPTION USING"
        " MESSAGE = 'Rückweg von 0019 würde das Audit-Log löschen; abgebrochen.',"
        " ERRCODE = 'object_not_in_prerequisite_state';"
        " END IF;"
        " END $$"
    )
    for tabelle, trigger in TRIGGER_0018:
        op.execute(f"ALTER TABLE public.{tabelle} ENABLE TRIGGER {trigger}")
    for tabelle, _, _ in reversed(TABELLEN):
        op.execute(f"DROP TRIGGER audit_log ON public.{tabelle}")
    op.execute("DROP FUNCTION public.kern_audit()")
    op.drop_table("audit_log")
