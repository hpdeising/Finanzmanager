# SPDX-License-Identifier: AGPL-3.0-or-later
"""Der Dienst ``sicherung`` gegen echtes PostgreSQL 18 (Fachkonzept 11.1, E-44, Variante C).

Aufbau wie in ``test_rundlauf.py``: eigene Datenbank je Test (Fixtures in ``conftest.py``),
``pg_dump`` und ``pg_restore`` aus ``FINANZMANAGER_TEST_PG_BIN``. Alle Daten sind erfunden.
"""

import itertools
import shutil
import threading
import time
import uuid
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from datetime import time as uhrzeit
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy import URL, Engine, text

from app.kern.db import erzeuge_engine
from app.kern.sicherheit import Benutzer, aendere_passwort
from app.kern.sicherung import GeheimnisFalschError, dienst
from app.kern.sicherung.__main__ import main
from app.kern.sicherung.auftrag import lege_auftrag_an, lies_auftrag
from app.kern.sicherung.erstellen import MARKIERUNG
from app.kern.sicherung.format import dateiname
from app.kern.sicherung.modelle import Anlass
from app.kern.sicherung.zeitplan import STANDARD_UHRZEIT
from tests.anmeldung import GUENSTIG, PASSWORT
from tests.datenbank import neue_testdatenbank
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
            passwort=PASSWORT,
            neues_passwort=NEUES_PASSWORT,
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
    # Eine Sicherung von heute, damit keine tägliche fällig ist; die neue ersetzt sie, weil die
    # Aufbewahrung je Tag nur die jüngste behält.
    (instanz.ziel / dateiname(dienst.jetzt())).write_bytes(b"heute schon gesichert")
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

    assert aufrufe == [
        {
            "owner_url": owner_url,
            "ablage": instanz.ablage,
            "ziel": instanz.ziel,
            "uhrzeit": STANDARD_UHRZEIT,
        }
    ]


def sichere_taeglich(instanz: Instanz, nicht_vor: datetime | None = None) -> datetime | None:
    return dienst.sichere_taeglich(
        owner_url=instanz.datenbank.owner_url,
        ablage=instanz.ablage,
        ziel=instanz.ziel,
        uhrzeit=STANDARD_UHRZEIT,
        nicht_vor=nicht_vor,
    )


def test_taegliche_sicherung_ohne_sicherung_im_ziel(instanz: Instanz) -> None:
    """Noch keine Sicherung im Ziel: Der Dienst holt die tägliche sofort nach."""
    assert sichere_taeglich(instanz) is None

    [datei] = sicherungen(instanz)
    stelle_her(instanz, datei, PASSWORT)


def test_keine_taegliche_sicherung_nach_einer_sicherung_seit_dem_termin(instanz: Instanz) -> None:
    vorhanden = instanz.ziel / dateiname(dienst.jetzt())
    vorhanden.write_bytes(b"seit dem letzten Termin gesichert")

    assert sichere_taeglich(instanz) is None

    assert sicherungen(instanz) == [vorhanden]


