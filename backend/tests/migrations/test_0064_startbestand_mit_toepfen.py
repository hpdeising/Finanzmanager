# SPDX-License-Identifier: AGPL-3.0-or-later
"""Migration 0064: Ein Konto mit Töpfen zählt im Startbestand ganz (Fachkonzept Kap. 5.6, E-78).

Die Auswahl steht wie in v0.1.0a15 (Stand 0063) in der Datenbank. Danach nennt die Vorschau
denselben Startbestand wie vorher. Alle Daten sind erfunden.
"""

from collections.abc import Generator, Mapping
from contextlib import contextmanager
from decimal import Decimal
from pathlib import Path

import pytest
from alembic import command
from fastapi.testclient import TestClient
from sqlalchemy import URL, Engine, text
from sqlalchemy.orm import sessionmaker

from app.api.app import erzeuge_app
from app.kern.db import erzeuge_engine
from app.kern.dokumente import Ablage
from app.kern.zeit import heute
from tests.anmeldung import GUENSTIG, richte_ein
from tests.api.test_konten_api import K, konten, kontoangaben, neuer_umsatz, neues_konto
from tests.api.test_unterkonten_api import topf_anlegen
from tests.api.test_vorschau_api import lies, stelle_ein
from tests.datenbank import alembic_config, migriere, neue_testdatenbank

# Je Fall die alte Auswahl und die neue; „rest“ ist die neue Kennung von „noch nicht zugeordnet“.
# Töpfe: A 300, B 200; „zu“ ist geschlossen, „voll“ ebenso, aber mit 70 darin.
FAELLE: Mapping[str, tuple[set[str], set[str]]] = {
    "Konto und alle Töpfe": ({"konto", "A", "B"}, {"konto"}),
    "Konto, alle Töpfe und ein geschlossener": ({"konto", "A", "B", "zu"}, {"konto"}),
    "Konto und ein Topf": ({"konto", "A"}, {"rest", "A"}),
    "nur das Konto": ({"konto"}, {"rest"}),
    "nur Töpfe": ({"A", "B"}, {"A", "B"}),
    "nichts": (set(), set()),
}


@contextmanager
def _anwendung(url: URL, ordner: Path) -> Generator[TestClient]:
    engine = erzeuge_engine(url)
    try:
        fabrik = sessionmaker(engine, expire_on_commit=False)
        app = erzeuge_app(fabrik, passwort_hasher=GUENSTIG, dokumente=Ablage(ordner))
        with TestClient(app) as client:
            yield client
    finally:
        engine.dispose()


def _auswahl(owner: Engine) -> set[str]:
    with owner.connect() as verbindung:
        return set(
            verbindung.scalar(text("SELECT geldbestaende FROM liquiditaet_einstellung")) or ()
        )


def _setze(owner: Engine, auswahl: set[str]) -> None:
    with owner.begin() as verbindung:
        verbindung.execute(
            text("UPDATE liquiditaet_einstellung SET geldbestaende = CAST(:a AS text[])"),
            {"a": sorted(auswahl)},
        )


def _zurueck(owner: Engine) -> None:
    with owner.begin() as verbindung:
        command.downgrade(alembic_config(verbindung), "0063")


def _alter_startbestand(client: TestClient, auswahl: set[str]) -> Decimal:
    """Wie v0.1.0a15: Jeder offene gewählte Bestand zählt mit ``stand``, das Konto ohne Töpfe."""
    offene = [k for k in konten(client) if k["geschlossen_am"] is None]
    return sum(
        (Decimal(k["stand"]) for k in offene if f"konten.konto:{k['id']}" in auswahl), Decimal(0)
    )


def _schliesse(client: TestClient, name: str) -> None:
    [topf] = [k for k in konten(client) if k["name"] == name]
    ohne = dict.fromkeys(("iban", "bank", "bekannter_stand", "bekannt_am"))
    angaben = kontoangaben(
        name=name, hauptkonto_id=topf["hauptkonto_id"], topf=True, geschlossen_am="2026-01-31"
    )
    antwort = client.put(f"{K}/bankkonten/{topf['id']}", json=angaben | ohne)
    assert antwort.status_code == 204, antwort.text


