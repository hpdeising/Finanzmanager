# SPDX-License-Identifier: AGPL-3.0-or-later
"""Kursabruf im Depot (M9j).

Revision: 0051
Vorgänger: 0050

Umsetzung von Fachkonzept Kap. 4.5, 5.7 und 11.1 und E-73.

- kursquelle: je Benutzer höchstens eine Zeile, nur solange der Abruf eingeschaltet ist. Quelle,
  Adresse und API-Schlüssel (beide verschlüsselt mit dem DEK, E-62), Fundstellen in der Antwort
  einer eigenen Adresse, Tag und Ergebnis des letzten Abrufs.
- kurs_kennung: Kennung eines Wertpapiers bei einer Quelle, mit Name und Börsenplatz
  (verschlüsselt).
- kurs: Herkunft; leer bei vorhandenen Kursen, die von Hand oder aus einer Datei stammen. Daneben
  der Kurs der Quelle für einen Tag, an dem ein anderer Vorrang hat.

Rechte der Laufzeitrolle (E-19): Benutzer, Wertpapier, Quelle einer Kennung und „angelegt am“
ändern sich nie. Den Schlüssel ändert auch der Schlüsselwechsel (E-52).

Audit-Log (E-55): Der Kursabruf steht unter dem Benutzer, eine Kennung unter ihrem Wertpapier,
mit den Namen der Felder, nie mit Werten. Tag und Ergebnis eines Abrufs sind kein Eintrag.

Rückweg: Er bricht ab, solange es eine Einrichtung, eine Kennung oder einen abgerufenen Kurs gibt.
"""

import sqlalchemy as sa
from alembic import op

revision: str = "0051"
down_revision: str | tuple[str, ...] | None = "0050"
branch_labels: str | tuple[str, ...] | None = None
depends_on: str | tuple[str, ...] | None = None

APP = "finanzmanager_app"


def _version() -> sa.Column[int]:
    return sa.Column("schluesselversion", sa.Integer(), nullable=False)


def _zeitpunkt(name: str) -> sa.Column[object]:
    return sa.Column(
        name, sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False
    )


def _regel(tabelle: str, name: str, ausdruck: str) -> sa.CheckConstraint:
    return sa.CheckConstraint(ausdruck, name=op.f(f"ck_{tabelle}_{name}"))


def _audit_log(tabelle: str, *angaben: str) -> None:
    argumente = ", ".join(f"'{angabe}'" for angabe in angaben)
    op.execute(
        "CREATE CONSTRAINT TRIGGER audit_log AFTER INSERT OR UPDATE OR DELETE"
        f" ON public.{tabelle} DEFERRABLE INITIALLY DEFERRED FOR EACH ROW"
        f" EXECUTE FUNCTION public.kern_audit({argumente})"
    )
    # ENABLE ALWAYS: Der Trigger feuert auch bei session_replication_role = replica.
    op.execute(f"ALTER TABLE public.{tabelle} ENABLE ALWAYS TRIGGER audit_log")


