# SPDX-License-Identifier: AGPL-3.0-or-later
"""Früheres Ende der Verjährung für eigene Forderungen (Fachkonzept Kap. 5.5, E-70).

Wo ein Prüfpunkt offen ist, zählt für den Gläubiger das früheste Ende aller zulässigen
Varianten. Land SH; Wochentage stehen an den Erwartungen, wo sie zählen.
"""

from datetime import date
from decimal import Decimal
from itertools import product

import pytest
from hypothesis import given
from hypothesis import strategies as st

from app.kern.stammdaten import lade_basiszinsreihe, lade_feiertagskalender
from app.rechenwerk import (
    Aktenparameter,
    Bestandteil,
    Bestandteilart,
    Ereignis,
    Ereignistyp,
    Zahlung,
    Zinsregel,
    Zinsregeltyp,
)
from app.rechenwerk.berechnung import berechne
from app.rechenwerk.verjaehrung import (
    FruehesteVerjaehrung,
    NeubeginnUmfang,
    Neubeginnwahl,
    Pruefpunkte,
    Ruecklastschriftwahl,
    Verjaehrungseinstellungen,
    Werktagswahl,
    frueheste_verjaehrung,
    verjaehrung_berechnen,
)

T = date
D = Decimal
E = Ereignistyp
KALENDER = lade_feiertagskalender()
REIHE = lade_basiszinsreihe()
FAELLIG = T(2022, 3, 1)
STICHTAG = T(2026, 1, 15)


def teil(
    kennung: str = "hauptforderung",
    art: Bestandteilart = Bestandteilart.HAUPTFORDERUNG,
    betrag: str = "1000.00",
    regeln: tuple[Zinsregel, ...] = (),
    entstanden_am: date = FAELLIG,
) -> Bestandteil:
    return Bestandteil(kennung, art, D(betrag), regeln, entstanden_am, faellig_am=entstanden_am)


def zahlung(tag: date, betrag: str = "50.00", *, zurueck: bool = False) -> Ereignis:
    return Ereignis(E.ZAHLUNG, tag, betrag=None, zurueckgegeben=zurueck)


def rechne(
    bestandteile: list[Bestandteil],
    zahlungen: list[tuple[date, str]],
    *ereignisse: Ereignis,
    punkte: Pruefpunkte | None = None,
    stichtag: date = STICHTAG,
) -> dict[str, FruehesteVerjaehrung]:
    ergebnis = berechne(
        Aktenparameter(), bestandteile, [Zahlung(t, D(b)) for t, b in zahlungen], stichtag, REIHE
    )
    alle = [*(zahlung(t, b) for t, b in zahlungen), *ereignisse]
    werte, _ = frueheste_verjaehrung(
        bestandteile,
        alle,
        stichtag,
        KALENDER,
        "SH",
        punkte or Pruefpunkte(),
        abschnitte=ergebnis.abschnitte,
        anrechnungen=ergebnis.anrechnungen,
    )
    return {w.eintrag.gegenstand: w for w in werte}


def test_ohne_ereignisse_gilt_die_regelmaessige_frist() -> None:
    """Fällig 2022, Beginn 01.01.2023, Ende 31.12.2025 (Mittwoch): kein Prüfpunkt berührt."""
    wert = rechne([teil()], [])["hauptforderung"]
    assert wert.eintrag.ende == T(2025, 12, 31)
    assert wert.gruende == ()


def test_ende_am_feiertag_verschiebt_sich_im_zweifel_nicht() -> None:
    """Fällig 2020, Ende 31.12.2023 (Sonntag). Mit § 193 BGB wäre es Dienstag, der 02.01.2024."""
    frueh = rechne([teil(entstanden_am=T(2020, 5, 4))], [])["hauptforderung"]
    assert frueh.eintrag.ende == T(2023, 12, 31)
    assert len(frueh.gruende) == 1
    assert "nächsten Werktag" in frueh.gruende[0]
    fest = rechne(
        [teil(entstanden_am=T(2020, 5, 4))], [], punkte=Pruefpunkte(p01=Werktagswahl.VERSCHIEBEN)
    )["hauptforderung"]
    assert fest.eintrag.ende == T(2024, 1, 2)
    assert fest.gruende == ()


