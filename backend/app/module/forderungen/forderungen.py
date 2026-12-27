# SPDX-License-Identifier: AGPL-3.0-or-later
"""Schuldner und Forderungen anlegen, ändern, buchen und stornieren (Fachkonzept Kap. 4.1 bis
4.5, 11.1; E-70).

Rechte: Nur wer einen Schuldner oder eine Forderung anlegt, sieht und ändert sie, in jeder
Betriebsart. Für alle anderen gibt es sie nicht. Alle Funktionen schreiben ohne Commit.
"""

import uuid
from collections.abc import Sequence
from datetime import date
from typing import Final

from sqlalchemy import delete, exists, select
from sqlalchemy.orm import Session, aliased

from app.kern.ledger import Buchung, Posting, storniere
from app.kern.sicherheit import Person, Schluesselbund
from app.kern.texte import setze_texte
from app.kern.zeit import heute
from app.module.forderungen.angaben import (
    Bestandteilangaben,
    Forderungsangaben,
    Schuldnerangaben,
    Titelangaben,
    Wiedervorlageangaben,
    nicht_in_zukunft,
    pruefe_ereignis,
    pruefe_faelligkeit,
)
from app.module.forderungen.buchung import (
    buche_entstehung,
    buche_zahlung,
    lege_zahlungskonto_an,
)
from app.module.forderungen.db import (
    BESTANDTEIL,
    FORDERUNG,
    SCHULDNER,
    TITEL,
    WIEDERVORLAGE,
    ForderungBestandteil,
    ForderungEreignis,
    ForderungKonto,
    ForderungTitel,
    ForderungWiedervorlage,
    ForderungZeile,
    ForderungZinsregel,
    Schuldner,
)
from app.module.forderungen.ereignisse import details, typ_text
from app.module.forderungen.fehler import (
    EingabeUngueltigError,
    NichtMoeglichError,
    UnbekanntError,
)
from app.rechenwerk import (
    Bestandteilart,
    Ereignis,
    Ereignistyp,
    Zahlung,
    Zinsregel,
)

KENNUNG: Final = {
    Bestandteilart.HAUPTFORDERUNG: "Hauptforderung",
    Bestandteilart.ZINSEN: "Zinsen",
    Bestandteilart.KOSTEN_VORGERICHTLICH: "Vorgerichtliche Kosten",
    Bestandteilart.KOSTEN_VERFAHREN: "Verfahrenskosten",
    Bestandteilart.KOSTEN_VOLLSTRECKUNG: "Vollstreckungskosten",
}
GESCHLOSSEN: Final = (
    "Die Forderung ist als irrtümlich angelegt geschlossen und lässt sich nicht mehr ändern. "
    "Lege sie bei Bedarf neu an."
)


# --- Rechte -------------------------------------------------------------------------------------


def eigener_schuldner(session: Session, person: Person, schuldner_id: uuid.UUID) -> Schuldner:
    """Raises: UnbekanntError, wenn der Schuldner der Person nicht gehört."""
    zeile = session.scalars(
        select(Schuldner).where(
            Schuldner.id == schuldner_id,
            Schuldner.haushalt_id == person.haushalt_id,
            Schuldner.eigentuemer_id == person.benutzer_id,
        )
    ).one_or_none()
    if zeile is None:
        raise UnbekanntError(str(schuldner_id))
    return zeile


def eigene_forderung(
    session: Session, person: Person, forderung_id: uuid.UUID, *, sperren: bool = False
) -> ForderungZeile:
    """Raises: UnbekanntError, wenn die Forderung der Person nicht gehört."""
    abfrage = select(ForderungZeile).where(
        ForderungZeile.id == forderung_id,
        ForderungZeile.haushalt_id == person.haushalt_id,
        ForderungZeile.eigentuemer_id == person.benutzer_id,
    )
    if sperren:
        abfrage = abfrage.with_for_update().execution_options(populate_existing=True)
    zeile = session.scalars(abfrage).one_or_none()
    if zeile is None:
        raise UnbekanntError(str(forderung_id))
    return zeile


