# SPDX-License-Identifier: AGPL-3.0-or-later
"""Gemerkter Absender am Benutzer, mit dem DEK verschlüsselt (Fachkonzept Kap. 9, E-47).

Alle Namen und Anschriften sind erfunden.
"""

import os
import uuid

import pytest
from sqlalchemy import select, text, update
from sqlalchemy.orm import Session

from app.kern.haushalt import lege_haushalt_an
from app.kern.sicherheit import Benutzer, Schluesselbund, lege_benutzer_an
from app.kern.sicherheit.daten import entschluessele_daten, verschluessele_daten
from app.kern.texte import REGISTER as TEXTE
from app.kern.texte import verschluessele_neu
from app.module.verbindlichkeiten.db import Absender
from app.module.verbindlichkeiten.db.texte import ABSENDER
from app.module.verbindlichkeiten.schreiben import (
    Postanschrift,
    lies_absender,
    merke_absender,
    vergiss_absender,
)
from tests.anmeldung import GUENSTIG

DEK = bytes(range(32))
ERIKA = Postanschrift("Erika Beispiel", ("c/o Muster", "Testweg 1"), "12345", "Beispielstadt")


def benutzer(session: Session, anmeldename: str = "erika") -> uuid.UUID:
    haushalt_id = lege_haushalt_an(session, betriebsart="einzel", bundesland="SH").id
    return lege_benutzer_an(
        session,
        haushalt_id=haushalt_id,
        anmeldename=anmeldename,
        passwort="Kartoffelsalat-42",
        hasher=GUENSTIG,
    ).id


@pytest.fixture
def benutzer_id(session: Session) -> uuid.UUID:
    return benutzer(session)


def test_ohne_gemerkten_absender(session: Session, benutzer_id: uuid.UUID) -> None:
    assert lies_absender(session, benutzer_id=benutzer_id, dek=DEK) is None


def test_merken_und_lesen(session: Session, benutzer_id: uuid.UUID) -> None:
    merke_absender(session, benutzer_id=benutzer_id, dek=DEK, absender=ERIKA)
    assert lies_absender(session, benutzer_id=benutzer_id, dek=DEK) == ERIKA


def test_umlaute_und_leere_felder(session: Session, benutzer_id: uuid.UUID) -> None:
    anschrift = Postanschrift("Jürgen Öztürk-Weiß")
    merke_absender(session, benutzer_id=benutzer_id, dek=DEK, absender=anschrift)
    assert lies_absender(session, benutzer_id=benutzer_id, dek=DEK) == anschrift


def test_neu_merken_ersetzt(session: Session, benutzer_id: uuid.UUID) -> None:
    merke_absender(session, benutzer_id=benutzer_id, dek=DEK, absender=ERIKA)
    neu = Postanschrift("Erika Beispiel", ("Neuer Weg 2",), "54321", "Musterort")
    merke_absender(session, benutzer_id=benutzer_id, dek=DEK, absender=neu)
    assert lies_absender(session, benutzer_id=benutzer_id, dek=DEK) == neu
    assert len(session.scalars(select(Absender)).all()) == 1


def test_gespeichert_nur_verschluesselt(session: Session, benutzer_id: uuid.UUID) -> None:
    merke_absender(session, benutzer_id=benutzer_id, dek=DEK, absender=ERIKA)
    zeile = session.scalars(select(Absender)).one()
    assert b"Beispiel" not in zeile.inhalt
    assert b"Testweg" not in zeile.inhalt
    assert zeile.schluesselversion == 1


def test_vergessen(session: Session, benutzer_id: uuid.UUID) -> None:
    merke_absender(session, benutzer_id=benutzer_id, dek=DEK, absender=ERIKA)
    assert vergiss_absender(session, benutzer_id=benutzer_id) is True
    assert lies_absender(session, benutzer_id=benutzer_id, dek=DEK) is None
    assert vergiss_absender(session, benutzer_id=benutzer_id) is False


def test_jeder_benutzer_sieht_nur_seinen(session: Session, benutzer_id: uuid.UUID) -> None:
    anderer = benutzer(session, "max")
    merke_absender(session, benutzer_id=benutzer_id, dek=DEK, absender=ERIKA)
    assert lies_absender(session, benutzer_id=anderer, dek=DEK) is None