def upgrade() -> None:
    op.create_table(
        "kursquelle",
        sa.Column("benutzer_id", sa.Uuid(), nullable=False),
        sa.Column("quelle", sa.Text(), nullable=False),
        sa.Column("adresse", sa.LargeBinary(), nullable=True),
        sa.Column("schluessel", sa.LargeBinary(), nullable=True),
        _version(),
        sa.Column("pfad_tag", sa.Text(), nullable=True),
        sa.Column("pfad_kurs", sa.Text(), nullable=True),
        sa.Column("pfad_waehrung", sa.Text(), nullable=True),
        sa.Column("abruf_tag", sa.Date(), nullable=True),
        sa.Column("abruf_am", sa.DateTime(timezone=True), nullable=True),
        sa.Column("abruf_ergebnis", sa.Text(), nullable=True),
        sa.Column("abruf_offen", sa.Integer(), server_default=sa.text("0"), nullable=False),
        _zeitpunkt("angelegt_am"),
        _zeitpunkt("geaendert_am"),
        sa.PrimaryKeyConstraint("benutzer_id", name=op.f("pk_kursquelle")),
        sa.ForeignKeyConstraint(
            ["benutzer_id"], ["benutzer.id"], name=op.f("fk_kursquelle_benutzer_id_benutzer")
        ),
        _regel("kursquelle", "quelle", "quelle IN ('eodhd', 'eigene')"),
        _regel("kursquelle", "adresse", "(quelle = 'eigene') = (adresse IS NOT NULL)"),
        _regel("kursquelle", "schluessel", "quelle = 'eigene' OR schluessel IS NOT NULL"),
        _regel(
            "kursquelle",
            "pfade",
            "(quelle = 'eigene') = (pfad_tag IS NOT NULL)"
            " AND (pfad_tag IS NULL) = (pfad_kurs IS NULL)"
            " AND (pfad_tag IS NULL) = (pfad_waehrung IS NULL)",
        ),
        _regel("kursquelle", "schluesselversion", "schluesselversion >= 1"),
        _regel("kursquelle", "abruf_offen", "abruf_offen >= 0"),
        _regel(
            "kursquelle",
            "abruf",
            "(abruf_am IS NULL) = (abruf_ergebnis IS NULL)"
            " AND (abruf_am IS NULL OR abruf_tag IS NOT NULL)",
        ),
    )
    op.create_table(
        "kurs_kennung",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("wertpapier_id", sa.Uuid(), nullable=False),
        sa.Column("quelle", sa.Text(), nullable=False),
        sa.Column("kennung", sa.LargeBinary(), nullable=False),
        sa.Column("name", sa.LargeBinary(), nullable=True),
        sa.Column("boersenplatz", sa.LargeBinary(), nullable=True),
        _version(),
        _zeitpunkt("angelegt_am"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_kurs_kennung")),
        sa.UniqueConstraint("wertpapier_id", "quelle", name=op.f("uq_kurs_kennung_wertpapier_id")),
        sa.ForeignKeyConstraint(
            ["wertpapier_id"],
            ["wertpapier.id"],
            name=op.f("fk_kurs_kennung_wertpapier_id_wertpapier"),
            ondelete="CASCADE",
        ),
        _regel("kurs_kennung", "quelle", "quelle IN ('eodhd', 'eigene')"),
        _regel("kurs_kennung", "schluesselversion", "schluesselversion >= 1"),
    )
    op.add_column("kurs", sa.Column("herkunft", sa.Text(), nullable=True))
    op.add_column("kurs", sa.Column("abgerufen", sa.Numeric(19, 8), nullable=True))
    op.create_check_constraint(
        op.f("ck_kurs_herkunft"), "kurs", "herkunft IN ('hand', 'datei', 'quelle')"
    )
    op.create_check_constraint(
        op.f("ck_kurs_abgerufen"),
        "kurs",
        "abgerufen IS NULL OR (abgerufen > 0 AND herkunft IS DISTINCT FROM 'quelle')",
    )
    for tabelle, spalten in (
        (
            "kursquelle",
            "quelle, adresse, schluessel, schluesselversion, pfad_tag, pfad_kurs, pfad_waehrung,"
            " abruf_tag, abruf_am, abruf_ergebnis, abruf_offen, geaendert_am",
        ),
        ("kurs_kennung", "kennung, name, boersenplatz, schluesselversion"),
    ):
        op.execute(f"GRANT SELECT, INSERT, DELETE ON public.{tabelle} TO {APP}")
        op.execute(f"GRANT UPDATE ({spalten}) ON public.{tabelle} TO {APP}")
    op.execute(f"GRANT UPDATE (herkunft, abgerufen) ON public.kurs TO {APP}")
    _audit_log(
        "kursquelle",
        "benutzer_id",
        "abruf_am",
        "abruf_ergebnis",
        "abruf_offen",
        "abruf_tag",
        "geaendert_am",
    )
    _audit_log("kurs_kennung", "wertpapier_id")


def downgrade() -> None:
    op.execute(
        "LOCK TABLE public.kursquelle, public.kurs_kennung, public.kurs IN ACCESS EXCLUSIVE MODE"
    )
    op.execute(
        "DO $$ BEGIN"
        " IF EXISTS (SELECT 1 FROM public.kursquelle)"
        " OR EXISTS (SELECT 1 FROM public.kurs_kennung)"
        " OR EXISTS (SELECT 1 FROM public.kurs"
        " WHERE herkunft = 'quelle' OR abgerufen IS NOT NULL) THEN"
        " RAISE EXCEPTION USING"
        " MESSAGE = 'Rückweg von 0051 würde Kursabruf, Kennungen oder abgerufene Kurse löschen;"
        " abgebrochen.',"
        " ERRCODE = 'object_not_in_prerequisite_state';"
        " END IF;"
        " END $$"
    )
    op.drop_constraint(op.f("ck_kurs_abgerufen"), "kurs")
    op.drop_constraint(op.f("ck_kurs_herkunft"), "kurs")
    op.drop_column("kurs", "abgerufen")
    op.drop_column("kurs", "herkunft")
    op.drop_table("kurs_kennung")
    op.drop_table("kursquelle")
