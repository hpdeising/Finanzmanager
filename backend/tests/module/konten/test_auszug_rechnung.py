# SPDX-License-Identifier: AGPL-3.0-or-later
"""Töpfe wählen, frühere Umsätze wiederfinden und Umbuchungen bilden, ohne Datenbank (Fachkonzept
Kap. 5.10, 8; E-78)."""

import uuid
from datetime import date, datetime
from decimal import Decimal

import pytest

from app.module.konten.auszug.abgleich import Freier, Gesucht, gleiche_ab, vergleichbar
from app.module.konten.auszug.datei import Neu, Ort
from app.module.konten.auszug.topfwahl import Bewegung, Topfwahl, waehle_toepfe
from app.module.konten.auszug.umbuchung import Seite, in_der_datei, ueber_iban

TAG = date(2025, 3, 3)
NULL = Decimal(0)


# --- Töpfe --------------------------------------------------------------------------------------


def bewegung(
    betrag: str,
    topf: str | None = None,
    *,
    offen: bool = False,
    stand_vorher: str | None = None,
    nur_vorschlag: bool = False,
) -> Bewegung[str]:
    return Bewegung(
        Decimal(betrag),
        topf,
        offen="x" if offen else None,
        stand_vorher=None if stand_vorher is None else Decimal(stand_vorher),
        nur_vorschlag=nur_vorschlag,
    )


def waehle(
    *bewegungen: Bewegung[str], ohne_topf: str | None = "0", **anfaenge: str
) -> Topfwahl[str]:
    ergebnis = waehle_toepfe(
        bewegungen,
        anfaenge={"A": NULL, "B": NULL} | {k: Decimal(v) for k, v in anfaenge.items()},
        ohne_topf=None if ohne_topf is None else Decimal(ohne_topf),
    )
    return ergebnis["x"]


def test_genau_ein_topf_deckt_den_betrag() -> None:
    wahl = waehle(bewegung("50", "A"), bewegung("20", "B"), bewegung("-30", offen=True))
    assert wahl == Topfwahl("A", ("A",))


def test_zwei_toepfe_decken_den_betrag() -> None:
    wahl = waehle(bewegung("50", "A"), bewegung("30", "B"), bewegung("-30", offen=True))
    assert wahl == Topfwahl(None, ("A", "B"))


def test_kein_topf_deckt_den_betrag() -> None:
    assert waehle(bewegung("5", "A"), bewegung("-30", offen=True)) == Topfwahl(None, ())


def test_unbekannter_anfangsstand_macht_nichts_eindeutig() -> None:
    """Das Unklare kann in jedem Topf stecken."""
    wahl = waehle(bewegung("50", "A"), bewegung("-30", offen=True), ohne_topf="100")
    assert wahl == Topfwahl(None, ("A", "B"))
    wahl = waehle(bewegung("50", "A"), bewegung("-30", offen=True), ohne_topf=None)
    assert wahl == Topfwahl(None, ("A", "B"))


def test_kleiner_rest_ohne_topf_schadet_nicht() -> None:
    """Mehr als der ungeklärte Rest: Nur A kommt infrage."""
    wahl = waehle(bewegung("50", "A"), bewegung("-30", offen=True), ohne_topf="10")
    assert wahl == Topfwahl("A", ("A",))
    # Den Rest allein könnte auch das Unklare tragen.
    wahl = waehle(bewegung("50", "A"), bewegung("-10", offen=True), ohne_topf="10")
    assert wahl.topf is None


def test_spaeteres_geld_zaehlt_nicht() -> None:
    wahl = waehle(bewegung("50", "A"), bewegung("-40", offen=True), bewegung("90", "B"))
    assert wahl == Topfwahl("A", ("A",))


def test_mehr_als_der_kontostand_ist_unmoeglich() -> None:
    wahl = waehle(bewegung("50", "A"), bewegung("-30", offen=True, stand_vorher="29.99"))
    assert wahl == Topfwahl(None, ())


def test_vor_einem_angegebenen_stand_nur_ein_vorschlag() -> None:
    wahl = waehle(bewegung("50", "A"), bewegung("-30", offen=True, nur_vorschlag=True))
    assert wahl == Topfwahl(None, ("A",))


# --- Frühere freie Importe ----------------------------------------------------------------------


def frei(nummer: int, betrag: str, text: str, *, ort: str = "K", tag: date = TAG) -> Freier:
    return Freier(uuid.UUID(int=nummer), ort, tag, Decimal(betrag), vergleichbar((text,)))


def gesucht(
    betrag: str,
    text: str,
    *,
    ort: str = "K",
    andere: tuple[str, ...] = (),
    beginn: date = TAG,
    ohne_gebuehr: str | None = None,
) -> Gesucht:
    return Gesucht(
        ort,
        andere,
        TAG,
        beginn,
        Decimal(betrag),
        Decimal(ohne_gebuehr or betrag),
        vergleichbar((text,)),
    )


def gefunden(zeilen: list[Gesucht], freie: list[Freier]) -> dict[int, int]:
    return {platz: i.int for platz, i in gleiche_ab(zeilen, freie).items()}


