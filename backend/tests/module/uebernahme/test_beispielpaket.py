# SPDX-License-Identifier: AGPL-3.0-or-later
"""Das Beispielpaket aus ``docs/import`` als Probelauf und echt (Kap. 8, 12; E-63).

Der Probelauf schreibt nichts; der echte Lauf legt alles an, was das Paket nennt, mit dem
übernehmenden Benutzer als Eigentümer, verschlüsselten Texten (E-62) und Dokumenten wie beim
Hochladen (E-43). Ein zweiter Lauf legt nichts an und ändert nichts. Alle Werte sind erfunden.
"""

from datetime import date
from decimal import Decimal

from sqlalchemy import Engine, select, text
from sqlalchemy.orm import Session

from app.kern.dokumente import Ablage
from app.kern.sicherheit import person as person_von
from app.kern.sicherheit import schluesselbund
from app.module.liquiditaet.staende import staende
from app.module.verbindlichkeiten.akten import akten, lade_akte, lies_aktentexte
from app.module.verbindlichkeiten.db import Akte, Glaeubiger, Herkunft, Vertreter
from app.module.verbindlichkeiten.domain import Ereignistyp
from tests.kern.uebernahme.testmodul import Person, stand
from tests.module.uebernahme.pakete import beispielpaket, lauf, zahlen

ALLES = {
    "glaeubiger": (1, 1, 0, 0),
    "vertreter": (1, 1, 0, 0),
    "akten": (1, 1, 0, 0),
    "eintraege_am_glaeubiger": (1, 1, 0, 0),
    "liquiditaet": (1, 1, 0, 0),
}


def dateien(ablage: Ablage) -> list[str]:
    return sorted(p.name for p in ablage.verzeichnis.iterdir())


def zaehle(session: Session, person: Person) -> dict[str, int]:
    """Was die Ereignisliste der Akte nicht zeigt, gezählt im Haushalt der Person."""
    abfragen = {
        "schriftverkehr_akte": "SELECT count(*) FROM ereignis e JOIN akte a ON a.id = e.akte_id"
        " WHERE a.haushalt_id = :h AND e.typ = 'schriftverkehr'",
        "schriftverkehr_glaeubiger": "SELECT count(*) FROM ereignis e"
        " JOIN glaeubiger g ON g.id = e.glaeubiger_id"
        " WHERE g.haushalt_id = :h AND e.typ = 'schriftverkehr'",
        "belege": "SELECT count(*) FROM ereignis_beleg b JOIN dokument d ON d.id = b.dokument_id"
        " WHERE d.haushalt_id = :h",
        "dokumente_akte": "SELECT count(*) FROM akte_dokument x JOIN akte a ON a.id = x.akte_id"
        " WHERE a.haushalt_id = :h",
        "dokumente_glaeubiger": "SELECT count(*) FROM glaeubiger_dokument x"
        " JOIN glaeubiger g ON g.id = x.glaeubiger_id WHERE g.haushalt_id = :h",
        "wiedervorlagen": "SELECT count(*) FROM wiedervorlage w JOIN akte a ON a.id = w.akte_id"
        " WHERE a.haushalt_id = :h",
    }
    return {
        name: session.execute(text(sql), {"h": person.haushalt_id}).scalar_one()
        for name, sql in abfragen.items()
    }


def test_probelauf_schreibt_nichts(
    app: Engine, owner: Engine, person: Person, ablage: Ablage
) -> None:
    vorher = stand(owner)
    bericht = lauf(app, person, ablage, beispielpaket(), echt=False)
    assert not bericht.abgelehnt
    assert zahlen(bericht) == ALLES, bericht.zeilen()
    assert stand(owner) == vorher
    assert dateien(ablage) == []


