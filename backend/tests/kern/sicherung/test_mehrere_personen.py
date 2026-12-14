# SPDX-License-Identifier: AGPL-3.0-or-later
"""Sicherung und Wiederherstellung mit mehreren Personen (Fachkonzept 11.1, E-56).

Der Prüflauf prüft die Umschläge aller aktiven Benutzer gegen den Kopf, nicht nur den
Umschlag dessen, der wiederherstellt. Bringt eine Wiederherstellung eine inzwischen entfernte
Person zurück, schaltet sie nur mit Zustimmung um und trägt sich ins Audit-Log ein. Alle Daten
sind erfunden.
"""

import io
import sys
import uuid
from collections.abc import Iterator
from pathlib import Path

import pytest
from sqlalchemy import Connection, text

from app.kern.db import erzeuge_engine
from app.kern.schluesselwechsel import entferne_benutzer
from app.kern.sicherheit import Benutzer
from app.kern.sicherung import (
    Rueckkehr,
    RueckkehrAbgelehntError,
    zurueckgekehrte,
)
from app.kern.sicherung.__main__ import main
from app.kern.sicherung.format import Kopf, oeffne
from app.kern.sicherung.pruefung import pruefe_umschlaege, pruefe_wiederherstellung
from tests.anmeldung import PASSWORT
from tests.kern.sicherung.instanz import (
    T0,
    ZWEITE_PERSON,
    ZWEITES_PASSWORT,
    Instanz,
    lade_zweite_person_ein,
    stelle_her,
)
from tests.kern.sicherung.test_rundlauf import sichere

pytestmark = pytest.mark.usefixtures("pg_bin")


def _kopf(datei: Path) -> Kopf:
    with oeffne(datei) as inhalt:
        return inhalt.kopf


@pytest.fixture
def eigentuemer(instanz: Instanz) -> Iterator[Connection]:
    """Verbindung der Eigentümerrolle auf den laufenden Bestand; am Ende zurückgerollt."""
    engine = erzeuge_engine(instanz.datenbank.owner_url)
    try:
        with engine.connect() as verbindung:
            verbindung.begin()
            yield verbindung
            verbindung.rollback()
    finally:
        engine.dispose()


def test_zweite_person_oeffnet_die_sicherung(instanz: Instanz) -> None:
    jonas = lade_zweite_person_ein(instanz)
    datei = sichere(instanz)
    assert {u.benutzer_id for u in _kopf(datei).umschlaege} == {instanz.benutzer_id, jonas}
    stelle_her(instanz, datei, ZWEITES_PASSWORT)
    assert instanz.zeilen("SELECT count(*) FROM benutzer WHERE deaktiviert_am IS NULL") == [(2,)]


def test_umschlaege_passen_zum_kopf(instanz: Instanz, eigentuemer: Connection) -> None:
    lade_zweite_person_ein(instanz)
    kopf = _kopf(sichere(instanz))
    assert pruefe_umschlaege(eigentuemer, kopf) == []


def test_fehlender_umschlag_im_kopf(instanz: Instanz, eigentuemer: Connection) -> None:
    jonas = lade_zweite_person_ein(instanz)
    kopf = _kopf(sichere(instanz))
    ohne = kopf.model_copy(
        update={"umschlaege": [u for u in kopf.umschlaege if u.benutzer_id != jonas]}
    )
    assert pruefe_umschlaege(eigentuemer, ohne) == [
        f"Die Umschläge des Benutzers {jonas} passen nicht zum Kopf."
    ]
    # Auch über den ganzen Prüflauf, nicht nur über die einzelne Prüfung.
    befunde = pruefe_wiederherstellung(eigentuemer, ohne, instanz.dek, instanz.ablage)
    assert f"Die Umschläge des Benutzers {jonas} passen nicht zum Kopf." in befunde


def test_veraenderter_umschlag_im_kopf(instanz: Instanz, eigentuemer: Connection) -> None:
    jonas = lade_zweite_person_ein(instanz)
    kopf = _kopf(sichere(instanz))
    umschlaege = [
        u.model_copy(update={"salz": bytes(16)}) if u.benutzer_id == jonas else u
        for u in kopf.umschlaege
    ]
    assert pruefe_umschlaege(eigentuemer, kopf.model_copy(update={"umschlaege": umschlaege})) == [
        f"Die Umschläge des Benutzers {jonas} passen nicht zum Kopf."
    ]


def test_fehlende_zustellung_im_kopf(instanz: Instanz, eigentuemer: Connection) -> None:
    jonas = lade_zweite_person_ein(instanz)
    kopf = _kopf(sichere(instanz))
    ohne = kopf.model_copy(
        update={"dek_umschlaege": [d for d in kopf.dek_umschlaege if d.benutzer_id != jonas]}
    )
    assert pruefe_umschlaege(eigentuemer, ohne) == ["Die Umschläge des DEK passen nicht zum Kopf."]


