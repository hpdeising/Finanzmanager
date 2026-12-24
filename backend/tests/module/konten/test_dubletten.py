# SPDX-License-Identifier: AGPL-3.0-or-later
"""Suche nach möglichen Dubletten beim Einlesen (Fachkonzept Kap. 8, E-68). Alles erfunden."""

import uuid
from collections import Counter
from datetime import date, timedelta
from decimal import Decimal

from hypothesis import given
from hypothesis import strategies as st

from app.module.konten.db import Umsatzstand
from app.module.konten.dubletten import (
    HOECHSTENS_TAGE,
    Bekannt,
    Glied,
    Schluessel,
    dublettenschluessel,
    finde_gleiche,
    steht_in_frueherem_import,
    ursprung,
)

MAERZ = date(2026, 3, 1)


def zeile(tag: int = 0, betrag: str = "-10.00", zweck: str = "Einkauf") -> Schluessel:
    return dublettenschluessel(MAERZ + timedelta(days=tag), Decimal(betrag), None, zweck)


def bekannt(
    schluessel: Schluessel,
    *,
    importiert: bool = False,
    gebucht: bool = True,
    ursprung: uuid.UUID | None = None,
    gegenueber: bool = False,
) -> Bekannt:
    eigene = uuid.uuid4()
    return Bekannt(eigene, ursprung or eigene, schluessel, gebucht, importiert, gegenueber)


def test_gleiche_zeilen_derselben_datei() -> None:
    """Die erste zählt, jede weitere gleicht ihr."""
    assert finde_gleiche([zeile(), zeile(), zeile(1), zeile()], []) == [None, 0, None, 0]


def test_ueberlappende_auszuege() -> None:
    """Zwei gleiche Umsätze des ersten Auszugs stehen zwei Zeilen des zweiten gegenüber; eine
    dritte gleiche Zeile ist neu und gleicht nur der ersten in der Datei."""
    eins, zwei = bekannt(zeile(), importiert=True), bekannt(zeile(), importiert=True)
    assert finde_gleiche([zeile(), zeile(), zeile()], [eins, zwei]) == [eins.id, zwei.id, 0]


def test_von_hand_erfasst_und_danach_eingelesen() -> None:
    """Gleicher Betrag, höchstens fünf Tage Abstand, der Text ist egal."""
    hand = bekannt(zeile(3, zweck="Miete März"))
    assert finde_gleiche([zeile(8, zweck="DAUERAUFTRAG")], [hand]) == [hand.id]
    assert finde_gleiche([zeile(9, zweck="DAUERAUFTRAG")], [hand]) == [None]
    assert finde_gleiche([zeile(3, "-10.01")], [hand]) == [None]
    assert finde_gleiche([zeile(3, "10.00")], [hand]) == [None]


def test_naechster_tag_zuerst() -> None:
    """Jeder Umsatz von Hand steht höchstens einer Zeile gegenüber, der nächstgelegenen."""
    hand = bekannt(zeile(4, zweck="Bargeld"))
    assert finde_gleiche([zeile(0), zeile(3), zeile(9)], [hand]) == [None, hand.id, None]


def test_umsatz_von_hand_mit_gegenstueck_bleibt_aussen_vor() -> None:
    hand = bekannt(zeile(1, zweck="Bargeld"), gegenueber=True)
    assert finde_gleiche([zeile(0)], [hand]) == [None]


def test_genauer_treffer_geht_vor() -> None:
    """Dieselbe Zeile aus einem früheren Auszug zählt mehr als ein Umsatz von Hand, und auch als
    bestätigte Dublette eines Umsatzes von Hand wird sie wiedererkannt."""
    hand = bekannt(zeile(1, zweck="Bargeld"), gegenueber=True)
    dublette = bekannt(zeile(), importiert=True, gebucht=False, ursprung=hand.id)
    anderer = bekannt(zeile(2, zweck="Bargeld"))
    assert finde_gleiche([zeile()], [anderer, hand, dublette]) == [dublette.id]


def test_ursprung() -> None:
    a, b, c, d = (uuid.uuid4() for _ in range(4))
    eins, zwei = uuid.uuid4(), uuid.uuid4()
    glieder = {
        a: Glied(Umsatzstand.GEBUCHT, None, eins),
        b: Glied(Umsatzstand.DUBLETTE, a, zwei),
        c: Glied(Umsatzstand.MOEGLICHE_DUBLETTE, b, uuid.uuid4()),
        d: Glied(Umsatzstand.DUBLETTE, None, zwei),
    }
    assert [ursprung(i, glieder) for i in (a, b, c, d)] == [a, a, a, None]
    assert steht_in_frueherem_import(c, glieder)
    # Über b ist entschieden, und a zählt.
    assert not any(steht_in_frueherem_import(i, glieder) for i in (a, b, d))
    glieder[a] = Glied(Umsatzstand.STORNIERT, None, eins)
    assert ursprung(c, glieder) is None
    assert not steht_in_frueherem_import(c, glieder)


def test_gemeinsam_nur_aus_einem_anderen_import() -> None:
    hand, erste, zweite, von_hand = (uuid.uuid4() for _ in range(4))
    lauf = uuid.uuid4()
    glieder = {
        hand: Glied(Umsatzstand.GEBUCHT, None, None),
        erste: Glied(Umsatzstand.GEBUCHT, None, lauf),
        zweite: Glied(Umsatzstand.MOEGLICHE_DUBLETTE, erste, lauf),
        von_hand: Glied(Umsatzstand.MOEGLICHE_DUBLETTE, hand, lauf),
    }
    assert not steht_in_frueherem_import(zweite, glieder)
    assert not steht_in_frueherem_import(von_hand, glieder)


schluessel = st.builds(
    zeile,
    st.integers(0, 12),
    st.sampled_from(["-10.00", "-20.00"]),
    st.sampled_from(["Einkauf", "Miete"]),
)


@given(
    st.lists(schluessel, max_size=12),
    st.lists(
        st.builds(bekannt, schluessel, importiert=st.booleans(), gegenueber=st.booleans()),
        max_size=12,
    ),
)
def test_jeder_umsatz_hoechstens_einmal(zeilen: list[Schluessel], bekannte: list[Bekannt]) -> None:
    ergebnis = finde_gleiche(zeilen, bekannte)
    nach_id = {b.id: b for b in bekannte}
    treffer = [nach_id[g] for g in ergebnis if isinstance(g, uuid.UUID)]
    assert all(n == 1 for n in Counter(b.ursprung for b in treffer).values())
    neu = 0
    for platz, gleicht in enumerate(ergebnis):
        tag, betrag = zeilen[platz][:2]
        if gleicht is None:
            neu += 1
            # Keine genaue Dublette zählt ungefragt.
            assert zeilen[platz] not in zeilen[:platz]
            assert zeilen[platz] not in [b.schluessel for b in bekannte]
        elif isinstance(gleicht, int):
            assert gleicht < platz
            assert zeilen[gleicht] == zeilen[platz]
        elif nach_id[gleicht].schluessel != zeilen[platz]:
            b = nach_id[gleicht]
            assert not b.importiert
            assert not b.gegenueber
            assert b.betrag == betrag
            assert abs((b.tag - tag).days) <= HOECHSTENS_TAGE
    assert neu <= len(set(zeilen))
