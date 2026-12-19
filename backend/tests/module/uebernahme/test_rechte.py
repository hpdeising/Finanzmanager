# SPDX-License-Identifier: AGPL-3.0-or-later
"""Eigentümer und Sichtbarkeit nach der Übernahme wie in der Oberfläche (Kap. 4.5, 11.1; E-63).

Erika übernimmt das Beispielpaket und wird Eigentümerin von allem. Jonas wohnt im selben
Haushalt: Im gemeinsamen Haushalt sieht er, was Erika übernommen hat, und derselbe Lauf
überspringt Gläubiger, Vertreter und Akte, legt aber seine eigenen Einträge am Gläubiger und
seinen eigenen Stand an. Im getrennten Haushalt sieht er nichts davon; seine Einheiten scheitern
an den schon vergebenen Herkunftsschlüsseln, statt Erikas Daten zu verwenden. Gläubiger ohne
Herkunftsschlüssel werden nie über den Namen zugeordnet. Alle Namen sind erfunden.
"""

import pytest
from sqlalchemy import Engine, func, select
from sqlalchemy.orm import Session

from app.kern.audit import handle_als
from app.kern.dokumente import Ablage
from app.kern.sicherheit import person as person_von
from app.kern.sicherheit import schluesselbund
from app.kern.sicherheit.einladung import GewaehlteBetriebsart
from app.module.liquiditaet.db import Liquiditaetsstand
from app.module.liquiditaet.staende import staende
from app.module.verbindlichkeiten.akten import akten, lege_glaeubiger_an
from app.module.verbindlichkeiten.db import (
    Akte,
    EreignisZeile,
    Glaeubiger,
    GlaeubigerDokument,
    Vertreter,
)
from app.module.verbindlichkeiten.uebernahme.einheiten import VERGEBEN
from tests.kern.uebernahme.testmodul import Person
from tests.module.uebernahme.pakete import (
    beispiel_json,
    beispielpaket,
    lauf,
    zahlen,
    zweite_person,
)


def eigentuemer(app: Engine, person: Person) -> dict[str, set[object]]:
    """Eigentümer und Anleger je Art im Haushalt der Person."""
    h = person.haushalt_id
    with Session(app) as session:
        return {
            "akte": set(session.scalars(select(Akte.eigentuemer_id).where(Akte.haushalt_id == h))),
            "glaeubiger": set(
                session.scalars(select(Glaeubiger.angelegt_von).where(Glaeubiger.haushalt_id == h))
            ),
            "vertreter": set(
                session.scalars(select(Vertreter.angelegt_von).where(Vertreter.haushalt_id == h))
            ),
            "schriftverkehr_am_glaeubiger": set(
                session.scalars(
                    select(EreignisZeile.eigentuemer_id)
                    .join(Glaeubiger, Glaeubiger.id == EreignisZeile.glaeubiger_id)
                    .where(Glaeubiger.haushalt_id == h)
                )
            ),
            "dokument_am_glaeubiger": set(
                session.scalars(
                    select(GlaeubigerDokument.eigentuemer_id)
                    .join(Glaeubiger, Glaeubiger.id == GlaeubigerDokument.glaeubiger_id)
                    .where(Glaeubiger.haushalt_id == h)
                )
            ),
            "stand": set(
                session.scalars(
                    select(Liquiditaetsstand.eigentuemer_id).where(
                        Liquiditaetsstand.haushalt_id == h
                    )
                )
            ),
        }


def sieht(app: Engine, wer: Person) -> tuple[int, int]:
    """Akten und Stände, die die Person in der Oberfläche sähe."""
    with Session(app) as session:
        p = person_von(session, wer.benutzer_id)
        bund = schluesselbund(session, wer.haushalt_id, wer.dek)
        return (
            len(akten(session, haushalt_id=wer.haushalt_id, person=p)),
            len(staende(session, person=p, bund=bund)),
        )


def test_einzel_eigentuemer_ist_wer_uebernimmt(app: Engine, person: Person, ablage: Ablage) -> None:
    bericht = lauf(app, person, ablage, beispielpaket())
    assert not bericht.gescheitert, bericht.zeilen()
    assert eigentuemer(app, person) == {
        art: {person.benutzer_id}
        for art in (
            "akte",
            "glaeubiger",
            "vertreter",
            "schriftverkehr_am_glaeubiger",
            "dokument_am_glaeubiger",
            "stand",
        )
    }
    assert sieht(app, person) == (2, 1)


