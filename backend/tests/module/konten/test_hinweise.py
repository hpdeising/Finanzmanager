# SPDX-License-Identifier: AGPL-3.0-or-later
"""Hinweise auf eigene Konten, die nur als Gegenseite vorkommen, und Paare mit ihrem späteren Auszug
(Fachkonzept Kap. 5.10, 8, 12; E-80). Alle Namen und Beträge sind erfunden."""

import uuid
from collections.abc import Callable
from dataclasses import replace
from datetime import date, datetime, timedelta
from decimal import Decimal

import pytest

from app.module.konten.auszug.datei import Neu
from app.module.konten.auszug.umbuchung import NULL, Paar, Seite, mit_ziel
from app.module.konten.db import Auszugsformat, Kontotyp
from app.module.konten.fehler import EingabeUngueltigError
from app.module.konten.hinweise import (
    Fund,
    Hinweis,
    Hinweisgeber,
    Hinweisgrund,
    fasse_zusammen,
    geprueft_name,
    ist_frage,
    nennen_dasselbe,
    ohne_andere_seite,
)

TAG = date(2025, 3, 3)
IBAN = "DE02120300000000202051"
ERIKA = Hinweisgeber(["Erika Muster", "Erika Maria Muster"])
REVOLUT = [Auszugsformat.REVOLUT]
VORSILBEN = ["To", "From", "Überweisung an", "Überweisung von", "Zahlung an", "Zahlung von"]


def finde(text: str | None, waehrung: str = "EUR", **angaben: str) -> Hinweis | None:
    return ERIKA.finde(text, angaben.get("zweck"), angaben.get("iban"), waehrung)


# --- Feste Texte --------------------------------------------------------------------------------


@pytest.mark.parametrize("vorsilbe", ["Von", "Nach", "Auf", "To", "From", "NACH", "from"])
@pytest.mark.parametrize(
    ("rest", "art", "waehrung", "name"),
    [
        ("USD Geldmarktinvest", Kontotyp.GELDMARKTFONDS, "USD", "Revolut Geldmarkt USD"),
        ("EUR geldmarktinvest", Kontotyp.GELDMARKTFONDS, "EUR", "Revolut Geldmarkt"),
        ("Flexible Geldmarktfonds", Kontotyp.GELDMARKTFONDS, "EUR", "Revolut Geldmarktfonds"),
        ("Anlagekonto", Kontotyp.SPAREN, "EUR", "Revolut Anlagekonto"),
        ("Robo portfolio", Kontotyp.SPAREN, "EUR", "Revolut Robo-Portfolio"),
        ("USD Personal", Kontotyp.GIRO, "USD", "Revolut Giro USD"),
    ],
)
def test_jeder_feste_text(
    vorsilbe: str, rest: str, art: Kontotyp, waehrung: str, name: str
) -> None:
    hinweis = finde(f"{vorsilbe} {rest}")
    assert hinweis is not None
    assert (hinweis.grund, hinweis.art, hinweis.waehrung, hinweis.name, hinweis.bank) == (
        Hinweisgrund.TEXT,
        art,
        waehrung,
        name,
        "Revolut",
    )
    # Beide Richtungen sind derselbe Vorschlag.
    andere = finde(f"Von {rest.upper()}")
    assert andere is not None
    assert andere.kennung == hinweis.kennung


def test_umtausch_nennt_die_waehrung_die_man_bekommt() -> None:
    raus, rein = finde("Umgetauscht in USD"), finde("umgetauscht  in EUR")
    assert raus is not None
    assert rein is not None
    assert (raus.waehrung, raus.name) == ("USD", "Revolut Giro USD")
    # Auf dem Euro-Konto kam das Geld aus einer Währung, die nicht dasteht.
    assert (rein.waehrung, rein.name, rein.dateikonto) == (None, "Weiteres Konto", None)
    in_dollar = finde("Umgetauscht in USD", "USD")
    assert in_dollar is not None
    assert (in_dollar.waehrung, in_dollar.kennung == rein.kennung) == (None, False)


