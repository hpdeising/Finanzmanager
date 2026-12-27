# SPDX-License-Identifier: AGPL-3.0-or-later
"""Alle Unterkonten samt „noch nicht zugeordnet“ ergeben nach jeder Zeile den Kontostand der Bank
(Fachkonzept Kap. 5.10, 12; E-78).

hypothesis erzeugt eine Folge von Bewegungen in Töpfe, aus ihnen heraus und in zwei Währungen,
schneidet sie in überlappende Auszüge, legt sie in beliebiger Reihenfolge vor und verschiebt danach
Umsätze. Alle Daten sind erfunden.
"""

import secrets
from collections import defaultdict
from contextlib import suppress
from datetime import date, timedelta
from decimal import Decimal
from random import Random

from hypothesis import given
from hypothesis import strategies as st
from sqlalchemy import Engine, func, select, text
from sqlalchemy.orm import Session

from app.kern.ledger import Posting, salden
from app.kern.sicherheit import Schluesselbund, person
from app.module.konten.auszug.einlesen import lies_ein
from app.module.konten.auszug.plan import Auszug
from app.module.konten.auszug.revolut import VORLAGE
from app.module.konten.db import Bankkonto, Umsatzstand, UmsatzZeile
from app.module.konten.fehler import NichtMoeglichError
from app.module.konten.toepfe import teile_auf, verschiebe, verteile
from tests.datenbank import DB_EINSTELLUNGEN, roh_haushalt, sitzung_mit_rollback
from tests.datenbank import person as roh_person
from tests.module.konten.revolutdatei import ERSPARTES, GIRO, Auszugsbau, als_datei

TAG = date(2025, 3, 3)
TOEPFE = ("Urlaub", "Rad von Anna", "Käse & Brot")
SPAET = date(2099, 1, 1)
bewegungen = st.lists(
    st.tuples(
        st.sampled_from(["zahlen", "sparen", "entnehmen", "gebuehr"]),
        st.sampled_from(["5.00", "5.00", "7.50", "20.00"]),
        st.sampled_from(TOEPFE),
        st.sampled_from(["EUR", "USD"]),
        st.integers(0, 1),
    ),
    min_size=1,
    max_size=14,
)


def _baue(folge: list[tuple[str, str, str, str, int]], anfang: int) -> Auszugsbau:
    bau = Auszugsbau(Giro="1000.00", Erspartes=str(anfang))
    tag = TAG
    for art, betrag, topf, waehrung, weiter in folge:
        tag += timedelta(days=weiter)
        bau.am(tag.isoformat())  # Vieles geschieht in derselben Sekunde.
        if art == "zahlen":
            bau.zeile(f"-{betrag}", waehrung=waehrung)
        elif art == "gebuehr":
            bau.zeile("0.00", "Gebühr", waehrung=waehrung, gebuehr=betrag)
        elif art == "sparen":
            bau.sparen(betrag, topf, waehrung)
        else:
            bau.entnehmen(betrag, waehrung)
    return bau