def test_echter_lauf_uebernimmt_alles(
    app: Engine, owner: Engine, person: Person, ablage: Ablage
) -> None:
    bericht = lauf(app, person, ablage, beispielpaket())
    assert zahlen(bericht) == ALLES, bericht.zeilen()
    assert not bericht.gescheitert
    assert len(dateien(ablage)) == 2

    with Session(app) as session:
        wer = person_von(session, person.benutzer_id)
        bund = schluesselbund(session, person.haushalt_id, person.dek)
        (kopf,) = akten(session, haushalt_id=person.haushalt_id, person=wer)
        assert kopf.glaeubiger_name == "Muster Versand GmbH"
        assert kopf.eroeffnet_am == date(2021, 3, 1)
        assert [a.aktenzeichen for a in kopf.aktenzeichen] == ["AZ-0001"]
        akte = session.get_one(Akte, kopf.id)
        assert akte.eigentuemer_id == person.benutzer_id
        inhalt = lade_akte(session, haushalt_id=person.haushalt_id, akte_id=kopf.id)
        assert [b.kennung for b in inhalt.bestandteile] == ["hauptforderung"]
        assert [(z.datum, z.betrag) for z in inhalt.zahlungen] == [
            (date(2022, 4, 1), Decimal("200.00")),
            (date(2022, 6, 28), Decimal("300.00")),
        ]
        typen = [e.typ for e in inhalt.ereignisse]
        for typ in (
            Ereignistyp.VERTRETERWECHSEL,
            Ereignistyp.ZUSTELLUNG_VOLLSTRECKUNGSBESCHEID,
            Ereignistyp.VERGLEICH_ANGEBOTEN,
            Ereignistyp.VERGLEICH_VEREINBART,
            Ereignistyp.ERLASS,
        ):
            assert typ in typen
        assert zaehle(session, person) == {
            "schriftverkehr_akte": 1,
            "schriftverkehr_glaeubiger": 1,
            "belege": 2,
            "dokumente_akte": 1,
            "dokumente_glaeubiger": 1,
            "wiedervorlagen": 1,
        }
        texte = lies_aktentexte(session, haushalt_id=person.haushalt_id, akte_id=kopf.id, bund=bund)
        assert texte.rechtsgrund == "Bestellung vom 10.01.2021"
        (stand_,) = staende(session, person=wer, bund=bund)
        assert (stand_.werte.stichtag, stand_.werte.einmalsumme) == (
            date(2022, 5, 1),
            Decimal("300.00"),
        )
        assert (stand_.notiz, stand_.eigen) == ("Erfundener Wert.", True)

        # Texte liegen nur verschlüsselt in der Datenbank (E-62).
        roh = session.execute(
            text("SELECT rechtsgrund FROM akte WHERE id = :id"), {"id": kopf.id}
        ).scalar_one()
        assert b"Bestellung" not in bytes(roh)

        herkunft = session.execute(
            select(Herkunft.art, Herkunft.schluessel).where(
                Herkunft.haushalt_id == person.haushalt_id
            )
        ).all()
        assert sorted(herkunft) == [
            ("akte", "A-001"),
            ("glaeubiger", "G-001"),
            ("vertreter", "V-001"),
        ]
        assert session.scalars(
            select(Glaeubiger.angelegt_von).where(Glaeubiger.haushalt_id == person.haushalt_id)
        ).all() == [person.benutzer_id]
        assert session.scalars(
            select(Vertreter.name).where(Vertreter.haushalt_id == person.haushalt_id)
        ).all() == ["Muster Inkasso"]


def test_zweiter_lauf_legt_nichts_an_und_aendert_nichts(
    app: Engine, owner: Engine, person: Person, ablage: Ablage
) -> None:
    erster = lauf(app, person, ablage, beispielpaket())
    assert not erster.gescheitert, erster.zeilen()
    vorher = (stand(owner), dateien(ablage))
    zweiter = lauf(app, person, ablage, beispielpaket())
    assert (stand(owner), dateien(ablage)) == vorher
    assert zahlen(zweiter) == dict.fromkeys(ALLES, (1, 0, 1, 0))