def test_teilzahlung_wirkt_im_zweifel_nur_wo_sie_angerechnet_ist() -> None:
    """Die Zahlung am 14.02.2024 geht nach § 367 Abs. 1 BGB ganz auf die Kosten: Sie beginnen
    neu (Ende 14.02.2027), die Hauptforderung im Zweifel nicht (Ende 31.12.2025)."""
    teile = [teil(), teil("mahnkosten", Bestandteilart.KOSTEN_VORGERICHTLICH, "80.00")]
    werte = rechne(teile, [(T(2024, 2, 14), "50.00")])
    assert werte["mahnkosten"].eintrag.ende == T(2027, 2, 14)
    assert werte["hauptforderung"].eintrag.ende == T(2025, 12, 31)
    assert any("angerechnet" in g for g in werte["hauptforderung"].gruende)
    alle = rechne(teile, [(T(2024, 2, 14), "50.00")], punkte=Pruefpunkte(p02=Neubeginnwahl.ALLE))
    assert alle["hauptforderung"].eintrag.ende == T(2027, 2, 14)


def test_zurueckgegebene_zahlung_zaehlt_im_zweifel_nicht() -> None:
    zurueck = zahlung(T(2024, 2, 14), zurueck=True)
    punkte = Pruefpunkte(p02=Neubeginnwahl.ALLE)
    wert = rechne([teil()], [], zurueck, punkte=punkte)["hauptforderung"]
    assert wert.eintrag.ende == T(2025, 12, 31)
    assert any("zurückgegebene Zahlung" in g for g in wert.gruende)
    fest = rechne(
        [teil()],
        [],
        zurueck,
        punkte=Pruefpunkte(p02=Neubeginnwahl.ALLE, p17=Ruecklastschriftwahl.NEUBEGINN),
    )["hauptforderung"]
    assert fest.eintrag.ende == T(2027, 2, 14)


def test_wirken_zwei_pruefpunkte_nur_gemeinsam_nennt_der_grund_beide() -> None:
    """Eine zurückgegebene Zahlung ist auf nichts angerechnet: Das spätere Ende gäbe es nur,
    wenn beide Prüfpunkte anders entschieden wären."""
    wert = rechne([teil()], [], zahlung(T(2024, 2, 14), zurueck=True))["hauptforderung"]
    assert wert.eintrag.ende == T(2025, 12, 31)
    assert len(wert.gruende) == 2


def test_neubeginn_vor_fristbeginn_zaehlt_als_ungeklaerte_variante() -> None:
    """Zahlung am 14.09.2022, die regelmäßige Frist beginnt erst am 01.01.2023: Drei Jahre ab
    der Zahlung enden am 14.09.2025, vor dem 31.12.2025."""
    wert = rechne([teil()], [(T(2022, 9, 14), "50.00")])["hauptforderung"]
    assert wert.eintrag.ende == T(2025, 9, 14)
    assert wert.eintrag.neubeginn == T(2022, 9, 14)
    assert any(g.startswith("Ungeklärt") for g in wert.gruende)


def test_vor_der_entstehung_beginnt_nichts_neu() -> None:
    """Ein Anerkenntnis vor der Entstehung ergibt keine Variante: Es gab noch keinen Anspruch."""
    wert = rechne([teil()], [], Ereignis(E.ANERKENNTNIS, T(2022, 2, 1)))["hauptforderung"]
    assert wert.eintrag.ende == T(2025, 12, 31)
    assert wert.gruende == ()


def test_zinsjahre_beginnen_nicht_vor_ihrer_entstehung_neu() -> None:
    """Zinsen 2025 sind bei der Zahlung 2022 noch nicht entstanden: Ende 31.12.2028."""
    regel = Zinsregel(Zinsregeltyp.FEST, T(2022, 4, 1), satz=D("4"))
    werte = rechne([teil(regeln=(regel,))], [(T(2022, 9, 14), "50.00")])
    assert werte["hauptforderung: Zinsen 2025"].eintrag.ende == T(2028, 12, 31)


def test_titel_kennt_keinen_neubeginn_vor_seiner_rechtskraft() -> None:
    """Die ungeklärte Variante gibt es nur für die regelmäßige Frist, nicht für die 30 Jahre."""
    wert = rechne([teil()], [(T(2022, 9, 14), "50.00")], Ereignis(E.RECHTSKRAFT, T(2023, 6, 1)))[
        "hauptforderung"
    ]
    assert wert.eintrag.ende == T(2053, 6, 1)