def test_ohne_umschlag_des_dek_der_neuesten_version(
    instanz: Instanz, eigentuemer: Connection
) -> None:
    jonas = lade_zweite_person_ein(instanz)
    eigentuemer.execute(text("DELETE FROM dek_umschlag WHERE benutzer_id = :id"), {"id": jonas})
    kopf = _kopf(sichere(instanz))
    ohne = kopf.model_copy(
        update={"dek_umschlaege": [d for d in kopf.dek_umschlaege if d.benutzer_id != jonas]}
    )
    assert pruefe_umschlaege(eigentuemer, ohne) == [
        f"Dem Benutzer {jonas} fehlt der Umschlag des DEK der neuesten Schlüsselversion."
    ]


def test_ohne_umschlag_fuer_das_passwort(instanz: Instanz, eigentuemer: Connection) -> None:
    jonas = lade_zweite_person_ein(instanz)
    eigentuemer.execute(
        text("DELETE FROM schluessel_umschlag WHERE benutzer_id = :id AND art = 'passwort'"),
        {"id": jonas},
    )
    kopf = _kopf(sichere(instanz))
    ohne = kopf.model_copy(
        update={
            "umschlaege": [
                u for u in kopf.umschlaege if (u.benutzer_id, u.art) != (jonas, "passwort")
            ]
        }
    )
    assert pruefe_umschlaege(eigentuemer, ohne) == [
        f"Der Benutzer {jonas} hat keinen Umschlag für sein Passwort."
    ]


def entferne(instanz: Instanz, benutzer_id: uuid.UUID) -> None:
    """Die Person entfernen wie der Verwalter in der Oberfläche (E-52)."""
    with instanz.sitzung() as session:
        entferne_benutzer(
            session,
            handelnder=session.get_one(Benutzer, instanz.benutzer_id),
            benutzer_id=benutzer_id,
            dek=instanz.dek,
            token="00" * 32,
            zeitpunkt=T0,
        )
        session.commit()


def aktiv(instanz: Instanz) -> list[str]:
    return [
        name
        for (name,) in instanz.zeilen(
            "SELECT anmeldename FROM benutzer WHERE deaktiviert_am IS NULL ORDER BY anmeldename"
        )
    ]


AUDIT = (
    "SELECT benutzer_id, zugang, entitaet_typ, entitaet_id FROM audit_log"
    " WHERE aktion = 'wiederherstellen' ORDER BY entitaet_typ DESC"
)


def _sicherung_vor_dem_entfernen(instanz: Instanz) -> tuple[uuid.UUID, Path]:
    jonas = lade_zweite_person_ein(instanz)
    datei = sichere(instanz)
    entferne(instanz, jonas)
    assert ZWEITE_PERSON not in aktiv(instanz)
    return jonas, datei


def test_rueckkehr_ohne_zustimmung_schaltet_nicht_um(instanz: Instanz) -> None:
    jonas, datei = _sicherung_vor_dem_entfernen(instanz)
    vorher = aktiv(instanz)
    with pytest.raises(RueckkehrAbgelehntError) as fehler:
        stelle_her(instanz, datei)
    assert fehler.value.zurueck == [Rueckkehr(benutzer_id=jonas, anmeldename=ZWEITE_PERSON)]
    assert aktiv(instanz) == vorher
    assert instanz.zeilen(AUDIT) == []


def test_rueckkehr_abgelehnt(instanz: Instanz) -> None:
    jonas, datei = _sicherung_vor_dem_entfernen(instanz)
    gefragt: list[list[Rueckkehr]] = []

    def nein(zurueck: list[Rueckkehr]) -> bool:
        gefragt.append(zurueck)
        return False

    with pytest.raises(RueckkehrAbgelehntError):
        stelle_her(instanz, datei, zustimmung=nein)
    assert gefragt == [[Rueckkehr(benutzer_id=jonas, anmeldename=ZWEITE_PERSON)]]
    assert ZWEITE_PERSON not in aktiv(instanz)


