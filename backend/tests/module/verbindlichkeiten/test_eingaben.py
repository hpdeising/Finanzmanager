# SPDX-License-Identifier: AGPL-3.0-or-later
"""Tests der Eingaben für Zinsen und Anrechnung (Fachkonzept Kap. 4.5, 5.1 bis 5.3)."""

import uuid
from collections.abc import Callable
from datetime import date
from decimal import Decimal

import pytest

from app.module.verbindlichkeiten.domain import (
    TITEL_EREIGNISSE,
    Aktenparameter,
    Anrechnungsregel,
    Bestandteil,
    Bestandteilart,
    EingabeUngueltigError,
    Ereignis,
    Ereignistyp,
    Gruppe,
    Zahlung,
    Zinsregel,
    Zinsregeltyp,
    vertreter_am,
)

T = date
EINS = Decimal("1.00")


@pytest.mark.parametrize(
    ("art", "gruppe"),
    [
        (Bestandteilart.HAUPTFORDERUNG, Gruppe.HAUPTFORDERUNG),
        (Bestandteilart.ZINSEN, Gruppe.ZINSEN),
        (Bestandteilart.KOSTEN_VORGERICHTLICH, Gruppe.KOSTEN),
        (Bestandteilart.KOSTEN_VERFAHREN, Gruppe.KOSTEN),
        (Bestandteilart.KOSTEN_VOLLSTRECKUNG, Gruppe.KOSTEN),
    ],
)
def test_gruppe_der_bestandteilart(art: Bestandteilart, gruppe: Gruppe) -> None:
    assert art.gruppe is gruppe


@pytest.mark.parametrize(
    "erzeuge",
    [
        pytest.param(lambda: Zinsregel(Zinsregeltyp.GESETZLICH_288_1), id="ohne ab"),
        pytest.param(lambda: Zinsregel(Zinsregeltyp.FEST, ab=T(2025, 1, 1)), id="fest ohne Satz"),
        pytest.param(
            lambda: Zinsregel(Zinsregeltyp.BASISZINS_PLUS, ab=T(2025, 1, 1)),
            id="basiszins_plus ohne Aufschlag",
        ),
        pytest.param(
            lambda: Zinsregel(Zinsregeltyp.GESETZLICH_288_1, ab=T(2025, 1, 1), satz=EINS),
            id="gesetzlich mit Satz",
        ),
        pytest.param(
            lambda: Zinsregel(Zinsregeltyp.KEINE, ab=T(2025, 1, 1), aufschlag=EINS),
            id="keine mit Aufschlag",
        ),
        pytest.param(lambda: Zinsregel(Zinsregeltyp.KEINE, bis=T(2025, 1, 1)), id="keine mit bis"),
        pytest.param(
            lambda: Zinsregel(Zinsregeltyp.FEST, ab=T(2025, 2, 1), bis=T(2025, 1, 31), satz=EINS),
            id="bis vor ab",
        ),
    ],
)
def test_zinsregel_prueft_ihre_felder(erzeuge: Callable[[], object]) -> None:
    with pytest.raises(EingabeUngueltigError):
        erzeuge()


def _hf(*regeln: Zinsregel, betrag: Decimal = Decimal(100)) -> Bestandteil:
    return Bestandteil("hauptforderung", Bestandteilart.HAUPTFORDERUNG, betrag, regeln)


def test_bestandteil_sortiert_zinsregeln_nach_beginn() -> None:
    spaeter = Zinsregel(Zinsregeltyp.FEST, ab=T(2025, 6, 1), satz=EINS)
    frueher = Zinsregel(Zinsregeltyp.FEST, ab=T(2025, 1, 1), bis=T(2025, 3, 31), satz=EINS)
    assert _hf(spaeter, frueher).zinsregeln == (frueher, spaeter)


