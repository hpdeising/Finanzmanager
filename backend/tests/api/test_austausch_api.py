# SPDX-License-Identifier: AGPL-3.0-or-later
"""Schnittstellen zwischen Modulen mit echten Akten (Fachkonzept Kap. 4.2, 4.6, 8, 10; E-72).

Akten entstehen über die API, danach fragt der Test die Schnittstellen des Kerns wie ein anderes
Modul ab. Jeder Test läuft in einer Transaktion, die am Ende zurückgerollt wird. Alle Namen,
IBANs und Beträge sind erfunden.
"""

import uuid
from collections.abc import Generator, Iterator
from contextlib import contextmanager
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Any, cast

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, func, select
from sqlalchemy.orm import sessionmaker

from app.api import erzeuge_app
from app.kern.austausch import (
    LAGEN,
    ZAHLUNGSPLAENE,
    ZUORDNUNGEN,
    Blick,
    Teilzuordnung,
    ZielUnbekanntError,
    Zuordnungsquelle,
    ZuordnungUngueltigError,
    pruefe_verknuepfung,
    uebernimm,
)
from app.kern.dokumente import Ablage
from app.kern.import_ import Richtung, Umsatz
from app.kern.ledger import Buchung, storniere
from app.kern.sicherheit import Benutzer, Schluesselbund, person
from tests.anmeldung import ANMELDENAME, GUENSTIG, richte_ein
from tests.api.test_rechte_api import GAST, als, gib_frei, zu_zweit
from tests.api.test_schluesselwechsel_api import Umgebung

V = "/api/verbindlichkeiten"
IBAN = "DE02120300000000202051"
QUELLE = "verbindlichkeiten.akte"


@pytest.fixture
def umgebung(app_engine: Engine, tmp_path: Path) -> Iterator[Umgebung]:
    with app_engine.connect() as verbindung:
        transaktion = verbindung.begin()
        fabrik = sessionmaker(
            bind=verbindung, join_transaction_mode="create_savepoint", expire_on_commit=False
        )
        try:
            app = erzeuge_app(fabrik, passwort_hasher=GUENSTIG, dokumente=Ablage(tmp_path))
            with TestClient(app) as testclient:
                yield Umgebung(testclient, fabrik, tmp_path)
        finally:
            transaktion.rollback()


@pytest.fixture
def allein(umgebung: Umgebung) -> Umgebung:
    richte_ein(umgebung.client)
    return umgebung


@contextmanager
def blick(umgebung: Umgebung, name: str = ANMELDENAME) -> Generator[Blick]:
    """Wie eine Route: die Person mit ihren Rechten. Das Modul braucht hier keinen Schlüssel."""
    with umgebung.fabrik() as session:
        benutzer_id = session.scalars(select(Benutzer.id).where(Benutzer.anmeldename == name)).one()
        yield Blick(
            session=session,
            person=person(session, benutzer_id),
            bund=cast("Schluesselbund", None),
            stammdaten=cast("Any", umgebung.client.app).state.stammdaten,
        )


def neue_akte(client: TestClient, name: str = "Muster Inkasso", zeichen: str = "AZ-778899") -> str:
    glaeubiger = client.post(f"{V}/glaeubiger", json={"name": name, "iban": IBAN})
    assert glaeubiger.status_code == 201, glaeubiger.text
    akte = client.post(
        f"{V}/akten",
        json={"glaeubiger_id": glaeubiger.json()["id"], "aktenzeichen_glaeubiger": zeichen},
    )
    assert akte.status_code == 201, akte.text
    akte_id = akte.json()["id"]
    antwort = client.post(
        f"{V}/akten/{akte_id}/bestandteile",
        json={
            "kennung": "hauptforderung",
            "art": "hauptforderung",
            "betrag": "1000.00",
            "entstanden_am": "2024-01-15",
            "zinsregeln": [],
        },
    )
    assert antwort.status_code == 201, antwort.text
    return akte_id


def zahle(client: TestClient, akte_id: str, tag: str, betrag: str) -> None:
    antwort = client.post(f"{V}/akten/{akte_id}/zahlungen", json={"datum": tag, "betrag": betrag})
    assert antwort.status_code == 201, antwort.text


def umsatz(
    tag: date, betrag: str = "50.00", richtung: Richtung = Richtung.BELASTUNG, **werte: Any
) -> Umsatz:
    angaben: dict[str, Any] = {
        "valuta": None,
        "gegen_name": "Muster Inkasso",
        "gegen_iban": IBAN,
        "verwendungszweck": "AZ 778899 Rate",
        "rueckbuchung": False,
        **werte,
    }
    return Umsatz(buchungstag=tag, betrag=Decimal(betrag), richtung=richtung, **angaben)


