# SPDX-License-Identifier: AGPL-3.0-or-later
"""Erlass (Fachkonzept Kap. 5.2, 6, E-58, P-27).

Ein Erlass wirkt in der Berechnung wie eine Zahlung am Tag des Erlasses, nach den Zahlungen
desselben Tags, ist aber keine: keine Überzahlung, kein Neubeginn der Verjährung. Erreicht die
Restschuld durch ihn 0,00 €, ist das ein Ausgleich, und eine Vereinbarung endet. Die Beträge sind
von Hand gerechnet, nicht mit dem Programm.
"""

from datetime import date
from decimal import Decimal

import pytest

from app.kern.stammdaten import lade_basiszinsreihe, lade_feiertagskalender
from app.module.verbindlichkeiten.akten.anlegen import details, ereignis_aus
from app.module.verbindlichkeiten.berechnung import Ergebnis, berechne
from app.module.verbindlichkeiten.domain import (
    Aktenparameter,
    Bestandteil,
    Bestandteilart,
    Bestreitensumfang,
    EingabeUngueltigError,
    Ereignis,
    Ereignistyp,
    Erlass,
    Erlassumfang,
    Grund,
    Gruppe,
    Zahltag,
    Zahlung,
    Zinsregel,
    Zinsregeltyp,
    erlasse_aus,
)
from app.module.verbindlichkeiten.status import (
    Merkmal,
    Status,
    Statusergebnis,
    erlass_vorschlagen,
    status_berechnen,
    vereinbarter_vergleich,
)
from app.module.verbindlichkeiten.verjaehrung import verjaehrung_berechnen

T = date
D = Decimal
E = Ereignistyp
REST = Erlassumfang.REST
BETRAG = Erlassumfang.BETRAG
REIHE = lade_basiszinsreihe()
KALENDER = lade_feiertagskalender()
STICHTAG = T(2025, 6, 30)

HF = Bestandteil(
    "hauptforderung",
    Bestandteilart.HAUPTFORDERUNG,
    D("1000.00"),
    [Zinsregel(Zinsregeltyp.FEST, ab=T(2025, 1, 1), satz=D("10"))],
    T(2024, 12, 1),
    faellig_am=T(2024, 12, 31),
)
KOSTEN = Bestandteil(
    "kosten_vorgerichtlich", Bestandteilart.KOSTEN_VORGERICHTLICH, D("100.00"), (), T(2024, 12, 15)
)
OHNE_ZINSEN = Bestandteil("hauptforderung", Bestandteilart.HAUPTFORDERUNG, D("1000.00"))


def rechne(
    erlasse: list[Erlass],
    *,
    stichtag: date = STICHTAG,
    bestandteile: tuple[Bestandteil, ...] = (HF, KOSTEN),
    zahlungen: tuple[Zahlung, ...] = (),
    parameter: Aktenparameter | None = None,
) -> Ergebnis:
    return berechne(
        parameter or Aktenparameter(), bestandteile, zahlungen, stichtag, REIHE, erlasse
    )


def erlass(tag: date, umfang: Erlassumfang = REST, **angaben: object) -> Ereignis:
    return Ereignis(E.ERLASS, tag, umfang=umfang, **angaben)  # type: ignore[arg-type]


# --- Eingaben ----------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("angaben", "meldung"),
    [
        ({"typ": E.ERLASS, "datum": None, "umfang": REST}, "braucht ein Datum"),
        ({"typ": E.ERLASS, "datum": T(2025, 2, 1)}, "fehlt der Umfang"),
        ({"typ": E.ERLASS, "datum": T(2025, 2, 1), "umfang": BETRAG}, "fehlt der Betrag"),
        (
            {"typ": E.ERLASS, "datum": T(2025, 2, 1), "umfang": REST, "betrag": D("1")},
            "keinen Betrag",
        ),
        (
            {
                "typ": E.ERLASS,
                "datum": T(2025, 2, 1),
                "umfang": REST,
                "bestandteile": ("hauptforderung",),
            },
            "keine Auswahl",
        ),
        (
            {"typ": E.ERLASS, "datum": T(2025, 2, 1), "umfang": BETRAG, "betrag": D("0")},
            "positiv",
        ),
        (
            {"typ": E.ERLASS, "datum": T(2025, 2, 1), "umfang": BETRAG, "betrag": D("1.00001")},
            "vier Nachkommastellen",
        ),
        (
            {
                "typ": E.ERLASS,
                "datum": T(2025, 2, 1),
                "umfang": BETRAG,
                "betrag": D("10"),
                "bestandteile": ("hauptforderung", "hauptforderung"),
            },
            "doppelt",
        ),
        (
            {"typ": E.ERLASS, "datum": T(2025, 2, 1), "umfang": Bestreitensumfang.GANZ},
            "rest oder betrag",
        ),
        (
            {"typ": E.FORDERUNG_BESTRITTEN, "datum": T(2025, 2, 1), "umfang": REST},
            "ganz oder teilweise",
        ),
        ({"typ": E.ANERKENNTNIS, "datum": T(2025, 2, 1), "umfang": REST}, "umfang gibt es nur"),
        (
            {"typ": E.ANERKENNTNIS, "datum": T(2025, 2, 1), "bestandteile": ("hauptforderung",)},
            "bestandteile gibt es nur",
        ),
        (
            {
                "typ": E.ERLASS,
                "datum": T(2025, 2, 1),
                "umfang": REST,
                "zahlbar_bis": T(2025, 3, 1),
            },
            "nur beim Vergleich",
        ),
    ],
)
def test_ungueltige_angaben(angaben: dict[str, object], meldung: str) -> None:
    with pytest.raises(EingabeUngueltigError, match=meldung):
        Ereignis(**angaben)  # type: ignore[arg-type]