@pytest.mark.parametrize("waehrung", ["EUR", "USD"])
def test_personal_in_der_eigenen_waehrung_nennt_keine_andere_seite(waehrung: str) -> None:
    raus, rein = (
        finde(f"To {waehrung} Personal", waehrung),
        finde(f"von {waehrung} PERSONAL", waehrung),
    )
    assert raus is not None
    assert rein is not None
    assert (raus.art, raus.waehrung, raus.name, raus.dateikonto, raus.waehrung_vermutet) == (
        Kontotyp.GIRO,
        None,
        "Weiteres Konto",
        None,
        False,
    )
    assert raus.kennung == rein.kennung
    andere = "CHF"
    fremd = finde(f"To {waehrung} Personal", andere)
    assert fremd is not None
    assert fremd.dateikonto is not None
    assert fremd.waehrung == waehrung
    # Eine Antwort zur anderen Seite des einen sagt nichts über die des anderen. So sah die
    # gemeinsame Kennung vorher aus; Antworten dazu gelten weiter.
    assert fremd.kennung != raus.kennung
    frueher = f'["text","revolut","personal","{waehrung}",null]'
    assert (raus.fruehere_kennung, fremd.fruehere_kennung) == (frueher, frueher)
    assert frueher not in (raus.kennung, fremd.kennung)


def test_personal_auf_einer_geldanlage_nennt_das_giro() -> None:
    hinweis = ERIKA.finde("To EUR Personal", None, None, "EUR", (), Kontotyp.SPAREN)
    assert hinweis is not None
    assert (hinweis.waehrung, hinweis.name) == ("EUR", "Revolut Giro")
    assert hinweis.dateikonto is not None


def test_dasselbe_bis_auf_die_waehrung_des_umsatzkontos() -> None:
    def kennung(text: str, waehrung: str, iban: str | None = None) -> str:
        hinweis = ERIKA.finde(text, None, iban, waehrung)
        assert hinweis is not None
        assert hinweis.waehrung_vermutet
        return hinweis.kennung

    anlage = kennung("Auf Anlagekonto", "EUR")
    assert nennen_dasselbe(anlage, kennung("Von Anlagekonto", "USD"))
    assert not nennen_dasselbe(anlage, kennung("To Robo portfolio", "USD"))
    name = kennung("Erika Muster", "EUR", IBAN)
    assert nennen_dasselbe(name, kennung("Erika Muster", "USD", IBAN))
    assert not nennen_dasselbe(name, kennung("Erika Muster", "USD"))
    assert not nennen_dasselbe(name, anlage)
    for text in ("USD Geldmarktinvest", "USD Personal", "EUR Personal"):
        genannt = finde(f"Nach {text}")
        assert genannt is not None
        assert not genannt.waehrung_vermutet


@pytest.mark.parametrize(
    "text",
    [
        "Umgetauscht in XQZ",
        "Umgetauscht in USD heute",
        "Mein Anlagekonto",
        "Anlagekonto",
        "Nach Anlagekonto GmbH",
        "To Robo portfolio fee",
        "Personal",
        "Vermietung Beispiel",
        "",
        None,
    ],
)
def test_andere_texte_sind_kein_hinweis(text: str | None) -> None:
    assert finde(text) is None


def test_verwendungszweck_zaehlt_nur_ohne_gegenueber() -> None:
    assert finde(None, zweck="Auf Anlagekonto") is not None
    assert finde("Musterladen", zweck="Auf Anlagekonto") is None
    assert finde(None, zweck="Erika Muster") is None


# --- Der eigene Name ----------------------------------------------------------------------------


def test_nur_der_ganze_name() -> None:
    hinweis = finde("ERIKA  muster", iban="DE02 1203 0000 0000 2020 51")
    assert hinweis is not None
    assert (hinweis.grund, hinweis.name, hinweis.iban, hinweis.waehrung) == (
        Hinweisgrund.NAME,
        "Konto …2051",
        IBAN,
        "EUR",
    )
    for teil in ("Erika", "Muster", "Erika Muster-Beispiel", "Dr. Erika Muster", "Erik Muster"):
        assert finde(teil) is None
    # Verschiedene IBANs sind verschiedene Konten.
    ohne = finde("Erika Muster")
    assert ohne is not None
    assert ohne.kennung != hinweis.kennung


@pytest.mark.parametrize("vorsilbe", VORSILBEN)
def test_vorsilbe_vor_dem_ganzen_namen(vorsilbe: str) -> None:
    def aus_vorlage(text: str, waehrung: str = "EUR") -> Hinweis | None:
        return ERIKA.finde(text, None, None, waehrung, REVOLUT)

    hinweis = aus_vorlage(f"{vorsilbe.upper()}   erika  MUSTER")
    assert hinweis is not None
    assert (hinweis.grund, hinweis.art, hinweis.waehrung, hinweis.bank, hinweis.name) == (
        Hinweisgrund.NAME,
        Kontotyp.GIRO,
        "EUR",
        None,
        "Weiteres Konto",
    )
    # Alle Vorsilben mit demselben Namen und derselben Währung sind ein Vorschlag.
    andere, dollar = aus_vorlage("To Erika Muster"), aus_vorlage("To Erika Muster", "USD")
    zweiter = aus_vorlage(f"{vorsilbe} Erika Maria Muster")
    assert andere is not None
    assert dollar is not None
    assert zweiter is not None
    assert andere.kennung == hinweis.kennung
    assert len({hinweis.kennung, dollar.kennung, zweiter.kennung}) == 3
    # Angehörige, zusätzlicher oder fehlender Vorname und ein Rest dahinter zählen nicht.
    for name in (
        "Bernd Muster",
        "Erika Anna Muster",
        "Dr. Erika Muster",
        "Erika",
        "Muster",
        "Erika Muster GmbH",
        "",
    ):
        assert aus_vorlage(f"{vorsilbe} {name}") is None
    assert aus_vorlage(f"{vorsilbe}Erika Muster") is None
    # Ohne die Vorlage bleibt es beim genauen Vergleich.
    assert finde(f"{vorsilbe} Erika Muster") is None