def offene_forderung(session: Session, person: Person, forderung_id: uuid.UUID) -> ForderungZeile:
    """Eigene Forderung zum Ändern, bis zum Ende der Transaktion gesperrt.

    Raises:
        UnbekanntError: wenn sie der Person nicht gehört.
        NichtMoeglichError: wenn sie als irrtümlich angelegt geschlossen ist.
    """
    zeile = eigene_forderung(session, person, forderung_id, sperren=True)
    if zeile.irrtuemlich_am is not None:
        raise NichtMoeglichError(GESCHLOSSEN)
    return zeile


# --- Schuldner ----------------------------------------------------------------------------------


def _schuldnertexte(angaben: Schuldnerangaben) -> dict[str, str | None]:
    return {
        "name": angaben.name,
        "anschrift": angaben.anschrift,
        "kontakt": angaben.kontakt,
        "notiz": angaben.notiz,
    }


def lege_schuldner_an(
    session: Session, *, person: Person, bund: Schluesselbund, angaben: Schuldnerangaben
) -> uuid.UUID:
    zeile = Schuldner(
        id=uuid.uuid4(), haushalt_id=person.haushalt_id, eigentuemer_id=person.benutzer_id
    )
    setze_texte(bund, SCHULDNER, zeile, _schuldnertexte(angaben))
    session.add(zeile)
    session.flush()
    return zeile.id


def aendere_schuldner(
    session: Session,
    *,
    person: Person,
    bund: Schluesselbund,
    schuldner_id: uuid.UUID,
    angaben: Schuldnerangaben,
) -> None:
    zeile = eigener_schuldner(session, person, schuldner_id)
    setze_texte(bund, SCHULDNER, zeile, _schuldnertexte(angaben))
    session.flush()


def loesche_schuldner(session: Session, *, person: Person, schuldner_id: uuid.UUID) -> None:
    """Raises: NichtMoeglichError, solange es eine Forderung gegen den Schuldner gibt."""
    zeile = eigener_schuldner(session, person, schuldner_id)
    if session.scalar(select(exists().where(ForderungZeile.schuldner_id == zeile.id))):
        msg = (
            "Zu diesem Schuldner gibt es Forderungen. Er lässt sich deshalb nicht löschen und "
            "bleibt stehen."
        )
        raise NichtMoeglichError(msg)
    session.delete(zeile)
    session.flush()


# --- Forderung ----------------------------------------------------------------------------------


def _setze_kopf(bund: Schluesselbund, zeile: ForderungZeile, angaben: Forderungsangaben) -> None:
    p, punkte = angaben.parameter, angaben.pruefpunkte
    zeile.schuldner_id = angaben.schuldner_id
    zeile.anrechnung = p.anrechnung.value
    zeile.reihenfolge = None if p.reihenfolge is None else [g.value for g in p.reihenfolge]
    zeile.tageszaehlung = p.tageszaehlung.value
    zeile.zinsbeginn = p.zinsbeginn.value
    zeile.zahltag = p.zahltag.value
    zeile.teilung = p.teilung.value
    zeile.p01, zeile.p02, zeile.p17 = punkte.p01.value, punkte.p02.value, punkte.p17.value
    setze_texte(
        bund,
        FORDERUNG,
        zeile,
        {
            "bezeichnung": angaben.bezeichnung,
            "rechtsgrund": angaben.rechtsgrund,
            "notiz": angaben.notiz,
        },
    )


def lege_forderung_an(
    session: Session,
    *,
    person: Person,
    bund: Schluesselbund,
    angaben: Forderungsangaben,
    bestandteile: Sequence[Bestandteilangaben] = (),
) -> uuid.UUID:
    """Forderung mit ihrem Zahlungskonto und den genannten Bestandteilen anlegen.

    Raises:
        UnbekanntError: wenn der Schuldner der Person nicht gehört.
    """
    eigener_schuldner(session, person, angaben.schuldner_id)
    zeile = ForderungZeile(
        id=uuid.uuid4(),
        haushalt_id=person.haushalt_id,
        eigentuemer_id=person.benutzer_id,
        eroeffnet_am=heute(),
    )
    _setze_kopf(bund, zeile, angaben)
    session.add(zeile)
    session.flush()
    lege_zahlungskonto_an(session, zeile)
    for teil in bestandteile:
        _lege_bestandteil_an(session, bund, zeile, teil)
    return zeile.id