def test_angaben_laufen_ueber_die_details_hin_und_zurueck() -> None:
    for ereignis in (
        erlass(T(2025, 2, 1)),
        erlass(T(2025, 2, 1), BETRAG, betrag=D("25.50"), bestandteile=("kosten_vorgerichtlich",)),
    ):
        werte = details(ereignis)
        assert ereignis_aus(ereignis.typ.value, ereignis.datum, werte) == ereignis
    assert details(erlass(T(2025, 2, 1), BETRAG, betrag=D("25.5"))) == {
        "umfang": "betrag",
        "betrag": "25.50",
    }


def test_erlasse_aus_den_ereignissen() -> None:
    ereignisse = [
        Ereignis(E.ANERKENNTNIS, T(2025, 1, 5)),
        erlass(T(2025, 2, 1), BETRAG, betrag=D("10.00")),
    ]
    assert erlasse_aus(ereignisse) == (Erlass(T(2025, 2, 1), BETRAG, D("10.00")),)


# --- Berechnung --------------------------------------------------------------------------------


def test_erlass_des_rests_bringt_die_restschuld_auf_null_und_beendet_die_zinsen() -> None:
    """Kap. 5.2: danach ist jeder Bestandteil 0,00 €, und mangels Basis laufen keine Zinsen."""
    ergebnis = rechne([Erlass(T(2025, 2, 1), REST)])
    assert ergebnis.gesamt == 0
    assert ergebnis.ueberzahlung == 0
    # 01.01. bis 01.02. sind 32 Tage: 1000 x 10 % x 32 / 365 = 8,767… → 8,77 € (alter_betrag).
    assert [(a.von, a.bis, a.zins) for a in ergebnis.abschnitte] == [
        (T(2025, 1, 1), T(2025, 2, 1), D("8.77"))
    ]
    assert [(z.bestandteil, z.gruppe, z.erlassen, z.offen_danach) for z in ergebnis.erlasse] == [
        ("kosten_vorgerichtlich", Gruppe.KOSTEN, D("100.00"), D("0.00")),
        ("hauptforderung", Gruppe.ZINSEN, D("8.77"), D("0.00")),
        ("hauptforderung", Gruppe.HAUPTFORDERUNG, D("1000.00"), D("0.00")),
    ]


def test_erlass_teilt_den_abschnitt_mit_dem_grund_erlass() -> None:
    """Kap. 5.2 Schritt 2: bei alter_betrag am Tag nach dem Erlass, sonst am Tag des Erlasses."""
    teil = [Erlass(T(2025, 2, 1), BETRAG, D("100.00"))]
    alt = rechne(teil)
    assert [(a.von, a.gruende) for a in alt.abschnitte][1] == (T(2025, 2, 2), (Grund.ERLASS,))
    vermindert = rechne(teil, parameter=Aktenparameter(zahltag=Zahltag.VERMINDERTER_BETRAG))
    assert [(a.von, a.gruende) for a in vermindert.abschnitte][1] == (
        T(2025, 2, 1),
        (Grund.ERLASS,),
    )


