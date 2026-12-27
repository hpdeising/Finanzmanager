# SPDX-License-Identifier: AGPL-3.0-or-later
"""Konten in jeder Währung (M9f).

Revision: 0056
Vorgänger: 0055

Umsetzung von Fachkonzept Kap. 4.1, 4.4, 4.5, 5.9 und 11.1 und E-77:

- konto: Die Währung ist ein Kürzel nach ISO 4217 statt immer EUR. Vorhandene Konten bleiben in
  Euro. Dass sie sich nie ändert, prüft weiter der Trigger aus 0001.
- posting: Alle Konten einer Buchung haben dieselbe Währung. Der Trigger für Summe null aus 0001
  bleibt unverändert.
- umbuchung: Gebühr eines Umtauschs und ihre Kategorie.
- umsatz_verknuepfung: Betrag in Euro laut Abrechnung bei einem Umsatz in fremder Währung.
- csv_profil: Spalte mit der Währung.
- wechselkurs_zustimmung: Zustimmung zum Laden der Wechselkurse je Person. Sie stand bisher an der
  Kursquelle des Depots und zieht hierher um.
- wechselkurs_eigen: Kurse, die eine Person selbst einträgt.

Rechte der Laufzeitrolle (E-19): Von einem eigenen Kurs ändert sie nur den Wert, eine Zustimmung
legt sie nur an und löscht sie. An ``umbuchung``, ``umsatz_verknuepfung`` und ``csv_profil``
genügen die vorhandenen Rechte.

Audit-Log (E-55): Beide neuen Tabellen stehen darin, je Person, ohne Werte.

Rückweg: Er bricht ab, solange es Konten in fremder Währung gibt. Eigene Kurse gehen verloren, und
Zustimmungen von Personen ohne Kursquelle.
"""

import sqlalchemy as sa
from alembic import op

revision: str = "0056"
down_revision: str | tuple[str, ...] | None = "0055"
branch_labels: str | tuple[str, ...] | None = None
depends_on: str | tuple[str, ...] | None = None

APP = "finanzmanager_app"

# Zurückgestellt wie ledger_pruefe_buchung aus 0001; feuert für jedes Posting.
PRUEFE_WAEHRUNG = """
CREATE FUNCTION public.ledger_pruefe_waehrung() RETURNS trigger
LANGUAGE plpgsql SET search_path = pg_catalog, pg_temp AS $$
BEGIN
    IF (SELECT count(DISTINCT k.waehrung)
          FROM public.posting AS p JOIN public.konto AS k ON k.id = p.konto_id
         WHERE p.buchung_id = NEW.buchung_id) > 1 THEN
        RAISE EXCEPTION USING
            MESSAGE = 'Buchung ' || NEW.buchung_id || ' bebucht Konten verschiedener Währungen.',
            ERRCODE = 'check_violation',
            CONSTRAINT = 'buchung_eine_waehrung', TABLE = 'posting';
    END IF;
    RETURN NULL;
END
$$
"""


def _regel(tabelle: str, name: str, ausdruck: str) -> sa.CheckConstraint:
    return sa.CheckConstraint(ausdruck, name=op.f(f"ck_{tabelle}_{name}"))


def _audit_log(tabelle: str) -> None:
    op.execute(
        "CREATE CONSTRAINT TRIGGER audit_log AFTER INSERT OR UPDATE OR DELETE"
        f" ON public.{tabelle} DEFERRABLE INITIALLY DEFERRED FOR EACH ROW"
        " EXECUTE FUNCTION public.kern_audit('benutzer_id')"
    )
    # ENABLE ALWAYS: Der Trigger feuert auch bei session_replication_role = replica.
    op.execute(f"ALTER TABLE public.{tabelle} ENABLE ALWAYS TRIGGER audit_log")


def _pruefe_anstehendes() -> None:
    """Aufgeschobene Prüfungen jetzt ausführen; sonst ließen sich die Tabellen in derselben
    Transaktion nicht weiter ändern (siehe 0055)."""
    op.execute("SET CONSTRAINTS ALL IMMEDIATE")
    op.execute("SET CONSTRAINTS ALL DEFERRED")


