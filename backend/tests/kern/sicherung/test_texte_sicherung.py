# SPDX-License-Identifier: AGPL-3.0-or-later
"""Stichprobe verschlüsselter Texte bei der Wiederherstellung (Fachkonzept 11.1, E-44, E-62).

Der Prüflauf öffnet neben den Dokumenten bis zu fünf zufällig gewählte Texte aus den Tabellen,
die Module beim Kern angemeldet haben; hier der gemerkte Absender. Alle Daten sind erfunden.
"""

from pathlib import Path

import pytest
from sqlalchemy import update

from app.kern.sicherheit.daten import verschluessele_daten
from app.kern.sicherung import PruefungFehlgeschlagenError, erstelle_sicherung
from app.module.verbindlichkeiten.db import Absender
from app.module.verbindlichkeiten.schreiben import Postanschrift, lies_absender, merke_absender
from tests.kern.sicherung.instanz import T0, Instanz, stelle_her

pytestmark = pytest.mark.usefixtures("pg_bin")

ERIKA = Postanschrift("Erika Beispiel", ("Testweg 1",), "12345", "Beispielstadt")


def sichere(instanz: Instanz) -> Path:
    return erstelle_sicherung(
        owner_url=instanz.datenbank.owner_url,
        ablage=instanz.ablage,
        ziel=instanz.ziel,
        zeitpunkt=T0,
    ).pfad


def merke(instanz: Instanz) -> None:
    with instanz.sitzung() as session:
        merke_absender(session, benutzer_id=instanz.benutzer_id, dek=instanz.dek, absender=ERIKA)
        session.commit()


def absender(instanz: Instanz) -> Postanschrift | None:
    with instanz.sitzung() as session:
        return lies_absender(session, benutzer_id=instanz.benutzer_id, dek=instanz.dek)


def test_texte_kommen_mit_zurueck(instanz: Instanz) -> None:
    merke(instanz)
    datei = sichere(instanz)
    stelle_her(instanz, datei)
    assert absender(instanz) == ERIKA


def test_unlesbarer_text_haelt_die_wiederherstellung_an(instanz: Instanz) -> None:
    merke(instanz)
    with instanz.sitzung() as session:
        session.execute(update(Absender).values(inhalt=b"\x00" * 40))
        session.commit()
    datei = sichere(instanz)
    with pytest.raises(PruefungFehlgeschlagenError) as fehler:
        stelle_her(instanz, datei, nur_pruefen=True)
    befund = (
        f"Der Text absender.inhalt der Zeile {instanz.benutzer_id} lässt sich nicht entschlüsseln."
    )
    assert befund in fehler.value.befunde


def test_altbestand_vor_e62_besteht_die_stichprobe(instanz: Instanz) -> None:
    """Sicherungen aus der Zeit vor E-62 tragen den Absender im alten Format."""
    klartext = (
        '{"name":"Erika Beispiel","zeilen":["Testweg 1"],"plz":"12345","ort":"Beispielstadt"}'
    )
    alt = verschluessele_daten(
        instanz.dek, f"verbindlichkeiten/absender/{instanz.benutzer_id}/1", klartext.encode()
    )
    merke(instanz)
    with instanz.sitzung() as session:
        session.execute(update(Absender).values(inhalt=alt))
        session.commit()
    datei = sichere(instanz)
    stelle_her(instanz, datei)
    assert absender(instanz) == ERIKA
