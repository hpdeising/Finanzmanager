# SPDX-License-Identifier: AGPL-3.0-or-later
"""Salden eines Kontoauszugs (Fachkonzept Kap. 8, E-76). Alle Daten sind erfunden."""

from datetime import date
from decimal import Decimal

import pytest

from app.kern.import_ import (
    CsvProfil,
    Dateisalden,
    Format,
    ImportUngueltigError,
    Kontokennung,
    Schlusssaldo,
    lies_csv,
    lies_salden,
)
from tests.kern.import_.test_camt053 import auszug, eintrag, saldo

PROFIL = CsvProfil(
    name="Musterbank",
    spalte_buchungstag="Tag",
    spalte_betrag="Betrag",
    spalten_verwendungszweck=("Zweck",),
    spalte_saldo="Saldo",
)
ZEILEN = (
    "01.03.2026;100,00;Eins;1.100,00",
    "02.03.2026;-30,00;Zwei;1.070,00",
    "02.03.2026;-1.200,00;Drei;-130,00",
    "05.03.2026;50,00;Vier;-80,00",
)
STAENDE = (
    Schlusssaldo(date(2026, 3, 1), Decimal(1100)),
    Schlusssaldo(date(2026, 3, 2), Decimal(-130)),
    Schlusssaldo(date(2026, 3, 5), Decimal(-80)),
)


def salden(*zeilen: str) -> Dateisalden:
    daten = "\n".join(("Tag;Betrag;Zweck;Saldo", *zeilen)).encode()
    [ergebnis] = lies_salden(daten, Format.CSV, lies_csv(daten, PROFIL)).values()
    return ergebnis


def test_tagesstaende_in_beiden_reihenfolgen() -> None:
    """Der letzte Saldo eines Tages ist sein Stand, auch wenn der neueste Umsatz oben steht."""
    aelteste, neueste = salden(*ZEILEN), salden(*ZEILEN[::-1])
    assert (aelteste.staende, aelteste.neueste_zuerst) == (STAENDE, False)
    assert (neueste.staende, neueste.neueste_zuerst) == (STAENDE, True)
    assert neueste.schlusssaldo == STAENDE[-1]
    assert aelteste.hinweis is neueste.hinweis is None


def test_ein_einziger_umsatz() -> None:
    assert salden(ZEILEN[0]).staende == STAENDE[:1]


@pytest.mark.parametrize(
    ("zeilen", "grund"),
    [
        ((*ZEILEN[:2], "02.03.2026;-1.200,00;Drei;-130,01", ZEILEN[3]), "Umsatz Nr. 3"),
        ((ZEILEN[3], "02.03.2026;-1.200,00;Drei;-130,01", *ZEILEN[1::-1]), "Umsatz Nr. 2"),
        ((*ZEILEN[:3], "05.03.2026;50,00;Vier;"), "Umsatz Nr. 4 hat keinen Saldo"),
        (
            ("01.03.2026;5,00;Hin;5,00", "01.03.2026;-5,00;Her;0,00"),
            "Reihenfolge der Umsätze ist nicht zu erkennen",
        ),
    ],
)
def test_unbrauchbare_salden_werden_genannt(zeilen: tuple[str, ...], grund: str) -> None:
    """Kein Saldo zählt, und die Meldung nennt den Umsatz, nie einen Wert."""
    ergebnis = salden(*zeilen)
    assert (ergebnis.staende, ergebnis.schlusssaldo) == ((), None)
    assert ergebnis.hinweis is not None
    assert grund in ergebnis.hinweis
    assert "130" not in ergebnis.hinweis


def test_saldo_in_falscher_schreibweise() -> None:
    with pytest.raises(ImportUngueltigError, match=r"Zeile 2: Der Saldo") as fehler:
        salden("01.03.2026;100,00;Eins;1100.0.0")
    assert "1100" not in str(fehler.value)


def test_ohne_spalte_und_camt053() -> None:
    umsatz = b"Tag;Betrag;Zweck\n01.03.2026;5,00;Eins"
    ohne = CsvProfil("Ohne", "Tag", "Betrag", ("Zweck",))
    assert lies_salden(umsatz, Format.CSV, lies_csv(umsatz, ohne)) == {
        Kontokennung(): Dateisalden()
    }
    [(konto, camt)] = lies_salden(auszug(saldo("550.00"), eintrag()), Format.CAMT053, ()).items()
    assert konto == Kontokennung("EUR")
    assert (camt.staende, camt.neueste_zuerst) == (
        (Schlusssaldo(date(2025, 2, 28), Decimal(550), "EUR", konto),),
        None,
    )
    assert lies_salden(auszug(eintrag()), Format.CAMT053, ()) == {}
