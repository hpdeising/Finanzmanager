# SPDX-License-Identifier: AGPL-3.0-or-later
"""Benutzer entfernen und Schlüsselwechsel über die Schnittstelle (Fachkonzept 11.1, E-52,
E-54, P-23).

Erfundene Personen: ``erika`` richtet den Haushalt ein und lädt ``jonas`` und ``lena`` ein.
Jeder Test läuft in einer äußeren Transaktion, die am Ende zurückgerollt wird.
"""

import logging
import uuid
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, func, select, text
from sqlalchemy.orm import Session, sessionmaker

from app.api import erzeuge_app
from app.kern.audit import BENUTZER_EINSTELLUNG, AuditEintrag
from app.kern.dokumente import Ablage
from app.kern.dokumente.verschluesselung import entschluessele, verschluessele
from app.kern.haushalt import Haushalt
from app.kern.schluesselwechsel import (
    REGISTER,
    Datensatzregister,
    SchluesselPasstNichtError,
    setze_fort,
)
from app.kern.schluesselwechsel import wechsel as wechsel_modul
from app.kern.sicherheit import (
    DekUmschlag,
    Einladung,
    Fehlversuch,
    GeraeteSperre,
    Schluesselbund,
    Sitzung,
    dek_der_sitzung,
    jetzt,
    pruefe_sitzung,
)
from app.kern.sicherung import Sicherungsauftrag, Sicherungsschluessel
from app.kern.web.abhaengigkeiten import CSRF_HEADER, SITZUNG_COOKIE
from app.module.verbindlichkeiten.db import Absender
from tests.anmeldung import ANMELDENAME, GUENSTIG, PASSWORT, melde_an, richte_ein
from tests.api.test_schreiben_api import ABSENDER
from tests.kern.dokumente.beispiele import JPEG, PDF

V = "/api/verbindlichkeiten"
PASSWOERTER = {
    ANMELDENAME: PASSWORT,
    "jonas": "Gurkensalat-mit-Dill",
    "lena": "Linsensuppe-mit-Speck",
}


@dataclass
class Umgebung:
    client: TestClient
    fabrik: sessionmaker[Session]
    ablage: Path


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


def als(client: TestClient, name: str) -> TestClient:
    client.cookies.clear()
    client.headers.pop(CSRF_HEADER, None)
    melde_an(client, anmeldename=name, passwort=PASSWOERTER[name])
    return client


def lade_ein(client: TestClient, name: str, betriebsart: str | None) -> None:
    """Der angemeldete Verwalter lädt ``name`` ein; danach ist er wieder angemeldet."""
    eingabe = {} if betriebsart is None else {"betriebsart": betriebsart}
    einladung = client.post("/api/einladungen", json=eingabe)
    assert einladung.status_code == 201, einladung.text
    verwalter = (client.cookies.get(SITZUNG_COOKIE), client.headers[CSRF_HEADER])
    client.cookies.clear()
    angenommen = client.post(
        "/api/einladung/annahme",
        json={
            "einladungscode": einladung.json()["einladungscode"],
            "anmeldename": name,
            "passwort": PASSWOERTER[name],
        },
    )
    assert angenommen.status_code == 201, angenommen.text
    client.cookies.clear()
    client.cookies.set(SITZUNG_COOKIE, verwalter[0] or "", path="/api")
    client.headers[CSRF_HEADER] = verwalter[1]


def benutzer_id(client: TestClient, name: str) -> str:
    return next(b["id"] for b in client.get("/api/benutzer").json() if b["anmeldename"] == name)


def neue_akte(client: TestClient) -> str:
    glaeubiger_id = client.post(f"{V}/glaeubiger", json={"name": "Muster Inkasso"}).json()["id"]
    antwort = client.post(f"{V}/akten", json={"glaeubiger_id": glaeubiger_id})
    assert antwort.status_code == 201, antwort.text
    return antwort.json()["id"]


def lade_hoch(client: TestClient, akte_id: str, daten: bytes, name: str) -> str:
    antwort = client.post(
        f"{V}/akten/{akte_id}/dokumente",
        content=daten,
        headers={"content-type": "application/octet-stream", "X-Dateiname": f"UTF-8''{name}"},
    )
    assert antwort.status_code == 201, antwort.text
    return antwort.json()["id"]


