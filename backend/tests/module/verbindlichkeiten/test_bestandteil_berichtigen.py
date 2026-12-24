# SPDX-License-Identifier: AGPL-3.0-or-later
"""Bestandteil berichtigen und stornieren (Fachkonzept Kap. 4.1, 4.3; E-25, E-26, E-58).

Ein Erfassungsfehler wird durch Storno und Neubuchung korrigiert; keine Buchung ändert sich. Für
einen festgeschriebenen Zeitraum gleicht die nächste Festschreibung aus. Alle Daten sind erfunden.
"""

import uuid
from datetime import date
from decimal import Decimal

import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.kern.ledger import Buchung, Konto, Posting
from app.kern.stammdaten import lade_basiszinsreihe
from app.kern.zeit import heute
from app.module.verbindlichkeiten.akten import (
    Akteninhalt,
    berichtige_bestandteil,
    erfasse_ereignis,
    erfasse_zahlung,
    festschreibe,
    lade_akte,
    lege_bestandteil_an,
    lege_zinsregel_an,
    storniere_bestandteil,
    teile_nebenforderung_auf,
)
from app.module.verbindlichkeiten.db import AkteKonto, BestandteilZeile
from app.module.verbindlichkeiten.domain import (
    Bestandteil,
    Bestandteilart,
    EingabeUngueltigError,
    Ereignis,
    Ereignistyp,
    Erlassumfang,
    Zahlung,
    Zinsregel,
    Zinsregeltyp,
)
from app.rechenwerk.berechnung import berechne
from tests.module.verbindlichkeiten.test_akten import ENTSTANDEN, HF, neue_akte

T = date
D = Decimal
STICHTAG = T(2024, 6, 30)
FAELLIG = T(2024, 1, 31)
KOSTEN = Bestandteil("mahnkosten", Bestandteilart.KOSTEN_VORGERICHTLICH, D("40.00"), (), ENTSTANDEN)


def akte(session: Session, *teile: Bestandteil) -> tuple[uuid.UUID, uuid.UUID]:
    haushalt_id, akte_id = neue_akte(session)
    for teil in teile:
        lege_bestandteil_an(session, akte_id=akte_id, bestandteil=teil)
    return haushalt_id, akte_id


def berichtige(
    session: Session,
    akte_id: uuid.UUID,
    kennung: str = "hauptforderung",
    betrag: str = "1000.00",
    entstanden: date | None = ENTSTANDEN,
    faellig: date | None = FAELLIG,
) -> None:
    berichtige_bestandteil(
        session,
        akte_id=akte_id,
        kennung=kennung,
        betrag=D(betrag),
        entstanden_am=entstanden,
        faellig_am=faellig,
        kenntnis_am=None,
    )


def buchungen(session: Session, akte_id: uuid.UUID, kennung: str) -> list[tuple[str, Decimal]]:
    """Art und Betrag jeder Buchung auf dem Konto des Bestandteils in der Folge der Erfassung."""
    return [
        (art, betrag)
        for art, betrag in session.execute(
            select(Buchung.art, Posting.betrag)
            .join(Posting, Posting.buchung_id == Buchung.id)
            .join(BestandteilZeile, BestandteilZeile.konto_id == Posting.konto_id)
            .where(BestandteilZeile.akte_id == akte_id, BestandteilZeile.kennung == kennung)
            .order_by(Buchung.erfasst_am, Buchung.storno_von.nulls_last(), Posting.betrag)
        )
    ]


def salden(session: Session, akte_id: uuid.UUID) -> dict[str, Decimal]:
    """Summe je Konto der Akte über alle Buchungen."""
    zeilen = session.execute(
        select(Konto.bezeichnung, func.sum(Posting.betrag))
        .join(Posting, Posting.konto_id == Konto.id)
        .join(AkteKonto, AkteKonto.konto_id == Konto.id)
        .where(AkteKonto.akte_id == akte_id)
        .group_by(Konto.id, Konto.bezeichnung)
    )
    return {zeile[0]: zeile[1] for zeile in zeilen}


def schreibe_fest(session: Session, haushalt_id: uuid.UUID, akte_id: uuid.UUID, tag: date) -> None:
    festschreibe(
        session,
        haushalt_id=haushalt_id,
        akte_id=akte_id,
        stichtag=tag,
        heute=heute(),
        reihe=lade_basiszinsreihe(),
    )


def gesamt(inhalt: Akteninhalt) -> Decimal:
    return berechne(
        inhalt.parameter,
        inhalt.bestandteile,
        inhalt.zahlungen,
        STICHTAG,
        lade_basiszinsreihe(),
        inhalt.erlasse,
    ).gesamt