def test_gemeinsamer_haushalt(app: Engine, person: Person, ablage: Ablage) -> None:
    erika = person
    jonas = zweite_person(app, erika, "haushalt_gemeinsam")
    assert not lauf(app, erika, ablage, beispielpaket()).gescheitert
    assert sieht(app, jonas) == (2, 1)

    bericht = lauf(app, jonas, ablage, beispielpaket())
    assert zahlen(bericht) == {
        "glaeubiger": (1, 0, 1, 0),
        "eintraege_am_glaeubiger": (1, 1, 0, 0),
        "liquiditaet": (1, 1, 0, 0),
        "vertreter": (1, 0, 1, 0),
        "akten": (2, 0, 2, 0),
    }
    beide = {erika.benutzer_id, jonas.benutzer_id}
    assert eigentuemer(app, erika) == {
        "akte": {erika.benutzer_id},
        "glaeubiger": {erika.benutzer_id},
        "vertreter": {erika.benutzer_id},
        "schriftverkehr_am_glaeubiger": beide,
        "dokument_am_glaeubiger": beide,
        "stand": beide,
    }
    assert sieht(app, jonas) == (2, 2)


@pytest.mark.parametrize("echt", [False, True])
def test_getrennter_haushalt(app: Engine, person: Person, ablage: Ablage, echt: bool) -> None:
    erika = person
    jonas = zweite_person(app, erika, "haushalt_getrennt")
    assert not lauf(app, erika, ablage, beispielpaket()).gescheitert
    assert sieht(app, jonas) == (0, 0)

    bericht = lauf(app, jonas, ablage, beispielpaket(), echt=echt)
    assert zahlen(bericht) == {
        "glaeubiger": (1, 0, 0, 1),
        "eintraege_am_glaeubiger": (1, 0, 0, 1),
        "liquiditaet": (1, 1, 0, 0),
        "vertreter": (1, 0, 0, 1),
        "akten": (2, 0, 0, 2),
    }
    gruende = {m.zeiger: m.grund for m in bericht.meldungen}
    assert gruende == {
        "/glaeubiger/0": VERGEBEN,
        "/vertreter/0": VERGEBEN,
        "/akten/0": VERGEBEN,
        "/akten/1": VERGEBEN,
        "/eintraege_am_glaeubiger/0": "/eintraege_am_glaeubiger/0/glaeubiger: Der Gläubiger ist"
        " gelöscht oder für diese Person nicht sichtbar.",
    }
    # Erikas Daten bleiben ihre; Jonas sieht weiter nur, was ihm gehört.
    besitz = eigentuemer(app, erika)
    assert besitz["akte"] == {erika.benutzer_id}
    assert besitz["stand"] == (
        {erika.benutzer_id, jonas.benutzer_id} if echt else {erika.benutzer_id}
    )
    assert sieht(app, jonas) == (0, 1 if echt else 0)


@pytest.mark.parametrize("betriebsart", ["haushalt_gemeinsam", "haushalt_getrennt"])
def test_jonas_uebernimmt_eigene_daten_unter_eigenen_schluesseln(
    app: Engine, person: Person, ablage: Ablage, betriebsart: GewaehlteBetriebsart
) -> None:
    """Andere Herkunftsschlüssel: Jonas bekommt eigene Gläubiger, Vertreter und Akten."""
    erika = person
    jonas = zweite_person(app, erika, betriebsart)
    assert not lauf(app, erika, ablage, beispielpaket()).gescheitert
    paket = beispiel_json()
    paket["glaeubiger"][0]["herkunft"] = "G-JONAS"
    paket["vertreter"][0]["herkunft"] = "V-JONAS"
    paket["akten"][0].update(herkunft="A-JONAS", glaeubiger="G-JONAS")
    paket["akten"][0]["aktenzeichen"][0]["vertreter"] = "V-JONAS"
    paket["akten"][0]["ereignisse"][0]["vertreter"] = "V-JONAS"
    paket["akten"][1].update(herkunft="A-JONAS-2", glaeubiger="G-JONAS")
    paket["eintraege_am_glaeubiger"][0]["glaeubiger"] = "G-JONAS"
    del paket["liquiditaet"]
    bericht = lauf(app, jonas, ablage, beispielpaket(paket))
    assert not bericht.gescheitert, bericht.zeilen()
    assert sieht(app, jonas)[0] == (4 if betriebsart == "haushalt_gemeinsam" else 2)
    assert eigentuemer(app, erika)["akte"] == {erika.benutzer_id, jonas.benutzer_id}


def test_gleichnamiger_glaeubiger_ohne_herkunft_wird_nicht_zugeordnet(
    app: Engine, person: Person, ablage: Ablage
) -> None:
    with Session(app) as session:
        handle_als(session, person.benutzer_id)
        lege_glaeubiger_an(
            session,
            haushalt_id=person.haushalt_id,
            angelegt_von=person.benutzer_id,
            name="Muster Versand GmbH",
        )
        session.commit()
    bericht = lauf(app, person, ablage, beispielpaket())
    assert zahlen(bericht)["glaeubiger"] == (1, 1, 0, 0)
    with Session(app) as session:
        anzahl = session.scalar(
            select(func.count())
            .select_from(Glaeubiger)
            .where(
                Glaeubiger.haushalt_id == person.haushalt_id,
                Glaeubiger.name == "Muster Versand GmbH",
            )
        )
    assert anzahl == 2
