# SPDX-License-Identifier: AGPL-3.0-or-later
"""Kein Benutzer sieht eine Akte ohne Recht (Fachkonzept 11.1, Rechte; E-53, E-54).

hypothesis erzeugt einen Haushalt mit mehreren Personen, Betriebsart, Akten mit Eigentümern,
Freigaben, Gläubigern und Importläufen; einzelne Personen sind deaktiviert. Dazu kommt ein
zweiter Haushalt mit einer Person, einem Gläubiger, einer Akte und einem Importlauf. Geprüft
wird gegen ein einfaches Modell der Regeln aus Kap. 11.1, das den SQL-Ausdruck nicht kennt:

- In ``einzel`` und ``haushalt_gemeinsam`` bearbeitet jede Person die Akten aktiver
  Eigentümer; sonst gilt nur die Freigabe. Der Eigentümer ist immer Eigentümer.
- Einen Gläubiger sieht, wer ihn angelegt hat; außerhalb von ``haushalt_getrennt`` jede
  Person, solange der Benutzer aktiv ist, der ihn angelegt hat; sonst nur, wer eine Akte mit
  ihm sieht.
- Einen Importlauf sieht, wem er gehört; außerhalb von ``haushalt_getrennt`` jede Person,
  solange sein Benutzer aktiv ist. Den Lauf einer entfernten Person sieht also niemand
  (Entscheidung vom 14.12.2026, E-54).
- Nichts aus einem anderen Haushalt.

In ``einzel`` ist genau eine Person aktiv; die übrigen sind entfernt (Kap. 11.1: „Ist nur noch
ein Benutzer aktiv, gilt wieder einzel“). Ist eine Person entfernt, hat sie stets einen
Gläubiger und einen Importlauf angelegt; feste Beispiele decken das in allen drei
Betriebsarten ab. Jedes Beispiel läuft in einer Transaktion, die am
Ende zurückgerollt wird. Die Schnittstelle prüft dieser Test ohne Anmeldung: Die Abhängigkeit
``angemeldet`` ist durch eine ersetzt, die die gewählte Person einsetzt; Stufe und Betriebsart
liest die echte Abhängigkeit ``person_der_anfrage`` aus der Datenbank. Die Anmeldung selbst
prüfen die Tests in ``tests/api``.
"""

import secrets
import uuid
from collections.abc import Iterator
from dataclasses import dataclass, field
from typing import Final

import pytest
from fastapi.testclient import TestClient
from hypothesis import example, given, settings
from hypothesis import strategies as st
from sqlalchemy import Engine, select, text
from sqlalchemy.orm import Session, sessionmaker

from app.api import erzeuge_app
from app.kern.audit.handelnde import handle_als
from app.kern.haushalt import BETRIEBSARTEN, Betriebsart, lege_haushalt_an
from app.kern.import_ import Format, importiere, sichtbare_laeufe
from app.kern.sicherheit import person
from app.kern.web.abhaengigkeiten import Angemeldet, Sitzung, angemeldet
from app.module.verbindlichkeiten.akten import (
    Freigabestufe,
    akten,
    glaeubiger_sichtbar,
    lege_akte_an,
    lege_glaeubiger_an,
    sichtbar,
    stufe,
    stufen,
)
from app.module.verbindlichkeiten.db import Akte, AkteFreigabe, Glaeubiger
from tests.anmeldung import GUENSTIG
from tests.datenbank import DB_EINSTELLUNGEN

V = "/api/verbindlichkeiten"
STUFEN_DER_FREIGABE: tuple[Freigabestufe, ...] = ("lesen", "bearbeiten")
# Je Beispiel viele Anfragen; weniger Beispiele als die übrigen Datenbank-Eigenschaften,
# damit die CI nicht spürbar länger läuft.
MODELL_EINSTELLUNGEN = settings(
    DB_EINSTELLUNGEN, max_examples=min(DB_EINSTELLUNGEN.max_examples, 40)
)
API_EINSTELLUNGEN = settings(DB_EINSTELLUNGEN, max_examples=min(DB_EINSTELLUNGEN.max_examples, 15))


# --- Plan und Modell -----------------------------------------------------------------------------