def test_eins_zu_eins_und_bei_mehreren_ueber_das_gegenueber() -> None:
    freie = [frei(1, "-5", "Bäcker"), frei(2, "-5", "Kiosk"), frei(3, "-5", "Markt")]
    zeilen = [gesucht("-5", t) for t in ("Unbekannt", "MARKT", "Bäcker", "Neu")]
    # Die zwei mit passendem Gegenüber zuerst, der Rest der Reihe nach, der Vierte ist neu.
    assert gefunden(zeilen, freie) == {1: 3, 2: 1, 0: 2}


def test_tag_des_beginns_und_betrag_ohne_gebuehr() -> None:
    vortag = date(2025, 3, 2)
    freie = [frei(1, "-5", "a", tag=vortag), frei(2, "-10", "b"), frei(3, "-12", "b")]
    zeilen = [gesucht("-5", "a", beginn=vortag), gesucht("-12", "b", ohne_gebuehr="-10")]
    # Der Betrag samt Gebühr geht vor.
    assert gefunden(zeilen, freie) == {0: 1, 1: 3}


def test_eigenes_konto_vor_anderen() -> None:
    freie = [frei(1, "5", "a", ort="Giro"), frei(2, "5", "a", ort="Sparen")]
    zeilen = [gesucht("5", "a", ort="Sparen", andere=("Giro",)), gesucht("5", "a", ort="Giro")]
    assert gefunden(zeilen, freie) == {0: 2, 1: 1}
    assert gefunden(zeilen[:1], freie[:1]) == {0: 1}


# --- Umbuchungen --------------------------------------------------------------------------------

BEGINN = datetime(2025, 3, 3, 9)  # noqa: DTZ001 - die Datei nennt keine Zeitzone


def seite(
    platz: int,
    konto: int,
    betrag: str,
    *,
    waehrung: str = "EUR",
    neu: bool = True,
    text: str | None = "Um",
    beginn: datetime | None = BEGINN,
    gebuehr: str = "0",
    gegen_iban: str | None = None,
    tag: date = TAG,
) -> Seite:
    return Seite(
        platz=platz,
        konto=Neu(konto),
        waehrung=waehrung,
        tag=tag,
        betrag=Decimal(betrag),
        neu=neu,
        text=text,
        beginn=beginn,
        gebuehr=Decimal(gebuehr),
        gegen_iban=gegen_iban,
    )


def paare(*seiten: Seite, mit_gebuehr: bool = True) -> list[tuple[object, object]]:
    return [(p.abgang.platz, p.zugang.platz) for p in in_der_datei(seiten, mit_gebuehr=mit_gebuehr)]


def test_beide_seiten_in_der_datei() -> None:
    assert paare(seite(1, 1, "5"), seite(2, 2, "-5")) == [(2, 1)]
    # Zwei verschiedene Beträge in derselben Sekunde sind zwei Paare.
    assert paare(seite(1, 1, "-5"), seite(2, 2, "5"), seite(3, 1, "-7"), seite(4, 2, "7")) == [
        (1, 2),
        (3, 4),
    ]


@pytest.mark.parametrize(
    "seiten",
    [
        [seite(1, 1, "-5"), seite(2, 2, "5"), seite(3, 2, "5")],
        [seite(1, 1, "-5"), seite(2, 2, "5", text="anders")],
        [seite(1, 1, "-5"), seite(2, 2, "5", beginn=datetime(2025, 3, 3, 9, 0, 1))],  # noqa: DTZ001
        [seite(1, 1, "-5"), seite(2, 1, "5")],
        [seite(1, 1, "-5"), seite(2, 2, "-5")],
        [seite(1, 1, "-5", neu=False), seite(2, 2, "5", neu=False)],
    ],
    ids=["mehrdeutig", "text", "beginn", "selbes_konto", "gleiche_richtung", "nichts_neu"],
)
def test_nicht_eindeutig(seiten: list[Seite]) -> None:
    assert paare(*seiten) == []


def test_umtausch_mit_gebuehr_braucht_eine_kategorie() -> None:
    seiten = (
        seite(1, 1, "-10.50", gebuehr="0.50"),
        seite(2, 2, "11", waehrung="USD"),
    )
    [paar] = in_der_datei(seiten, mit_gebuehr=True)
    assert (paar.umtausch, paar.gebuehr) == (True, Decimal("0.50"))
    assert paare(*seiten, mit_gebuehr=False) == []


def test_ueber_die_iban_eines_eigenen_kontos() -> None:
    ibans: dict[Ort, str] = {Neu(1): "DE1", Neu(2): "DE2"}
    ab = seite(1, 1, "-5", gegen_iban="DE2")
    zu = seite(2, 2, "5", neu=False, tag=date(2025, 3, 5))
    assert [(p.abgang, p.zugang) for p in ueber_iban([ab, zu], ibans)] == [(ab, zu)]
    # Nennt die andere Seite ein fremdes Konto, gehört sie nicht dazu.
    assert ueber_iban([ab, seite(2, 2, "5", gegen_iban="DE9")], ibans) == []
    # Zwei mögliche Gegenseiten bleiben ein Vorschlag.
    assert ueber_iban([ab, zu, seite(3, 2, "5")], ibans) == []
    # Ohne IBAN auf beiden Seiten wird nichts angenommen.
    assert ueber_iban([seite(1, 1, "-5"), zu], ibans) == []
    assert ueber_iban([ab, seite(2, 2, "5", tag=date(2025, 3, 9))], ibans) == []