def inhalt(client: TestClient, akte_id: str, dokument_id: str) -> bytes | int:
    antwort = client.get(f"{V}/akten/{akte_id}/dokumente/{dokument_id}/inhalt")
    return antwort.content if antwort.status_code == 200 else antwort.status_code


def entferne(client: TestClient, name_oder_id: str) -> Any:
    ziel = name_oder_id if name_oder_id.count("-") == 4 else benutzer_id(client, name_oder_id)
    return client.post(f"/api/benutzer/{ziel}/entfernung")


def dek_des_clients(umgebung: Umgebung) -> bytes:
    token = umgebung.client.cookies.get(SITZUNG_COOKIE) or ""
    with umgebung.fabrik() as session:
        sitzung = pruefe_sitzung(session, token=token, zeitpunkt=jetzt())
        assert sitzung is not None
        return dek_der_sitzung(sitzung, token)


@dataclass
class Haushaltsstand:
    akte: str
    dokumente: dict[str, bytes]
    akte_jonas: str


def zu_dritt(umgebung: Umgebung) -> Haushaltsstand:
    """Erika, Jonas und Lena in ``haushalt_gemeinsam``; Erika hat eine Akte mit zwei
    Dokumenten und einen gemerkten Absender, Jonas eine eigene Akte. Danach ist Erika
    angemeldet."""
    client = umgebung.client
    richte_ein(client)
    lade_ein(client, "jonas", "haushalt_gemeinsam")
    lade_ein(client, "lena", None)
    akte = neue_akte(client)
    dokumente = {lade_hoch(client, akte, PDF, "Titel.pdf"): PDF}
    dokumente[lade_hoch(client, akte, JPEG, "Brief.jpg")] = JPEG
    assert client.put(f"{V}/absender", json=ABSENDER).status_code == 204
    als(client, "jonas")
    akte_jonas = neue_akte(client)
    assert client.put(f"{V}/absender", json=ABSENDER).status_code == 204
    als(client, ANMELDENAME)
    return Haushaltsstand(akte, dokumente, akte_jonas)


