# SPDX-License-Identifier: AGPL-3.0-or-later
"""Vertreter und Aktenzeichen einer Akte (M9b).

Revision: 0027
Vorgänger: 0026

Umsetzung von Fachkonzept Kap. 4.5 und 11.1 und E-59.

- vertreter: wer für einen Gläubiger schreibt, mit Art (``inkasso``, ``rechtsanwalt``,
  ``sonstige``), Name, Anschrift, Ansprechpartner, Telefon, E-Mail und Notiz, angelegt von.
  Name und Kontaktangaben sind je eine Zeile bis 300 Zeichen ohne Steuerzeichen, lesbar. Die
  Notiz hat bis 20.000 Zeichen und ist mit dem DEK verschlüsselt (E-62), ihre Schlüsselversion
  steht daneben und ist ``NULL`` genau dann, wenn es keine Notiz gibt.
- akte_aktenzeichen: beliebig viele Aktenzeichen je Akte, je mit der Stelle, die es vergeben
  hat (``glaeubiger``, ``vertreter`` mit Verweis auf den Vertreter, ``gericht``,
  ``gerichtsvollzieher``, ``behoerde``, ``sonstige``); eine Zeile bis 300 Zeichen ohne
  Steuerzeichen. Die Laufnummer hält die Reihenfolge der Erfassung, auch innerhalb einer
  Transaktion. Akte und Vertreter gehören zum selben Haushalt (zusammengesetzte
  Fremdschlüssel, dafür je eine Eindeutigkeit über Haushalt und ID). Mit der Akte verschwinden
  ihre Aktenzeichen.
- akte.aktenzeichen_glaeubiger wird zur ersten Zeile in akte_aktenzeichen mit der Stelle
  ``glaeubiger`` und entfällt. Steuerzeichen und Zeilenumbrüche darin werden zu einem
  Leerzeichen, der Rand fällt weg; ein danach leeres Aktenzeichen ergibt keine Zeile. Ist eines
  länger als 300 Zeichen, bricht die Migration ab, statt es zu kürzen.

Wer der Vertreter einer Akte ist, steht nicht in einer Spalte: Er folgt aus den Ereignissen
``vertreterwechsel`` (E-59, E-38); deren Typ prüft ``ereignis`` nur auf sein Format.

Rechte der Laufzeitrolle (E-19): ``vertreter`` lesen, anlegen und seine Angaben ändern, nicht
löschen; ``akte_aktenzeichen`` lesen, anlegen und löschen. Beide protokolliert das Audit-Log
(Migration 0019), das Aktenzeichen unter seiner Akte.

Rückweg: Er bricht ab, sobald es einen Vertreter, ein Ereignis ``vertreterwechsel``, ein
Aktenzeichen einer anderen Stelle als ``glaeubiger`` oder mehr als eines je Akte gibt; das ginge
sonst verloren. Sonst kommt das Aktenzeichen zurück in die Spalte der Akte.
"""

import sqlalchemy as sa
from alembic import op

revision: str = "0027"
down_revision: str | tuple[str, ...] | None = "0026"
branch_labels: str | tuple[str, ...] | None = None
depends_on: str | tuple[str, ...] | None = None

APP = "finanzmanager_app"
UEBERHANG = 28  # Nonce (12 Byte) und Tag (16 Byte)
NOTIZ = 20_000
ZEILE = 300
KONTAKT = ("ansprechpartner", "telefon", "email")
ARTEN = "'inkasso', 'rechtsanwalt', 'sonstige'"
STELLEN = "'glaeubiger', 'vertreter', 'gericht', 'gerichtsvollzieher', 'behoerde', 'sonstige'"
# Das bisherige Aktenzeichen ohne Steuerzeichen und Rand.
BEREINIGT = r"btrim(regexp_replace(aktenzeichen_glaeubiger, '[\x01-\x1f]+', ' ', 'g'))"


def _zeile(spalte: str) -> str:
    return rf"char_length({spalte}) BETWEEN 1 AND {ZEILE} AND {spalte} !~ '[\x01-\x1f]'"