def test_vorsilbe_aendert_nichts_am_namen_allein() -> None:
    ohne, mit = finde("Erika Muster"), ERIKA.finde("Erika Muster", None, None, "EUR", REVOLUT)
    vorsilbe = ERIKA.finde("To Erika Muster", None, None, "EUR", REVOLUT)
    assert ohne is not None
    assert ohne == mit
    # So sah die Kennung schon vor den Vorsilben aus; frühere Antworten bleiben gültig.
    assert ohne.kennung == '["name","erika muster",null,"EUR"]'
    assert vorsilbe is not None
    assert vorsilbe.kennung != ohne.kennung


def test_vorsilbe_im_verwendungszweck_nur_ohne_gegenueber() -> None:
    assert ERIKA.finde(None, "To Erika Muster", None, "EUR", REVOLUT) is not None
    assert ERIKA.finde("Musterladen", "To Erika Muster", None, "EUR", REVOLUT) is None
    assert ERIKA.finde(None, "Erika Muster", None, "EUR", REVOLUT) is None


def test_iban_eines_vorhandenen_kontos_ist_eine_umbuchung() -> None:
    hinweis = finde("Erika Muster", iban=IBAN)
    assert hinweis is not None
    assert ist_frage(hinweis, {}, [])
    assert not ist_frage(hinweis, {}, [IBAN])
    assert not ist_frage(hinweis, {hinweis.kennung: object()}, [])


def test_name_braucht_zwei_woerter() -> None:
    assert geprueft_name("  Erika   Muster ") == "Erika Muster"
    with pytest.raises(EingabeUngueltigError, match="ganzen Namen"):
        geprueft_name("Erika")


# --- Zusammenfassen -----------------------------------------------------------------------------


def fund(
    text: str, betrag: str, konto: int = 1, waehrung: str = "EUR", beginn: datetime | None = None
) -> Fund:
    hinweis = finde(text, waehrung)
    assert hinweis is not None
    return Fund(hinweis, Neu(konto), waehrung, TAG, Decimal(betrag), beginn)


def test_ein_vorschlag_fuer_beide_richtungen() -> None:
    funde = [
        fund("Auf Anlagekonto", "-50"),
        fund("Von Anlagekonto", "20"),
        fund("AUF ANLAGEKONTO", "-5"),
        fund("Umgetauscht in USD", "-9"),
    ]
    anlage, dollar = fasse_zusammen(funde, lambda ort: ort)
    assert (anlage.anzahl, anlage.hauptkonto, dollar.anzahl) == (3, Neu(1), 1)
    assert anlage.texte == ("Auf Anlagekonto", "Von Anlagekonto")
    [fluss] = anlage.fluesse
    assert (fluss.waehrung, fluss.hinein, fluss.heraus) == ("EUR", Decimal(55), Decimal(20))


def test_beide_seiten_vorhanden_ist_kein_vorschlag() -> None:
    zeit = datetime(2025, 3, 3, 9)  # noqa: DTZ001 - Ortszeit der Datei
    ab = fund("Umgetauscht in USD", "-10", 1, "EUR", zeit)
    zu = fund("Umgetauscht in USD", "11", 2, "USD", zeit)
    allein = fund("Umgetauscht in USD", "-10", 1, "EUR", zeit + timedelta(minutes=1))
    assert ohne_andere_seite([ab, zu, allein]) == [allein]


def test_vorsilben_beider_seiten_unterscheiden_sich() -> None:
    zeit = datetime(2025, 3, 3, 9)  # noqa: DTZ001 - Ortszeit der Datei

    def seite_mit(text: str, betrag: str, konto: int, waehrung: str) -> Fund:
        hinweis = ERIKA.finde(text, None, None, waehrung, REVOLUT)
        assert hinweis is not None
        return Fund(hinweis, Neu(konto), waehrung, TAG, Decimal(betrag), zeit)

    ab = seite_mit("To Erika Muster", "-10", 1, "EUR")
    zu = seite_mit("From Erika Muster", "11", 2, "USD")
    assert ohne_andere_seite([ab, zu]) == []
    assert ohne_andere_seite([ab]) == [ab]