def test_rueckkehr_mit_zustimmung(instanz: Instanz) -> None:
    jonas, datei = _sicherung_vor_dem_entfernen(instanz)
    bericht = stelle_her(instanz, datei, zustimmung=lambda _: True)
    assert bericht.zurueck == [Rueckkehr(benutzer_id=jonas, anmeldename=ZWEITE_PERSON)]
    assert ZWEITE_PERSON in aktiv(instanz)
    # Ein Eintrag für den Haushalt, einer für die zurückgekehrte Person; gehandelt hat, wessen
    # Passwort die Sicherung geöffnet hat (E-55, E-56).
    assert instanz.zeilen(AUDIT) == [
        (instanz.benutzer_id, "wiederherstellung", "haushalt", instanz.haushalt_id),
        (instanz.benutzer_id, "wiederherstellung", "benutzer", jonas),
    ]
    with instanz.sitzung() as session:
        assert zurueckgekehrte(session, instanz.haushalt_id) == {jonas}


def test_ohne_rueckkehr_keine_frage(instanz: Instanz) -> None:
    jonas = lade_zweite_person_ein(instanz)
    datei = sichere(instanz)

    def nie(_: list[Rueckkehr]) -> bool:
        raise AssertionError

    bericht = stelle_her(instanz, datei, ZWEITES_PASSWORT, zustimmung=nie)
    assert bericht.zurueck == []
    # Geöffnet hat die zweite Person; sie steht als Handelnde im Audit-Log.
    assert instanz.zeilen(AUDIT) == [(jonas, "wiederherstellung", "haushalt", instanz.haushalt_id)]
    with instanz.sitzung() as session:
        assert zurueckgekehrte(session, instanz.haushalt_id) == set()


def test_probe_nennt_die_rueckkehr_ohne_frage(instanz: Instanz) -> None:
    jonas, datei = _sicherung_vor_dem_entfernen(instanz)

    def nie(_: list[Rueckkehr]) -> bool:
        raise AssertionError

    bericht = stelle_her(instanz, datei, zustimmung=nie, nur_pruefen=True)
    assert bericht.zurueck == [Rueckkehr(benutzer_id=jonas, anmeldename=ZWEITE_PERSON)]
    assert ZWEITE_PERSON not in aktiv(instanz)


@pytest.fixture
def befehlszeile(instanz: Instanz, monkeypatch: pytest.MonkeyPatch) -> Instanz:
    for variable, url in (
        ("FINANZMANAGER_MIGRATION_DATABASE_URL", instanz.datenbank.owner_url),
        ("FINANZMANAGER_ADMIN_DATABASE_URL", instanz.admin_url),
    ):
        monkeypatch.setenv(variable, url.render_as_string(hide_password=False))
    monkeypatch.setenv("FINANZMANAGER_DOKUMENTE", str(instanz.ablage))
    return instanz


def test_befehlszeile_fragt_nach(
    befehlszeile: Instanz, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    instanz = befehlszeile
    _, datei = _sicherung_vor_dem_entfernen(instanz)
    instanz.neu_verbinden()
    monkeypatch.setattr(sys, "stdin", io.StringIO(f"{PASSWORT}\nnein\n"))
    with pytest.raises(SystemExit, match="unverändert"):
        main(["wiederherstellen", str(datei)])
    ausgabe = capsys.readouterr().out
    assert "1 Person zurück, die inzwischen entfernt ist: jonas." in ausgabe
    assert "Trotzdem wiederherstellen?" in ausgabe
    instanz.neu_verbinden()
    assert ZWEITE_PERSON not in aktiv(instanz)

    monkeypatch.setattr(sys, "stdin", io.StringIO(f"{PASSWORT}\nJa\n"))
    assert main(["wiederherstellen", str(datei)]) == 0
    assert "erneut entfernen" in capsys.readouterr().out
    instanz.neu_verbinden()
    assert ZWEITE_PERSON in aktiv(instanz)


def test_befehlszeile_ohne_antwort_schaltet_nicht_um(
    befehlszeile: Instanz, monkeypatch: pytest.MonkeyPatch
) -> None:
    instanz = befehlszeile
    _, datei = _sicherung_vor_dem_entfernen(instanz)
    instanz.neu_verbinden()
    monkeypatch.setattr(sys, "stdin", io.StringIO(f"{PASSWORT}\n"))
    with pytest.raises(SystemExit, match="unverändert"):
        main(["wiederherstellen", str(datei)])
    instanz.neu_verbinden()
    assert ZWEITE_PERSON not in aktiv(instanz)


def test_befehlszeile_probe_nennt_nur_die_zahl(
    befehlszeile: Instanz, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    instanz = befehlszeile
    _, datei = _sicherung_vor_dem_entfernen(instanz)
    instanz.neu_verbinden()
    monkeypatch.setattr(sys, "stdin", io.StringIO(f"{PASSWORT}\n"))
    assert main(["wiederherstellen", "--nur-pruefen", str(datei)]) == 0
    ausgabe = capsys.readouterr().out
    assert "kämen 1 Person zurück" in ausgabe
    assert ZWEITE_PERSON not in ausgabe
