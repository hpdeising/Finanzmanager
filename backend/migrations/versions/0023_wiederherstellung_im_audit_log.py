# SPDX-License-Identifier: AGPL-3.0-or-later
"""Wiederherstellung im Audit-Log (M9a).

Revision: 0023
Vorgänger: 0022

Umsetzung von Fachkonzept Kap. 4.5 und 11.1 (Benutzer nach einer Wiederherstellung), E-55,
E-56.

- audit_log.aktion: neu ``wiederherstellen``. Die Wiederherstellung trägt sich selbst ein,
  einmal für den Haushalt und je Benutzer, den sie nach seinem Entfernen zurückbringt. Ein
  Trigger schreibt diese Aktion nie.
- audit_log.zugang: neu ``wiederherstellung``, genau bei dieser Aktion.

Rechte bleiben, wie sie sind (E-19): Die Wiederherstellung schreibt als Eigentümerrolle in die
Prüfdatenbank, bevor sie umschaltet.

Rückweg: Er bricht ab, sobald das Audit-Log eine Wiederherstellung nennt.
"""

from alembic import op

revision: str = "0023"
down_revision: str | tuple[str, ...] | None = "0022"
branch_labels: str | tuple[str, ...] | None = None
depends_on: str | tuple[str, ...] | None = None

AKTIONEN_ALT = "'anlegen', 'aendern', 'loeschen'"
AKTIONEN_NEU = f"{AKTIONEN_ALT}, 'wiederherstellen'"
ZUGAENGE_ALT = "'anmeldung'"
ZUGAENGE_NEU = f"{ZUGAENGE_ALT}, 'wiederherstellung'"


def _setze(aktionen: str, zugaenge: str) -> None:
    op.drop_constraint(op.f("ck_audit_log_aktion"), "audit_log")
    op.create_check_constraint(op.f("ck_audit_log_aktion"), "audit_log", f"aktion IN ({aktionen})")
    op.drop_constraint(op.f("ck_audit_log_zugang"), "audit_log")
    op.create_check_constraint(op.f("ck_audit_log_zugang"), "audit_log", f"zugang IN ({zugaenge})")


def upgrade() -> None:
    _setze(AKTIONEN_NEU, ZUGAENGE_NEU)
    op.create_check_constraint(
        op.f("ck_audit_log_wiederherstellung"),
        "audit_log",
        "(aktion = 'wiederherstellen') = (zugang = 'wiederherstellung')",
    )


def downgrade() -> None:
    op.execute("LOCK TABLE public.audit_log IN ACCESS EXCLUSIVE MODE")
    op.execute(
        "DO $$ BEGIN"
        " IF EXISTS (SELECT 1 FROM public.audit_log WHERE aktion = 'wiederherstellen') THEN"
        " RAISE EXCEPTION USING"
        " MESSAGE = 'Rückweg von 0023 würde Einträge der Wiederherstellung löschen; abgebrochen.',"
        " ERRCODE = 'object_not_in_prerequisite_state';"
        " END IF;"
        " END $$"
    )
    op.drop_constraint(op.f("ck_audit_log_wiederherstellung"), "audit_log")
    _setze(AKTIONEN_ALT, ZUGAENGE_ALT)
