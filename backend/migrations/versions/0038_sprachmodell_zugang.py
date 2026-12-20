# SPDX-License-Identifier: AGPL-3.0-or-later
"""Zugang eines Sprachmodells freischalten und widerrufen (M9c).

Revision: 0038
Vorgänger: 0037

Umsetzung von Fachkonzept Kap. 4.5 und 11.1 („Sprachmodelle (M9c, E-64)“), technische
Festlegungen im Rahmen von E-64 (Review vom 19.12.2026).

- schluessel_umschlag: neue Art ``sprachmodell``. Sie umschließt den privaten Schlüssel der
  Person (``inhalt = 'privat'``) mit einem Schlüssel, den HKDF-SHA256 aus dem Zugangstoken
  ableitet; die Parameter von Argon2id bleiben bei ihr leer, bei den anderen Arten Pflicht.
- sprachmodell_zugang: je Benutzer höchstens ein Zugang mit dem SHA-256 des Zugangstokens (nie
  dem Token selbst). Der Zugang verweist auf seinen Umschlag; wird der Umschlag gelöscht, etwa
  beim Entfernen der Person (E-52), verschwindet der Zugang mit ihm.
- audit_log: Zugang ``sprachmodell`` und Aktion ``lesen``. ``lesen`` gibt es nur mit diesem
  Zugang; mit ihm nur ``lesen`` und ``anlegen`` (Vorschläge). Lesende Zugriffe von Personen
  stehen weiter nicht darin (P-24).

Rechte der Laufzeitrolle (E-19): sprachmodell_zugang lesen, anlegen und löschen. An
schluessel_umschlag ändert sich nichts; die Laufzeitrolle darf dort schon anlegen und löschen
(Migrationen 0007, 0022). Das Audit-Log protokolliert den Zugang unter dem Benutzer.

Rückweg: Er bricht ab, solange es einen Zugang oder einen Eintrag des Zugangs im Audit-Log
gibt.
"""

import sqlalchemy as sa
from alembic import op

revision: str = "0038"
down_revision: str | tuple[str, ...] | None = "0037"
branch_labels: str | tuple[str, ...] | None = None
depends_on: str | tuple[str, ...] | None = None

APP = "finanzmanager_app"

ARTEN_ALT = "'passwort', 'wiederherstellung'"
ARTEN_NEU = f"{ARTEN_ALT}, 'sprachmodell'"
AKTIONEN_ALT = "'anlegen', 'aendern', 'loeschen', 'wiederherstellen'"
AKTIONEN_NEU = f"{AKTIONEN_ALT}, 'lesen'"
ZUGAENGE_ALT = "'anmeldung', 'wiederherstellung'"
ZUGAENGE_NEU = f"{ZUGAENGE_ALT}, 'sprachmodell'"
KDF = ("kdf_speicher", "kdf_durchlaeufe", "kdf_parallel")


def _setze(tabelle: str, name: str, ausdruck: str) -> None:
    op.drop_constraint(op.f(f"ck_{tabelle}_{name}"), tabelle)
    op.create_check_constraint(op.f(f"ck_{tabelle}_{name}"), tabelle, ausdruck)