def quelle() -> Zuordnungsquelle:
    gefunden = ZUORDNUNGEN.finde(QUELLE)
    assert gefunden is not None
    return gefunden


def buchungen(b: Blick) -> int:
    return b.session.scalar(select(func.count()).select_from(Buchung)) or 0


# --- Vermögenslage -------------------------------------------------------------------------------


def test_vermoegen_zeigt_die_restschuld_als_schuld(allein: Umgebung) -> None:
    client = allein.client
    leer = client.get("/api/vermoegen")
    assert leer.status_code == 200
    assert leer.json()["zeilen"] == []
    assert leer.headers["Cache-Control"] == "no-store"
    akte_id = neue_akte(client)
    zahle(client, akte_id, "2025-03-01", "150.00")
    assert client.get("/api/vermoegen").json()["zeilen"] == [
        {
            "kennung": "verbindlichkeiten.restschuld",
            "name": "Verbindlichkeiten",
            "betrag": "-850.00",
            "hinweis": None,
        }
    ]


def test_vermoegen_nur_mit_anmeldung(allein: Umgebung) -> None:
    client = allein.client
    assert client.post("/api/abmeldung").status_code == 204
    assert client.get("/api/vermoegen").status_code == 401


def test_vermoegen_nach_betriebsart(umgebung: Umgebung) -> None:
    client = umgebung.client
    zu_zweit(client, "haushalt_getrennt")
    akte_id = neue_akte(als(client, ANMELDENAME))
    assert als(client, GAST).get("/api/vermoegen").json()["zeilen"] == []
    gib_frei(als(client, ANMELDENAME), akte_id, "lesen")
    assert len(als(client, GAST).get("/api/vermoegen").json()["zeilen"]) == 1


# --- Zahlungsplan --------------------------------------------------------------------------------


def test_zahlungsplan_meldet_raten(allein: Umgebung) -> None:
    akte_id = neue_akte(allein.client)
    antwort = allein.client.post(
        f"{V}/akten/{akte_id}/ereignisse",
        json={"typ": "ratenplan_vereinbart", "datum": "2026-11-05", "rate": "400.00"},
    )
    assert antwort.status_code == 201, antwort.text
    plan = ZAHLUNGSPLAENE.finde("verbindlichkeiten.raten")
    assert plan is not None
    with blick(allein) as b:
        zahlungen = plan.lies(b, date(2027, 1, 1), date(2027, 12, 31))
    assert [(z.tag, z.betrag, z.richtung.value, z.herkunft) for z in zahlungen] == [
        (date(2027, 1, 5), Decimal(400), "ausgang", "Muster Inkasso, AZ-778899"),
        (date(2027, 2, 5), Decimal(400), "ausgang", "Muster Inkasso, AZ-778899"),
        (date(2027, 3, 5), Decimal(200), "ausgang", "Muster Inkasso, AZ-778899"),
    ]


# --- Zuordnung von Umsätzen ----------------------------------------------------------------------


def test_vorschlag_und_neue_zahlung(allein: Umgebung) -> None:
    akte_id = neue_akte(allein.client)
    tag = date(2026, 11, 2)
    with blick(allein) as b:
        passend, fremd = quelle().schlage_vor(
            b, [umsatz(tag), umsatz(tag, gegen_iban=None, verwendungszweck="Einkauf")]
        )
        assert fremd == ()
        assert [(v.ziel.kennung, v.empfohlen, v.buchung_id) for v in passend] == [
            (akte_id, True, None)
        ]
        uebernimm(b, quelle(), umsatz(tag), [Teilzuordnung(akte_id, Decimal("50.00"))])
        b.session.commit()
    verlauf = allein.client.get(f"{V}/akten/{akte_id}").json()
    assert [(e["datum"], e["betrag"]) for e in verlauf["ereignisse"] if e["typ"] == "zahlung"] == [
        ("2026-11-02", "50.00")
    ]


def test_vorhandene_zahlung_wird_nur_verknuepft(allein: Umgebung) -> None:
    akte_id = neue_akte(allein.client)
    zahle(allein.client, akte_id, "2026-11-01", "50.00")
    beleg = umsatz(date(2026, 11, 4))
    with blick(allein) as b:
        vorher = buchungen(b)
        ((erster, *_),) = quelle().schlage_vor(b, [beleg])
        assert erster.empfohlen
        assert erster.buchung_id is not None
        assert erster.gruende[0] == "Zahlung vom 01.11.2026 ist schon erfasst"
        teil = Teilzuordnung(akte_id, Decimal("50.00"), erster.buchung_id)
        assert uebernimm(b, quelle(), beleg, [teil]) == [erster.buchung_id]
        assert buchungen(b) == vorher
        # Sechs Tage Abstand sind zu viel; dann bleibt nur der Vorschlag nach den Regeln.
        ((spaeter,),) = quelle().schlage_vor(b, [umsatz(date(2026, 11, 7))])
        assert spaeter.buchung_id is None


