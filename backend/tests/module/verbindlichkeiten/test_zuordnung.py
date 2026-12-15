# SPDX-License-Identifier: AGPL-3.0-or-later
"""Zuordnung importierter Zahlungen zu Akten (Fachkonzept Kap. 8, 5.3).

Zuordnungsregeln nach Kap. 8: Gegen-IBAN des Gläubigers, Aktenzeichen im Verwendungszweck und
Betrag der vereinbarten Rate (Entscheidung vom 29.11.2026). Bestimmt der Verwendungszweck eine
Akte, gilt sie (§ 366 Abs. 1 BGB, Kap. 5.3); fehlt eine Bestimmung bei mehreren Akten, wird
manuell zugeordnet. Gebucht wird erst nach Bestätigung. Alle Namen, IBANs und Beträge sind erfunden.
"""

import uuid
from datetime import date
from decimal import Decimal

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.kern.haushalt import lege_haushalt_an
from app.kern.import_ import (
    Format,
    ImportLauf,
    LaufAbgeschlossenError,
    Richtung,
    Umsatz,
    WertstellungAus,
    ZeileNichtBuchbarError,
    ZeileUnbekanntError,
    importiere,
    kandidaten,
    schliesse_ab,
)
from app.module.verbindlichkeiten.akten import (
    AkteUnbekanntError,
    erfasse_ereignis,
    lade_akte,
    lege_akte_an,
    lege_glaeubiger_an,
)
from app.module.verbindlichkeiten.db import Akte, EreignisZeile
from app.module.verbindlichkeiten.domain import EingabeUngueltigError, Ereignis, Ereignistyp
from app.module.verbindlichkeiten.zuordnung import (
    AktenMerkmal,
    Grund,
    Treffer,
    Vorschlag,
    Zuordnung,
    bestaetige,
    kompakt,
    laufende_rate,
    schlage_vor,
    vorschlaege,
)
from tests.datenbank import person

IBAN_A = "DE02120300000000202051"
TAG = date(2025, 2, 3)
IBAN_B = "DE02100500000054540402"
A, B, C = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()


# --- Vorschlag (ohne Datenbank) ---------------------------------------------------------------


def vorschlag(
    iban: str | None,
    zweck: str,
    akten: list[AktenMerkmal],
    betrag: str = "150.00",
    datum: date = TAG,
) -> Vorschlag:
    return schlage_vor(iban, zweck, akten, betrag=Decimal(betrag), datum=datum)


def plan(*eintraege: tuple[date, str | None]) -> tuple[Ereignis, ...]:
    """Ratenplan-Ereignisse: (Tag, Rate) vereinbart, (Tag, None) beendet."""
    return tuple(
        Ereignis(Ereignistyp.RATENPLAN_VEREINBART, tag, rate=Decimal(rate))
        if rate is not None
        else Ereignis(Ereignistyp.RATENPLAN_BEENDET, tag)
        for tag, rate in eintraege
    )


def test_kompakt_ohne_leerzeichen_und_gross_klein() -> None:
    """Banken teilen den Zweck auf mehrere Felder auf; Leerzeichen entstehen mitten im Zeichen."""
    assert kompakt("AZ 47 11/2025\n Rate") == "az4711/2025rate"


def test_aktenzeichen_im_verwendungszweck_auch_zerteilt() -> None:
    akten = [AktenMerkmal(A, IBAN_A, ("AZ-4711",)), AktenMerkmal(B, IBAN_A, ("AZ-0815",))]
    ergebnis = vorschlag(IBAN_A, "Rate November AZ- 47 11", akten)
    assert ergebnis.akte_id == A
    assert ergebnis.treffer == (
        Treffer(A, (Grund.GEGEN_IBAN, Grund.AKTENZEICHEN)),
        Treffer(B, (Grund.GEGEN_IBAN,)),
    )