@given(
    folge=bewegungen,
    anfang=st.sampled_from([0, 50]),
    schnitt=st.tuples(st.integers(0, 27), st.integers(0, 27)),
    neueres_zuerst=st.booleans(),
    saat=st.integers(0, 999),
)
@DB_EINSTELLUNGEN
def test_summe_ist_nach_jeder_zeile_der_kontostand_der_bank(
    app_engine: Engine,
    folge: list[tuple[str, str, str, str, int]],
    anfang: int,
    schnitt: tuple[int, int],
    saat: int,
    *,
    neueres_zuerst: bool,
) -> None:
    bau, zufall = _baue(folge, anfang), Random(saat)  # noqa: S311 - nur Testdaten
    von, bis = sorted(n % (len(bau.zeilen) + 1) for n in schnitt)
    # Zwei Auszüge, die sich zwischen ``von`` und ``bis`` überlappen und zusammen alles enthalten.
    # Eine Bank beginnt einen Auszug am Anfang eines Tages; enden kann er mitten darin.
    von = min(von, len(bau.zeilen) - 1)
    while von and bau.zeilen[von - 1][3][:10] == bau.zeilen[von][3][:10]:
        von -= 1
    auszuege = [bau.zeilen[: max(bis, 1)], bau.zeilen[von:]]
    if neueres_zuerst:
        auszuege.reverse()
    with sitzung_mit_rollback(app_engine) as session:
        wer = person(session, roh_person(session, roh_haushalt(session)))
        bund = Schluesselbund(1, secrets.token_bytes(32))
        for zeilen in auszuege:
            datei = VORLAGE.lies(als_datei(zeilen))
            # Wo sich ein Auszug mitten in einer Sekunde teilt, ist die Reihenfolge nicht zu
            # erkennen; die Kette reißt trotzdem nie.
            assert datei.luecken == ()
            lies_ein(session, person=wer, bund=bund, auszug=Auszug(datei))
        assert _umsaetze(session) == len(bau.zeilen)
        _pruefe(session, bau)

        # Danach beliebig umräumen: Die Summe bleibt.
        for konto in session.scalars(select(Bankkonto).where(~Bankkonto.topf)).all():
            toepfe = session.scalars(
                select(Bankkonto).where(Bankkonto.hauptkonto_id == konto.id, Bankkonto.topf)
            ).all()
            orte = [konto, *toepfe]
            for zeile in session.scalars(
                select(UmsatzZeile).where(
                    UmsatzZeile.bankkonto_id.in_([o.id for o in orte]),
                    UmsatzZeile.stand == Umsatzstand.GEBUCHT.value,
                )
            ).all():
                if zufall.random() < 0.4:
                    ziel = zufall.choice(orte)
                    verschiebe(
                        session, person=wer, bund=bund, umsatz_ids=[zeile.id], nach_id=ziel.id
                    )
            if toepfe:
                staende = {zufall.choice(toepfe).id: Decimal(zufall.randint(-9, 99))}
                verteile(session, person=wer, konto_id=konto.id, staende=staende)
                for topf_id, stand in staende.items():
                    topf = session.get_one(Bankkonto, topf_id)
                    ist = salden(session, konto_ids=[topf.konto_id], stichtag=SPAET)
                    assert ist[topf.konto_id] == stand
            with suppress(NichtMoeglichError):  # wenn es nichts aufzuteilen gibt
                teile_auf(session, person=wer, bund=bund, konto_id=konto.id, namen={})
        assert _umsaetze(session) == len(bau.zeilen)
        _pruefe(session, bau)
        session.execute(text("SET CONSTRAINTS ALL IMMEDIATE"))


def _umsaetze(session: Session) -> int:
    return len(
        session.scalars(
            select(UmsatzZeile.id).where(UmsatzZeile.stand == Umsatzstand.GEBUCHT.value)
        ).all()
    )


def _pruefe(session: Session, bau: Auszugsbau) -> None:
    """Je Produkt und Währung und je Tag: Konto und Töpfe zusammen wie bei der Bank."""
    letzter: dict[tuple[str, str], dict[date, Decimal]] = defaultdict(dict)
    for z in bau.zeilen:
        letzter[z[1], z[7]][date.fromisoformat(z[3][:10])] = Decimal(z[9])
    konten = session.scalars(select(Bankkonto)).all()
    for (produkt, waehrung), tage in letzter.items():
        art = {GIRO: "giro", ERSPARTES: "sparen"}[produkt]
        [konto] = [k for k in konten if not k.topf and (k.art, k.waehrung) == (art, waehrung)]
        ledger = [
            k.konto_id
            for k in konten
            if k.id == konto.id or (k.topf and k.hauptkonto_id == konto.id)
        ]
        for tag, stand in tage.items():
            summe = sum(salden(session, konto_ids=ledger, stichtag=tag).values(), Decimal(0))
            assert summe == stand, (produkt, waehrung, tag)
    gesamt = session.scalar(select(func.sum(Posting.betrag)))
    assert not gesamt