def test_startbestand_bleibt_gleich(admin_url: URL, tmp_path: Path) -> None:
    with neue_testdatenbank(admin_url) as datenbank:
        owner = erzeuge_engine(datenbank.owner_url)
        try:
            with _anwendung(datenbank.app_url, tmp_path) as client:
                richte_ein(client)
                ids = {"konto": neues_konto(client, bekannter_stand="100.00")}
                for name in ("A", "B", "zu"):
                    ids[name] = topf_anlegen(client, ids["konto"], name)
                neuer_umsatz(client, ids["A"], "300.00", buchungstag="2024-12-01")
                neuer_umsatz(client, ids["B"], "200.00", buchungstag="2024-12-01")
                _schliesse(client, "zu")
                neues_konto(client, name="Ohne Töpfe", iban=None, bekannter_stand="7.00")
                [andere] = [k["id"] for k in konten(client) if k["name"] == "Ohne Töpfe"]
                assert stelle_ein(client, puffer="5").status_code == 204
                kennung = {n: f"konten.konto:{i}" for n, i in ids.items()}
                kennung["rest"] = f"{kennung['konto']}:rest"
                immer = {f"konten.konto:{andere}"}  # Ein Konto ohne Töpfe bleibt, wie es ist.
                for fall, (alt, neu) in FAELLE.items():
                    vorher = {kennung[n] for n in alt} | immer
                    _zurueck(owner)
                    _setze(owner, vorher)
                    erwartet = _alter_startbestand(client, vorher)
                    migriere(datenbank.owner_url)
                    assert _auswahl(owner) == {kennung[n] for n in neu} | immer, fall
                    v = lies(client, "vorschau")
                    assert (Decimal(v["startbestand"]), v["puffer"]) == (erwartet, "5.00"), fall
                    assert v["fehlende_bestaende"] == 0, fall
                    # Der Rückweg stellt dieselbe Rechnung wieder her.
                    _zurueck(owner)
                    assert _alter_startbestand(client, _auswahl(owner)) == erwartet, fall
                    migriere(datenbank.owner_url)
        finally:
            owner.dispose()


@pytest.mark.parametrize("gewaehlt", [("konto",), ("konto", "A")], ids=["Konto", "Konto und Topf"])
def test_geld_in_geschlossenem_topf_zaehlt_weiter_nicht_mit(
    admin_url: URL, tmp_path: Path, gewaehlt: tuple[str, ...]
) -> None:
    """Es zählte bisher nicht mit. Das ganze Konto wäre deshalb mehr als der alte Startbestand."""
    with neue_testdatenbank(admin_url) as datenbank:
        owner = erzeuge_engine(datenbank.owner_url)
        try:
            with _anwendung(datenbank.app_url, tmp_path) as client:
                richte_ein(client)
                konto_id = neues_konto(client, bekannter_stand="100.00")
                voll = topf_anlegen(client, konto_id, "voll")
                neuer_umsatz(client, voll, "70.00", buchungstag="2024-12-01")
                # Mit dem Konto schließt der Topf; das Konto öffnet danach allein wieder.
                for tag in (heute().isoformat(), None):
                    angaben = kontoangaben(bekannter_stand="100.00", geschlossen_am=tag)
                    antwort = client.put(f"{K}/bankkonten/{konto_id}", json=angaben)
                    assert antwort.status_code == 204, antwort.text
                ids = {"konto": konto_id, "A": topf_anlegen(client, konto_id, "A")}
                assert stelle_ein(client).status_code == 204
                vorher = {f"konten.konto:{ids[n]}" for n in gewaehlt}
                _zurueck(owner)
                _setze(owner, vorher)
                assert _alter_startbestand(client, vorher) == 30
                migriere(datenbank.owner_url)
                assert f"konten.konto:{konto_id}:rest" in _auswahl(owner)
                assert lies(client, "vorschau")["startbestand"] == "30.00"
        finally:
            owner.dispose()