def test_entfernen_und_schluesselwechsel(umgebung: Umgebung) -> None:
    client = umgebung.client
    stand = zu_dritt(umgebung)
    alter_dek = dek_des_clients(umgebung)
    als(client, "jonas")
    sitzung_jonas = client.cookies.get(SITZUNG_COOKIE)
    als(client, "lena")
    sitzung_lena = client.cookies.get(SITZUNG_COOKIE)
    als(client, ANMELDENAME)
    with umgebung.fabrik() as session:
        alter_schluessel = session.scalars(select(Sicherungsschluessel.oeffentlich)).one()

    antwort = entferne(client, "jonas")
    assert antwort.status_code == 200, antwort.text
    assert antwort.json() == {"laeuft": True, "offene_dokumente": 2, "sicherungsauftrag": None}

    # Sofort gesperrt: Jonas fehlt in der Liste, kann sich nicht anmelden, seine Sitzung endet.
    assert [b["anmeldename"] for b in client.get("/api/benutzer").json()] == [ANMELDENAME, "lena"]
    erika = (client.cookies.get(SITZUNG_COOKIE), client.headers[CSRF_HEADER])
    for sitzung in (sitzung_jonas, sitzung_lena):
        client.cookies.clear()
        client.cookies.set(SITZUNG_COOKIE, sitzung or "", path="/api")
        assert client.get("/api/benutzer").status_code == 401
    client.cookies.clear()
    gesperrt = client.post(
        "/api/anmeldung", json={"anmeldename": "jonas", "passwort": PASSWOERTER["jonas"]}
    )
    assert gesperrt.status_code == 401
    with umgebung.fabrik() as session:
        # Wie ein unbekannter Name: kein Zähler, keine Sperre für die entfernte Person.
        assert session.scalars(select(Fehlversuch)).all() == []
        assert session.scalars(select(GeraeteSperre)).all() == []
    client.cookies.clear()
    client.cookies.set(SITZUNG_COOKIE, erika[0] or "", path="/api")
    client.headers[CSRF_HEADER] = erika[1]

    # Die Sitzung, die entfernt hat, bleibt und hält den neuen DEK; der Wechsel ist offen.
    neuer_dek = dek_des_clients(umgebung)
    assert neuer_dek != alter_dek
    assert client.get("/api/sitzung").json()["schluesselwechsel_laeuft"] is True
    assert client.get("/api/schluesselwechsel").json()["offene_dokumente"] == 2
    with umgebung.fabrik() as session:
        assert session.scalars(select(Sicherungsschluessel.oeffentlich)).one() != alter_schluessel
        assert session.scalars(select(Einladung)).all() == []
        assert session.scalars(select(Haushalt.betriebsart)).one() == "haushalt_gemeinsam"
    # Während des Wechsels lesen sich alte und neue Dokumente.
    for dokument_id, daten in stand.dokumente.items():
        assert inhalt(client, stand.akte, dokument_id) == daten

    fertig = client.post("/api/schluesselwechsel/abschnitt")
    assert fertig.status_code == 200, fertig.text
    assert fertig.json()["laeuft"] is False
    auftrag = fertig.json()["sicherungsauftrag"]
    assert auftrag is not None
    with umgebung.fabrik() as session:
        assert session.get_one(Sicherungsauftrag, uuid.UUID(auftrag)).anlass == (
            "schluesselwechsel_beendet"
        )
        assert sorted(session.scalars(select(DekUmschlag.schluesselversion))) == [2, 2]
    assert client.get("/api/sitzung").json()["schluesselwechsel_laeuft"] is False
    for dokument_id, daten in stand.dokumente.items():
        datei = (umgebung.ablage / dokument_id).read_bytes()
        assert entschluessele(alter_dek, uuid.UUID(dokument_id), 1, datei) is None
        assert entschluessele(neuer_dek, uuid.UUID(dokument_id), 2, datei) == daten
        assert inhalt(client, stand.akte, dokument_id) == daten
    assert client.get(f"{V}/absender").json()["absender"]["ort"] == ABSENDER["ort"]

    # Lena bekam den neuen Schlüssel zugestellt und liest alles; Jonas' Akte sieht niemand.
    als(client, "lena")
    assert dek_des_clients(umgebung) == neuer_dek
    assert [a["id"] for a in client.get(f"{V}/akten").json()] == [stand.akte]
    assert inhalt(client, stand.akte, next(iter(stand.dokumente))) == PDF
    assert client.get(f"{V}/akten/{stand.akte_jonas}").status_code == 404
    als(client, ANMELDENAME)
    assert client.get(f"{V}/akten/{stand.akte_jonas}").status_code == 404


def test_der_absender_der_entfernten_person_wird_neu_verschluesselt(
    umgebung: Umgebung,
) -> None:
    client = umgebung.client
    zu_dritt(umgebung)
    jonas = uuid.UUID(benutzer_id(client, "jonas"))
    assert entferne(client, "jonas").status_code == 200
    assert client.post("/api/schluesselwechsel/abschnitt").json()["laeuft"] is False
    with umgebung.fabrik() as session:
        versionen = session.execute(select(Absender.benutzer_id, Absender.schluesselversion)).all()
    assert sorted(v for _, v in versionen) == [2, 2]
    assert jonas in {b for b, _ in versionen}


def test_einzel_wenn_nur_noch_eine_person_bleibt(umgebung: Umgebung) -> None:
    client = umgebung.client
    zu_dritt(umgebung)
    assert entferne(client, "jonas").status_code == 200
    assert entferne(client, "lena").status_code == 409
    client.post("/api/schluesselwechsel/abschnitt")
    antwort = entferne(client, "lena")
    assert antwort.status_code == 200, antwort.text
    with umgebung.fabrik() as session:
        assert session.scalars(select(Haushalt.betriebsart)).one() == "einzel"
    assert client.post("/api/schluesselwechsel/abschnitt").json()["laeuft"] is False
    with umgebung.fabrik() as session:
        assert list(session.scalars(select(DekUmschlag.schluesselversion))) == [3]