def upgrade() -> None:
    _setze("schluessel_umschlag", "art", f"art IN ({ARTEN_NEU})")
    for spalte in KDF:
        op.alter_column("schluessel_umschlag", spalte, nullable=True)
    op.create_check_constraint(
        op.f("ck_schluessel_umschlag_kdf_nur_mit_argon2"),
        "schluessel_umschlag",
        "(art = 'sprachmodell') = (kdf_speicher IS NULL)"
        " AND (kdf_speicher IS NULL) = (kdf_durchlaeufe IS NULL)"
        " AND (kdf_speicher IS NULL) = (kdf_parallel IS NULL)",
    )
    op.create_check_constraint(
        op.f("ck_schluessel_umschlag_sprachmodell_privat"),
        "schluessel_umschlag",
        "art <> 'sprachmodell' OR inhalt = 'privat'",
    )

    op.create_table(
        "sprachmodell_zugang",
        sa.Column("benutzer_id", sa.Uuid(), nullable=False),
        sa.Column("art", sa.Text(), server_default=sa.text("'sprachmodell'"), nullable=False),
        sa.Column("token_hash", sa.Text(), nullable=False),
        sa.Column(
            "angelegt_am",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("benutzer_id", name=op.f("pk_sprachmodell_zugang")),
        sa.ForeignKeyConstraint(
            ["benutzer_id", "art"],
            ["schluessel_umschlag.benutzer_id", "schluessel_umschlag.art"],
            name=op.f("fk_sprachmodell_zugang_benutzer_id_schluessel_umschlag"),
            ondelete="CASCADE",
        ),
        sa.UniqueConstraint("token_hash", name=op.f("uq_sprachmodell_zugang_token_hash")),
        sa.CheckConstraint("art = 'sprachmodell'", name=op.f("ck_sprachmodell_zugang_art")),
        sa.CheckConstraint(
            "token_hash ~ '^[0-9a-f]{64}$'", name=op.f("ck_sprachmodell_zugang_token_hash")
        ),
    )

    _setze("audit_log", "aktion", f"aktion IN ({AKTIONEN_NEU})")
    _setze("audit_log", "zugang", f"zugang IN ({ZUGAENGE_NEU})")
    op.create_check_constraint(
        op.f("ck_audit_log_sprachmodell"),
        "audit_log",
        "(aktion <> 'lesen' OR zugang = 'sprachmodell')"
        " AND (zugang <> 'sprachmodell' OR aktion IN ('lesen', 'anlegen'))",
    )

    # Audit-Log (Migration 0019): der Zugang unter seinem Benutzer.
    op.execute(
        "CREATE CONSTRAINT TRIGGER audit_log AFTER INSERT OR UPDATE OR DELETE"
        " ON public.sprachmodell_zugang DEFERRABLE INITIALLY DEFERRED FOR EACH ROW"
        " EXECUTE FUNCTION public.kern_audit('benutzer_id')"
    )
    # ENABLE ALWAYS: Der Trigger feuert auch bei session_replication_role = replica.
    op.execute("ALTER TABLE public.sprachmodell_zugang ENABLE ALWAYS TRIGGER audit_log")
    op.execute(f"GRANT SELECT, INSERT, DELETE ON public.sprachmodell_zugang TO {APP}")


def downgrade() -> None:
    op.execute("LOCK TABLE public.schluessel_umschlag IN ACCESS EXCLUSIVE MODE")
    op.execute("LOCK TABLE public.audit_log IN ACCESS EXCLUSIVE MODE")
    op.execute(
        "DO $$ BEGIN"
        " IF EXISTS (SELECT 1 FROM public.schluessel_umschlag WHERE art = 'sprachmodell')"
        " OR EXISTS (SELECT 1 FROM public.audit_log WHERE zugang = 'sprachmodell') THEN"
        " RAISE EXCEPTION USING"
        " MESSAGE = 'Rückweg von 0038 würde Zugänge von Sprachmodellen oder ihre Einträge"
        " im Audit-Log löschen; abgebrochen.',"
        " ERRCODE = 'object_not_in_prerequisite_state';"
        " END IF;"
        " END $$"
    )
    op.drop_table("sprachmodell_zugang")
    op.drop_constraint(op.f("ck_audit_log_sprachmodell"), "audit_log")
    _setze("audit_log", "zugang", f"zugang IN ({ZUGAENGE_ALT})")
    _setze("audit_log", "aktion", f"aktion IN ({AKTIONEN_ALT})")
    op.drop_constraint(op.f("ck_schluessel_umschlag_sprachmodell_privat"), "schluessel_umschlag")
    op.drop_constraint(op.f("ck_schluessel_umschlag_kdf_nur_mit_argon2"), "schluessel_umschlag")
    for spalte in KDF:
        op.alter_column("schluessel_umschlag", spalte, nullable=False)
    _setze("schluessel_umschlag", "art", f"art IN ({ARTEN_ALT})")
