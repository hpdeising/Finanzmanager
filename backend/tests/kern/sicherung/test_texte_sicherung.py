# SPDX-License-Identifier: AGPL-3.0-or-later
"""Stichprobe verschlüsselter Texte bei der Wiederherstellung (Fachkonzept 11.1, E-44, E-62).

Der Prüflauf öffnet neben den Dokumenten bis zu fünf zufällig gewählte Texte aus den Tabellen,
die Module beim Kern angemeldet haben; hier der gemerkte Absender, die Texte einer Akte und die
Notizen an Gläubiger und Vertreter. Dazu die freien Felder am Gläubiger aus der Zeit vor M9b
(Ergänzung B). Alle Daten sind erfunden.
"""

import uuid
from pathlib import Path

import pytest
from sqlalchemy import update

from app.kern.sicherheit import schluesselbund_des_benutzers
from app.kern.sicherheit.daten import verschluessele_daten
from app.kern.sicherung import PruefungFehlgeschlagenError, erstelle_sicherung
from app.kern.texte import trage_nach
from app.module.verbindlichkeiten.akten import (
    Aktentexte,
    Glaeubigerangaben,
    Vertreterangaben,
    aendere_glaeubiger,
    lege_akte_an,
    lege_glaeubiger_an,
    lege_vertreter_an,
    lies_aktentexte,
    lies_glaeubiger,
    lies_vertreter,
    schreibe_aktentexte,
)
from app.module.verbindlichkeiten.db import Absender, Akte, Glaeubiger
from app.module.verbindlichkeiten.domain import Vertreterart
from app.module.verbindlichkeiten.schreiben import Postanschrift, lies_absender, merke_absender
from tests.kern.sicherung.instanz import T0, Instanz, stelle_her

pytestmark = pytest.mark.usefixtures("pg_bin")

ERIKA = Postanschrift("Erika Beispiel", ("Testweg 1",), "12345", "Beispielstadt")
TEXTE = Aktentexte(rechtsgrund="Mietvertrag", notiz="erfundene Notiz", einschaetzung="offen")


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


def akte_mit_texten(instanz: Instanz) -> uuid.UUID:
    with instanz.sitzung() as session:
        glaeubiger_id = lege_glaeubiger_an(
            session, haushalt_id=instanz.haushalt_id, angelegt_von=instanz.benutzer_id, name="M"
        )
        akte_id = lege_akte_an(
            session,
            haushalt_id=instanz.haushalt_id,
            eigentuemer_id=instanz.benutzer_id,
            glaeubiger_id=glaeubiger_id,
        )
        schreibe_aktentexte(
            session,
            haushalt_id=instanz.haushalt_id,
            akte_id=akte_id,
            bund=schluesselbund_des_benutzers(session, instanz.benutzer_id, instanz.dek),
            texte=TEXTE,
        )
        session.commit()
    return akte_id


def aktentexte(instanz: Instanz, akte_id: uuid.UUID) -> Aktentexte:
    with instanz.sitzung() as session:
        return lies_aktentexte(
            session,
            haushalt_id=instanz.haushalt_id,
            akte_id=akte_id,
            bund=schluesselbund_des_benutzers(session, instanz.benutzer_id, instanz.dek),
        )


def test_texte_kommen_mit_zurueck(instanz: Instanz) -> None:
    merke(instanz)
    akte_id = akte_mit_texten(instanz)
    datei = sichere(instanz)
    stelle_her(instanz, datei)
    assert absender(instanz) == ERIKA
    assert aktentexte(instanz, akte_id) == TEXTE


def test_unlesbarer_text_einer_akte_haelt_die_wiederherstellung_an(instanz: Instanz) -> None:
    akte_id = akte_mit_texten(instanz)
    with instanz.sitzung() as session:
        session.execute(update(Akte).values(rechtsgrund=b"\x00" * 40))
        session.commit()
    datei = sichere(instanz)
    with pytest.raises(PruefungFehlgeschlagenError) as fehler:
        stelle_her(instanz, datei, nur_pruefen=True)
    befund = f"Der Text akte.rechtsgrund der Zeile {akte_id} lässt sich nicht entschlüsseln."
    assert befund in fehler.value.befunde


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