def test_nach_abbruch_setzt_die_naechste_anmeldung_fort(umgebung: Umgebung) -> None:
    client = umgebung.client
    stand = zu_dritt(umgebung)
    assert entferne(client, "jonas").status_code == 200
    neuer_dek = dek_des_clients(umgebung)
    # Abbruch mitten im Abschnitt: Eine Datei ist schon neu verschlüsselt, die Datenbank weiß
    # es nicht. Lesen geht trotzdem, und der nächste Abschnitt trägt nur die Version nach.
    dokument_id, daten = next(iter(stand.dokumente.items()))
    (umgebung.ablage / dokument_id).write_bytes(
        verschluessele(neuer_dek, uuid.UUID(dokument_id), 2, daten)
    )
    als(client, "lena")
    assert client.get("/api/sitzung").json()["schluesselwechsel_laeuft"] is True
    assert inhalt(client, stand.akte, dokument_id) == daten
    assert client.post("/api/schluesselwechsel/abschnitt").json()["laeuft"] is False
    for dokument_id, daten in stand.dokumente.items():
        assert inhalt(client, stand.akte, dokument_id) == daten


def test_beschaedigte_datei_haelt_den_wechsel_nicht_auf(
    umgebung: Umgebung, caplog: pytest.LogCaptureFixture
) -> None:
    client = umgebung.client
    stand = zu_dritt(umgebung)
    assert entferne(client, "jonas").status_code == 200
    kaputt, heil = list(stand.dokumente)
    (umgebung.ablage / kaputt).write_bytes(b"kaputt" * 10)
    with caplog.at_level(logging.WARNING):
        assert client.post("/api/schluesselwechsel/abschnitt").json()["laeuft"] is False
    meldungen = [r.getMessage() for r in caplog.records if r.name.startswith("app.kern")]
    assert meldungen == [f"Dokument {kaputt} ließ sich beim Schlüsselwechsel nicht öffnen."]
    assert inhalt(client, stand.akte, kaputt) != stand.dokumente[kaputt]
    assert inhalt(client, stand.akte, heil) == stand.dokumente[heil]


def test_abschnitte(umgebung: Umgebung) -> None:
    """Die Oberfläche treibt den Wechsel in Abschnitten an; hier je ein Dokument."""
    client = umgebung.client
    zu_dritt(umgebung)
    assert entferne(client, "jonas").status_code == 200
    with umgebung.fabrik() as session:
        haushalt_id = session.scalars(select(Haushalt.id)).one()
        dek = dek_des_clients(umgebung)
        offen = [
            setze_fort(
                session,
                Ablage(umgebung.ablage),
                haushalt_id=haushalt_id,
                dek=dek,
                zeitpunkt=jetzt(),
                anzahl=1,
            ).offene_dokumente
            for _ in range(3)
        ]
        session.commit()
    assert offen == [1, 0, 0]


def test_ohne_wechsel_ist_ein_abschnitt_nichts(umgebung: Umgebung) -> None:
    client = umgebung.client
    richte_ein(client)
    antwort = client.post("/api/schluesselwechsel/abschnitt")
    assert antwort.json() == {"laeuft": False, "offene_dokumente": 0, "sicherungsauftrag": None}
    assert client.get("/api/sitzung").json()["schluesselwechsel_laeuft"] is False


def test_alter_schluessel_passt_nicht(umgebung: Umgebung) -> None:
    client = umgebung.client
    zu_dritt(umgebung)
    alter_dek = dek_des_clients(umgebung)
    assert entferne(client, "jonas").status_code == 200
    with umgebung.fabrik() as session:
        haushalt_id = session.scalars(select(Haushalt.id)).one()
        with pytest.raises(SchluesselPasstNichtError):
            setze_fort(session, None, haushalt_id=haushalt_id, dek=alter_dek, zeitpunkt=jetzt())