def test_fehlende_faelligkeit_bleibt_offen() -> None:
    ohne = Bestandteil("hauptforderung", Bestandteilart.HAUPTFORDERUNG, D("10"), (), FAELLIG)
    wert = rechne([ohne], [])["hauptforderung"]
    assert wert.eintrag.ende is None
    assert wert.eintrag.fehlt is not None


def test_ende_nach_dem_feiertagskalender_braucht_keine_verschiebung() -> None:
    """30 Jahre ab 2055 liegen hinter dem Kalender. Ohne Verschiebung braucht es ihn nicht; die
    Werktagsregel kann das Ende nur nach hinten schieben."""
    wert = rechne(
        [teil()], [], Ereignis(E.ERRICHTUNG_TITEL, T(2055, 6, 1)), stichtag=T(2056, 1, 1)
    )["hauptforderung"]
    assert wert.eintrag.ende == T(2085, 6, 1)


@pytest.mark.parametrize("vor_beginn", [False, True])
def test_neubeginn_vor_beginn_ist_ohne_wahl_aus(vor_beginn: bool) -> None:
    """Das Modul Verbindlichkeiten rechnet unverändert ohne diese Variante."""
    ergebnis = verjaehrung_berechnen(
        [teil()],
        [zahlung(T(2022, 9, 14))],
        STICHTAG,
        KALENDER,
        "SH",
        einstellungen=Verjaehrungseinstellungen(neubeginn_vor_beginn=vor_beginn),
    )
    erwartet = T(2025, 9, 15) if vor_beginn else T(2025, 12, 31)  # 14.09.2025 ist ein Sonntag
    assert ergebnis.eintraege[0].ende == erwartet
    assert Verjaehrungseinstellungen().neubeginn_vor_beginn is False


TAGE = st.dates(T(2022, 3, 1), T(2025, 12, 31))


@given(
    zahlungen=st.lists(st.tuples(TAGE, st.booleans()), max_size=4),
    anerkannt=st.lists(TAGE, max_size=2),
)
def test_kein_ende_einer_zulaessigen_variante_liegt_frueher(
    zahlungen: list[tuple[date, bool]], anerkannt: list[date]
) -> None:
    teile = [
        teil(regeln=(Zinsregel(Zinsregeltyp.FEST, T(2022, 4, 1), satz=D("4")),)),
        teil("mahnkosten", Bestandteilart.KOSTEN_VORGERICHTLICH, "80.00"),
    ]
    ereignisse = [
        *(zahlung(t, zurueck=z) for t, z in zahlungen),
        *(Ereignis(E.ANERKENNTNIS, t) for t in anerkannt),
    ]
    gezahlt = [Zahlung(t, D("50.00")) for t, z in zahlungen if not z]
    ergebnis = berechne(Aktenparameter(), teile, gezahlt, STICHTAG, REIHE)
    werte, _ = frueheste_verjaehrung(
        teile,
        ereignisse,
        STICHTAG,
        KALENDER,
        "SH",
        Pruefpunkte(),
        abschnitte=ergebnis.abschnitte,
        anrechnungen=ergebnis.anrechnungen,
    )
    enden: dict[str, set[date]] = {w.eintrag.gegenstand: set() for w in werte}
    for p01, p02, p17, vor in product((True, False), NeubeginnUmfang, (True, False), (True, False)):
        variante = verjaehrung_berechnen(
            teile,
            ereignisse,
            STICHTAG,
            KALENDER,
            "SH",
            einstellungen=Verjaehrungseinstellungen(
                p01_193_bgb=p01,
                p17_ruecklastschrift_neubeginn=p17,
                p02_neubeginn=p02,
                neubeginn_vor_beginn=vor,
            ),
            abschnitte=ergebnis.abschnitte,
            anrechnungen=ergebnis.anrechnungen,
        )
        for e in variante.eintraege:
            assert e.ende is not None
            enden[e.gegenstand].add(e.ende)
    for w in werte:
        assert w.eintrag.ende == min(enden[w.eintrag.gegenstand])
        assert bool(w.gruende) == (len(enden[w.eintrag.gegenstand]) > 1)