@dataclass(frozen=True)
class AktePlan:
    eigentuemer: int
    glaeubiger: int
    freigaben: dict[int, Freigabestufe]


@dataclass(frozen=True)
class Plan:
    betriebsart: Betriebsart
    aktiv: tuple[bool, ...]
    verwalter: tuple[bool, ...]
    glaeubiger_von: tuple[int, ...]
    akten: tuple[AktePlan, ...]
    laeufe_von: tuple[int, ...]
    fremd_betriebsart: Betriebsart

    @property
    def getrennt(self) -> bool:
        return self.betriebsart == "haushalt_getrennt"

    def stufe(self, betrachter: int, akte: AktePlan) -> str | None:
        """Modell der Stufe nach Kap. 11.1, ohne Datenbank."""
        if akte.eigentuemer == betrachter:
            return "eigentuemer"
        if not self.getrennt and self.aktiv[akte.eigentuemer]:
            return "bearbeiten"
        return akte.freigaben.get(betrachter)

    def sieht_angelegtes(self, betrachter: int, angelegt_von: int) -> bool:
        if angelegt_von == betrachter:
            return True
        return not self.getrennt and self.aktiv[angelegt_von]

    def sieht_glaeubiger(self, betrachter: int, glaeubiger: int) -> bool:
        if self.sieht_angelegtes(betrachter, self.glaeubiger_von[glaeubiger]):
            return True
        return any(
            a.glaeubiger == glaeubiger and self.stufe(betrachter, a) is not None for a in self.akten
        )

    def sieht_lauf(self, betrachter: int, lauf: int) -> bool:
        return self.sieht_angelegtes(betrachter, self.laeufe_von[lauf])

    def betrachter(self) -> list[int]:
        """Wer sich anmelden kann: die aktiven Personen."""
        return [i for i, a in enumerate(self.aktiv) if a]


def _beispiel(betriebsart: Betriebsart) -> Plan:
    """Person 1 ist entfernt und hat einen Gläubiger, eine Akte und einen Lauf angelegt; mit
    ihrem Gläubiger legt Person 0 eine eigene Akte an, Person 2 hat eine Freigabe an ihrer Akte.
    In ``einzel`` ist auch Person 2 entfernt."""
    return Plan(
        betriebsart=betriebsart,
        aktiv=(True, False, betriebsart != "einzel"),
        verwalter=(True, False, False),
        glaeubiger_von=(1, 1, 0),
        akten=(AktePlan(1, 0, {2: "lesen"}), AktePlan(0, 1, {})),
        laeufe_von=(1, 0),
        fremd_betriebsart="einzel",
    )


BEISPIELE: Final = tuple(_beispiel(b) for b in BETRIEBSARTEN)


@st.composite
def plaene(draw: st.DrawFn, *, max_personen: int = 4, max_akten: int = 5) -> Plan:
    betriebsart = draw(st.sampled_from(BETRIEBSARTEN))
    anzahl = draw(st.integers(1 if betriebsart == "einzel" else 2, max_personen))
    immer_aktiv = draw(st.integers(0, anzahl - 1))
    if betriebsart == "einzel":
        aktiv = tuple(i == immer_aktiv for i in range(anzahl))
    else:
        gezogen = draw(st.lists(st.booleans(), min_size=anzahl, max_size=anzahl))
        aktiv = tuple(a or i == immer_aktiv for i, a in enumerate(gezogen))
    gezogen_verwalter = draw(st.lists(st.booleans(), min_size=anzahl, max_size=anzahl))
    verwalter = tuple(v or i == immer_aktiv for i, v in enumerate(gezogen_verwalter))
    person_index = st.integers(0, anzahl - 1)
    # Jede entfernte Person hat einen Gläubiger und einen Lauf angelegt (E-54, 14.12.2026).
    entfernte = [i for i, a in enumerate(aktiv) if not a]
    glaeubiger_von = (*draw(st.lists(person_index, min_size=1, max_size=3)), *entfernte)
    akten_plan: list[AktePlan] = []
    for _ in range(draw(st.integers(0, max_akten))):
        eigentuemer = draw(person_index)
        andere = [i for i in range(anzahl) if i != eigentuemer]
        freigaben = (
            draw(
                st.dictionaries(
                    st.sampled_from(andere), st.sampled_from(STUFEN_DER_FREIGABE), max_size=3
                )
            )
            if andere
            else {}
        )
        akten_plan.append(
            AktePlan(eigentuemer, draw(st.integers(0, len(glaeubiger_von) - 1)), freigaben)
        )
    return Plan(
        betriebsart=betriebsart,
        aktiv=aktiv,
        verwalter=verwalter,
        glaeubiger_von=glaeubiger_von,
        akten=tuple(akten_plan),
        laeufe_von=(*draw(st.lists(person_index, max_size=3)), *entfernte),
        fremd_betriebsart=draw(st.sampled_from(BETRIEBSARTEN)),
    )