def aendere_forderung(
    session: Session,
    *,
    person: Person,
    bund: Schluesselbund,
    forderung_id: uuid.UUID,
    angaben: Forderungsangaben,
) -> None:
    zeile = offene_forderung(session, person, forderung_id)
    eigener_schuldner(session, person, angaben.schuldner_id)
    _setze_kopf(bund, zeile, angaben)
    session.flush()


def schliesse_irrtuemlich(session: Session, *, person: Person, forderung_id: uuid.UUID) -> int:
    """Alle offenen Buchungen stornieren und die Forderung schließen; liefert ihre Anzahl.

    Für eine Forderung, die es nie gab. Danach nimmt sie nichts mehr an (wie E-46 bei Akten).
    """
    zeile = offene_forderung(session, person, forderung_id)
    storno = aliased(Buchung)
    konten = select(ForderungKonto.konto_id).where(ForderungKonto.forderung_id == zeile.id)
    offen = session.scalars(
        select(Buchung.id)
        .where(
            Buchung.storno_von.is_(None),
            Buchung.id.in_(select(Posting.buchung_id).where(Posting.konto_id.in_(konten))),
            ~exists().where(storno.storno_von == Buchung.id),
        )
        .order_by(Buchung.erfasst_am, Buchung.id)
    ).all()
    for buchung_id in offen:
        storniere(session, buchung_id=buchung_id)
    zeile.irrtuemlich_am = heute()
    session.flush()
    return len(offen)


# --- Bestandteile -------------------------------------------------------------------------------


def _bestandteil(
    session: Session, forderung: ForderungZeile, bestandteil_id: uuid.UUID
) -> ForderungBestandteil:
    zeile = session.scalars(
        select(ForderungBestandteil).where(
            ForderungBestandteil.id == bestandteil_id,
            ForderungBestandteil.forderung_id == forderung.id,
        )
    ).one_or_none()
    if zeile is None:
        raise UnbekanntError(str(bestandteil_id))
    if zeile.storniert_am is not None:
        msg = "Der Bestandteil ist schon storniert. Lade die Seite neu."
        raise NichtMoeglichError(msg)
    return zeile


def _freie_kennung(session: Session, forderung_id: uuid.UUID, art: Bestandteilart) -> str:
    """„Hauptforderung“, „Hauptforderung 2“ und so weiter. Auch eine stornierte Kennung wird
    nicht wieder vergeben, damit der Verlauf eindeutig bleibt."""
    vergeben = set(
        session.scalars(
            select(ForderungBestandteil.kennung).where(
                ForderungBestandteil.forderung_id == forderung_id
            )
        )
    )
    name, nummer = KENNUNG[art], 1
    kennung = name
    while kennung in vergeben:
        nummer += 1
        kennung = f"{name} {nummer}"
    return kennung


def _speichere_zinsregeln(
    session: Session, bestandteil_id: uuid.UUID, regeln: Sequence[Zinsregel]
) -> None:
    session.add_all(
        ForderungZinsregel(
            bestandteil_id=bestandteil_id,
            typ=r.typ.value,
            aufschlag=r.aufschlag,
            satz=r.satz,
            ab=r.ab,
            bis=r.bis,
        )
        for r in regeln
    )
    session.flush()


def _lege_bestandteil_an(
    session: Session, bund: Schluesselbund, forderung: ForderungZeile, angaben: Bestandteilangaben
) -> uuid.UUID:
    kennung = _freie_kennung(session, forderung.id, angaben.art)
    konto_id, buchung_id = buche_entstehung(
        session,
        forderung,
        kennung=kennung,
        betrag=angaben.betrag,
        entstanden_am=angaben.entstanden_am,
    )
    zeile = ForderungBestandteil(
        id=uuid.uuid4(),
        forderung_id=forderung.id,
        kennung=kennung,
        art=angaben.art.value,
        konto_id=konto_id,
        buchung_id=buchung_id,
        ursprungsbetrag=angaben.betrag,
        entstanden_am=angaben.entstanden_am,
        faellig_am=angaben.faellig_am,
        kenntnis_am=angaben.kenntnis_am,
    )
    setze_texte(bund, BESTANDTEIL, zeile, {"bezeichnung": angaben.bezeichnung})
    session.add(zeile)
    session.flush()
    _speichere_zinsregeln(session, zeile.id, angaben.zinsregeln)
    return zeile.id