def test_mit_falschem_dek_unlesbar(session: Session, benutzer_id: uuid.UUID) -> None:
    merke_absender(session, benutzer_id=benutzer_id, dek=DEK, absender=ERIKA)
    assert lies_absender(session, benutzer_id=benutzer_id, dek=os.urandom(32)) is None


def test_in_fremde_zeile_kopiert_unlesbar(session: Session, benutzer_id: uuid.UUID) -> None:
    """Das Chiffrat ist an den Benutzer gebunden, auch bei gleichem DEK."""
    anderer = benutzer(session, "max")
    merke_absender(session, benutzer_id=benutzer_id, dek=DEK, absender=ERIKA)
    merke_absender(session, benutzer_id=anderer, dek=DEK, absender=Postanschrift("Max"))
    inhalt = session.scalars(select(Absender.inhalt).where(Absender.benutzer_id == benutzer_id))
    session.execute(
        update(Absender).where(Absender.benutzer_id == anderer).values(inhalt=inhalt.one())
    )
    assert lies_absender(session, benutzer_id=anderer, dek=DEK) is None


def test_unbekannte_schluesselversion(session: Session, benutzer_id: uuid.UUID) -> None:
    merke_absender(session, benutzer_id=benutzer_id, dek=DEK, absender=ERIKA)
    session.execute(text("UPDATE absender SET schluesselversion = 2"))
    assert lies_absender(session, benutzer_id=benutzer_id, dek=DEK) is None


# --- Verschlüsselte Texte im Kern (E-62) ----------------------------------------------------


def _merke_im_alten_format(session: Session, benutzer_id: uuid.UUID) -> bytes:
    """Ein Absender, wie ihn die Fassung vor E-62 gespeichert hat."""
    klartext = (
        '{"name":"Erika Beispiel","zeilen":["Testweg 1"],"plz":"12345","ort":"Beispielstadt"}'
    )
    inhalt = verschluessele_daten(
        DEK, f"verbindlichkeiten/absender/{benutzer_id}/1", klartext.encode()
    )
    session.add(Absender(benutzer_id=benutzer_id, inhalt=inhalt, schluesselversion=1))
    session.flush()
    return inhalt


def test_beim_kern_angemeldet() -> None:
    assert ABSENDER in TEXTE.tabellen()
    assert ABSENDER.name == "absender"
    assert ABSENDER.spalten == ("inhalt",)
    assert ABSENDER.zeile == "benutzer_id"


def test_zusatzdaten_nennen_tabelle_spalte_zeile_und_version(
    session: Session, benutzer_id: uuid.UUID
) -> None:
    merke_absender(session, benutzer_id=benutzer_id, dek=DEK, absender=ERIKA)
    inhalt = session.scalars(select(Absender.inhalt)).one()
    zweck = f"text/absender/inhalt/{benutzer_id}/1"
    assert entschluessele_daten(DEK, zweck, inhalt) is not None


def test_altes_format_bleibt_lesbar(session: Session, benutzer_id: uuid.UUID) -> None:
    _merke_im_alten_format(session, benutzer_id)
    assert lies_absender(session, benutzer_id=benutzer_id, dek=DEK) == Postanschrift(
        "Erika Beispiel", ("Testweg 1",), "12345", "Beispielstadt"
    )


def test_neu_merken_schreibt_das_neue_format(session: Session, benutzer_id: uuid.UUID) -> None:
    alt = _merke_im_alten_format(session, benutzer_id)
    merke_absender(session, benutzer_id=benutzer_id, dek=DEK, absender=ERIKA)
    session.expire_all()
    neu = session.scalars(select(Absender.inhalt)).one()
    assert neu != alt
    assert entschluessele_daten(DEK, f"text/absender/inhalt/{benutzer_id}/1", neu) is not None


def test_schluesselwechsel_schreibt_das_neue_format(
    session: Session, benutzer_id: uuid.UUID
) -> None:
    _merke_im_alten_format(session, benutzer_id)
    haushalt_id = session.get_one(Benutzer, benutzer_id).haushalt_id
    neuer_dek = os.urandom(32)
    bund = Schluesselbund(version=2, dek=neuer_dek, alte_version=1, alter_dek=DEK)
    verschluessele_neu(session, haushalt_id, bund, tabellen=[ABSENDER])
    session.expire_all()
    zeile = session.scalars(select(Absender)).one()
    assert zeile.schluesselversion == 2
    assert (
        entschluessele_daten(neuer_dek, f"text/absender/inhalt/{benutzer_id}/2", zeile.inhalt)
        is not None
    )