def upgrade() -> None:
    op.drop_constraint(op.f("ck_konto_nur_eur"), "konto")
    op.create_check_constraint(op.f("ck_konto_waehrung"), "konto", "waehrung ~ '^[A-Z]{3}$'")
    op.execute(PRUEFE_WAEHRUNG)
    op.execute("REVOKE ALL ON FUNCTION public.ledger_pruefe_waehrung() FROM PUBLIC")
    op.execute(
        "CREATE CONSTRAINT TRIGGER posting_waehrung AFTER INSERT ON public.posting"
        " DEFERRABLE INITIALLY DEFERRED"
        " FOR EACH ROW EXECUTE FUNCTION public.ledger_pruefe_waehrung()"
    )
    op.execute("ALTER TABLE public.posting ENABLE ALWAYS TRIGGER posting_waehrung")

    op.add_column("umbuchung", sa.Column("gebuehr", sa.Numeric(19, 4), nullable=True))
    op.add_column("umbuchung", sa.Column("gebuehr_kategorie_id", sa.Uuid(), nullable=True))
    op.create_foreign_key(
        op.f("fk_umbuchung_gebuehr_kategorie_id_kategorie"),
        "umbuchung",
        "kategorie",
        ["gebuehr_kategorie_id"],
        ["id"],
    )
    op.create_index(
        op.f("ix_umbuchung_gebuehr_kategorie_id"), "umbuchung", ["gebuehr_kategorie_id"]
    )
    op.create_check_constraint(
        op.f("ck_umbuchung_gebuehr"),
        "umbuchung",
        "(gebuehr IS NULL) = (gebuehr_kategorie_id IS NULL) AND (gebuehr IS NULL OR gebuehr > 0)",
    )
    op.add_column("umsatz_verknuepfung", sa.Column("euro_betrag", sa.Numeric(19, 4), nullable=True))
    op.create_check_constraint(
        op.f("ck_umsatz_verknuepfung_euro_betrag"), "umsatz_verknuepfung", "euro_betrag > 0"
    )
    op.add_column("csv_profil", sa.Column("spalte_waehrung", sa.Text(), nullable=True))

    op.create_table(
        "wechselkurs_zustimmung",
        sa.Column("benutzer_id", sa.Uuid(), nullable=False),
        sa.Column("seit", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("benutzer_id", name=op.f("pk_wechselkurs_zustimmung")),
        sa.ForeignKeyConstraint(
            ["benutzer_id"],
            ["benutzer.id"],
            name=op.f("fk_wechselkurs_zustimmung_benutzer_id_benutzer"),
        ),
    )
    op.create_table(
        "wechselkurs_eigen",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("benutzer_id", sa.Uuid(), nullable=False),
        sa.Column("waehrung", sa.Text(), nullable=False),
        sa.Column("tag", sa.Date(), nullable=False),
        sa.Column("kurs", sa.Numeric(19, 8), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_wechselkurs_eigen")),
        sa.ForeignKeyConstraint(
            ["benutzer_id"],
            ["benutzer.id"],
            name=op.f("fk_wechselkurs_eigen_benutzer_id_benutzer"),
        ),
        sa.UniqueConstraint(
            "benutzer_id",
            "waehrung",
            "tag",
            name=op.f("uq_wechselkurs_eigen_benutzer_id"),
        ),
        _regel("wechselkurs_eigen", "kurs", "kurs > 0"),
        _regel("wechselkurs_eigen", "waehrung", "waehrung ~ '^[A-Z]{3}$' AND waehrung <> 'EUR'"),
    )
    for tabelle in ("wechselkurs_zustimmung", "wechselkurs_eigen"):
        op.execute(f"GRANT SELECT, INSERT, DELETE ON public.{tabelle} TO {APP}")
        _audit_log(tabelle)
    op.execute(f"GRANT UPDATE (kurs) ON public.wechselkurs_eigen TO {APP}")

    op.execute(
        "INSERT INTO public.wechselkurs_zustimmung (benutzer_id, seit)"
        " SELECT benutzer_id, ezb_seit FROM public.kursquelle WHERE ezb_seit IS NOT NULL"
    )
    _pruefe_anstehendes()
    op.drop_column("kursquelle", "ezb_seit")


def downgrade() -> None:
    op.execute("LOCK TABLE public.konto IN ACCESS EXCLUSIVE MODE")
    op.execute(
        "DO $$ BEGIN"
        " IF EXISTS (SELECT 1 FROM public.konto WHERE waehrung <> 'EUR') THEN"
        " RAISE EXCEPTION USING"
        " MESSAGE = 'Rückweg von 0056 ist mit Konten in fremder Währung nicht möglich;"
        " abgebrochen.',"
        " ERRCODE = 'object_not_in_prerequisite_state';"
        " END IF;"
        " END $$"
    )
    op.add_column("kursquelle", sa.Column("ezb_seit", sa.DateTime(timezone=True), nullable=True))
    op.execute(f"GRANT UPDATE (ezb_seit) ON public.kursquelle TO {APP}")
    op.execute(
        "UPDATE public.kursquelle AS q SET ezb_seit = z.seit"
        " FROM public.wechselkurs_zustimmung AS z WHERE z.benutzer_id = q.benutzer_id"
    )
    _pruefe_anstehendes()
    op.drop_table("wechselkurs_eigen")
    op.drop_table("wechselkurs_zustimmung")
    op.drop_column("csv_profil", "spalte_waehrung")
    op.drop_constraint(op.f("ck_umsatz_verknuepfung_euro_betrag"), "umsatz_verknuepfung")
    op.drop_column("umsatz_verknuepfung", "euro_betrag")
    op.drop_constraint(op.f("ck_umbuchung_gebuehr"), "umbuchung")
    op.drop_index(op.f("ix_umbuchung_gebuehr_kategorie_id"), "umbuchung")
    op.drop_constraint(op.f("fk_umbuchung_gebuehr_kategorie_id_kategorie"), "umbuchung")
    op.drop_column("umbuchung", "gebuehr_kategorie_id")
    op.drop_column("umbuchung", "gebuehr")
    op.execute("DROP TRIGGER posting_waehrung ON public.posting")
    op.execute("DROP FUNCTION public.ledger_pruefe_waehrung()")
    op.drop_constraint(op.f("ck_konto_waehrung"), "konto")
    op.create_check_constraint(op.f("ck_konto_nur_eur"), "konto", "waehrung = 'EUR'")