def lege_bestandteil_an(
    session: Session,
    *,
    person: Person,
    bund: Schluesselbund,
    forderung_id: uuid.UUID,
    angaben: Bestandteilangaben,
) -> uuid.UUID:
    """Weiteren Bestandteil buchen (Kap. 4.3)."""
    forderung = offene_forderung(session, person, forderung_id)
    return _lege_bestandteil_an(session, bund, forderung, angaben)


def aendere_bestandteil(
    session: Session,
    *,
    person: Person,
    bund: Schluesselbund,
    forderung_id: uuid.UUID,
    bestandteil_id: uuid.UUID,
    bezeichnung: str | None,
    faellig_am: date | None,
    kenntnis_am: date | None,
    zinsregeln: Sequence[Zinsregel],
) -> None:
    """Angaben ändern, die nicht gebucht sind: Bezeichnung, Fälligkeit, Kenntnis, Zinsregeln.

    Art, Betrag und Tag der Entstehung stehen in der Buchung; sie ändern nur Storno und
    Neuerfassung (Kap. 4.1).
    """
    forderung = offene_forderung(session, person, forderung_id)
    zeile = _bestandteil(session, forderung, bestandteil_id)
    pruefe_faelligkeit(zeile.entstanden_am, faellig_am)
    neu = Bestandteilangaben(
        art=Bestandteilart(zeile.art),
        betrag=zeile.ursprungsbetrag,
        bezeichnung=bezeichnung,
        entstanden_am=zeile.entstanden_am,
        faellig_am=faellig_am,
        kenntnis_am=kenntnis_am,
        zinsregeln=tuple(zinsregeln),
    )
    setze_texte(bund, BESTANDTEIL, zeile, {"bezeichnung": neu.bezeichnung})
    zeile.faellig_am = faellig_am
    zeile.kenntnis_am = kenntnis_am
    session.execute(delete(ForderungZinsregel).where(ForderungZinsregel.bestandteil_id == zeile.id))
    _speichere_zinsregeln(session, zeile.id, neu.zinsregeln)


def storniere_bestandteil(
    session: Session, *, person: Person, forderung_id: uuid.UUID, bestandteil_id: uuid.UUID
) -> None:
    """Falsch erfassten Bestandteil stornieren; er gilt dann als nie entstanden (E-26).

    Raises:
        NichtMoeglichError: wenn ein Verzicht ihn ausdrücklich nennt.
    """
    forderung = offene_forderung(session, person, forderung_id)
    zeile = _bestandteil(session, forderung, bestandteil_id)
    verzichte = session.scalars(
        select(ForderungEreignis.details).where(
            ForderungEreignis.forderung_id == forderung.id,
            ForderungEreignis.typ == Ereignistyp.ERLASS.value,
        )
    )
    if any(zeile.kennung in d.get("bestandteile", ()) for d in verzichte):
        msg = "Ein Verzicht gilt nur für diesen Bestandteil. Lösche zuerst den Verzicht."
        raise NichtMoeglichError(msg)
    storniere(session, buchung_id=zeile.buchung_id)
    zeile.storniert_am = heute()
    session.flush()


# --- Zahlungen und Ereignisse -----------------------------------------------------------------