def glaeubiger(instanz: Instanz) -> uuid.UUID:
    with instanz.sitzung() as session:
        glaeubiger_id = lege_glaeubiger_an(
            session, haushalt_id=instanz.haushalt_id, angelegt_von=instanz.benutzer_id, name="M"
        )
        session.commit()
    return glaeubiger_id


def notiz(instanz: Instanz, glaeubiger_id: uuid.UUID) -> str | None:
    with instanz.sitzung() as session:
        daten = lies_glaeubiger(
            session,
            haushalt_id=instanz.haushalt_id,
            glaeubiger_id=glaeubiger_id,
            bund=schluesselbund_des_benutzers(session, instanz.benutzer_id, instanz.dek),
        )
        session.commit()
    return daten.angaben.notiz


def test_notiz_am_glaeubiger_kommt_mit_zurueck(instanz: Instanz) -> None:
    glaeubiger_id = glaeubiger(instanz)
    with instanz.sitzung() as session:
        aendere_glaeubiger(
            session,
            haushalt_id=instanz.haushalt_id,
            glaeubiger_id=glaeubiger_id,
            bund=schluesselbund_des_benutzers(session, instanz.benutzer_id, instanz.dek),
            angaben=Glaeubigerangaben(name="M", notiz="erfundene Notiz"),
        )
        session.commit()
    stelle_her(instanz, sichere(instanz))
    assert notiz(instanz, glaeubiger_id) == "erfundene Notiz"


def test_freie_felder_vor_der_ersten_anmeldung_gehen_nicht_verloren(instanz: Instanz) -> None:
    """Ergänzung B, Test b: Sicherung und Wiederherstellung zwischen Update und erster Anmeldung
    tragen die freien Felder im Klartext mit; erst der Zugang mit dem DEK überträgt sie."""
    glaeubiger_id = glaeubiger(instanz)
    with instanz.sitzung() as session:
        session.execute(
            update(Glaeubiger).values(vertreter="Muster Recht", kontakt="Herr Beispiel")
        )
        session.commit()
    stelle_her(instanz, sichere(instanz))
    with instanz.sitzung() as session:
        zeile = session.get_one(Glaeubiger, glaeubiger_id)
        assert (zeile.vertreter, zeile.kontakt, zeile.notiz) == (
            "Muster Recht",
            "Herr Beispiel",
            None,
        )
        trage_nach(
            session,
            instanz.haushalt_id,
            schluesselbund_des_benutzers(session, instanz.benutzer_id, instanz.dek),
        )
        session.commit()
    assert notiz(instanz, glaeubiger_id) == "Vertreter: Muster Recht\nKontakt: Herr Beispiel"
    with instanz.sitzung() as session:
        zeile = session.get_one(Glaeubiger, glaeubiger_id)
        assert (zeile.vertreter, zeile.kontakt) == (None, None)


def test_notiz_am_vertreter_kommt_mit_zurueck(instanz: Instanz) -> None:
    with instanz.sitzung() as session:
        vertreter_id = lege_vertreter_an(
            session,
            haushalt_id=instanz.haushalt_id,
            angelegt_von=instanz.benutzer_id,
            bund=schluesselbund_des_benutzers(session, instanz.benutzer_id, instanz.dek),
            angaben=Vertreterangaben(name="V", art=Vertreterart.INKASSO, notiz="erfundene Notiz"),
        )
        session.commit()
    stelle_her(instanz, sichere(instanz))
    with instanz.sitzung() as session:
        daten = lies_vertreter(
            session,
            haushalt_id=instanz.haushalt_id,
            vertreter_id=vertreter_id,
            bund=schluesselbund_des_benutzers(session, instanz.benutzer_id, instanz.dek),
        )
        session.commit()
    assert daten.angaben.notiz == "erfundene Notiz"