def test_aktenzeichen_bestimmt_auch_ohne_passende_iban() -> None:
    """Die Bestimmung des Schuldners im Verwendungszweck gilt (§ 366 Abs. 1 BGB)."""
    akten = [AktenMerkmal(A, IBAN_A, ("AZ-4711",)), AktenMerkmal(B, IBAN_B, ())]
    ergebnis = vorschlag(IBAN_B, "AZ-4711", akten)
    assert ergebnis.akte_id == A
    assert ergebnis.treffer == (
        Treffer(A, (Grund.AKTENZEICHEN,)),
        Treffer(B, (Grund.GEGEN_IBAN,)),
    )


def test_iban_einer_einzigen_akte() -> None:
    akten = [AktenMerkmal(A, IBAN_A, ("AZ-4711",)), AktenMerkmal(B, IBAN_B, ("AZ-0815",))]
    ergebnis = vorschlag("de02 1005 0000 0054 5404 02", "Rate", akten)
    assert ergebnis.akte_id == B
    assert ergebnis.treffer == (Treffer(B, (Grund.GEGEN_IBAN,)),)


def test_mehrere_akten_desselben_glaeubigers_ohne_bestimmung() -> None:
    """Kap. 5.3: Fehlt eine Bestimmung, wird die Zahlung zur manuellen Zuordnung vorgelegt."""
    akten = [AktenMerkmal(A, IBAN_A, ("AZ-4711",)), AktenMerkmal(B, IBAN_A, ("AZ-0815",))]
    ergebnis = vorschlag(IBAN_A, "Rate November", akten)
    assert ergebnis.akte_id is None
    assert [t.akte_id for t in ergebnis.treffer] == [A, B]


def test_mehrdeutiges_aktenzeichen() -> None:
    akten = [AktenMerkmal(A, IBAN_A, ("AZ-4711",)), AktenMerkmal(B, IBAN_B, ("AZ-0815",))]
    ergebnis = vorschlag(None, "AZ-4711 und AZ-0815", akten)
    assert ergebnis.akte_id is None
    assert [t.akte_id for t in ergebnis.treffer] == [A, B]


def test_laengeres_aktenzeichen_schliesst_enthaltenes_aus() -> None:
    """„AZ-12“ enthält „AZ-1“; bestimmt ist die Akte mit dem längeren Aktenzeichen."""
    akten = [AktenMerkmal(A, None, ("AZ-1",)), AktenMerkmal(B, None, ("AZ-12",))]
    ergebnis = vorschlag(None, "Zahlung AZ-12", akten)
    assert ergebnis.akte_id == B
    assert ergebnis.treffer == (Treffer(B, (Grund.AKTENZEICHEN,)),)


def test_jedes_aktenzeichen_der_akte_zaehlt() -> None:
    """Die Zuordnung sucht in allen Aktenzeichen einer Akte, auch dem des Vertreters (E-59)."""
    akten = [
        AktenMerkmal(A, IBAN_A, ("AZ-4711", "INK 2025/99")),
        AktenMerkmal(B, IBAN_A, ("AZ-0815",)),
    ]
    ergebnis = vorschlag(IBAN_A, "Rate Zeichen ink 2025 / 99", akten)
    assert ergebnis.akte_id == A
    assert ergebnis.treffer == (
        Treffer(A, (Grund.GEGEN_IBAN, Grund.AKTENZEICHEN)),
        Treffer(B, (Grund.GEGEN_IBAN,)),
    )


def test_zwei_aktenzeichen_derselben_akte_bestimmen_sie_einmal() -> None:
    akten = [AktenMerkmal(A, None, ("AZ-4711", "INK-99")), AktenMerkmal(B, None, ("AZ-0815",))]
    ergebnis = vorschlag(None, "AZ-4711 INK-99", akten)
    assert ergebnis.akte_id == A
    assert ergebnis.treffer == (Treffer(A, (Grund.AKTENZEICHEN,)),)


def test_enthaltenes_aktenzeichen_auch_ueber_mehrere_zeichen_einer_akte() -> None:
    """„INK-12“ der Akte B enthält „INK-1“ der Akte A; nur das längere zählt."""
    akten = [AktenMerkmal(A, None, ("AZ-4711", "INK-1")), AktenMerkmal(B, None, ("INK-12",))]
    ergebnis = vorschlag(None, "Zahlung INK-12", akten)
    assert ergebnis.akte_id == B
    assert ergebnis.treffer == (Treffer(B, (Grund.AKTENZEICHEN,)),)