def erfasse_zahlung(
    session: Session, *, person: Person, forderung_id: uuid.UUID, zahlung: Zahlung
) -> tuple[uuid.UUID, uuid.UUID]:
    """Zahlungseingang buchen und als Ereignis erfassen; liefert Ereignis und Buchung.

    Das Datum ist die Wertstellung, der Tag des Eingangs.
    """
    forderung = offene_forderung(session, person, forderung_id)
    nicht_in_zukunft(zahlung.datum, "Der Tag der Zahlung")
    buchung = buche_zahlung(session, forderung, datum=zahlung.datum, betrag=zahlung.betrag)
    zeile = ForderungEreignis(
        forderung_id=forderung.id,
        typ=Ereignistyp.ZAHLUNG.value,
        datum=zahlung.datum,
        details={},
        buchung_id=buchung.id,
    )
    session.add(zeile)
    session.flush()
    return zeile.id, buchung.id


def _ereignis(
    session: Session, forderung: ForderungZeile, ereignis_id: uuid.UUID
) -> ForderungEreignis:
    zeile = session.scalars(
        select(ForderungEreignis).where(
            ForderungEreignis.id == ereignis_id, ForderungEreignis.forderung_id == forderung.id
        )
    ).one_or_none()
    if zeile is None:
        raise UnbekanntError(str(ereignis_id))
    return zeile


def storniere_zahlung(
    session: Session, *, person: Person, forderung_id: uuid.UUID, ereignis_id: uuid.UUID
) -> None:
    """Falsch erfasste Zahlung stornieren; sie gilt dann als nie geschehen (E-26)."""
    forderung = offene_forderung(session, person, forderung_id)
    zeile = _ereignis(session, forderung, ereignis_id)
    if zeile.buchung_id is None:
        msg = "Stornieren lässt sich nur eine Zahlung. Lösche dieses Ereignis stattdessen."
        raise NichtMoeglichError(msg)
    storniere(session, buchung_id=zeile.buchung_id)
    session.flush()


def erfasse_ereignis(
    session: Session, *, person: Person, forderung_id: uuid.UUID, ereignis: Ereignis
) -> uuid.UUID:
    """Ereignis ohne Buchung erfassen, etwa Verzicht, Ratenplan oder Anerkenntnis.

    Raises:
        EingabeUngueltigError: bei einem anderen Typ, unpassenden Angaben oder einem Bestandteil,
            den die Forderung nicht hat.
        UnbekanntError: bei einem Titel, den die Forderung nicht hat.
    """
    forderung = offene_forderung(session, person, forderung_id)
    pruefe_ereignis(ereignis)
    if ereignis.titel_id is not None:
        _titel(session, forderung, ereignis.titel_id)
    if ereignis.bestandteile:
        kennungen = set(
            session.scalars(
                select(ForderungBestandteil.kennung).where(
                    ForderungBestandteil.forderung_id == forderung.id,
                    ForderungBestandteil.storniert_am.is_(None),
                )
            )
        )
        if not set(ereignis.bestandteile) <= kennungen:
            msg = "Diesen Bestandteil hat die Forderung nicht. Wähle einen aus der Liste."
            raise EingabeUngueltigError(msg)
    zeile = ForderungEreignis(
        forderung_id=forderung.id,
        typ=typ_text(ereignis),
        datum=ereignis.datum,
        details=details(ereignis),
        titel_id=ereignis.titel_id,
    )
    session.add(zeile)
    session.flush()
    return zeile.id


def loesche_ereignis(
    session: Session, *, person: Person, forderung_id: uuid.UUID, ereignis_id: uuid.UUID
) -> None:
    """Falsch erfasstes Ereignis ohne Buchung löschen; eine Zahlung wird storniert."""
    forderung = offene_forderung(session, person, forderung_id)
    zeile = _ereignis(session, forderung, ereignis_id)
    if zeile.buchung_id is not None:
        msg = "Eine Zahlung lässt sich nicht löschen. Storniere sie stattdessen."
        raise NichtMoeglichError(msg)
    session.delete(zeile)
    session.flush()


# --- Titel --------------------------------------------------------------------------------------


def _titel(session: Session, forderung: ForderungZeile, titel_id: uuid.UUID) -> ForderungTitel:
    zeile = session.scalars(
        select(ForderungTitel).where(
            ForderungTitel.id == titel_id, ForderungTitel.forderung_id == forderung.id
        )
    ).one_or_none()
    if zeile is None:
        raise UnbekanntError(str(titel_id))
    return zeile