@pytest.mark.parametrize(
    "regeln",
    [
        pytest.param(
            (
                Zinsregel(Zinsregeltyp.FEST, ab=T(2025, 1, 1), bis=T(2025, 6, 1), satz=EINS),
                Zinsregel(Zinsregeltyp.FEST, ab=T(2025, 6, 1), satz=EINS),
            ),
            id="überlappend",
        ),
        pytest.param(
            (
                Zinsregel(Zinsregeltyp.FEST, ab=T(2025, 1, 1), satz=EINS),
                Zinsregel(Zinsregeltyp.FEST, ab=T(2025, 1, 1), satz=EINS),
            ),
            id="gleicher Beginn",
        ),
        pytest.param(
            (Zinsregel(Zinsregeltyp.KEINE), Zinsregel(Zinsregeltyp.KEINE)),
            id="zweimal keine ohne ab",
        ),
    ],
)
def test_bestandteil_lehnt_ueberlappende_zinsregeln_ab(regeln: tuple[Zinsregel, ...]) -> None:
    with pytest.raises(EingabeUngueltigError):
        _hf(*regeln)


def test_zinsen_als_bestandteil_sind_nie_verzinslich() -> None:
    """§ 289 S. 1 BGB: keine Zinsen auf Zinsen (Kap. 5.2 Schritt 5)."""
    with pytest.raises(EingabeUngueltigError, match="289"):
        Bestandteil(
            "zinsen",
            Bestandteilart.ZINSEN,
            EINS,
            (Zinsregel(Zinsregeltyp.FEST, ab=T(2025, 1, 1), satz=EINS),),
        )


@pytest.mark.parametrize("betrag", [Decimal(0), Decimal("-1.00")])
def test_bestandteil_und_zahlung_brauchen_positive_betraege(betrag: Decimal) -> None:
    with pytest.raises(EingabeUngueltigError):
        _hf(betrag=betrag)
    with pytest.raises(EingabeUngueltigError):
        Zahlung(T(2025, 1, 1), betrag)


def test_aktenparameter_voreinstellungen_wie_fachkonzept() -> None:
    parameter = Aktenparameter()
    assert parameter.anrechnung.value == "bgb_367"
    assert parameter.tageszaehlung.value == "act_365"
    assert parameter.zinsbeginn.value == "genannter_tag"
    assert parameter.zahltag.value == "alter_betrag"
    assert parameter.teilung.value == "kalender"
    assert parameter.teilungstage == frozenset()


def test_individuelle_anrechnung_braucht_eine_vollstaendige_reihenfolge() -> None:
    with pytest.raises(EingabeUngueltigError):
        Aktenparameter(anrechnung=Anrechnungsregel.INDIVIDUELL)
    with pytest.raises(EingabeUngueltigError):
        Aktenparameter(
            anrechnung=Anrechnungsregel.INDIVIDUELL,
            reihenfolge=(Gruppe.ZINSEN, Gruppe.KOSTEN),
        )
    parameter = Aktenparameter(
        anrechnung=Anrechnungsregel.INDIVIDUELL,
        reihenfolge=(Gruppe.HAUPTFORDERUNG, Gruppe.ZINSEN, Gruppe.KOSTEN),
    )
    assert parameter.gruppenfolge == (Gruppe.HAUPTFORDERUNG, Gruppe.ZINSEN, Gruppe.KOSTEN)


def test_reihenfolge_nur_bei_individueller_anrechnung() -> None:
    with pytest.raises(EingabeUngueltigError):
        Aktenparameter(reihenfolge=(Gruppe.HAUPTFORDERUNG, Gruppe.ZINSEN, Gruppe.KOSTEN))