def test_gleiches_aktenzeichen_an_zwei_akten_ist_mehrdeutig() -> None:
    akten = [AktenMerkmal(A, None, ("DR 1/25",)), AktenMerkmal(B, None, ("AZ-0815", "DR 1/25"))]
    ergebnis = vorschlag(None, "DR 1/25", akten)
    assert ergebnis.akte_id is None
    assert [t.akte_id for t in ergebnis.treffer] == [A, B]


def test_kein_treffer() -> None:
    akten = [AktenMerkmal(A, IBAN_A, ("AZ-4711",)), AktenMerkmal(C, None, (" ",))]
    ergebnis = vorschlag(IBAN_B, "Miete", akten)
    assert ergebnis.akte_id is None
    assert ergebnis.treffer == ()


def test_laufende_rate() -> None:
    """Maßgeblich ist der Ratenplan, der zur Wertstellung läuft (29.11.2026)."""
    ereignisse = plan(
        (date(2024, 1, 10), "100.00"), (date(2024, 6, 1), None), (date(2024, 9, 1), "150.00")
    )
    assert laufende_rate(ereignisse, date(2024, 1, 9)) is None
    assert laufende_rate(ereignisse, date(2024, 1, 10)) == Decimal("100.00")
    assert laufende_rate(ereignisse, date(2024, 6, 1)) is None
    assert laufende_rate(ereignisse, date(2025, 2, 3)) == Decimal("150.00")
    ohne_rate = (Ereignis(Ereignistyp.RATENPLAN_VEREINBART, date(2024, 1, 10)),)
    assert laufende_rate(ohne_rate, date(2025, 2, 3)) is None


def test_rate_entscheidet_zwischen_akten_mit_gleicher_iban() -> None:
    akten = [
        AktenMerkmal(A, IBAN_A, ("AZ-4711",), plan((date(2024, 1, 1), "100.00"))),
        AktenMerkmal(B, IBAN_A, ("AZ-0815",), plan((date(2024, 1, 1), "150.00"))),
    ]
    ergebnis = vorschlag(IBAN_A, "Rate November", akten, betrag="150.00")
    assert ergebnis.akte_id == B
    assert ergebnis.treffer == (
        Treffer(A, (Grund.GEGEN_IBAN,)),
        Treffer(B, (Grund.GEGEN_IBAN, Grund.RATE)),
    )


def test_rate_nie_ohne_iban() -> None:
    """Sonst passte jede gleich hohe Abbuchung (29.11.2026)."""
    akten = [AktenMerkmal(A, IBAN_A, ("AZ-4711",), plan((date(2024, 1, 1), "150.00")))]
    ergebnis = vorschlag(IBAN_B, "Miete", akten, betrag="150.00")
    assert ergebnis.akte_id is None
    assert ergebnis.treffer == ()


def test_rate_bei_einziger_iban_akte_als_grund() -> None:
    akten = [AktenMerkmal(A, IBAN_A, (), plan((date(2024, 1, 1), "150.00")))]
    ergebnis = vorschlag(IBAN_A, "Rate", akten, betrag="150.00")
    assert ergebnis.akte_id == A
    assert ergebnis.treffer == (Treffer(A, (Grund.GEGEN_IBAN, Grund.RATE)),)


def test_beendeter_oder_spaeterer_ratenplan_zaehlt_nicht() -> None:
    akten = [
        AktenMerkmal(A, IBAN_A, (), plan((date(2024, 1, 1), "150.00"), (date(2025, 1, 1), None))),
        AktenMerkmal(B, IBAN_A, (), plan((date(2025, 3, 1), "150.00"))),
    ]
    ergebnis = vorschlag(IBAN_A, "Rate", akten, betrag="150.00")
    assert ergebnis.akte_id is None
    assert all(Grund.RATE not in t.gruende for t in ergebnis.treffer)


