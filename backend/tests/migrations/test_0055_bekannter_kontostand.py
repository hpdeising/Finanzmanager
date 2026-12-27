# SPDX-License-Identifier: AGPL-3.0-or-later
"""Migration 0055: Aus dem Anfangsbestand wird der bekannte Stand am Vortag (Fachkonzept Kap. 4.5,
5.8, E-76). Alle Daten sind erfunden.
"""

from collections.abc import Sequence
from datetime import date
from decimal import Decimal

from alembic import command
from sqlalchemy import URL, Engine, func, select, text
from sqlalchemy.orm import Session

from app.kern.db import erzeuge_engine
from app.kern.db.bootstrap import APP_ROLE
from app.kern.ledger import Buchung, saldo
from app.module.konten.db import Bankkonto
from app.module.konten.stand import ziehe_anfang_nach
from tests.datenbank import HEAD, alembic_config, neue_testdatenbank, roh_haushalt
from tests.datenbank import person as roh_person
from tests.migrations.test_0008_dokumente import katalog

TAGE = [date(2026, 1, 1), date(2026, 1, 2), date(2026, 2, 1), date(2026, 3, 1), date(2099, 1, 1)]


def _buche(sitzung: Session, haushalt_id: object, konto_id: object, tag: str, betrag: str) -> None:
    sitzung.execute(
        text(
            "WITH g AS (INSERT INTO konto (haushalt_id, kontoart, rolle, bezeichnung)"
            " VALUES (:h, 'eigenkapital',"
            " 'konten.gegen' || translate(gen_random_uuid()::text, '-0123456789', 'ghijklmnopq'),"
            " 'Gegenkonto') RETURNING id),"
            " b AS (INSERT INTO buchung (haushalt_id, art, wertstellung, buchungsdatum)"
            " VALUES (:h, 'konten.eroeffnung', CAST(:t AS date), CAST(:t AS date)) RETURNING id)"
            " INSERT INTO posting (buchung_id, konto_id, betrag)"
            " SELECT b.id, k, x FROM b, g, LATERAL (VALUES (CAST(:k AS uuid),"
            " CAST(:x AS numeric)), (g.id, -CAST(:x AS numeric))) AS p(k, x)"
        ),
        {"h": haushalt_id, "k": konto_id, "t": tag, "x": betrag},
    )


def _altes_konto(sitzung: Session, art: str, anfang: str, umsatz: str) -> None:
    """Konto wie vor 0055: Anfangsbestand am 02.01.2026, ein Umsatz am 01.02.2026."""
    haushalt_id = sitzung.scalar(text("SELECT id FROM haushalt")) or roh_haushalt(sitzung)
    person_id = sitzung.scalar(text("SELECT id FROM benutzer")) or roh_person(sitzung, haushalt_id)
    konto_id = sitzung.scalar(
        text(
            "INSERT INTO konto (haushalt_id, kontoart, rolle, bezeichnung) VALUES"
            " (:h, 'aktiv', 'konten.bankkonto', 'Konto') RETURNING id"
        ),
        {"h": haushalt_id},
    )
    if Decimal(anfang):
        _buche(sitzung, haushalt_id, konto_id, "2026-01-02", anfang)
    eroeffnung = sitzung.scalar(
        text("SELECT buchung_id FROM posting WHERE konto_id = :k"), {"k": konto_id}
    )
    bankkonto_id = sitzung.scalar(
        text(
            "INSERT INTO bankkonto (haushalt_id, eigentuemer_id, konto_id, art, name,"
            " schluesselversion, anfangsbestand, anfang_am, anfang_buchung_id)"
            " VALUES (:h, :p, :k, :a, :c, 1, :x, DATE '2026-01-02', :b) RETURNING id"
        ),
        {
            "h": haushalt_id,
            "p": person_id,
            "k": konto_id,
            "a": art,
            "c": bytes(29),
            "x": Decimal(anfang),
            "b": eroeffnung,
        },
    )
    _buche(sitzung, haushalt_id, konto_id, "2026-02-01", umsatz)
    sitzung.execute(
        text(
            "INSERT INTO umsatz (haushalt_id, bankkonto_id, buchungstag, betrag, herkunft, stand,"
            " buchung_id) SELECT :h, :b, DATE '2026-02-01', :x, 'hand', 'gebucht', buchung_id"
            " FROM posting WHERE konto_id = :k AND betrag = :x"
        ),
        {"h": haushalt_id, "b": bankkonto_id, "x": Decimal(umsatz), "k": konto_id},
    )


def _staende(engine: Engine, konto_ids: Sequence[object]) -> list[list[Decimal]]:
    with Session(engine) as sitzung:
        return [[saldo(sitzung, konto_id=k, stichtag=t) for t in TAGE] for k in konto_ids]  # pyright: ignore[reportArgumentType]


def test_kein_kontostand_aendert_sich(admin_url: URL) -> None:
    with neue_testdatenbank(admin_url) as datenbank:
        owner = erzeuge_engine(datenbank.owner_url)
        try:
            with owner.begin() as verbindung:
                command.downgrade(alembic_config(verbindung), "0054")
            with Session(owner) as sitzung:
                _altes_konto(sitzung, "giro", "1000.00", "-250.00")
                _altes_konto(sitzung, "kreditkarte", "-80.00", "-20.00")
                _altes_konto(sitzung, "giro", "0", "12.34")
                sitzung.commit()
            konten = [k for (k,) in katalog(owner, "SELECT konto_id FROM bankkonto ORDER BY id")]
            vorher = _staende(owner, konten)
            assert sorted(stand[-1] for stand in vorher) == [-100, Decimal("12.34"), 750]
            with owner.begin() as verbindung:
                command.upgrade(alembic_config(verbindung), HEAD)
            assert _staende(owner, konten) == vorher
            assert sorted(
                katalog(
                    owner,
                    "SELECT bekannter_stand, bekannt_am, bekannt_offen, anfang_am FROM bankkonto",
                )
            ) == [(Decimal(b), date(2026, 1, 1), False, date(2026, 1, 2)) for b in (-80, 0, 1000)]
            _rechne_nach(owner, konten, vorher)
            for spalte in ("bekannter_stand", "bekannt_am", "bekannt_offen"):
                assert katalog(
                    owner,
                    "SELECT has_column_privilege(:rolle, 'public.bankkonto', :spalte, 'UPDATE')",
                    rolle=APP_ROLE,
                    spalte=spalte,
                ) == [(True,)]
            with owner.begin() as verbindung:
                command.downgrade(alembic_config(verbindung), "0054")
            assert [s[1:] for s in _staende(owner, konten)] == [s[1:] for s in vorher]
        finally:
            owner.dispose()


def _rechne_nach(
    owner: Engine, konten: Sequence[object], vorher: Sequence[Sequence[Decimal]]
) -> None:
    """Die erste Neuberechnung findet denselben Anfangsbestand; das Konto beginnt nur einen Tag
    früher, weil der bekannte Stand am Ende des Vortags gilt. Eine zweite ändert nichts mehr."""
    with Session(owner) as sitzung:
        buchungen = select(func.count()).select_from(Buchung)
        for _ in range(2):
            for konto in sitzung.scalars(select(Bankkonto)):
                ziehe_anfang_nach(sitzung, konto)
        # Zu den 5 Buchungen kommen Storno und Neubuchung für zwei Konten; das dritte hatte 0,00.
        assert sitzung.scalar(buchungen) == 5 + 4
        sitzung.commit()
    assert [s[1:] for s in _staende(owner, konten)] == [s[1:] for s in vorher]
