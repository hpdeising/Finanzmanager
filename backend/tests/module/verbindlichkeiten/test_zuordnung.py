# SPDX-License-Identifier: AGPL-3.0-or-later
"""Zuordnung importierter Zahlungen zu Akten (Fachkonzept Kap. 8, 5.3).

Zuordnungsregeln nach Kap. 8: Gegen-IBAN des Gläubigers und Aktenzeichen im
Verwendungszweck. Bestimmt der Verwendungszweck eine Akte, gilt sie (§ 366 Abs. 1 BGB,
Kap. 5.3); fehlt eine Bestimmung bei mehreren Akten, wird manuell zugeordnet. Gebucht wird
erst nach Bestätigung. Alle Namen, IBANs und Beträge sind erfunden.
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
    lade_akte,
    lege_akte_an,
    lege_glaeubiger_an,
)
from app.module.verbindlichkeiten.db import Akte, EreignisZeile
from app.module.verbindlichkeiten.domain import EingabeUngueltigError, Ereignistyp
from app.module.verbindlichkeiten.zuordnung import (
    AktenMerkmal,
    Grund,
    Treffer,
    Zuordnung,
    bestaetige,
    kompakt,
    schlage_vor,
    vorschlaege,
)

IBAN_A = "DE02120300000000202051"
IBAN_B = "DE02100500000054540402"
A, B, C = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()


# --- Vorschlag (ohne Datenbank) ---------------------------------------------------------------


def test_kompakt_ohne_leerzeichen_und_gross_klein() -> None:
    """Banken teilen den Zweck auf mehrere Felder auf; Leerzeichen entstehen mitten im Zeichen."""
    assert kompakt("AZ 47 11/2025\n Rate") == "az4711/2025rate"


def test_aktenzeichen_im_verwendungszweck_auch_zerteilt() -> None:
    akten = [AktenMerkmal(A, IBAN_A, "AZ-4711"), AktenMerkmal(B, IBAN_A, "AZ-0815")]
    vorschlag = schlage_vor(IBAN_A, "Rate November AZ- 47 11", akten)
    assert vorschlag.akte_id == A
    assert vorschlag.treffer == (
        Treffer(A, (Grund.GEGEN_IBAN, Grund.AKTENZEICHEN)),
        Treffer(B, (Grund.GEGEN_IBAN,)),
    )


def test_aktenzeichen_bestimmt_auch_ohne_passende_iban() -> None:
    """Die Bestimmung des Schuldners im Verwendungszweck gilt (§ 366 Abs. 1 BGB)."""
    akten = [AktenMerkmal(A, IBAN_A, "AZ-4711"), AktenMerkmal(B, IBAN_B, None)]
    vorschlag = schlage_vor(IBAN_B, "AZ-4711", akten)
    assert vorschlag.akte_id == A
    assert vorschlag.treffer == (
        Treffer(A, (Grund.AKTENZEICHEN,)),
        Treffer(B, (Grund.GEGEN_IBAN,)),
    )


def test_iban_einer_einzigen_akte() -> None:
    akten = [AktenMerkmal(A, IBAN_A, "AZ-4711"), AktenMerkmal(B, IBAN_B, "AZ-0815")]
    vorschlag = schlage_vor("de02 1005 0000 0054 5404 02", "Rate", akten)
    assert vorschlag.akte_id == B
    assert vorschlag.treffer == (Treffer(B, (Grund.GEGEN_IBAN,)),)


def test_mehrere_akten_desselben_glaeubigers_ohne_bestimmung() -> None:
    """Kap. 5.3: Fehlt eine Bestimmung, wird die Zahlung zur manuellen Zuordnung vorgelegt."""
    akten = [AktenMerkmal(A, IBAN_A, "AZ-4711"), AktenMerkmal(B, IBAN_A, "AZ-0815")]
    vorschlag = schlage_vor(IBAN_A, "Rate November", akten)
    assert vorschlag.akte_id is None
    assert [t.akte_id for t in vorschlag.treffer] == [A, B]


def test_mehrdeutiges_aktenzeichen() -> None:
    akten = [AktenMerkmal(A, IBAN_A, "AZ-4711"), AktenMerkmal(B, IBAN_B, "AZ-0815")]
    vorschlag = schlage_vor(None, "AZ-4711 und AZ-0815", akten)
    assert vorschlag.akte_id is None
    assert [t.akte_id for t in vorschlag.treffer] == [A, B]


def test_laengeres_aktenzeichen_schliesst_enthaltenes_aus() -> None:
    """„AZ-12“ enthält „AZ-1“; bestimmt ist die Akte mit dem längeren Aktenzeichen."""
    akten = [AktenMerkmal(A, None, "AZ-1"), AktenMerkmal(B, None, "AZ-12")]
    vorschlag = schlage_vor(None, "Zahlung AZ-12", akten)
    assert vorschlag.akte_id == B
    assert vorschlag.treffer == (Treffer(B, (Grund.AKTENZEICHEN,)),)


def test_kein_treffer() -> None:
    akten = [AktenMerkmal(A, IBAN_A, "AZ-4711"), AktenMerkmal(C, None, " ")]
    vorschlag = schlage_vor(IBAN_B, "Miete", akten)
    assert vorschlag.akte_id is None
    assert vorschlag.treffer == ()


# --- Mit Datenbank ----------------------------------------------------------------------------


class Haushalt:
    def __init__(self, session: Session) -> None:
        self.session = session
        self.id = lege_haushalt_an(session, betriebsart="einzel", bundesland="SH").id

    def akte(self, iban: str | None, aktenzeichen: str | None) -> uuid.UUID:
        glaeubiger = lege_glaeubiger_an(
            self.session, haushalt_id=self.id, name="Muster Inkasso", iban=iban
        )
        return lege_akte_an(
            self.session,
            haushalt_id=self.id,
            glaeubiger_id=glaeubiger,
            aktenzeichen_glaeubiger=aktenzeichen,
        )

    def lauf(self, *zwecke: str, betrag: str = "150.00") -> ImportLauf:
        return importiere(
            self.session,
            haushalt_id=self.id,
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