def test_rate_passt_bei_mehreren_akten() -> None:
    akten = [
        AktenMerkmal(A, IBAN_A, (), plan((date(2024, 1, 1), "150.00"))),
        AktenMerkmal(B, IBAN_A, (), plan((date(2024, 1, 1), "150.0"))),
    ]
    assert vorschlag(IBAN_A, "Rate", akten, betrag="150.00").akte_id is None


def test_aktenzeichen_vor_rate() -> None:
    """§ 366 Abs. 1 BGB: Die Bestimmung des Schuldners geht vor (unverändert)."""
    akten = [
        AktenMerkmal(A, IBAN_A, ("AZ-4711",), plan((date(2024, 1, 1), "100.00"))),
        AktenMerkmal(B, IBAN_A, ("AZ-0815",), plan((date(2024, 1, 1), "150.00"))),
    ]
    assert vorschlag(IBAN_A, "AZ-4711", akten, betrag="150.00").akte_id == A


# --- Mit Datenbank ----------------------------------------------------------------------------


class Haushalt:
    def __init__(self, session: Session) -> None:
        self.session = session
        self.id = lege_haushalt_an(session, betriebsart="einzel", bundesland="SH").id
        self.person_id = person(session, self.id)

    def akte(self, iban: str | None, aktenzeichen: str | None) -> uuid.UUID:
        glaeubiger = lege_glaeubiger_an(
            self.session,
            haushalt_id=self.id,
            angelegt_von=self.person_id,
            name="Muster Inkasso",
            iban=iban,
        )
        return lege_akte_an(
            self.session,
            haushalt_id=self.id,
            eigentuemer_id=self.person_id,
            glaeubiger_id=glaeubiger,
            aktenzeichen_glaeubiger=aktenzeichen,
        )

    def lauf(self, *zwecke: str, betrag: str = "150.00") -> ImportLauf:
        return importiere(
            self.session,
            haushalt_id=self.id,
            benutzer_id=self.person_id,
            umsaetze=[
                Umsatz(
                    buchungstag=date(2025, 2, 3),
                    valuta=date(2025, 2, 4),
                    betrag=Decimal(betrag),
                    richtung=Richtung.BELASTUNG,
                    gegen_name="Muster Inkasso GmbH",
                    gegen_iban=IBAN_A,
                    verwendungszweck=zweck,
                )
                for zweck in zwecke
            ],
            dateiformat=Format.CAMT053,
            profil_name=None,
            wertstellung_aus=WertstellungAus.BUCHUNGSTAG,
        )

    def zeile(self, lauf: ImportLauf, nummer: int = 0) -> uuid.UUID:
        return kandidaten(self.session, lauf)[nummer].zeile.id


def zahlungen(session: Session, akte_id: uuid.UUID) -> list[tuple[date, Decimal]]:
    akte = session.get(Akte, akte_id)
    assert akte is not None
    inhalt = lade_akte(session, haushalt_id=akte.haushalt_id, akte_id=akte_id)
    return [(z.datum, z.betrag) for z in inhalt.zahlungen]


def test_vorschlaege_eines_laufs(session: Session) -> None:
    haushalt = Haushalt(session)
    erste = haushalt.akte(IBAN_A, "AZ 4711")
    zweite = haushalt.akte(IBAN_A, "AZ 0815")
    lauf = haushalt.lauf("Rate AZ47 11", "Rate ohne Zeichen")
    ergebnis = vorschlaege(session, haushalt.id, lauf.id)
    assert [v.zeile_id for v in ergebnis] == [haushalt.zeile(lauf, 0), haushalt.zeile(lauf, 1)]
    assert ergebnis[0].vorschlag.akte_id == erste
    assert ergebnis[1].vorschlag.akte_id is None
    assert {t.akte_id for t in ergebnis[1].vorschlag.treffer} == {erste, zweite}