def _setze_titel(bund: Schluesselbund, zeile: ForderungTitel, angaben: Titelangaben) -> None:
    zeile.art = angaben.art.value
    zeile.land = angaben.land
    zeile.erlassen_am = angaben.erlassen_am
    setze_texte(
        bund, TITEL, zeile, {"stelle": angaben.stelle, "aktenzeichen": angaben.aktenzeichen}
    )


def lege_titel_an(
    session: Session,
    *,
    person: Person,
    bund: Schluesselbund,
    forderung_id: uuid.UUID,
    angaben: Titelangaben,
) -> uuid.UUID:
    forderung = offene_forderung(session, person, forderung_id)
    zeile = ForderungTitel(id=uuid.uuid4(), forderung_id=forderung.id)
    _setze_titel(bund, zeile, angaben)
    session.add(zeile)
    session.flush()
    return zeile.id


def aendere_titel(
    session: Session,
    *,
    person: Person,
    bund: Schluesselbund,
    forderung_id: uuid.UUID,
    titel_id: uuid.UUID,
    angaben: Titelangaben,
) -> None:
    forderung = offene_forderung(session, person, forderung_id)
    _setze_titel(bund, _titel(session, forderung, titel_id), angaben)
    session.flush()


def loesche_titel(
    session: Session, *, person: Person, forderung_id: uuid.UUID, titel_id: uuid.UUID
) -> None:
    """Raises: NichtMoeglichError, solange ein Ereignis auf den Titel verweist."""
    forderung = offene_forderung(session, person, forderung_id)
    zeile = _titel(session, forderung, titel_id)
    if session.scalar(select(exists().where(ForderungEreignis.titel_id == zeile.id))):
        msg = "Ein Ereignis verweist auf diesen Titel. Lösche zuerst das Ereignis."
        raise NichtMoeglichError(msg)
    session.delete(zeile)
    session.flush()


# --- Wiedervorlagen -----------------------------------------------------------------------------


def _wiedervorlage(
    session: Session, forderung: ForderungZeile, wiedervorlage_id: uuid.UUID
) -> ForderungWiedervorlage:
    zeile = session.scalars(
        select(ForderungWiedervorlage).where(
            ForderungWiedervorlage.id == wiedervorlage_id,
            ForderungWiedervorlage.forderung_id == forderung.id,
        )
    ).one_or_none()
    if zeile is None:
        raise UnbekanntError(str(wiedervorlage_id))
    return zeile


def _setze_wiedervorlage(
    bund: Schluesselbund, zeile: ForderungWiedervorlage, angaben: Wiedervorlageangaben
) -> None:
    zeile.faellig_am = angaben.faellig_am
    zeile.erledigt_am = angaben.erledigt_am
    setze_texte(bund, WIEDERVORLAGE, zeile, {"betreff": angaben.betreff, "notiz": angaben.notiz})


def lege_wiedervorlage_an(
    session: Session,
    *,
    person: Person,
    bund: Schluesselbund,
    forderung_id: uuid.UUID,
    angaben: Wiedervorlageangaben,
) -> uuid.UUID:
    forderung = offene_forderung(session, person, forderung_id)
    zeile = ForderungWiedervorlage(id=uuid.uuid4(), forderung_id=forderung.id)
    _setze_wiedervorlage(bund, zeile, angaben)
    session.add(zeile)
    session.flush()
    return zeile.id


def aendere_wiedervorlage(
    session: Session,
    *,
    person: Person,
    bund: Schluesselbund,
    forderung_id: uuid.UUID,
    wiedervorlage_id: uuid.UUID,
    angaben: Wiedervorlageangaben,
) -> None:
    forderung = offene_forderung(session, person, forderung_id)
    _setze_wiedervorlage(bund, _wiedervorlage(session, forderung, wiedervorlage_id), angaben)
    session.flush()


def loesche_wiedervorlage(
    session: Session, *, person: Person, forderung_id: uuid.UUID, wiedervorlage_id: uuid.UUID
) -> None:
    forderung = offene_forderung(session, person, forderung_id)
    session.delete(_wiedervorlage(session, forderung, wiedervorlage_id))
    session.flush()
