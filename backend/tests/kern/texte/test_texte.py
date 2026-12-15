# SPDX-License-Identifier: AGPL-3.0-or-later
"""Verschlüsselte Texte: Zusatzdaten, Lesen, Schlüsselwechsel, Stichprobe (Fachkonzept 11.1,
E-44, E-52, E-62).

Gegen eine Probetabelle in der Testdatenbank (``probe.py``); jeder Test rollt zurück. Alle Texte
sind erfunden.
"""

import logging
import os
import uuid

import pytest
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.kern.sicherheit import Schluesselbund
from app.kern.sicherheit.daten import verschluessele_daten
from app.kern.texte import (
    NICHT_LESBAR,
    STICHPROBE,
    lies_text,
    oeffne_text,
    offene_texte,
    stichprobe,
    verschluessele_neu,
    verschluessele_text,
)
from tests.kern.texte.probe import ALT, PROBE, Probe, lege_tabelle_an, lege_zeile_an

DEK = bytes(range(32))
NEUER_DEK = bytes(range(32, 64))
HAUSHALT = uuid.UUID(int=1)
ANDERER_HAUSHALT = uuid.UUID(int=2)
WECHSEL = Schluesselbund(version=2, dek=NEUER_DEK, alte_version=1, alter_dek=DEK)


@pytest.fixture
def tabelle(owner_session: Session) -> Session:
    lege_tabelle_an(owner_session)
    return owner_session


def zeile(session: Session, zeile_id: uuid.UUID) -> Probe:
    session.expire_all()
    return session.get_one(Probe, zeile_id)


# --- Zusatzdaten ---------------------------------------------------------------------------


def test_hin_und_zurueck() -> None:
    zeile_id = uuid.uuid4()
    inhalt = verschluessele_text(DEK, PROBE, "notiz", zeile_id, 1, "Vergleich über 60 % möglich")
    assert oeffne_text(DEK, PROBE, "notiz", zeile_id, 1, inhalt) == "Vergleich über 60 % möglich"
    assert b"Vergleich" not in inhalt


def test_leerer_text_bleibt_ein_text() -> None:
    zeile_id = uuid.uuid4()
    inhalt = verschluessele_text(DEK, PROBE, "notiz", zeile_id, 1, "")
    assert oeffne_text(DEK, PROBE, "notiz", zeile_id, 1, inhalt) == ""


@pytest.mark.parametrize(
    ("dek", "spalte", "andere_zeile", "version"),
    [
        (os.urandom(32), "notiz", False, 1),
        (DEK, "einschaetzung", False, 1),
        (DEK, "notiz", True, 1),
        (DEK, "notiz", False, 2),
    ],
    ids=["anderer DEK", "andere Spalte", "andere Zeile", "andere Version"],
)
def test_zusatzdaten_binden_den_text(
    dek: bytes, spalte: str, andere_zeile: bool, version: int
) -> None:
    zeile_id = uuid.uuid4()
    inhalt = verschluessele_text(DEK, PROBE, "notiz", zeile_id, 1, "Ratenzahlung angeboten")
    ziel = uuid.uuid4() if andere_zeile else zeile_id
    assert oeffne_text(dek, PROBE, spalte, ziel, version, inhalt) is None


def test_beschaedigt_oder_zu_kurz() -> None:
    zeile_id = uuid.uuid4()
    inhalt = bytearray(verschluessele_text(DEK, PROBE, "notiz", zeile_id, 1, "Notiz"))
    inhalt[-1] ^= 1
    assert oeffne_text(DEK, PROBE, "notiz", zeile_id, 1, bytes(inhalt)) is None
    assert oeffne_text(DEK, PROBE, "notiz", zeile_id, 1, b"kurz") is None


def test_kein_gueltiges_utf8_ist_nicht_lesbar() -> None:
    zeile_id = uuid.uuid4()
    inhalt = verschluessele_daten(DEK, f"text/probe_text/notiz/{zeile_id}/1", b"\xff\xfe")
    assert oeffne_text(DEK, PROBE, "notiz", zeile_id, 1, inhalt) is None


def test_nur_angemeldete_spalten() -> None:
    with pytest.raises(ValueError, match="nicht als verschlüsselter Text angemeldet"):
        verschluessele_text(DEK, PROBE, "haushalt_id", uuid.uuid4(), 1, "x")
    with pytest.raises(ValueError, match="nicht als verschlüsselter Text angemeldet"):
        oeffne_text(DEK, PROBE, "haushalt_id", uuid.uuid4(), 1, b"x" * 40)


