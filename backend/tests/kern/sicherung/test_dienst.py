# SPDX-License-Identifier: AGPL-3.0-or-later
"""Der Dienst ``sicherung`` gegen echtes PostgreSQL 18 (Fachkonzept 11.1, E-44, Variante C).

Aufbau wie in ``test_rundlauf.py``: eigene Datenbank je Test (Fixtures in ``conftest.py``),
``pg_dump`` und ``pg_restore`` aus ``FINANZMANAGER_TEST_PG_BIN``. Alle Daten sind erfunden.
"""

import itertools
import threading
import time
import uuid
from collections.abc import Iterator
from datetime import timedelta
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy import Engine, text

from app.kern.db import erzeuge_engine
from app.kern.sicherheit import Benutzer, aendere_passwort
from app.kern.sicherung import GeheimnisFalschError, dienst
from app.kern.sicherung.__main__ import main
from app.kern.sicherung.auftrag import lege_auftrag_an, lies_auftrag
from app.kern.sicherung.format import dateiname
from app.kern.sicherung.modelle import Anlass
from tests.anmeldung import GUENSTIG, PASSWORT
from tests.kern.sicherung.instanz import NEUES_PASSWORT, T0, Instanz, stelle_her

pytestmark = pytest.mark.usefixtures("pg_bin")


@pytest.fixture
def owner(instanz: Instanz) -> Iterator[Engine]:
    engine = erzeuge_engine(instanz.datenbank.owner_url)
    yield engine
    engine.dispose()


def beauftrage(instanz: Instanz, anlass: Anlass = "passwort_geaendert") -> uuid.UUID:
    with instanz.sitzung() as session:
        auftrag_id = lege_auftrag_an(session, haushalt_id=instanz.haushalt_id, anlass=anlass)
        session.commit()
    return auftrag_id


def aendere_passwort_mit_auftrag(instanz: Instanz) -> uuid.UUID:
    """Passwort ändern und den Auftrag in derselben Transaktion anlegen, wie die Anwendung."""
    with instanz.sitzung() as session:
        aendere_passwort(
            session,
            benutzer=session.get_one(Benutzer, instanz.benutzer_id),
            neues_passwort=NEUES_PASSWORT,
            dek=instanz.dek,
            hasher=GUENSTIG,
            zeitpunkt=T0 + timedelta(hours=1),
        )
        auftrag_id = lege_auftrag_an(
            session, haushalt_id=instanz.haushalt_id, anlass="passwort_geaendert"
        )
        session.commit()
    return auftrag_id


def auftrag(instanz: Instanz, auftrag_id: uuid.UUID) -> Any:
    with instanz.sitzung() as session:
        stand = lies_auftrag(session, haushalt_id=instanz.haushalt_id, auftrag_id=auftrag_id)
    assert stand is not None
    return stand


def bearbeite(instanz: Instanz, owner: Engine) -> list[uuid.UUID]:
    return dienst.bearbeite_auftraege(
        owner, owner_url=instanz.datenbank.owner_url, ablage=instanz.ablage, ziel=instanz.ziel
    )


def sicherungen(instanz: Instanz) -> list[Path]:
    return sorted(instanz.ziel.glob("finanzmanager-*.sicherung"))


def test_neue_sicherung_oeffnet_nur_das_neue_passwort(instanz: Instanz, owner: Engine) -> None:
    """Alle offenen Aufträge, eine Sicherung; sie entsteht nach der Änderung."""
    erster = aendere_passwort_mit_auftrag(instanz)
    zweiter = beauftrage(instanz, "wiederherstellungsschluessel_bestaetigt")

    assert sorted(bearbeite(instanz, owner)) == sorted([erster, zweiter])

    [datei] = sicherungen(instanz)
    for auftrag_id in (erster, zweiter):
        stand = auftrag(instanz, auftrag_id)
        assert (stand.status, stand.datei, stand.fehler) == ("fertig", datei.name, None)
        assert stand.beendet_am is not None
    with pytest.raises(GeheimnisFalschError):
        stelle_her(instanz, datei, PASSWORT)
    stelle_her(instanz, datei, NEUES_PASSWORT)
    # Aufträge gehören zum Betrieb des Rechners und kommen nicht mit zurück.
    assert instanz.zeilen("SELECT count(*) FROM sicherungsauftrag") == [(0,)]


def test_ohne_offenen_auftrag_keine_sicherung(instanz: Instanz, owner: Engine) -> None:
    assert bearbeite(instanz, owner) == []
    assert sicherungen(instanz) == []