# --- Aufbau in der Datenbank ---------------------------------------------------------------------


@dataclass
class Welt:
    haushalt_id: uuid.UUID
    personen: list[uuid.UUID]
    glaeubiger: list[uuid.UUID]
    akten: list[uuid.UUID]
    laeufe: list[uuid.UUID]
    fremd_haushalt_id: uuid.UUID
    fremd_person: uuid.UUID
    fremd_glaeubiger: uuid.UUID
    fremd_akte: uuid.UUID
    fremd_lauf: uuid.UUID
    alle_akten: list[uuid.UUID] = field(default_factory=list[uuid.UUID])


def _benutzer(session: Session, haushalt_id: uuid.UUID, *, verwalter: bool) -> uuid.UUID:
    return session.execute(
        text(
            "INSERT INTO benutzer (haushalt_id, anmeldename, passwort_hash, verwalter)"
            " VALUES (:h, :name, '$argon2id$attrappe', :v) RETURNING id"
        ),
        {"h": haushalt_id, "name": f"person-{secrets.token_hex(4)}", "v": verwalter},
    ).scalar_one()


def _akte(
    session: Session, haushalt_id: uuid.UUID, eigentuemer: uuid.UUID, glaeubiger: uuid.UUID
) -> uuid.UUID:
    handle_als(session, eigentuemer)
    return lege_akte_an(
        session, haushalt_id=haushalt_id, eigentuemer_id=eigentuemer, glaeubiger_id=glaeubiger
    )


def _lauf(session: Session, haushalt_id: uuid.UUID, benutzer: uuid.UUID) -> uuid.UUID:
    handle_als(session, benutzer)
    return importiere(
        session,
        haushalt_id=haushalt_id,
        benutzer_id=benutzer,
        umsaetze=[],
        dateiformat=Format.CAMT053,
        profil_name=None,
    ).id


def baue(session: Session, plan: Plan) -> Welt:
    haushalt_id = lege_haushalt_an(session, betriebsart=plan.betriebsart, bundesland="SH").id
    personen = [_benutzer(session, haushalt_id, verwalter=v) for v in plan.verwalter]
    glaeubiger: list[uuid.UUID] = []
    for von in plan.glaeubiger_von:
        handle_als(session, personen[von])
        glaeubiger.append(
            lege_glaeubiger_an(
                session, haushalt_id=haushalt_id, angelegt_von=personen[von], name="Muster Inkasso"
            )
        )
    akte_ids: list[uuid.UUID] = []
    for a in plan.akten:
        akte_id = _akte(session, haushalt_id, personen[a.eigentuemer], glaeubiger[a.glaeubiger])
        for benutzer, s in a.freigaben.items():
            session.add(AkteFreigabe(akte_id=akte_id, benutzer_id=personen[benutzer], stufe=s))
        akte_ids.append(akte_id)
    laeufe = [_lauf(session, haushalt_id, personen[von]) for von in plan.laeufe_von]
    session.flush()
    for benutzer, aktiv in zip(personen, plan.aktiv, strict=True):
        if not aktiv:
            session.execute(
                text("UPDATE benutzer SET deaktiviert_am = now() WHERE id = :id"), {"id": benutzer}
            )

    fremd_haushalt_id = lege_haushalt_an(
        session, betriebsart=plan.fremd_betriebsart, bundesland="SH"
    ).id
    fremd_person = _benutzer(session, fremd_haushalt_id, verwalter=True)
    handle_als(session, fremd_person)
    fremd_glaeubiger = lege_glaeubiger_an(
        session, haushalt_id=fremd_haushalt_id, angelegt_von=fremd_person, name="Beispiel AG"
    )
    fremd_akte = _akte(session, fremd_haushalt_id, fremd_person, fremd_glaeubiger)
    fremd_lauf = _lauf(session, fremd_haushalt_id, fremd_person)
    session.flush()
    session.expire_all()
    return Welt(
        haushalt_id=haushalt_id,
        personen=personen,
        glaeubiger=glaeubiger,
        akten=akte_ids,
        laeufe=laeufe,
        fremd_haushalt_id=fremd_haushalt_id,
        fremd_person=fremd_person,
        fremd_glaeubiger=fremd_glaeubiger,
        fremd_akte=fremd_akte,
        fremd_lauf=fremd_lauf,
        alle_akten=[*akte_ids, fremd_akte],
    )