def test_altes_format_nur_wo_angemeldet() -> None:
    zeile_id = uuid.uuid4()
    inhalt = verschluessele_daten(DEK, f"test/probe/{zeile_id}/1", b"aus der Zeit davor")
    assert oeffne_text(DEK, ALT, "notiz", zeile_id, 1, inhalt) == "aus der Zeit davor"
    assert oeffne_text(DEK, PROBE, "notiz", zeile_id, 1, inhalt) is None
    assert oeffne_text(DEK, ALT, "notiz", uuid.uuid4(), 1, inhalt) is None


# --- Lesen mit dem Schlüsselbund ------------------------------------------------------------


def test_lesen_mit_dem_schluesselbund() -> None:
    zeile_id = uuid.uuid4()
    bund = Schluesselbund(version=1, dek=DEK)
    inhalt = verschluessele_text(DEK, PROBE, "notiz", zeile_id, 1, "Notiz")
    assert lies_text(bund, PROBE, "notiz", zeile_id, 1, inhalt) == "Notiz"
    assert lies_text(bund, PROBE, "notiz", zeile_id, 1, None) is None


def test_nicht_lesbar_statt_abbruch() -> None:
    zeile_id = uuid.uuid4()
    inhalt = verschluessele_text(DEK, PROBE, "notiz", zeile_id, 1, "Notiz")
    fremd = Schluesselbund(version=1, dek=os.urandom(32))
    assert lies_text(fremd, PROBE, "notiz", zeile_id, 1, inhalt) is NICHT_LESBAR
    unbekannte_version = Schluesselbund(version=3, dek=DEK)
    assert lies_text(unbekannte_version, PROBE, "notiz", zeile_id, 1, inhalt) is NICHT_LESBAR


def test_waehrend_des_wechsels_lesen_beide_versionen() -> None:
    zeile_id = uuid.uuid4()
    alt = verschluessele_text(DEK, PROBE, "notiz", zeile_id, 1, "alt")
    neu = verschluessele_text(NEUER_DEK, PROBE, "notiz", zeile_id, 2, "neu")
    assert lies_text(WECHSEL, PROBE, "notiz", zeile_id, 1, alt) == "alt"
    assert lies_text(WECHSEL, PROBE, "notiz", zeile_id, 2, neu) == "neu"


# --- Schlüsselwechsel -----------------------------------------------------------------------


def test_wechsel_verschluesselt_alle_texte_des_haushalts_neu(tabelle: Session) -> None:
    beide = lege_zeile_an(tabelle, DEK, haushalt_id=HAUSHALT, einschaetzung="aussichtsreich")
    ohne_text = lege_zeile_an(tabelle, DEK, haushalt_id=HAUSHALT, notiz=None)
    fremd = lege_zeile_an(tabelle, DEK, haushalt_id=ANDERER_HAUSHALT)
    assert offene_texte(tabelle, HAUSHALT, 1, [PROBE]) == 2

    verschluessele_neu(tabelle, HAUSHALT, WECHSEL, tabellen=[PROBE])

    assert offene_texte(tabelle, HAUSHALT, 1, [PROBE]) == 0
    neu = zeile(tabelle, beide)
    assert neu.schluesselversion == 2
    assert neu.notiz is not None
    assert neu.einschaetzung is not None
    assert oeffne_text(NEUER_DEK, PROBE, "notiz", beide, 2, neu.notiz) == "Ratenzahlung angeboten"
    assert oeffne_text(NEUER_DEK, PROBE, "einschaetzung", beide, 2, neu.einschaetzung) == (
        "aussichtsreich"
    )
    leer = zeile(tabelle, ohne_text)
    assert (leer.schluesselversion, leer.notiz, leer.einschaetzung) == (2, None, None)
    assert zeile(tabelle, fremd).schluesselversion == 1


def test_wechsel_in_abschnitten_und_wiederholbar(tabelle: Session) -> None:
    for _ in range(5):
        lege_zeile_an(tabelle, DEK, haushalt_id=HAUSHALT)
    verschluessele_neu(tabelle, HAUSHALT, WECHSEL, anzahl=2, tabellen=[PROBE])
    assert offene_texte(tabelle, HAUSHALT, 1, [PROBE]) == 3
    verschluessele_neu(tabelle, HAUSHALT, WECHSEL, anzahl=2, tabellen=[PROBE])
    verschluessele_neu(tabelle, HAUSHALT, WECHSEL, anzahl=2, tabellen=[PROBE])
    assert offene_texte(tabelle, HAUSHALT, 1, [PROBE]) == 0
    vorher = [(z.id, z.notiz) for z in tabelle.scalars(select(Probe).order_by(Probe.id))]
    verschluessele_neu(tabelle, HAUSHALT, WECHSEL, anzahl=2, tabellen=[PROBE])
    tabelle.expire_all()
    assert [(z.id, z.notiz) for z in tabelle.scalars(select(Probe).order_by(Probe.id))] == vorher