def test_angemeldete_datensaetze_laufen_mit(
    umgebung: Umgebung, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Module melden ihre verschlüsselten Datensätze beim Kern an; jeder Abschnitt ruft sie."""
    assert REGISTER.kennungen() == ("verbindlichkeiten.absender",)
    aufrufe: list[Schluesselbund] = []
    register = Datensatzregister()
    register.melde_an("test.beobachter", lambda _s, _h, bund: aufrufe.append(bund))
    monkeypatch.setattr(wechsel_modul, "REGISTER", register)
    client = umgebung.client
    zu_dritt(umgebung)
    assert entferne(client, "jonas").status_code == 200
    assert client.post("/api/schluesselwechsel/abschnitt").json()["laeuft"] is False
    assert [(b.alte_version, b.version) for b in aufrufe] == [(1, 2)]


@pytest.mark.parametrize(
    ("name", "ziel", "status"),
    [
        ("jonas", ANMELDENAME, 403),
        (ANMELDENAME, ANMELDENAME, 403),
        (ANMELDENAME, str(uuid.UUID(int=7)), 404),
    ],
)
def test_wer_wen_entfernen_darf(umgebung: Umgebung, name: str, ziel: str, status: int) -> None:
    client = umgebung.client
    zu_dritt(umgebung)
    ziel_id = ziel if ziel.count("-") == 4 else benutzer_id(client, ziel)
    als(client, name)
    assert entferne(client, ziel_id).status_code == status
    with umgebung.fabrik() as session:
        assert session.scalars(select(Sitzung)).all() != []


def test_entfernte_person_nicht_zweimal(umgebung: Umgebung) -> None:
    client = umgebung.client
    zu_dritt(umgebung)
    jonas = benutzer_id(client, "jonas")
    assert entferne(client, jonas).status_code == 200
    client.post("/api/schluesselwechsel/abschnitt")
    assert entferne(client, jonas).status_code == 404


# --- Akten einer entfernten Person (E-54, P-23) ---------------------------------------------------


def test_akten_der_entfernten_person_uebertragen(umgebung: Umgebung) -> None:
    client = umgebung.client
    stand = zu_dritt(umgebung)
    jonas = benutzer_id(client, "jonas")
    lena = benutzer_id(client, "lena")
    assert client.get(f"{V}/entfernte-akten").json() == []
    assert entferne(client, jonas).status_code == 200
    assert client.get(f"{V}/entfernte-akten").json() == [
        {"benutzer_id": jonas, "anmeldename": "jonas", "anzahl": 1}
    ]
    assert stand.akte_jonas not in [a["id"] for a in client.get(f"{V}/akten").json()]
    protokoll(umgebung, stand.akte_jonas)
    # Nur an aktive Benutzer, und nur von entfernten Personen.
    for von, an in ((jonas, jonas), (lena, lena), (jonas, str(uuid.UUID(int=7)))):
        antwort = client.post(f"{V}/entfernte-akten/{von}/uebertragung", json={"an": an})
        assert antwort.status_code == 422, antwort.text
    antwort = client.post(f"{V}/entfernte-akten/{jonas}/uebertragung", json={"an": lena})
    assert antwort.status_code == 200, antwort.text
    assert antwort.json() == {"anzahl": 1}
    assert client.get(f"{V}/entfernte-akten").json() == []
    assert ("aendern", ["eigentuemer_id"], uuid.UUID(benutzer_id(client, ANMELDENAME))) in (
        protokoll(umgebung, stand.akte_jonas)
    )
    als(client, "lena")
    assert client.get(f"{V}/akten/{stand.akte_jonas}").json()["stufe"] == "eigentuemer"


def protokoll(umgebung: Umgebung, akte_id: str) -> list[tuple[str, list[str] | None, uuid.UUID]]:
    """Ausstehende Trigger auslösen, wie in test_einladung_api: Die Tests laufen in einer
    äußeren Transaktion, und das Audit-Log schreibt erst beim Festschreiben."""
    with umgebung.fabrik() as session:
        session.execute(text("SET CONSTRAINTS ALL IMMEDIATE"))
        session.execute(text("SET CONSTRAINTS ALL DEFERRED"))
        session.execute(select(func.set_config(BENUTZER_EINSTELLUNG, "", True)))
        zeilen = session.execute(
            select(AuditEintrag.aktion, AuditEintrag.felder, AuditEintrag.benutzer_id)
            .where(
                AuditEintrag.entitaet_typ == "akte",
                AuditEintrag.entitaet_id == uuid.UUID(akte_id),
            )
            .order_by(AuditEintrag.id)
        ).all()
        session.commit()
    return [(a, f, b) for a, f, b in zeilen]


def test_akten_entfernter_nur_fuer_verwalter(umgebung: Umgebung) -> None:
    client = umgebung.client
    zu_dritt(umgebung)
    jonas = benutzer_id(client, "jonas")
    assert entferne(client, jonas).status_code == 200
    client.post("/api/schluesselwechsel/abschnitt")
    als(client, "lena")
    assert client.get(f"{V}/entfernte-akten").status_code == 403
    antwort = client.post(
        f"{V}/entfernte-akten/{jonas}/uebertragung", json={"an": benutzer_id(client, "lena")}
    )
    assert antwort.status_code == 403