def test_gescheiterte_taegliche_sicherung_wartet_eine_stunde(
    instanz: Instanz, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    jetzt = datetime(2026, 12, 9, 12, tzinfo=UTC)
    monkeypatch.setattr(dienst, "jetzt", lambda: jetzt)
    versuche: list[object] = []

    def kaputt(**kwargs: object) -> None:
        versuche.append(kwargs)
        raise ValueError("Inhalt, der nicht in die Meldung gehört")

    monkeypatch.setattr(dienst, "erstelle_sicherung", kaputt)

    nicht_vor = sichere_taeglich(instanz)
    assert nicht_vor == jetzt + dienst.NEUER_TAGESVERSUCH
    assert len(versuche) == 1
    assert "Inhalt" not in capsys.readouterr().out
    # Bis dahin kein neuer Versuch, danach wieder.
    assert sichere_taeglich(instanz, nicht_vor) == nicht_vor
    assert len(versuche) == 1
    assert nicht_vor is not None
    jetzt = nicht_vor
    assert sichere_taeglich(instanz, nicht_vor) == jetzt + dienst.NEUER_TAGESVERSUCH
    assert len(versuche) == 2
    assert sicherungen(instanz) == []


def test_unerreichbares_ziel_haelt_den_dienst_nicht_an(
    instanz: Instanz, capsys: pytest.CaptureFixture[str]
) -> None:
    """Ist das Ziel weg (NAS nicht eingebunden), folgt nur ein neuer Versuch."""
    shutil.rmtree(instanz.ziel)

    assert sichere_taeglich(instanz) is not None

    assert "Tägliche Sicherung gescheitert (FileNotFoundError)." in capsys.readouterr().out


def test_ohne_haushalt_keine_taegliche_sicherung(
    pg_bin: str, admin_url: URL, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Vor der Einrichtung gibt es nichts zu sichern; der Dienst meldet es und wartet."""
    (tmp_path / MARKIERUNG).write_text("", encoding="utf-8")
    with neue_testdatenbank(admin_url) as datenbank:
        nicht_vor = dienst.sichere_taeglich(
            owner_url=datenbank.owner_url,
            ablage=None,
            ziel=tmp_path,
            uhrzeit=STANDARD_UHRZEIT,
            nicht_vor=None,
        )
    assert nicht_vor is not None
    assert list(tmp_path.iterdir()) == [tmp_path / MARKIERUNG]
    assert "kein Haushalt eingerichtet" in capsys.readouterr().out


def test_dienst_holt_die_taegliche_sicherung_beim_start_nach(instanz: Instanz) -> None:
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
        frist = time.monotonic() + 60
        while not sicherungen(instanz):
            assert time.monotonic() < frist, "Der Dienst hat nicht täglich gesichert."
            time.sleep(0.1)
    finally:
        halt.set()
        lauf.join(timeout=30)
    assert not lauf.is_alive()
    assert len(sicherungen(instanz)) == 1


@pytest.mark.parametrize(("wert", "erwartet"), [("22:15", uhrzeit(22, 15)), ("", STANDARD_UHRZEIT)])
def test_befehlszeile_liest_die_uhrzeit(
    instanz: Instanz, monkeypatch: pytest.MonkeyPatch, wert: str, erwartet: uhrzeit
) -> None:
    owner_url = instanz.datenbank.owner_url.render_as_string(hide_password=False)
    monkeypatch.setenv("FINANZMANAGER_MIGRATION_DATABASE_URL", owner_url)
    monkeypatch.setenv("FINANZMANAGER_SICHERUNGEN", str(instanz.ziel))
    monkeypatch.setenv("FINANZMANAGER_SICHERUNG_UHRZEIT", wert)
    aufrufe: list[object] = []

    def laufe(**kwargs: object) -> None:
        aufrufe.append(kwargs["uhrzeit"])

    monkeypatch.setattr(dienst, "laufe", laufe)

    assert main(["dienst"]) == 0
    assert aufrufe == [erwartet]


def test_befehlszeile_lehnt_eine_falsche_uhrzeit_ab(
    instanz: Instanz, monkeypatch: pytest.MonkeyPatch
) -> None:
    owner_url = instanz.datenbank.owner_url.render_as_string(hide_password=False)
    monkeypatch.setenv("FINANZMANAGER_MIGRATION_DATABASE_URL", owner_url)
    monkeypatch.setenv("FINANZMANAGER_SICHERUNGEN", str(instanz.ziel))
    monkeypatch.setenv("FINANZMANAGER_SICHERUNG_UHRZEIT", "3 Uhr")

    def laufe(**_: object) -> None:
        pytest.fail("Der Dienst darf mit falscher Uhrzeit nicht starten.")

    monkeypatch.setattr(dienst, "laufe", laufe)

    with pytest.raises(SystemExit, match="FINANZMANAGER_SICHERUNG_UHRZEIT"):
        main(["dienst"])