def test_gescheiterte_sicherung_meldet_den_grund(instanz: Instanz, owner: Engine) -> None:
    next(p for p in instanz.ablage.iterdir()).unlink()
    auftrag_id = beauftrage(instanz)

    assert bearbeite(instanz, owner) == [auftrag_id]

    stand = auftrag(instanz, auftrag_id)
    assert stand.status == "fehlgeschlagen"
    assert stand.datei is None
    assert stand.fehler is not None
    assert "fehlt die Datei" in stand.fehler
    assert sicherungen(instanz) == []


def test_unerwarteter_fehler_laesst_den_dienst_weiterlaufen(
    instanz: Instanz, owner: Engine, monkeypatch: pytest.MonkeyPatch
) -> None:
    def kaputt(**_: object) -> None:
        raise ValueError("Inhalt, der nicht in die Meldung gehört")

    monkeypatch.setattr(dienst, "erstelle_sicherung", kaputt)
    auftrag_id = beauftrage(instanz)

    assert bearbeite(instanz, owner) == [auftrag_id]

    stand = auftrag(instanz, auftrag_id)
    assert (stand.status, stand.fehler) == ("fehlgeschlagen", dienst.UNERWARTET)


def test_haengende_auftraege_gelten_als_gescheitert(instanz: Instanz, owner: Engine) -> None:
    haengend = beauftrage(instanz)
    offen = beauftrage(instanz)
    with owner.begin() as verbindung:
        verbindung.execute(
            text(
                "UPDATE sicherungsauftrag SET status = 'laeuft', begonnen_am = now() WHERE id = :id"
            ),
            {"id": haengend},
        )

    assert dienst.raeume_haengende_auf(owner) == 1

    stand = auftrag(instanz, haengend)
    assert (stand.status, stand.fehler) == ("fehlgeschlagen", dienst.ABGEBROCHEN)
    assert auftrag(instanz, offen).status == "offen"


def test_zweite_sicherung_derselben_sekunde_wartet(
    instanz: Instanz, owner: Engine, monkeypatch: pytest.MonkeyPatch
) -> None:
    zeitpunkte = itertools.chain([T0, T0], itertools.repeat(T0 + timedelta(seconds=1)))
    monkeypatch.setattr(dienst, "jetzt", lambda: next(zeitpunkte))

    def schlafe(_sekunden: float) -> None:
        return None

    monkeypatch.setattr(dienst.time, "sleep", schlafe)
    (instanz.ziel / dateiname(T0)).write_bytes(b"belegt")
    auftrag_id = beauftrage(instanz)

    bearbeite(instanz, owner)

    assert auftrag(instanz, auftrag_id).datei == dateiname(T0 + timedelta(seconds=1))


def test_dienst_reagiert_auf_neue_auftraege(instanz: Instanz) -> None:
    halt = threading.Event()
    lauf = threading.Thread(
        target=dienst.laufe,
        kwargs={
            "owner_url": instanz.datenbank.owner_url,
            "ablage": instanz.ablage,
            "ziel": instanz.ziel,
            "wartezeit": timedelta(milliseconds=200),
            "weiter": lambda: not halt.is_set(),
        },
    )
    lauf.start()
    try:
        auftrag_id = aendere_passwort_mit_auftrag(instanz)
        frist = time.monotonic() + 60
        while auftrag(instanz, auftrag_id).status in {"offen", "laeuft"}:
            assert time.monotonic() < frist, "Der Dienst hat den Auftrag nicht erledigt."
            time.sleep(0.1)
    finally:
        halt.set()
        lauf.join(timeout=30)
    assert not lauf.is_alive()
    stand = auftrag(instanz, auftrag_id)
    assert stand.status == "fertig"
    assert [p.name for p in sicherungen(instanz)] == [stand.datei]


def test_befehlszeile_startet_den_dienst(instanz: Instanz, monkeypatch: pytest.MonkeyPatch) -> None:
    owner_url = instanz.datenbank.owner_url.render_as_string(hide_password=False)
    monkeypatch.setenv("FINANZMANAGER_MIGRATION_DATABASE_URL", owner_url)
    monkeypatch.setenv("FINANZMANAGER_DOKUMENTE", str(instanz.ablage))
    monkeypatch.setenv("FINANZMANAGER_SICHERUNGEN", str(instanz.ziel))
    aufrufe: list[dict[str, object]] = []

    def laufe(**kwargs: object) -> None:
        aufrufe.append(kwargs)

    monkeypatch.setattr(dienst, "laufe", laufe)

    assert main(["dienst"]) == 0

    assert aufrufe == [{"owner_url": owner_url, "ablage": instanz.ablage, "ziel": instanz.ziel}]