@pytest.mark.parametrize(
    ("regel", "folge"),
    [
        # § 367 Abs. 1 BGB: Kosten → Zinsen → Hauptforderung.
        (Anrechnungsregel.BGB_367, (Gruppe.KOSTEN, Gruppe.ZINSEN, Gruppe.HAUPTFORDERUNG)),
        # § 497 Abs. 3 BGB: Kosten der Rechtsverfolgung → Hauptforderung → Zinsen.
        (Anrechnungsregel.BGB_497, (Gruppe.KOSTEN, Gruppe.HAUPTFORDERUNG, Gruppe.ZINSEN)),
    ],
)
def test_gruppenfolge_der_gesetzlichen_regeln(
    regel: Anrechnungsregel, folge: tuple[Gruppe, ...]
) -> None:
    assert Aktenparameter(anrechnung=regel).gruppenfolge == folge


@pytest.mark.parametrize(
    "erzeuge",
    [
        lambda: Ereignis(Ereignistyp.RATENPLAN_BEENDET, date(2024, 1, 1), rate=Decimal("10")),
        lambda: Ereignis(Ereignistyp.RATENPLAN_VEREINBART, date(2024, 1, 1), rate=Decimal("0")),
        lambda: Ereignis(
            Ereignistyp.RATENPLAN_VEREINBART, date(2024, 1, 1), rate=Decimal("1.00001")
        ),
    ],
)
def test_rate_nur_positiv_speicherbar_und_beim_ratenplan(erzeuge: Callable[[], object]) -> None:
    """Rate nur bei ``ratenplan_vereinbart``, positiv, in NUMERIC(19,4) (29.11.2026)."""
    with pytest.raises(EingabeUngueltigError):
        erzeuge()


def test_angaben_zur_eintragungsanordnung() -> None:
    """DR-Aktenzeichen und Gerichtsvollzieher, optional (Kap. 4.5, 9; Entscheidung 08.12.2026)."""
    ereignis = Ereignis(
        Ereignistyp.EINTRAGUNGSANORDNUNG,
        T(2025, 3, 1),
        dr_aktenzeichen="DR II 123/26",
        gerichtsvollzieher="Gerichtsvollzieherin Beispiel",
    )
    assert (ereignis.dr_aktenzeichen, ereignis.gerichtsvollzieher) == (
        "DR II 123/26",
        "Gerichtsvollzieherin Beispiel",
    )
    ohne = Ereignis(Ereignistyp.EINTRAGUNGSANORDNUNG, T(2025, 3, 1))
    assert (ohne.dr_aktenzeichen, ohne.gerichtsvollzieher) == (None, None)


@pytest.mark.parametrize(
    ("angaben", "meldung"),
    [
        ({"dr_aktenzeichen": ""}, "leer"),
        ({"gerichtsvollzieher": "   "}, "leer"),
        ({"dr_aktenzeichen": " DR II 1/26"}, "Leerzeichen"),
        ({"gerichtsvollzieher": "Erika\nBeispiel"}, "Steuerzeichen"),
        ({"dr_aktenzeichen": "x" * 301}, "300 Zeichen"),
    ],
)
def test_angaben_zur_eintragungsanordnung_ungueltig(angaben: dict[str, str], meldung: str) -> None:
    """Die Meldung nennt das Feld, nie den Wert (CLAUDE.md, Sicherheit und Datenschutz)."""
    with pytest.raises(EingabeUngueltigError, match=meldung) as fehler:
        Ereignis(Ereignistyp.EINTRAGUNGSANORDNUNG, T(2025, 3, 1), **angaben)  # type: ignore[arg-type]
    (wert,) = angaben.values()
    if wert.strip():
        assert wert.strip()[:5] not in str(fehler.value)


@pytest.mark.parametrize("feld", ["dr_aktenzeichen", "gerichtsvollzieher"])
def test_angaben_nur_bei_eintragungsanordnung(feld: str) -> None:
    with pytest.raises(EingabeUngueltigError, match="nur bei eintragungsanordnung"):
        Ereignis(Ereignistyp.ANERKENNTNIS, T(2025, 3, 1), **{feld: "DR II 123/26"})  # type: ignore[arg-type]