def test_berichtigen_storniert_und_bucht_neu(session: Session) -> None:
    haushalt_id, akte_id = akte(session, HF)
    berichtige(session, akte_id, betrag="1200.50", entstanden=T(2024, 1, 20))
    gebucht = buchungen(session, akte_id, "hauptforderung")
    assert sorted(gebucht) == [
        ("kern.storno", D("1000.00")),
        ("verbindlichkeiten.entstehung", D("-1200.50")),
        ("verbindlichkeiten.entstehung", D("-1000.00")),
    ]
    inhalt = lade_akte(session, haushalt_id=haushalt_id, akte_id=akte_id)
    (teil,) = inhalt.bestandteile
    assert (teil.betrag, teil.entstanden_am) == (D("1200.50"), T(2024, 1, 20))
    assert teil.zinsregeln == HF.zinsregeln
    assert inhalt.storniert == ()


def test_nur_faelligkeit_bucht_nichts(session: Session) -> None:
    haushalt_id, akte_id = akte(session, HF)
    berichtige(session, akte_id, faellig=T(2024, 2, 15))
    assert buchungen(session, akte_id, "hauptforderung") == [
        ("verbindlichkeiten.entstehung", D("-1000.00"))
    ]
    (teil,) = lade_akte(session, haushalt_id=haushalt_id, akte_id=akte_id).bestandteile
    assert teil.faellig_am == T(2024, 2, 15)


def test_mehrmals_berichtigen(session: Session) -> None:
    _, akte_id = akte(session, HF)
    berichtige(session, akte_id, betrag="1100.00")
    berichtige(session, akte_id, betrag="900.00")
    assert salden(session, akte_id)["hauptforderung"] == D("-900.00")


def test_stornieren_laesst_den_bestandteil_sichtbar(session: Session) -> None:
    haushalt_id, akte_id = akte(session, HF, KOSTEN)
    storniere_bestandteil(session, akte_id=akte_id, kennung="hauptforderung")
    inhalt = lade_akte(session, haushalt_id=haushalt_id, akte_id=akte_id)
    assert [b.kennung for b in inhalt.bestandteile] == ["mahnkosten"]
    ((storniert, tag),) = inhalt.storniert
    assert (storniert.kennung, storniert.betrag, tag) == ("hauptforderung", D("1000.00"), heute())
    assert gesamt(inhalt) == D("40.00")


@pytest.mark.parametrize("stornieren", [True, False])
def test_festgeschriebener_zeitraum_wird_ausgeglichen(session: Session, stornieren: bool) -> None:
    """Nach der nächsten Festschreibung stehen die Konten so, als wäre es von Anfang an richtig
    erfasst; die alten Buchungen der Festschreibung bleiben (E-25)."""
    haushalt_id, akte_id = akte(session, HF, KOSTEN)
    erfasse_zahlung(session, akte_id=akte_id, zahlung=Zahlung(T(2024, 3, 15), D("30.00")))
    schreibe_fest(session, haushalt_id, akte_id, T(2024, 3, 31))
    if stornieren:
        storniere_bestandteil(session, akte_id=akte_id, kennung="hauptforderung")
    else:
        berichtige(session, akte_id, betrag="1500.00")
    storno = session.scalars(
        select(Buchung)
        .join(Posting, Posting.buchung_id == Buchung.id)
        .join(BestandteilZeile, BestandteilZeile.konto_id == Posting.konto_id)
        .where(BestandteilZeile.akte_id == akte_id, Buchung.art == "kern.storno")
    ).one()
    assert (storno.buchungsdatum, storno.wertstellung) == (heute(), ENTSTANDEN)
    schreibe_fest(session, haushalt_id, akte_id, STICHTAG)

    berichtigt = Bestandteil(
        HF.kennung, HF.art, D("1500.00"), HF.zinsregeln, ENTSTANDEN, faellig_am=FAELLIG
    )
    richtig = [KOSTEN] if stornieren else [berichtigt, KOSTEN]
    vergleich_haushalt, vergleich = akte(session, *richtig)
    erfasse_zahlung(session, akte_id=vergleich, zahlung=Zahlung(T(2024, 3, 15), D("30.00")))
    schreibe_fest(session, vergleich_haushalt, vergleich, STICHTAG)
    erwartet = salden(session, vergleich)
    ist = salden(session, akte_id)
    assert {k: v for k, v in ist.items() if v != 0} == {k: v for k, v in erwartet.items() if v != 0}