def test_vorschlaege_mit_rate(session: Session) -> None:
    haushalt = Haushalt(session)
    erste = haushalt.akte(IBAN_A, "AZ 4711")
    zweite = haushalt.akte(IBAN_A, "AZ 0815")
    for akte, rate in ((erste, "100.00"), (zweite, "150.00")):
        erfasse_ereignis(
            session,
            akte_id=akte,
            ereignis=Ereignis(
                Ereignistyp.RATENPLAN_VEREINBART, date(2024, 1, 1), rate=Decimal(rate)
            ),
        )
    lauf = haushalt.lauf("Rate November")
    (ergebnis,) = vorschlaege(session, haushalt.id, lauf.id)
    assert ergebnis.vorschlag.akte_id == zweite
    assert Treffer(zweite, (Grund.GEGEN_IBAN, Grund.RATE)) in ergebnis.vorschlag.treffer


def test_vorschlaege_nur_fuer_offene_zeilen(session: Session) -> None:
    haushalt = Haushalt(session)
    akte = haushalt.akte(IBAN_A, "AZ-4711")
    lauf = haushalt.lauf("AZ-4711", "AZ-4711 Rate 2", betrag="150.00")
    bestaetige(
        session,
        haushalt_id=haushalt.id,
        zeile_id=haushalt.zeile(lauf),
        zuordnungen=[Zuordnung(akte, Decimal("150.00"))],
    )
    assert [v.zeile_id for v in vorschlaege(session, haushalt.id, lauf.id)] == [
        haushalt.zeile(lauf, 1)
    ]


def test_bestaetigung_bucht_zahlung_und_markiert_die_zeile(session: Session) -> None:
    """Kap. 8, Schritt 6: Erst nach Bestätigung entstehen Buchung und Ereignis zahlung."""
    haushalt = Haushalt(session)
    akte = haushalt.akte(IBAN_A, "AZ-4711")
    lauf = haushalt.lauf("AZ-4711")
    assert zahlungen(session, akte) == []
    ereignisse = bestaetige(
        session,
        haushalt_id=haushalt.id,
        zeile_id=haushalt.zeile(lauf),
        zuordnungen=[Zuordnung(akte, Decimal("150.00"))],
    )
    assert len(ereignisse) == 1
    ereignis = session.get(EreignisZeile, ereignisse[0])
    assert ereignis is not None
    assert (ereignis.typ, ereignis.datum) == (Ereignistyp.ZAHLUNG.value, date(2025, 2, 3))
    assert zahlungen(session, akte) == [(date(2025, 2, 3), Decimal("150.00"))]
    assert kandidaten(session, lauf)[0].zeile.status == "gebucht"


def test_bestaetigung_aufgeteilt_auf_zwei_akten(session: Session) -> None:
    """Je Akte eine Buchung und ein Ereignis (Kap. 8, Schritt 6)."""
    haushalt = Haushalt(session)
    erste = haushalt.akte(IBAN_A, "AZ-4711")
    zweite = haushalt.akte(IBAN_A, "AZ-0815")
    lauf = haushalt.lauf("AZ-4711 AZ-0815")
    ereignisse = bestaetige(
        session,
        haushalt_id=haushalt.id,
        zeile_id=haushalt.zeile(lauf),
        zuordnungen=[Zuordnung(erste, Decimal("100.00")), Zuordnung(zweite, Decimal("50.00"))],
    )
    assert len(ereignisse) == 2
    assert zahlungen(session, erste) == [(date(2025, 2, 3), Decimal("100.00"))]
    assert zahlungen(session, zweite) == [(date(2025, 2, 3), Decimal("50.00"))]


@pytest.mark.parametrize(
    "betraege",
    [[], ["140.00"], ["100.00", "60.00"], ["150.00", "0.00"]],
)
def test_aufteilung_muss_aufgehen(session: Session, betraege: list[str]) -> None:
    haushalt = Haushalt(session)
    akten = [haushalt.akte(IBAN_A, f"AZ-{n}") for n in range(len(betraege))]
    lauf = haushalt.lauf("Rate")
    with pytest.raises(EingabeUngueltigError):
        bestaetige(
            session,
            haushalt_id=haushalt.id,
            zeile_id=haushalt.zeile(lauf),
            zuordnungen=[Zuordnung(a, Decimal(b)) for a, b in zip(akten, betraege, strict=True)],
        )
    assert all(zahlungen(session, a) == [] for a in akten)