def test_ohne_wechsel_aendert_sich_nichts(tabelle: Session) -> None:
    zeile_id = lege_zeile_an(tabelle, DEK, haushalt_id=HAUSHALT)
    verschluessele_neu(tabelle, HAUSHALT, Schluesselbund(version=1, dek=DEK), tabellen=[PROBE])
    assert zeile(tabelle, zeile_id).schluesselversion == 1


def test_unlesbarer_text_haelt_den_wechsel_nicht_auf(
    tabelle: Session, caplog: pytest.LogCaptureFixture
) -> None:
    zeile_id = lege_zeile_an(tabelle, DEK, haushalt_id=HAUSHALT, einschaetzung="fraglich")
    kaputt = b"\x00" * 40
    tabelle.execute(update(Probe).where(Probe.id == zeile_id).values(notiz=kaputt))
    with caplog.at_level(logging.WARNING):
        verschluessele_neu(tabelle, HAUSHALT, WECHSEL, tabellen=[PROBE])
    neu = zeile(tabelle, zeile_id)
    assert neu.schluesselversion == 2
    assert neu.notiz == kaputt
    assert neu.einschaetzung is not None
    assert lies_text(WECHSEL, PROBE, "notiz", zeile_id, 2, neu.notiz) is NICHT_LESBAR
    assert lies_text(WECHSEL, PROBE, "einschaetzung", zeile_id, 2, neu.einschaetzung) == (
        "fraglich"
    )
    assert offene_texte(tabelle, HAUSHALT, 1, [PROBE]) == 0
    # Das Protokoll nennt Tabelle, Spalte und Zeile, keinen Text.
    assert str(zeile_id) in caplog.text
    assert "fraglich" not in caplog.text


def test_wechsel_schreibt_altes_format_neu(tabelle: Session) -> None:
    zeile_id = uuid.uuid4()
    tabelle.add(
        Probe(
            id=zeile_id,
            haushalt_id=HAUSHALT,
            notiz=verschluessele_daten(DEK, f"test/probe/{zeile_id}/1", "von früher".encode()),
            schluesselversion=1,
        )
    )
    tabelle.flush()
    verschluessele_neu(tabelle, HAUSHALT, WECHSEL, tabellen=[ALT])
    neu = zeile(tabelle, zeile_id)
    assert neu.notiz is not None
    assert oeffne_text(NEUER_DEK, PROBE, "notiz", zeile_id, 2, neu.notiz) == "von früher"


# --- Stichprobe der Wiederherstellung -------------------------------------------------------


def test_stichprobe_ohne_befund(tabelle: Session) -> None:
    lege_zeile_an(tabelle, DEK, haushalt_id=HAUSHALT, einschaetzung="aussichtsreich")
    lege_zeile_an(tabelle, NEUER_DEK, haushalt_id=HAUSHALT, version=2)
    schluessel = {1: DEK, 2: NEUER_DEK}
    befunde = stichprobe(tabelle.connection(), HAUSHALT, lambda v: schluessel[v], tabellen=[PROBE])
    assert befunde == []


def test_stichprobe_findet_unlesbaren_text(tabelle: Session) -> None:
    gut = lege_zeile_an(tabelle, DEK, haushalt_id=HAUSHALT, notiz="Hallo Inkasso")
    schlecht = lege_zeile_an(tabelle, DEK, haushalt_id=HAUSHALT, notiz="Geheime Notiz")
    tabelle.execute(update(Probe).where(Probe.id == schlecht).values(notiz=b"\x00" * 40))
    befunde = stichprobe(tabelle.connection(), HAUSHALT, lambda _v: DEK, tabellen=[PROBE])
    assert befunde == [
        f"Der Text probe_text.notiz der Zeile {schlecht} lässt sich nicht entschlüsseln."
    ]
    assert str(gut) not in befunde[0]


def test_stichprobe_zieht_hoechstens_fuenf(tabelle: Session) -> None:
    for _ in range(STICHPROBE + 3):
        lege_zeile_an(tabelle, DEK, haushalt_id=HAUSHALT)
    befunde = stichprobe(
        tabelle.connection(), HAUSHALT, lambda _v: os.urandom(32), tabellen=[PROBE]
    )
    assert STICHPROBE == 5
    assert len(befunde) == STICHPROBE


def test_stichprobe_nur_im_haushalt(tabelle: Session) -> None:
    lege_zeile_an(tabelle, os.urandom(32), haushalt_id=ANDERER_HAUSHALT)
    assert stichprobe(tabelle.connection(), HAUSHALT, lambda _v: DEK, tabellen=[PROBE]) == []