def test_erlass_nach_der_zahlung_desselben_tags_mit_beiden_gruenden() -> None:
    ergebnis = rechne(
        [Erlass(T(2025, 2, 1), REST)],
        zahlungen=(Zahlung(T(2025, 2, 1), D("50.00")),),
    )
    assert ergebnis.abschnitte[1:] == ()
    # Die Zahlung zuerst: 50 € auf die Kosten; der Erlass nimmt den Rest der Kosten.
    assert [(z.gruppe, z.angerechnet) for z in ergebnis.anrechnungen] == [
        (Gruppe.KOSTEN, D("50.00"))
    ]
    assert ergebnis.erlasse[0].erlassen == D("50.00")
    teil = rechne(
        [Erlass(T(2025, 2, 1), BETRAG, D("10.00"))],
        zahlungen=(Zahlung(T(2025, 2, 1), D("10.00")),),
    )
    assert teil.abschnitte[1].gruende == (Grund.ZAHLUNG, Grund.ERLASS)


def test_teilerlass_nach_der_anrechnungsregel_ohne_ueberzahlung() -> None:
    """P-27, Voreinstellung: wie eine Zahlung nach § 367 Abs. 1 BGB; zu viel wird nicht erlassen."""
    ergebnis = rechne([Erlass(T(2025, 2, 1), BETRAG, D("150.00"))])
    assert [(z.gruppe, z.erlassen) for z in ergebnis.erlasse] == [
        (Gruppe.KOSTEN, D("100.00")),
        (Gruppe.ZINSEN, D("8.77")),
        (Gruppe.HAUPTFORDERUNG, D("41.23")),
    ]
    zu_viel = rechne([Erlass(T(2025, 2, 1), BETRAG, D("5000.00"))])
    assert zu_viel.gesamt == 0
    assert zu_viel.ueberzahlung == 0
    assert sum((z.erlassen for z in zu_viel.erlasse), D(0)) == D("1108.77")


def test_teilerlass_auf_genannte_bestandteile() -> None:
    """P-27: nur auf die genannten Bestandteile, in der Reihenfolge der Anrechnungsregel; was dort
    nicht offen ist, wird nicht erlassen."""
    ergebnis = rechne([Erlass(T(2025, 2, 1), BETRAG, D("500.00"), ("kosten_vorgerichtlich",))])
    assert [(z.bestandteil, z.erlassen) for z in ergebnis.erlasse] == [
        ("kosten_vorgerichtlich", D("100.00"))
    ]
    assert ergebnis.kosten == 0
    hf = rechne([Erlass(T(2025, 2, 1), BETRAG, D("20.00"), ("hauptforderung",))])
    assert [(z.gruppe, z.erlassen) for z in hf.erlasse] == [
        (Gruppe.ZINSEN, D("8.77")),
        (Gruppe.HAUPTFORDERUNG, D("11.23")),
    ]


def test_erlass_nur_auf_bestandteile_die_schon_entstanden_sind() -> None:
    ergebnis = rechne([Erlass(T(2024, 12, 10), REST)], stichtag=T(2024, 12, 31))
    assert [z.bestandteil for z in ergebnis.erlasse] == ["hauptforderung"]
    assert ergebnis.kosten == D("100.00")


def test_erlass_nach_dem_stichtag_zaehlt_nicht() -> None:
    ergebnis = rechne([Erlass(T(2025, 7, 1), REST)])
    assert ergebnis.erlasse == ()
    assert ergebnis == rechne([])


def test_erlass_ist_keine_zahlung() -> None:
    """Kap. 5.2: kein Zahlungskonto, keine Anrechnungszeile, keine Überzahlung."""
    ergebnis = rechne([Erlass(T(2025, 2, 1), REST)])
    assert ergebnis.anrechnungen == ()
    assert ergebnis.angerechnet_je_konto == {}
    assert ergebnis.erlassen_je_konto == {
        ("kosten_vorgerichtlich", None): D("100.00"),
        ("hauptforderung", 0): D("8.77"),
        ("hauptforderung", None): D("1000.00"),
    }


# --- Status ------------------------------------------------------------------------------------


def status(
    ereignisse: list[Ereignis], zahlungen: tuple[Zahlung, ...] = ()
) -> tuple[Statusergebnis, Ergebnis]:
    stichtag = T(2025, 6, 30)
    ergebnis = rechne(
        list(erlasse_aus(ereignisse)),
        zahlungen=zahlungen,
        bestandteile=(OHNE_ZINSEN,),
        stichtag=stichtag,
    )
    return status_berechnen(ereignisse, stichtag, ergebnis), ergebnis


