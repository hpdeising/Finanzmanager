# SPDX-License-Identifier: AGPL-3.0-or-later
"""Angaben zu Wertpapier, Vorgang, Kurs und Sparplan (Fachkonzept Kap. 4.5, 5.7; E-71).

Alle ISIN sind erfunden; das Länderkürzel ZZ ist nicht vergeben."""

import uuid
from datetime import date, timedelta
from decimal import Decimal

import pytest

from app.kern.rhythmus import Rhythmus
from app.kern.zeit import heute
from app.module.depot.angaben import (
    Depotangaben,
    Kursangaben,
    Sparplanangaben,
    Vorgangsangaben,
    gepruefte_isin,
)
from app.module.depot.bestand import Vorgangsart
from app.module.depot.fehler import EingabeUngueltigError

TAG = date(2025, 3, 3)
PAPIER = uuid.uuid4()


def test_isin_mit_pruefziffer() -> None:
    assert gepruefte_isin(" zz00 testwlt0 ") == "ZZ00TESTWLT0"


@pytest.mark.parametrize(
    "isin", ["ZZ00TESTWLT1", "ZZ00TESTVLT0", "ZZ00TESTWLT", "1Z00TESTWLT0", ""]
)
def test_falsche_isin(isin: str) -> None:
    """Eine andere Prüfziffer und ein anderer Buchstabe fallen auf."""
    with pytest.raises(EingabeUngueltigError):
        gepruefte_isin(isin)


GUELTIG: dict[Vorgangsart, dict[str, object]] = {
    Vorgangsart.KAUF: {
        "stueck": Decimal("0.12345678"),
        "betrag": Decimal("10.00"),
        "gebuehr": Decimal(1),
    },
    Vorgangsart.VERKAUF: {
        "stueck": Decimal(1),
        "betrag": Decimal("10.00"),
        "steuer": Decimal("-3.00"),
    },
    Vorgangsart.AUSSCHUETTUNG: {
        "betrag": Decimal(5),
        "fremdwaehrung": "usd",
        "umrechnungskurs": Decimal(1),
    },
    Vorgangsart.GEBUEHR: {"gebuehr": Decimal(2)},
    Vorgangsart.STEUER: {"steuer": Decimal(2)},
    Vorgangsart.EINBUCHUNG: {
        "stueck": Decimal(1),
        "einstand": Decimal(0),
        "angeschafft_am": date(2020, 1, 1),
    },
    Vorgangsart.AUSBUCHUNG: {"stueck": Decimal(1)},
    Vorgangsart.TEILUNG: {"neu": Decimal(2), "alt": Decimal(1)},
}


def angaben(art: Vorgangsart, **werte: object) -> Vorgangsangaben:
    return Vorgangsangaben(art, TAG, PAPIER, **(GUELTIG[art] | werte))  # pyright: ignore[reportArgumentType]


@pytest.mark.parametrize("art", Vorgangsart)
def test_jede_art_mit_ihren_angaben(art: Vorgangsart) -> None:
    assert angaben(art).art is art


def test_null_heisst_keine_gebuehr() -> None:
    assert angaben(Vorgangsart.KAUF, gebuehr=Decimal("0.00")).gebuehr is None


@pytest.mark.parametrize(
    ("art", "werte", "meldung"),
    [
        (Vorgangsart.KAUF, {"stueck": None}, "Die Stückzahl fehlt."),
        (
            Vorgangsart.KAUF,
            {"stueck": Decimal("0.123456789")},
            "Die Stückzahl ist zu groß oder hat zu viele Stellen.",
        ),
        (Vorgangsart.KAUF, {"stueck": Decimal(0)}, "Die Stückzahl muss größer als null sein."),
        (
            Vorgangsart.KAUF,
            {"betrag": Decimal("1.005")},
            "Der Betrag ist zu groß oder hat zu viele Stellen.",
        ),
        (Vorgangsart.KAUF, {"gebuehr": Decimal(-1)}, "Die Gebühr muss größer als null sein."),
        (
            Vorgangsart.KAUF,
            {"einstand": Decimal(1)},
            "Der Einstand gehört nicht zu diesem Vorgang.",
        ),
        (Vorgangsart.GEBUEHR, {"gebuehr": Decimal(0)}, "Die Gebühr fehlt."),
        (Vorgangsart.TEILUNG, {"alt": None}, "Das Verhältnis fehlt."),
        (
            Vorgangsart.EINBUCHUNG,
            {"einstand": Decimal(-1)},
            "Der Einstand darf nicht negativ sein.",
        ),
        (
            Vorgangsart.EINBUCHUNG,
            {"angeschafft_am": TAG + timedelta(days=1)},
            "Der Tag der Anschaffung liegt nach dem Tag",
        ),
        (Vorgangsart.AUSSCHUETTUNG, {"fremdwaehrung": "US"}, "Die Fremdwährung ist nicht"),
        (Vorgangsart.AUSSCHUETTUNG, {"fremdwaehrung": None}, "Zum Umrechnungskurs fehlt"),
    ],
)
def test_ungueltige_angaben(art: Vorgangsart, werte: dict[str, object], meldung: str) -> None:
    with pytest.raises(EingabeUngueltigError) as fehler:
        angaben(art, **werte)
    assert str(fehler.value).startswith(meldung)


def test_wertpapier_fehlt_nur_bei_kosten_des_depots() -> None:
    Vorgangsangaben(Vorgangsart.GEBUEHR, TAG, gebuehr=Decimal(1))
    with pytest.raises(EingabeUngueltigError):
        Vorgangsangaben(Vorgangsart.AUSSCHUETTUNG, TAG, betrag=Decimal(1))


def test_nichts_in_der_zukunft() -> None:
    morgen = heute() + timedelta(days=1)
    with pytest.raises(EingabeUngueltigError):
        Vorgangsangaben(Vorgangsart.GEBUEHR, morgen, gebuehr=Decimal(1))
    with pytest.raises(EingabeUngueltigError):
        Kursangaben(morgen, Decimal(1))
    with pytest.raises(EingabeUngueltigError):
        Depotangaben("Depot", geschlossen_am=morgen)


def test_kurs_und_sparplan() -> None:
    assert Kursangaben(TAG, Decimal(0)).kurs == 0  # wertlos
    with pytest.raises(EingabeUngueltigError):
        Kursangaben(TAG, Decimal(-1))
    with pytest.raises(EingabeUngueltigError):
        Sparplanangaben(PAPIER, Decimal(25), Rhythmus.MONATLICH, TAG, TAG - timedelta(days=1))