def test_akte_doppelt_genannt(session: Session) -> None:
    haushalt = Haushalt(session)
    akte = haushalt.akte(IBAN_A, "AZ-4711")
    lauf = haushalt.lauf("AZ-4711")
    with pytest.raises(EingabeUngueltigError):
        bestaetige(
            session,
            haushalt_id=haushalt.id,
            zeile_id=haushalt.zeile(lauf),
            zuordnungen=[Zuordnung(akte, Decimal("75.00")), Zuordnung(akte, Decimal("75.00"))],
        )


def test_akte_eines_anderen_haushalts(session: Session) -> None:
    haushalt = Haushalt(session)
    fremd = Haushalt(session).akte(IBAN_A, "AZ-4711")
    lauf = haushalt.lauf("AZ-4711")
    with pytest.raises(AkteUnbekanntError):
        bestaetige(
            session,
            haushalt_id=haushalt.id,
            zeile_id=haushalt.zeile(lauf),
            zuordnungen=[Zuordnung(fremd, Decimal("150.00"))],
        )


def test_zeile_eines_anderen_haushalts(session: Session) -> None:
    haushalt = Haushalt(session)
    anderer = Haushalt(session)
    akte = anderer.akte(IBAN_A, "AZ-4711")
    lauf = haushalt.lauf("AZ-4711")
    with pytest.raises(ZeileUnbekanntError):
        bestaetige(
            session,
            haushalt_id=anderer.id,
            zeile_id=haushalt.zeile(lauf),
            zuordnungen=[Zuordnung(akte, Decimal("150.00"))],
        )


def test_duplikat_nur_mit_bestaetigung(session: Session) -> None:
    """Duplikate werden nur markiert; der Nutzer entscheidet (Entscheidung vom 26.11.2026)."""
    haushalt = Haushalt(session)
    akte = haushalt.akte(IBAN_A, "AZ-4711")
    lauf = haushalt.lauf("AZ-4711", "AZ-4711")
    erste, zweite = haushalt.zeile(lauf, 0), haushalt.zeile(lauf, 1)
    zuordnung = [Zuordnung(akte, Decimal("150.00"))]
    bestaetige(session, haushalt_id=haushalt.id, zeile_id=erste, zuordnungen=zuordnung)
    with pytest.raises(ZeileNichtBuchbarError, match="Duplikat"):
        bestaetige(session, haushalt_id=haushalt.id, zeile_id=zweite, zuordnungen=zuordnung)
    # Die abgelehnte Bestätigung hinterlässt keine Zahlung.
    assert zahlungen(session, akte) == [(date(2025, 2, 3), Decimal("150.00"))]
    bestaetige(
        session,
        haushalt_id=haushalt.id,
        zeile_id=zweite,
        zuordnungen=zuordnung,
        duplikat_bestaetigt=True,
    )
    assert len(zahlungen(session, akte)) == 2


def test_abgeschlossener_lauf(session: Session) -> None:
    haushalt = Haushalt(session)
    akte = haushalt.akte(IBAN_A, "AZ-4711")
    lauf = haushalt.lauf("AZ-4711", "AZ-4711 Rate 2")
    erste = haushalt.zeile(lauf)
    zuordnung = [Zuordnung(akte, Decimal("150.00"))]
    bestaetige(session, haushalt_id=haushalt.id, zeile_id=erste, zuordnungen=zuordnung)
    schliesse_ab(session, haushalt.id, lauf.id)
    with pytest.raises(LaufAbgeschlossenError):
        bestaetige(session, haushalt_id=haushalt.id, zeile_id=erste, zuordnungen=zuordnung)
    anzahl = session.scalars(select(EreignisZeile).where(EreignisZeile.akte_id == akte)).all()
    assert len(anzahl) == 1