def test_passende_konten_ohne_die_der_umsaetze() -> None:
    eins, zwei = uuid.uuid4(), uuid.uuid4()
    umsatz = replace(fund("Auf Anlagekonto", "-50"), konto=eins)
    [v] = fasse_zusammen([umsatz], lambda ort: ort, lambda _: (eins, zwei))
    assert v.passende_konten == (zwei,)


# --- Paare mit dem späteren Auszug --------------------------------------------------------------


def seite(
    platz: int,
    betrag: str,
    konto: int = 1,
    ziel: int | None = None,
    *,
    tage: int = 0,
    waehrung: str = "EUR",
    beginn: datetime | None = None,
    neu: bool = True,
    gebuehr: Decimal = NULL,
) -> Seite:
    return Seite(
        platz=platz,
        konto=Neu(konto),
        waehrung=waehrung,
        tag=TAG + timedelta(days=tage),
        betrag=Decimal(betrag),
        neu=neu,
        beginn=beginn,
        text="Umgetauscht in USD",
        gebuehr=gebuehr,
        ziel=None if ziel is None else Neu(ziel),
    )


def paare(
    *seiten: Seite,
    wert: Callable[[Seite], Decimal | None] = lambda s: abs(s.betrag),
    mit_gebuehr: bool = True,
) -> set[tuple[int, int]]:
    def platz(s: Seite) -> int:
        assert isinstance(s.platz, int)
        return s.platz

    gefunden: list[Paar] = mit_ziel(seiten, wert=wert, mit_gebuehr=mit_gebuehr)
    return {(platz(p.abgang), platz(p.zugang)) for p in gefunden}


def test_eindeutiges_paar_in_beide_richtungen() -> None:
    assert paare(seite(1, "-50", 1, 2), seite(2, "50", 2)) == {(1, 2)}
    assert paare(seite(1, "50", 1, 2), seite(2, "-50", 2, tage=5)) == {(2, 1)}
    # Nennen sich beide gegenseitig, bleibt es ein Paar.
    assert paare(seite(1, "-50", 1, 2), seite(2, "50", 2, 1)) == {(1, 2)}


@pytest.mark.parametrize(
    "andere",
    [
        seite(2, "50", 2, tage=6),
        seite(2, "49.99", 2),
        seite(2, "-50", 2),
        seite(2, "50", 3),
        seite(2, "50", 2, 3),
    ],
    ids=["zu_spaet", "anderer_betrag", "gleiche_richtung", "anderes_konto", "anderes_ziel"],
)
def test_kein_paar(andere: Seite) -> None:
    assert paare(seite(1, "-50", 1, 2), andere) == set()


def test_ohne_ziel_oder_ohne_neue_seite_kein_paar() -> None:
    assert paare(seite(1, "-50"), seite(2, "50", 2)) == set()
    assert paare(seite(1, "-50", 1, 2, neu=False), seite(2, "50", 2, neu=False)) == set()


def test_mehrdeutiges_bleibt_offen_ausser_der_beginn_entscheidet() -> None:
    eins, zwei = seite(1, "-50", 1, 2), seite(2, "-50", 1, 2, tage=1)
    assert paare(eins, zwei, seite(3, "50", 2)) == set()
    assert paare(eins, zwei, seite(3, "50", 2), seite(4, "50", 2, tage=1)) == set()
    zeit = datetime(2025, 3, 3, 9)  # noqa: DTZ001 - Ortszeit der Datei
    genau = seite(1, "-50", 1, 2, beginn=zeit)
    gegen = seite(3, "50", 2, beginn=zeit)
    # Was übrig bleibt, ist danach selbst eindeutig.
    assert paare(genau, zwei, gegen, seite(4, "50", 2, tage=1)) == {(1, 3), (2, 4)}


def test_umtausch_nach_kurs() -> None:
    raus = seite(1, "-100", 1, 2)
    assert paare(raus, seite(2, "95", 2, waehrung="USD")) == {(1, 2)}
    assert paare(raus, seite(2, "94.99", 2, waehrung="USD")) == set()
    assert paare(raus, seite(2, "95", 2, waehrung="USD"), wert=lambda _: None) == set()
    mit = seite(1, "-100", 1, 2, gebuehr=Decimal(1))
    assert paare(mit, seite(2, "99", 2, waehrung="USD"), mit_gebuehr=False) == set()