def test_falsche_teile_buchen_nichts(allein: Umgebung) -> None:
    akte_id = neue_akte(allein.client)
    beleg = umsatz(date(2026, 11, 2))
    with blick(allein) as b:
        vorher = buchungen(b)
        falsch: list[list[Teilzuordnung]] = [
            [],
            [Teilzuordnung(akte_id, Decimal("49.99"))],
            [Teilzuordnung(akte_id, Decimal(60)), Teilzuordnung(akte_id, Decimal(-10))],
            [Teilzuordnung(akte_id, Decimal(25)), Teilzuordnung(akte_id, Decimal(25))],
            [Teilzuordnung(akte_id, Decimal(50), uuid.uuid4())],
        ]
        for teile in falsch:
            with pytest.raises(ZuordnungUngueltigError):
                uebernimm(b, quelle(), beleg, teile)
        with pytest.raises(ZielUnbekanntError):
            uebernimm(
                b,
                quelle(),
                beleg,
                [
                    Teilzuordnung(akte_id, Decimal(25)),
                    Teilzuordnung(str(uuid.uuid4()), Decimal(25)),
                ],
            )
        with pytest.raises(ZuordnungUngueltigError):
            uebernimm(
                b,
                quelle(),
                umsatz(date(2026, 11, 2), richtung=Richtung.GUTSCHRIFT),
                [Teilzuordnung(akte_id, Decimal(50))],
            )
        assert buchungen(b) == vorher


def test_nur_akten_zum_bearbeiten(umgebung: Umgebung) -> None:
    client = umgebung.client
    zu_zweit(client, "haushalt_getrennt")
    akte_id = neue_akte(als(client, ANMELDENAME))
    beleg = umsatz(date(2026, 11, 2))
    teil = Teilzuordnung(akte_id, Decimal(50))
    for stufe in (None, "lesen"):
        if stufe is not None:
            gib_frei(als(client, ANMELDENAME), akte_id, stufe)
        with blick(umgebung, GAST) as b:
            assert quelle().ziele(b, Richtung.BELASTUNG) == ()
            assert quelle().schlage_vor(b, [beleg]) == [()]
            with pytest.raises(ZielUnbekanntError):
                uebernimm(b, quelle(), beleg, [teil])
    with blick(umgebung) as b:
        assert [z.kennung for z in quelle().ziele(b, Richtung.BELASTUNG)] == [akte_id]
        assert quelle().ziele(b, Richtung.GUTSCHRIFT) == ()


def test_kern_prueft_die_buchungen_des_moduls(allein: Umgebung) -> None:
    akte_id = neue_akte(allein.client)
    zahle(allein.client, akte_id, "2026-11-01", "50.00")
    with blick(allein) as b:
        haushalt = b.person.haushalt_id
        ((erster, *_),) = quelle().schlage_vor(b, [umsatz(date(2026, 11, 1))])
        assert erster.buchung_id is not None
        ids = [erster.buchung_id]

        def pruefe(
            buchung_ids: list[uuid.UUID],
            betrag: str = "50",
            richtung: Richtung = Richtung.BELASTUNG,
            haushalt_id: uuid.UUID = haushalt,
        ) -> None:
            pruefe_verknuepfung(
                b.session,
                haushalt_id=haushalt_id,
                buchung_ids=buchung_ids,
                richtung=richtung,
                betrag=Decimal(betrag),
            )

        pruefe(ids)
        with pytest.raises(ZuordnungUngueltigError, match="mindestens eine"):
            pruefe([])
        with pytest.raises(ZuordnungUngueltigError, match="nur einmal"):
            pruefe(ids * 2, "100")
        with pytest.raises(ZuordnungUngueltigError, match="im Haushalt nicht"):
            pruefe([uuid.uuid4()])
        with pytest.raises(ZuordnungUngueltigError, match="im Haushalt nicht"):
            pruefe(ids, haushalt_id=uuid.uuid4())
        with pytest.raises(ZuordnungUngueltigError, match="nicht genau den Betrag"):
            pruefe(ids, "49")
        with pytest.raises(ZuordnungUngueltigError, match="nicht genau den Betrag"):
            pruefe(ids, richtung=Richtung.GUTSCHRIFT)
        storniere(b.session, buchung_id=erster.buchung_id)
        with pytest.raises(ZuordnungUngueltigError, match="storniert"):
            pruefe(ids)


def test_anmeldungen_des_moduls() -> None:
    assert LAGEN.finde("verbindlichkeiten.restschuld") is not None
    assert ZUORDNUNGEN.finde(QUELLE) is not None