def _audit(tabelle: str, entitaet: str) -> None:
    op.execute(
        f"CREATE CONSTRAINT TRIGGER audit_log AFTER INSERT OR UPDATE OR DELETE"
        f" ON public.{tabelle} DEFERRABLE INITIALLY DEFERRED FOR EACH ROW"
        f" EXECUTE FUNCTION public.kern_audit('{entitaet}')"
    )
    # ENABLE ALWAYS: Der Trigger feuert auch bei session_replication_role = replica.
    op.execute(f"ALTER TABLE public.{tabelle} ENABLE ALWAYS TRIGGER audit_log")


def upgrade() -> None:
    op.create_table(
        "vertreter",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("haushalt_id", sa.Uuid(), nullable=False),
        sa.Column("angelegt_von", sa.Uuid(), nullable=False),
        sa.Column("art", sa.Text(), nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("anschrift", sa.Text(), nullable=True),
        *(sa.Column(spalte, sa.Text(), nullable=True) for spalte in KONTAKT),
        sa.Column("notiz", sa.LargeBinary(), nullable=True),
        sa.Column("schluesselversion", sa.Integer(), nullable=True),
        sa.Column(
            "angelegt_am",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_vertreter")),
        sa.ForeignKeyConstraint(
            ["haushalt_id"], ["haushalt.id"], name=op.f("fk_vertreter_haushalt_id_haushalt")
        ),
        sa.ForeignKeyConstraint(
            ["angelegt_von", "haushalt_id"],
            ["benutzer.id", "benutzer.haushalt_id"],
            name=op.f("fk_vertreter_angelegt_von_benutzer"),
        ),
        sa.UniqueConstraint("haushalt_id", "id", name=op.f("uq_vertreter_haushalt_id")),
        sa.CheckConstraint(f"art IN ({ARTEN})", name=op.f("ck_vertreter_art")),
        sa.CheckConstraint(_zeile("name"), name=op.f("ck_vertreter_name")),
        *(sa.CheckConstraint(_zeile(s), name=op.f(f"ck_vertreter_{s}")) for s in KONTAKT),
        sa.CheckConstraint(
            f"octet_length(notiz) BETWEEN {UEBERHANG + 1} AND {UEBERHANG + 4 * NOTIZ}",
            name=op.f("ck_vertreter_notiz_laenge"),
        ),
        sa.CheckConstraint("schluesselversion >= 1", name=op.f("ck_vertreter_schluesselversion")),
        sa.CheckConstraint(
            "(schluesselversion IS NULL) = (notiz IS NULL)",
            name=op.f("ck_vertreter_texte_version"),
        ),
    )
    op.create_index(op.f("ix_vertreter_haushalt_id"), "vertreter", ["haushalt_id"])
    op.create_index(op.f("ix_vertreter_angelegt_von"), "vertreter", ["angelegt_von"])

    op.create_unique_constraint(op.f("uq_akte_haushalt_id"), "akte", ["haushalt_id", "id"])
    op.create_table(
        "akte_aktenzeichen",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("haushalt_id", sa.Uuid(), nullable=False),
        sa.Column("akte_id", sa.Uuid(), nullable=False),
        sa.Column("stelle", sa.Text(), nullable=False),
        sa.Column("vertreter_id", sa.Uuid(), nullable=True),
        sa.Column("aktenzeichen", sa.Text(), nullable=False),
        sa.Column(
            "angelegt_am",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("laufnummer", sa.BigInteger(), sa.Identity(always=True), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_akte_aktenzeichen")),
        sa.ForeignKeyConstraint(
            ["haushalt_id", "akte_id"],
            ["akte.haushalt_id", "akte.id"],
            name=op.f("fk_akte_aktenzeichen_haushalt_id_akte"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["haushalt_id", "vertreter_id"],
            ["vertreter.haushalt_id", "vertreter.id"],
            name=op.f("fk_akte_aktenzeichen_haushalt_id_vertreter"),
        ),
        sa.CheckConstraint(f"stelle IN ({STELLEN})", name=op.f("ck_akte_aktenzeichen_stelle")),
        sa.CheckConstraint(
            "(stelle = 'vertreter') = (vertreter_id IS NOT NULL)",
            name=op.f("ck_akte_aktenzeichen_vertreter_bei_stelle"),
        ),
        sa.CheckConstraint(_zeile("aktenzeichen"), name=op.f("ck_akte_aktenzeichen_aktenzeichen")),
    )
    op.create_index(op.f("ix_akte_aktenzeichen_akte_id"), "akte_aktenzeichen", ["akte_id"])
    op.create_index(
        op.f("ix_akte_aktenzeichen_vertreter_id"), "akte_aktenzeichen", ["vertreter_id"]
    )

    op.execute("LOCK TABLE public.akte IN SHARE ROW EXCLUSIVE MODE")
    # S608: Die Abfragen setzen nur feste Bezeichner dieser Datei ein, keine Eingabe.
    op.execute(
        "DO $$ BEGIN"  # noqa: S608
        f" IF EXISTS (SELECT 1 FROM public.akte WHERE char_length({BEREINIGT}) > {ZEILE}) THEN"
        " RAISE EXCEPTION USING"
        " MESSAGE = 'Ein Aktenzeichen des Gläubigers ist länger als 300 Zeichen; die Migration"
        " 0027 kürzt es nicht und bricht ab.',"
        " ERRCODE = 'object_not_in_prerequisite_state';"
        " END IF;"
        " END $$"
    )
    op.execute(
        "INSERT INTO public.akte_aktenzeichen"  # noqa: S608
        " (haushalt_id, akte_id, stelle, aktenzeichen, angelegt_am)"
        f" SELECT haushalt_id, id, 'glaeubiger', {BEREINIGT}, angelegt_am FROM public.akte"
        f" WHERE {BEREINIGT} <> ''"
    )
    op.drop_column("akte", "aktenzeichen_glaeubiger")

    op.execute(f"GRANT SELECT, INSERT ON public.vertreter TO {APP}")
    op.execute(
        "GRANT UPDATE (art, name, anschrift, ansprechpartner, telefon, email, notiz,"
        f" schluesselversion) ON public.vertreter TO {APP}"
    )
    op.execute(f"GRANT SELECT, INSERT, DELETE ON public.akte_aktenzeichen TO {APP}")
    _audit("vertreter", "id")
    _audit("akte_aktenzeichen", "akte_id")


def downgrade() -> None:
    op.execute(
        "LOCK TABLE public.akte, public.akte_aktenzeichen, public.vertreter, public.ereignis"
        " IN ACCESS EXCLUSIVE MODE"
    )
    op.execute(
        "DO $$ BEGIN"
        " IF EXISTS (SELECT 1 FROM public.vertreter)"
        " OR EXISTS (SELECT 1 FROM public.ereignis WHERE typ = 'vertreterwechsel')"
        " OR EXISTS (SELECT 1 FROM public.akte_aktenzeichen WHERE stelle <> 'glaeubiger')"
        " OR EXISTS (SELECT 1 FROM public.akte_aktenzeichen GROUP BY akte_id"
        " HAVING count(*) > 1) THEN"
        " RAISE EXCEPTION USING"
        " MESSAGE = 'Rückweg von 0027 würde Vertreter oder Aktenzeichen löschen; abgebrochen.',"
        " ERRCODE = 'object_not_in_prerequisite_state';"
        " END IF;"
        " END $$"
    )
    op.add_column("akte", sa.Column("aktenzeichen_glaeubiger", sa.Text(), nullable=True))
    op.execute(
        "UPDATE public.akte SET aktenzeichen_glaeubiger = z.aktenzeichen"
        " FROM public.akte_aktenzeichen AS z WHERE z.akte_id = akte.id"
    )
    # Das UPDATE hinterlässt zurückgestellte Ereignisse des Audit-Triggers (Migration 0019);
    # mit ihnen lehnt PostgreSQL jedes weitere ALTER TABLE in dieser Transaktion ab. Sofort
    # ausgelöst schreibt der Trigger nichts, weil die Eigentümerrolle handelt (wie 0025).
    op.execute("SET CONSTRAINTS public.audit_log IMMEDIATE")
    op.execute("SET CONSTRAINTS public.audit_log DEFERRED")
    op.drop_table("akte_aktenzeichen")
    op.drop_constraint(op.f("uq_akte_haushalt_id"), "akte", type_="unique")
    op.drop_table("vertreter")