def erwartete_stufen(plan: Plan, welt: Welt, betrachter: int) -> dict[uuid.UUID, str]:
    erwartet: dict[uuid.UUID, str] = {}
    for akte_id, a in zip(welt.akten, plan.akten, strict=True):
        if (s := plan.stufe(betrachter, a)) is not None:
            erwartet[akte_id] = s
    return erwartet


# --- Eigenschaften der Funktionen ----------------------------------------------------------------


@MODELL_EINSTELLUNGEN
@given(plan=plaene())
@example(plan=BEISPIELE[0])
@example(plan=BEISPIELE[1])
@example(plan=BEISPIELE[2])
def test_sichtbarkeit_folgt_dem_modell(app_engine: Engine, plan: Plan) -> None:
    with app_engine.connect() as verbindung:
        transaktion = verbindung.begin()
        session = Session(bind=verbindung, join_transaction_mode="create_savepoint")
        try:
            welt = baue(session, plan)
            for i in plan.betrachter():
                p = person(session, welt.personen[i])
                erwartet = erwartete_stufen(plan, welt, i)
                # 1. stufe, stufen, sichtbar und die Aktenliste liefern genau das Modell.
                assert stufen(session, p) == erwartet
                for akte_id in welt.alle_akten:
                    assert stufe(session, p, akte_id) == erwartet.get(akte_id)
                assert set(session.scalars(select(Akte.id).where(sichtbar(p)))) == set(erwartet)
                assert {k.id for k in akten(session, haushalt_id=p.haushalt_id, person=p)} == set(
                    erwartet
                )
                # 2. Nichts aus dem anderen Haushalt.
                assert welt.fremd_akte not in erwartet
                # 4. Gläubiger und Importläufe.
                sichtbare_glaeubiger = set(
                    session.scalars(select(Glaeubiger.id).where(glaeubiger_sichtbar(p)))
                )
                assert sichtbare_glaeubiger == {
                    g for n, g in enumerate(welt.glaeubiger) if plan.sieht_glaeubiger(i, n)
                }
                assert {lauf.id for lauf in sichtbare_laeufe(session, p)} == {
                    lauf for n, lauf in enumerate(welt.laeufe) if plan.sieht_lauf(i, n)
                }
            # 2. Die Person des anderen Haushalts sieht nur ihre eigene Akte.
            fremd = person(session, welt.fremd_person)
            assert stufen(session, fremd) == {welt.fremd_akte: "eigentuemer"}
            assert set(
                session.scalars(select(Glaeubiger.id).where(glaeubiger_sichtbar(fremd)))
            ) == {welt.fremd_glaeubiger}
            assert [lauf.id for lauf in sichtbare_laeufe(session, fremd)] == [welt.fremd_lauf]
        finally:
            session.close()
            transaktion.rollback()


# --- Eigenschaften der Schnittstelle -------------------------------------------------------------


@dataclass
class Schnittstelle:
    client: TestClient
    fabrik: sessionmaker[Session]
    aktuell: list[uuid.UUID]