def test_erlass_mit_genanntem_bestandteil_lehnt_ab(session: Session) -> None:
    _, akte_id = akte(session, HF, KOSTEN)
    erlass = Ereignis(
        Ereignistyp.ERLASS,
        T(2024, 5, 2),
        umfang=Erlassumfang.BETRAG,
        betrag=D("40.00"),
        bestandteile=("mahnkosten",),
    )
    erfasse_ereignis(session, akte_id=akte_id, ereignis=erlass)
    with pytest.raises(EingabeUngueltigError, match="Ein Erlass nennt"):
        storniere_bestandteil(session, akte_id=akte_id, kennung="mahnkosten")
    with pytest.raises(EingabeUngueltigError, match="Ein Erlass nennt"):
        berichtige(session, akte_id, "mahnkosten", "50.00")
    # Ohne neue Buchung bleibt der Erlass eindeutig, ebenso bei einem anderen Bestandteil.
    berichtige(session, akte_id, "mahnkosten", "40.00", faellig=T(2024, 2, 1))
    storniere_bestandteil(session, akte_id=akte_id, kennung="hauptforderung")


def test_zinsen_vor_dem_neuen_tag_lehnen_ab(session: Session) -> None:
    _, akte_id = akte(session, HF)
    with pytest.raises(EingabeUngueltigError, match=r"beginnen am 01\.02\.2024"):
        berichtige(session, akte_id, entstanden=T(2024, 2, 2))
    berichtige(session, akte_id, entstanden=T(2024, 2, 1))


def test_stornierter_bestandteil_nimmt_nichts_mehr_an(session: Session) -> None:
    _, akte_id = akte(session, HF, KOSTEN)
    storniere_bestandteil(session, akte_id=akte_id, kennung="mahnkosten")
    regel = Zinsregel(Zinsregeltyp.FEST, ab=T(2024, 2, 1), satz=D(4))
    erlass = Ereignis(
        Ereignistyp.ERLASS,
        T(2024, 5, 2),
        umfang=Erlassumfang.BETRAG,
        betrag=D("1.00"),
        bestandteile=("mahnkosten",),
    )
    with pytest.raises(EingabeUngueltigError, match="schon storniert"):
        storniere_bestandteil(session, akte_id=akte_id, kennung="mahnkosten")
    with pytest.raises(EingabeUngueltigError, match="schon storniert"):
        berichtige(session, akte_id, "mahnkosten", "50.00")
    with pytest.raises(EingabeUngueltigError, match="schon storniert"):
        lege_zinsregel_an(session, akte_id=akte_id, kennung="mahnkosten", regel=regel)
    with pytest.raises(EingabeUngueltigError, match="storniert oder aufgeteilt"):
        erfasse_ereignis(session, akte_id=akte_id, ereignis=erlass)
    with pytest.raises(EingabeUngueltigError, match="stornierten Bestandteil mit dieser Kennung"):
        lege_bestandteil_an(session, akte_id=akte_id, bestandteil=KOSTEN)


def test_unbekannter_bestandteil_und_betrag_null(session: Session) -> None:
    _, akte_id = akte(session, HF)
    with pytest.raises(EingabeUngueltigError, match="gibt es in der Akte nicht"):
        berichtige(session, akte_id, "zinsen")
    with pytest.raises(EingabeUngueltigError, match="positiv"):
        berichtige(session, akte_id, betrag="0.00")


def test_nebenforderung_berichtigen_und_dann_aufteilen(session: Session) -> None:
    """Die Aufteilung storniert die geltende Buchung, nicht die schon stornierte (E-65)."""
    offen = Bestandteil("neben", Bestandteilart.NEBENFORDERUNG_UNAUFGETEILT, D("250.00"))
    haushalt_id, akte_id = akte(session, HF, offen)
    berichtige(session, akte_id, "neben", "260.00", None, None)
    teil = Bestandteil("zinsen", Bestandteilart.ZINSEN, D("260.00"))
    teile_nebenforderung_auf(
        session, akte_id=akte_id, kennung="neben", teile=[teil], tag=T(2026, 11, 2)
    )
    inhalt = lade_akte(session, haushalt_id=haushalt_id, akte_id=akte_id)
    assert [b.kennung for b, _ in inhalt.aufgeteilt] == ["neben"]
    assert inhalt.storniert == ()
    assert salden(session, akte_id)["neben"] == 0
    with pytest.raises(EingabeUngueltigError, match="schon storniert oder aufgeteilt"):
        berichtige(session, akte_id, "neben", "270.00", None, None)