# --- Vertreterwechsel (Kap. 4.5, E-59) ----------------------------------------------------------

KANZLEI = uuid.UUID(int=1)
INKASSO = uuid.UUID(int=2)


def wechsel(tag: date, vertreter: uuid.UUID | None) -> Ereignis:
    return Ereignis(Ereignistyp.VERTRETERWECHSEL, tag, vertreter_id=vertreter)


def test_vertreter_am_tag_nach_dem_letzten_wechsel() -> None:
    """„Kein Vertreter“ heißt, der Gläubiger schreibt selbst; andere Ereignisse zählen nicht."""
    ereignisse = [
        wechsel(T(2025, 3, 1), KANZLEI),
        Ereignis(Ereignistyp.ANERKENNTNIS, T(2025, 4, 1)),
        wechsel(T(2025, 6, 1), INKASSO),
        wechsel(T(2025, 9, 1), None),
    ]
    assert vertreter_am(ereignisse, T(2025, 2, 28)) is None
    assert vertreter_am(ereignisse, T(2025, 3, 1)) == KANZLEI
    assert vertreter_am(ereignisse, T(2025, 5, 31)) == KANZLEI
    assert vertreter_am(ereignisse, T(2025, 6, 1)) == INKASSO
    assert vertreter_am(ereignisse, T(2025, 9, 1)) is None
    assert vertreter_am([], T(2025, 9, 1)) is None


def test_am_selben_tag_gilt_der_spaeter_erfasste() -> None:
    """Die Ereignisse stehen in der Reihenfolge der Akte: nach Datum, dann nach Erfassung."""
    ereignisse = [wechsel(T(2025, 3, 1), KANZLEI), wechsel(T(2025, 3, 1), INKASSO)]
    assert vertreter_am(ereignisse, T(2025, 3, 1)) == INKASSO


def test_vertreterwechsel_braucht_ein_datum() -> None:
    with pytest.raises(EingabeUngueltigError, match="braucht ein Datum"):
        Ereignis(Ereignistyp.VERTRETERWECHSEL, None, vertreter_id=KANZLEI)


def test_vertreter_nur_beim_vertreterwechsel() -> None:
    with pytest.raises(EingabeUngueltigError, match="nur bei vertreterwechsel"):
        Ereignis(Ereignistyp.ANERKENNTNIS, T(2025, 3, 1), vertreter_id=KANZLEI)


# --- Verweis auf einen Titel (Kap. 4.5, E-59) ---------------------------------------------------

BESCHEID = uuid.UUID(int=3)


@pytest.mark.parametrize("typ", sorted(TITEL_EREIGNISSE))
def test_titel_bei_zustellung_rechtskraft_und_errichtung(typ: Ereignistyp) -> None:
    assert Ereignis(typ, T(2025, 3, 1), titel_id=BESCHEID).titel_id == BESCHEID


@pytest.mark.parametrize("typ", sorted(set(Ereignistyp) - TITEL_EREIGNISSE - {Ereignistyp.ZAHLUNG}))
def test_titel_nur_bei_titelereignissen(typ: Ereignistyp) -> None:
    with pytest.raises(EingabeUngueltigError, match="titel gibt es nur"):
        Ereignis(typ, T(2025, 3, 1), titel_id=BESCHEID)


def test_titelereignisse() -> None:
    """Die Ereignisse, die einen Titel zustellen, rechtskräftig machen oder errichten."""
    assert {
        Ereignistyp.ZUSTELLUNG_VOLLSTRECKUNGSBESCHEID,
        Ereignistyp.ZUSTELLUNG_URTEIL,
        Ereignistyp.ZUSTELLUNG_KOSTENFESTSETZUNGSBESCHLUSS,
        Ereignistyp.RECHTSKRAFT,
        Ereignistyp.ERRICHTUNG_TITEL,
    } == TITEL_EREIGNISSE