@pytest.fixture(scope="module")
def schnittstelle() -> Iterator[Schnittstelle]:
    """Eine App für alle Beispiele; die Verbindung setzt jedes Beispiel neu."""
    fabrik = sessionmaker(join_transaction_mode="create_savepoint", expire_on_commit=False)
    aktuell: list[uuid.UUID] = []

    def als_angemeldet(session: Sitzung) -> Angemeldet:
        benutzer_id = aktuell[0]
        haushalt_id = session.execute(
            text("SELECT haushalt_id FROM benutzer WHERE id = :id"), {"id": benutzer_id}
        ).scalar_one()
        handle_als(session, benutzer_id)
        return Angemeldet(
            benutzer_id=benutzer_id,
            haushalt_id=haushalt_id,
            anmeldename="person",
            csrf_token="",
            token="",
            dek=b"",
            schluesselversion=1,
        )

    app = erzeuge_app(fabrik, passwort_hasher=GUENSTIG)
    app.dependency_overrides[angemeldet] = als_angemeldet
    with TestClient(app) as client:
        yield Schnittstelle(client, fabrik, aktuell)


def _ids(client: TestClient, pfad: str) -> set[uuid.UUID]:
    antwort = client.get(pfad)
    assert antwort.status_code == 200, antwort.text
    eintraege: list[dict[str, object]] = antwort.json()
    return {uuid.UUID(str(eintrag["id"])) for eintrag in eintraege}


@API_EINSTELLUNGEN
@given(plan=plaene(max_personen=3, max_akten=3))
@example(plan=BEISPIELE[0])
@example(plan=BEISPIELE[1])
@example(plan=BEISPIELE[2])
def test_schnittstelle_folgt_dem_modell(
    app_engine: Engine, schnittstelle: Schnittstelle, plan: Plan
) -> None:
    client = schnittstelle.client
    with app_engine.connect() as verbindung:
        transaktion = verbindung.begin()
        schnittstelle.fabrik.configure(bind=verbindung)
        session = schnittstelle.fabrik()
        try:
            welt = baue(session, plan)
            session.commit()
            betrachter = [(i, welt.personen[i]) for i in plan.betrachter()]
            for i, benutzer_id in [*betrachter, (None, welt.fremd_person)]:
                schnittstelle.aktuell[:] = [benutzer_id]
                if i is None:
                    erwartet = {welt.fremd_akte: "eigentuemer"}
                    glaeubiger = {welt.fremd_glaeubiger}
                    laeufe = {welt.fremd_lauf}
                else:
                    erwartet = erwartete_stufen(plan, welt, i)
                    glaeubiger = {
                        g for n, g in enumerate(welt.glaeubiger) if plan.sieht_glaeubiger(i, n)
                    }
                    laeufe = {lauf for n, lauf in enumerate(welt.laeufe) if plan.sieht_lauf(i, n)}
                liste = client.get(f"{V}/akten").json()
                assert {uuid.UUID(a["id"]): a["stufe"] for a in liste} == erwartet
                assert _ids(client, f"{V}/glaeubiger") == glaeubiger
                assert _ids(client, "/api/import/laeufe") == laeufe
                for akte_id in welt.alle_akten:
                    s = erwartet.get(akte_id)
                    # 3. Lesend: unsichtbar 404, sonst die Stufe.
                    lesen = client.get(f"{V}/akten/{akte_id}")
                    if s is None:
                        assert lesen.status_code == 404, lesen.text
                    else:
                        assert lesen.status_code == 200, lesen.text
                        assert lesen.json()["stufe"] == s
                    # 3. Ändernd: unsichtbar 404, „lesen“ 403, sonst erfasst.
                    aendern = client.post(
                        f"{V}/akten/{akte_id}/ereignisse",
                        json={"typ": "anerkenntnis", "datum": "2025-01-02"},
                    )
                    assert aendern.status_code == {None: 404, "lesen": 403}.get(s, 201), (
                        aendern.text
                    )
                    # Nur der Eigentümer: unsichtbar 404, sonst 403.
                    eigen = client.get(f"{V}/akten/{akte_id}/freigaben")
                    assert eigen.status_code == {None: 404, "eigentuemer": 200}.get(s, 403), (
                        eigen.text
                    )
        finally:
            session.close()
            transaktion.rollback()
            schnittstelle.fabrik.configure(bind=None)