def test_erlass_der_die_restschuld_auf_null_bringt_ist_ein_ausgleich() -> None:
    """Kap. 6: Ausgleichstag ist der Tag des letzten Erlasses, wenn er nach der letzten
    Zahlung liegt."""
    s, _ = status(
        [erlass(T(2025, 3, 1))],
        zahlungen=(Zahlung(T(2025, 2, 1), D("100.00")),),
    )
    assert s.status is Status.NACHWIRKUNG
    assert s.ausgeglichen_am == T(2025, 3, 1)
    s, _ = status(
        [erlass(T(2025, 3, 1), BETRAG, betrag=D("900.00"))], (Zahlung(T(2025, 4, 1), D("100.00")),)
    )
    assert s.ausgeglichen_am == T(2025, 4, 1)


def test_ohne_den_erlass_gilt_wieder_der_status_aus_den_ereignissen() -> None:
    """E-37: Wird der Erlass gelöscht, gilt wieder der Status aus den Ereignissen."""
    s, _ = status([])
    assert s.status is Status.OFFEN
    assert s.ausgeglichen_am is None


def test_teilerlass_ist_kein_ausgleich() -> None:
    s, _ = status([erlass(T(2025, 3, 1), BETRAG, betrag=D("100.00"))])
    assert s.status is Status.OFFEN


def vereinbarung(tag: date, betrag: str = "600.00") -> Ereignis:
    return Ereignis(E.VERGLEICH_VEREINBART, tag, betrag=D(betrag), zahlbar_bis=T(2025, 5, 31))


def test_erlass_auf_null_beendet_die_vereinbarung() -> None:
    """Kap. 6: vergleich_vereinbart endet mit einem erlass, mit dem die Restschuld 0,00 €
    erreicht; ein Teilerlass beendet sie nicht."""
    zahlungen = (Zahlung(T(2025, 2, 10), D("600.00")),)
    s, _ = status([vereinbarung(T(2025, 2, 1)), erlass(T(2025, 3, 1))], zahlungen)
    assert Merkmal.VERGLEICH_VEREINBART not in s.merkmale
    teil = [vereinbarung(T(2025, 2, 1)), erlass(T(2025, 3, 1), BETRAG, betrag=D("100.00"))]
    s, ergebnis = status(teil, zahlungen)
    assert Merkmal.VERGLEICH_VEREINBART in s.merkmale
    assert vereinbarter_vergleich(teil, T(2025, 6, 30), ergebnis) == teil[0]
    # Eine spätere Vereinbarung gilt wieder, auch nach dem Erlass.
    s, _ = status([erlass(T(2025, 3, 1)), vereinbarung(T(2025, 4, 1))])
    assert Merkmal.VERGLEICH_VEREINBART in s.merkmale


def test_vorschlag_rest_zu_erlassen_sobald_der_vergleichsbetrag_bezahlt_ist() -> None:
    """E-58: Erreichen die Zahlungen seit der Vereinbarung den Vergleichsbetrag, schlägt das
    Programm den Erlass des Rests vor; erfasst wird er nicht."""
    ereignisse = [vereinbarung(T(2025, 2, 1))]
    stichtag = T(2025, 6, 30)

    def vorschlag(*zahlungen: Zahlung) -> Ereignis | None:
        _, ergebnis = status(ereignisse, zahlungen)
        return erlass_vorschlagen(ereignisse, zahlungen, stichtag, ergebnis)

    assert vorschlag() is None
    assert vorschlag(Zahlung(T(2025, 2, 1), D("599.99"))) is None
    # Zahlungen vor der Vereinbarung zählen nicht, solche nach dem Stichtag auch nicht.
    assert vorschlag(Zahlung(T(2025, 1, 31), D("600.00"))) is None
    assert vorschlag(Zahlung(T(2025, 7, 1), D("600.00"))) is None
    assert vorschlag(Zahlung(T(2025, 2, 1), D("300.00")), Zahlung(T(2025, 3, 1), D("300.00")))
    # Ist nichts mehr offen, gibt es keinen Vorschlag.
    assert vorschlag(Zahlung(T(2025, 2, 1), D("1000.00"))) is None


def test_erlass_ohne_neubeginn_der_verjaehrung() -> None:
    """Kap. 5.5: Ein Erlass ist keine Zahlung und löst keinen Neubeginn aus."""
    ohne: list[Ereignis] = []
    mit = [erlass(T(2025, 3, 1), BETRAG, betrag=D("100.00"))]
    assert verjaehrung_berechnen([HF], mit, T(2025, 6, 30), KALENDER, "BY") == (
        verjaehrung_berechnen([HF], ohne, T(2025, 6, 30), KALENDER, "BY")
    )
