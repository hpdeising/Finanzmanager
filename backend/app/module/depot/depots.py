# SPDX-License-Identifier: AGPL-3.0-or-later
"""Depots, Wertpapiere, Vorgänge, Kurse und Sparpläne anlegen und ändern (Fachkonzept Kap. 4.3,
4.5, 5.7, 11.1; E-71).

Alles gehört dem, der es anlegt; für alle anderen gibt es den Eintrag nicht. Ein Vorgang wird
nie geändert, sondern storniert und neu erfasst. Alle Funktionen schreiben ohne Commit.
"""

import uuid
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from itertools import repeat
from typing import Final

from sqlalchemy import case, delete, func, or_, select, union, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.kern.ledger import storniere
from app.kern.sicherheit import Person, Schluesselbund
from app.kern.texte import NICHT_LESBAR, lies_texte, setze_texte
from app.kern.zeit import datum_text
from app.module.depot.angaben import (
    Depotangaben,
    Kursangaben,
    Sparplanangaben,
    Vorgangsangaben,
    Wertpapierangaben,
    gepruefte_grenze,
    geprueftes_ziel,
)
from app.module.depot.bestand import (
    NULL,
    AbgerufenerKurs,
    BestandUeberschrittenError,
    Umrechnung,
    Vorgang,
    rechne_bestand,
)
from app.module.depot.buchung import buche_vorgaenge, lege_wertpapierkonto_an
from app.module.depot.db import (
    DEPOT,
    VORGANG,
    WERTPAPIER,
    AuszugskuerzelZeile,
    DepotVorgang,
    DepotZeile,
    Kursherkunft,
    KurskennungZeile,
    KursOffenZeile,
    KursZeile,
    SparplanZeile,
    WertpapierZeile,
)
from app.module.depot.fehler import EingabeUngueltigError, NichtMoeglichError, UnbekanntError
from app.module.depot.inhalt import als_vorgaenge, merkmal_von

# Felder, aus denen die Buchung eines Vorgangs entsteht (Kap. 4.3).
_BUCHUNGSFELDER: Final = ("art", "tag", "betrag", "gebuehr", "steuer", "einstand")
KURSE_JE_BEFEHL: Final = 1_000


# --- Depot --------------------------------------------------------------------------------------


def eigenes_depot(session: Session, person: Person, depot_id: uuid.UUID) -> DepotZeile:
    """Eigenes Depot, bis zum Ende der Transaktion gesperrt.

    Raises:
        UnbekanntError: wenn es das Depot nicht gibt oder es einer anderen Person gehört.
    """
    depot = session.scalars(
        select(DepotZeile)
        .where(
            DepotZeile.id == depot_id,
            DepotZeile.haushalt_id == person.haushalt_id,
            DepotZeile.eigentuemer_id == person.benutzer_id,
        )
        .with_for_update()
        .execution_options(populate_existing=True)
    ).one_or_none()
    if depot is None:
        raise UnbekanntError(str(depot_id))
    return depot


def offenes_depot(session: Session, person: Person, depot_id: uuid.UUID) -> DepotZeile:
    """Raises:
    UnbekanntError: siehe ``eigenes_depot``.
    NichtMoeglichError: wenn das Depot geschlossen ist.
    """
    depot = eigenes_depot(session, person, depot_id)
    if depot.geschlossen_am is not None:
        msg = "Das Depot ist geschlossen. Öffne es zuerst wieder."
        raise NichtMoeglichError(msg)
    return depot


def lege_depot_an(
    session: Session, *, person: Person, bund: Schluesselbund, angaben: Depotangaben
) -> uuid.UUID:
    depot = DepotZeile(
        id=uuid.uuid4(),  # steht in den Zusatzdaten der Texte, deshalb vor dem Speichern
        haushalt_id=person.haushalt_id,
        eigentuemer_id=person.benutzer_id,
        konto_id=lege_wertpapierkonto_an(session, person.haushalt_id),
        geschlossen_am=angaben.geschlossen_am,
    )
    setze_texte(bund, DEPOT, depot, {"name": angaben.name, "bank": angaben.bank})
    session.add(depot)
    session.flush()
    return depot.id


def aendere_depot(
    session: Session,
    *,
    person: Person,
    bund: Schluesselbund,
    depot_id: uuid.UUID,
    angaben: Depotangaben,
) -> None:
    """Alle Angaben ersetzen.

    Raises:
        UnbekanntError: siehe ``eigenes_depot``.
        NichtMoeglichError: wenn zum Tag der Schließung noch Stücke im Depot sind oder danach
            noch Vorgänge liegen.
    """
    depot = eigenes_depot(session, person, depot_id)
    if angaben.geschlossen_am is not None and angaben.geschlossen_am != depot.geschlossen_am:
        _pruefe_schliessen(session, bund, depot, angaben.geschlossen_am)
    depot.geschlossen_am = angaben.geschlossen_am
    setze_texte(bund, DEPOT, depot, {"name": angaben.name, "bank": angaben.bank})
    session.flush()


def setze_ziel(
    session: Session, *, person: Person, depot_id: uuid.UUID, betrag: Decimal | None
) -> None:
    """Ziel im Monat festlegen, mit ``None`` entfernen (Kap. 5.7, E-82).

    Raises:
        UnbekanntError: siehe ``eigenes_depot``.
        EingabeUngueltigError: siehe ``geprueftes_ziel``.
    """
    wert = None if betrag is None else geprueftes_ziel(betrag)
    eigenes_depot(session, person, depot_id).ziel_monat = wert
    session.flush()


def setze_grenze(
    session: Session, *, person: Person, depot_id: uuid.UUID, prozent: Decimal | None
) -> None:
    """Grenze für den Anteil eines Wertpapiers festlegen, mit ``None`` entfernen (E-82).

    Raises:
        UnbekanntError: siehe ``eigenes_depot``.
        EingabeUngueltigError: siehe ``gepruefte_grenze``.
    """
    wert = None if prozent is None else gepruefte_grenze(prozent)
    eigenes_depot(session, person, depot_id).anteil_grenze = wert
    session.flush()


def _pruefe_schliessen(
    session: Session, bund: Schluesselbund, depot: DepotZeile, tag: date
) -> None:
    zeilen = _geltende(session, depot.id)
    letzter = max((z.tag for z in zeilen), default=None)
    if letzter is not None and letzter > tag:
        msg = (
            f"Der letzte Vorgang ist vom {datum_text(letzter)}. Schließe das Depot zu diesem "
            "Tag oder später."
        )
        raise NichtMoeglichError(msg)
    if any(rechne_bestand(v).posten for v in _je_wertpapier(bund, zeilen).values()):
        msg = "Im Depot sind noch Wertpapiere. Erfasse zuerst ihren Verkauf oder ihre Ausbuchung."
        raise NichtMoeglichError(msg)


# --- Wertpapier ---------------------------------------------------------------------------------


def eigenes_wertpapier(
    session: Session, person: Person, wertpapier_id: uuid.UUID, *, sperren: bool = False
) -> WertpapierZeile:
    """``sperren`` hält es bis zum Ende der Transaktion fest. So speichert ein laufender Abruf
    nichts, während sich Zuordnung oder ISIN ändern und abgerufene Kurse entfernt werden (E-81).

    Raises:
        UnbekanntError: wenn es das Wertpapier nicht gibt oder es einer anderen Person gehört.
    """
    abfrage = select(WertpapierZeile).where(
        WertpapierZeile.id == wertpapier_id,
        WertpapierZeile.haushalt_id == person.haushalt_id,
        WertpapierZeile.eigentuemer_id == person.benutzer_id,
    )
    if sperren:
        abfrage = abfrage.with_for_update().execution_options(populate_existing=True)
    papier = session.scalars(abfrage).one_or_none()
    if papier is None:
        raise UnbekanntError(str(wertpapier_id))
    return papier


@dataclass(frozen=True, slots=True)
class Abgerufenes:
    """Was zur bisherigen ISIN eines Wertpapiers gehört."""

    kennungen: int
    kurse: int
    """Tage mit einem Kurs der Quelle, auch neben einem anderen oder noch nicht umgerechnet."""


def _pruefe_isin_frei(
    session: Session, papier: WertpapierZeile, bund: Schluesselbund, isin: str, rat: str
) -> None:
    """Die Meldung nennt den Namen des anderen eigenen Wertpapiers (Kap. 5.7, E-81)."""
    doppelt = session.scalars(
        select(WertpapierZeile).where(
            WertpapierZeile.eigentuemer_id == papier.eigentuemer_id,
            WertpapierZeile.isin == isin,
            WertpapierZeile.id != papier.id,
        )
    ).one_or_none()
    if doppelt is not None:
        name = lies_texte(bund, WERTPAPIER, doppelt)["name"]
        anderes = "einem anderen Wertpapier" if name is NICHT_LESBAR else f"„{name}“"
        msg = f"Diese ISIN gehört bei dir schon zu {anderes}. {rat}"
        raise NichtMoeglichError(msg)


def _schreibe_wertpapier(
    papier: WertpapierZeile, bund: Schluesselbund, angaben: Wertpapierangaben
) -> None:
    papier.isin, papier.art = angaben.isin, angaben.art.value
    setze_texte(bund, WERTPAPIER, papier, {"name": angaben.name})


def lege_wertpapier_an(
    session: Session, *, person: Person, bund: Schluesselbund, angaben: Wertpapierangaben
) -> uuid.UUID:
    """Raises:
    NichtMoeglichError: wenn die Person die ISIN schon führt.
    """
    papier = WertpapierZeile(
        id=uuid.uuid4(), haushalt_id=person.haushalt_id, eigentuemer_id=person.benutzer_id
    )
    _pruefe_isin_frei(session, papier, bund, angaben.isin, "Wähle es aus der Liste.")
    _schreibe_wertpapier(papier, bund, angaben)
    session.add(papier)
    session.flush()
    return papier.id


def aendere_wertpapier(
    session: Session,
    *,
    person: Person,
    bund: Schluesselbund,
    wertpapier_id: uuid.UUID,
    angaben: Wertpapierangaben,
    abgerufenes_entfernen: bool | None = None,
) -> Abgerufenes | None:
    """Alle Angaben ersetzen.

    Mit einer neuen ISIN gehören Kennungen und Kurse der Quelle zu einem anderen Papier (Kap. 5.7,
    E-81). Gibt es welche und fehlt ``abgerufenes_entfernen``, speichert die Funktion nichts und
    liefert ihre Zahl, sonst ``None``.

    Raises:
        UnbekanntError: siehe ``eigenes_wertpapier``.
        NichtMoeglichError: wenn ein anderes Wertpapier die ISIN schon hat.
    """
    papier = eigenes_wertpapier(session, person, wertpapier_id, sperren=True)
    _pruefe_isin_frei(
        session,
        papier,
        bund,
        angaben.isin,
        "Nutze künftig dieses. Vorgänge, die hier stehen, stornierst du und erfasst sie dort neu.",
    )
    if angaben.isin != papier.isin:
        vorhanden = _abgerufenes(session, papier.id)
        if abgerufenes_entfernen is None and (vorhanden.kennungen or vorhanden.kurse):
            return vorhanden
        if abgerufenes_entfernen:
            _entferne_abgerufenes(session, papier.id)
    _schreibe_wertpapier(papier, bund, angaben)
    session.flush()
    return None


def _abgerufenes(session: Session, wertpapier_id: uuid.UUID) -> Abgerufenes:
    kennungen = select(func.count()).where(KurskennungZeile.wertpapier_id == wertpapier_id)
    return Abgerufenes(
        session.scalar(kennungen) or 0, abgerufene_kurse(session, wertpapier_id).kurse
    )


def _entferne_abgerufenes(session: Session, wertpapier_id: uuid.UUID) -> None:
    """Kennungen und Kurse der Quelle; Kurse von Hand und aus einer Datei bleiben."""
    entferne_abgerufene_kurse(session, wertpapier_id)
    session.execute(delete(KurskennungZeile).where(KurskennungZeile.wertpapier_id == wertpapier_id))


def loesche_wertpapier(session: Session, *, person: Person, wertpapier_id: uuid.UUID) -> None:
    """Mit seinen Kursen, Kennungen und Kürzeln löschen.

    Raises:
        UnbekanntError: siehe ``eigenes_wertpapier``.
        NichtMoeglichError: wenn es Vorgänge, auch stornierte, oder Sparpläne dazu gibt.
    """
    papier = eigenes_wertpapier(session, person, wertpapier_id)
    for modell in (DepotVorgang, SparplanZeile):
        if session.scalar(select(modell.id).where(modell.wertpapier_id == papier.id).limit(1)):
            msg = (
                "Zu diesem Wertpapier gibt es Vorgänge oder Sparpläne. Es lässt sich deshalb "
                "nicht löschen und bleibt stehen."
            )
            raise NichtMoeglichError(msg)
    for modell in (KursZeile, KurskennungZeile, AuszugskuerzelZeile):
        session.execute(delete(modell).where(modell.wertpapier_id == papier.id))
    session.delete(papier)
    session.flush()


# --- Vorgang ------------------------------------------------------------------------------------


def _geltende(session: Session, depot_id: uuid.UUID) -> list[DepotVorgang]:
    return list(
        session.scalars(
            select(DepotVorgang).where(
                DepotVorgang.depot_id == depot_id, DepotVorgang.storniert_am.is_(None)
            )
        )
    )


def _je_wertpapier(
    bund: Schluesselbund, zeilen: list[DepotVorgang]
) -> dict[uuid.UUID | None, list[Vorgang]]:
    ergebnis: dict[uuid.UUID | None, list[Vorgang]] = {}
    for zeile, vorgang in zip(zeilen, als_vorgaenge(bund, zeilen), strict=True):
        ergebnis.setdefault(zeile.wertpapier_id, []).append(vorgang)
    return ergebnis


def pruefe_bestand(
    session: Session, bund: Schluesselbund, depot: DepotZeile, papiere: Iterable[uuid.UUID | None]
) -> None:
    """Nach jeder Änderung: Nie geht mehr hinaus, als im Depot ist (Kap. 5.7 Nr. 6).

    Raises:
        NichtMoeglichError: sonst; die Meldung nennt den Tag.
    """
    vorgaenge = _je_wertpapier(bund, _geltende(session, depot.id))
    for papier in set(papiere) - {None}:
        try:
            rechne_bestand(vorgaenge.get(papier, ()))
        except BestandUeberschrittenError as fehler:
            msg = (
                f"Am {datum_text(fehler.tag)} ginge mehr hinaus, als im Depot ist. Prüfe Tag und"
                " Stückzahl."
            )
            raise NichtMoeglichError(msg) from None


def _naechste_laufnummer(session: Session, depot: DepotZeile) -> int:
    hoechste = session.scalar(
        select(func.max(DepotVorgang.laufnummer)).where(DepotVorgang.depot_id == depot.id)
    )
    return (hoechste or 0) + 1


def _pruefe_wertpapiere(
    session: Session, person: Person, papiere: Iterable[uuid.UUID | None]
) -> None:
    try:
        for papier in {p for p in papiere if p is not None}:
            eigenes_wertpapier(session, person, papier)
    except UnbekanntError:
        msg = "Dieses Wertpapier gibt es nicht mehr. Lade die Seite neu."
        raise EingabeUngueltigError(msg) from None


def _neue_zeile(
    *,
    bund: Schluesselbund,
    depot: DepotZeile,
    angaben: Vorgangsangaben,
    laufnummer: int,
    merkmal: str | None = None,
) -> DepotVorgang:
    """Zeile ohne Buchung; Wertpapier und Bestand prüft der Aufrufer."""
    zeile = DepotVorgang(
        id=uuid.uuid4(),
        depot_id=depot.id,
        wertpapier_id=angaben.wertpapier_id,
        art=angaben.art.value,
        tag=angaben.tag,
        laufnummer=laufnummer,
        stueck=angaben.stueck,
        betrag=angaben.betrag,
        gebuehr=angaben.gebuehr or NULL,
        steuer=angaben.steuer or NULL,
        verhaeltnis_neu=angaben.neu,
        verhaeltnis_alt=angaben.alt,
        einstand=angaben.einstand,
        angeschafft_am=angaben.angeschafft_am,
        fremdwaehrung=angaben.fremdwaehrung,
        umrechnungskurs=angaben.umrechnungskurs,
    )
    setze_texte(bund, VORGANG, zeile, {"notiz": angaben.notiz, "merkmal": merkmal})
    return zeile


def erfasse_vorgaenge(
    session: Session,
    *,
    person: Person,
    bund: Schluesselbund,
    depot_id: uuid.UUID,
    angaben: Iterable[Vorgangsangaben],
    merkmale: Iterable[str] | None = None,
) -> list[uuid.UUID]:
    """Vorgänge in der gegebenen Reihenfolge erfassen und buchen; liefert ihre IDs.

    ``merkmale`` nennt bei einem Auszug mit Vorlage das Merkmal je Vorgang (E-74). Der Bestand
    wird erst am Ende geprüft, damit die Reihenfolge der Zeilen keine Rolle spielt.

    Raises:
        UnbekanntError: siehe ``eigenes_depot``.
        NichtMoeglichError: wenn das Depot geschlossen ist oder mehr hinausginge, als da ist.
        EingabeUngueltigError: wenn es das Wertpapier nicht gibt.
    """
    depot = offenes_depot(session, person, depot_id)
    nummer = _naechste_laufnummer(session, depot)
    zeilen: list[DepotVorgang] = []
    paare = zip(
        angaben, repeat(None) if merkmale is None else merkmale, strict=merkmale is not None
    )
    for eintrag, merkmal in paare:
        zeile = _neue_zeile(
            bund=bund,
            depot=depot,
            angaben=eintrag,
            laufnummer=nummer + len(zeilen),
            merkmal=merkmal,
        )
        zeilen.append(zeile)
    _pruefe_wertpapiere(session, person, (z.wertpapier_id for z in zeilen))
    for zeile, buchung_id in zip(zeilen, buche_vorgaenge(session, depot, zeilen), strict=True):
        zeile.buchung_id = buchung_id
    session.add_all(zeilen)
    session.flush()
    pruefe_bestand(session, bund, depot, (z.wertpapier_id for z in zeilen))
    return [z.id for z in zeilen]


def _eigener_vorgang(
    session: Session, person: Person, vorgang_id: uuid.UUID
) -> tuple[DepotZeile, DepotVorgang]:
    """Geltender Vorgang eines offenen eigenen Depots; das Depot ist gesperrt."""
    depot_id = session.scalar(select(DepotVorgang.depot_id).where(DepotVorgang.id == vorgang_id))
    if depot_id is None:
        raise UnbekanntError(str(vorgang_id))
    depot = offenes_depot(session, person, depot_id)
    zeile = session.get_one(DepotVorgang, vorgang_id, populate_existing=True)
    if zeile.storniert_am is not None:
        msg = "Der Vorgang ist schon storniert. Lade die Seite neu."
        raise NichtMoeglichError(msg)
    return depot, zeile


def storniere_vorgang(
    session: Session, *, person: Person, bund: Schluesselbund, vorgang_id: uuid.UUID
) -> None:
    """Vorgang mit seiner Buchung stornieren; er bleibt gespeichert, auch sein Merkmal (E-74).

    Raises:
        UnbekanntError: siehe ``eigenes_depot``.
        NichtMoeglichError: wenn er schon storniert oder das Depot geschlossen ist oder ein
            anderer Vorgang seine Stücke braucht.
    """
    depot, zeile = _eigener_vorgang(session, person, vorgang_id)
    _storniere_zeile(session, zeile)
    session.flush()
    pruefe_bestand(session, bund, depot, [zeile.wertpapier_id])


def _storniere_zeile(session: Session, zeile: DepotVorgang) -> None:
    if zeile.buchung_id is not None:
        storniere(session, buchung_id=zeile.buchung_id)
    zeile.buchung_id = None
    zeile.storniert_am = func.now()


def korrigiere_vorgang(
    session: Session,
    *,
    person: Person,
    bund: Schluesselbund,
    vorgang_id: uuid.UUID,
    angaben: Vorgangsangaben,
) -> uuid.UUID:
    """Vorgang stornieren und mit neuen Angaben erfassen; liefert die neue ID.

    Bleibt der Tag, behält er seinen Platz an diesem Tag und sein Merkmal (E-74). Ändert sich
    nichts, woraus die Buchung entsteht, geht sie auf die neue Zeile über, damit eine Verknüpfung
    mit einem Umsatz bleibt.

    Raises:
        UnbekanntError, NichtMoeglichError, EingabeUngueltigError: siehe ``storniere_vorgang``
            und ``erfasse_vorgaenge``.
    """
    depot, alt = _eigener_vorgang(session, person, vorgang_id)
    _pruefe_wertpapiere(session, person, [angaben.wertpapier_id])
    neu = _neue_zeile(
        bund=bund,
        depot=depot,
        angaben=angaben,
        laufnummer=(
            alt.laufnummer if alt.tag == angaben.tag else _naechste_laufnummer(session, depot)
        ),
        merkmal=merkmal_von(bund, alt) if alt.tag == angaben.tag else None,
    )
    if all(getattr(alt, f) == getattr(neu, f) for f in _BUCHUNGSFELDER):
        uebernommen, alt.buchung_id = alt.buchung_id, None
        _storniere_zeile(session, alt)
        session.flush()
        neu.buchung_id = uebernommen
    else:
        _storniere_zeile(session, alt)
        session.flush()
        [neu.buchung_id] = buche_vorgaenge(session, depot, [neu])
    session.add(neu)
    session.flush()
    pruefe_bestand(session, bund, depot, [alt.wertpapier_id, neu.wertpapier_id])
    return neu.id


# --- Kurs ---------------------------------------------------------------------------------------


def setze_kurs(
    session: Session,
    *,
    person: Person,
    wertpapier_id: uuid.UUID,
    angaben: Kursangaben,
    herkunft: Kursherkunft = Kursherkunft.HAND,
) -> None:
    """Kurs eines Tages von Hand oder aus einer Datei setzen; ein vorhandener desselben Tages wird
    ersetzt. War es einer der Quelle, bleibt er daneben stehen (Kap. 5.7, E-73).

    Raises:
        UnbekanntError: siehe ``eigenes_wertpapier``.
    """
    papier = eigenes_wertpapier(session, person, wertpapier_id)
    eintrag = insert(KursZeile).values(
        wertpapier_id=papier.id, tag=angaben.tag, kurs=angaben.kurs, herkunft=herkunft.value
    )
    session.execute(
        eintrag.on_conflict_do_update(
            index_elements=["wertpapier_id", "tag"],
            set_={
                "kurs": eintrag.excluded.kurs,
                "herkunft": eintrag.excluded.herkunft,
                "abgerufen": case(
                    (KursZeile.herkunft == Kursherkunft.QUELLE.value, KursZeile.kurs),
                    else_=KursZeile.abgerufen,
                ),
            },
        )
    )


def speichere_abgerufene(
    session: Session,
    *,
    person: Person,
    wertpapier_id: uuid.UUID,
    kurse: Mapping[date, AbgerufenerKurs],
) -> int:
    """Geprüfte Kurse der Quelle speichern; liefert, wie viele neu oder anders sind (Kap. 5.7,
    E-73, E-75).

    Ein Kurs von Hand oder aus einer Datei bleibt; der Kurs der Quelle steht dann daneben. Ersetzt
    wird nur ein vorläufiger, ein vorläufig und ein zu einem eigenen Kurs umgerechneter.

    Raises:
        UnbekanntError: siehe ``eigenes_wertpapier``.
    """
    papier = eigenes_wertpapier(session, person, wertpapier_id)
    zeilen = [
        {
            "wertpapier_id": papier.id,
            "tag": tag,
            "kurs": kurs.kurs,
            "herkunft": Kursherkunft.QUELLE.value,
            "vorlaeufig": kurs.vorlaeufig,
            **_umrechnungsspalten(kurs.umrechnung),
        }
        for tag, kurs in sorted(kurse.items())
    ]
    von_der_quelle = KursZeile.herkunft.is_not_distinct_from(Kursherkunft.QUELLE.value)
    ersetzbar = or_(KursZeile.vorlaeufig, KursZeile.umrechnung_vorlaeufig, KursZeile.eigener_kurs)
    vorlaeufige = {
        zeile.tag: zeile.kurs
        for zeile in session.execute(
            select(KursZeile.tag, KursZeile.kurs).where(
                KursZeile.wertpapier_id == papier.id, ersetzbar, von_der_quelle
            )
        )
    }
    neu = 0
    for ab in range(0, len(zeilen), KURSE_JE_BEFEHL):
        eintrag = insert(KursZeile).values(zeilen[ab : ab + KURSE_JE_BEFEHL])
        gespeichert = session.execute(
            eintrag.on_conflict_do_update(
                index_elements=["wertpapier_id", "tag"],
                set_={
                    "kurs": case((von_der_quelle, eintrag.excluded.kurs), else_=KursZeile.kurs),
                    "abgerufen": case((von_der_quelle, None), else_=eintrag.excluded.kurs),
                    "vorlaeufig": eintrag.excluded.vorlaeufig,
                    **{spalte: eintrag.excluded[spalte] for spalte in _umrechnungsspalten(None)},
                },
                where=or_(~von_der_quelle, ersetzbar),
            ).returning(KursZeile.tag, KursZeile.kurs, KursZeile.herkunft)
        )
        neu += sum(
            herkunft == Kursherkunft.QUELLE.value and vorlaeufige.get(tag) != kurs
            for tag, kurs, herkunft in gespeichert
        )
    return neu


def _umrechnungsspalten(umrechnung: Umrechnung | None) -> dict[str, object]:
    return {
        "quelle_kurs": None if umrechnung is None else umrechnung.kurs,
        "quelle_waehrung": None if umrechnung is None else umrechnung.waehrung,
        "referenzkurs": None if umrechnung is None else umrechnung.referenzkurs,
        "referenz_tag": None if umrechnung is None else umrechnung.tag,
        "umrechnung_vorlaeufig": umrechnung is not None and umrechnung.vorlaeufig,
        "eigener_kurs": umrechnung is not None and umrechnung.eigener,
    }


def loesche_kurs(session: Session, *, person: Person, kurs_id: uuid.UUID) -> None:
    """Kurs löschen. Steht daneben einer der Quelle, gilt danach dieser (Kap. 5.7, E-73).

    Raises:
        UnbekanntError: wenn es den Kurs nicht gibt oder er einer anderen Person gehört.
    """
    kurs = session.get(KursZeile, kurs_id)
    if kurs is None:
        raise UnbekanntError(str(kurs_id))
    eigenes_wertpapier(session, person, kurs.wertpapier_id)
    if kurs.abgerufen is None:
        session.delete(kurs)
    else:
        kurs.kurs, kurs.abgerufen = kurs.abgerufen, None
        kurs.herkunft = Kursherkunft.QUELLE.value
    session.flush()


# --- Abgerufene Kurse ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class AbgerufeneKurse:
    """Tage mit einem Kurs der Quelle, auch neben einem anderen oder noch nicht umgerechnet."""

    kurse: int
    von: date | None
    bis: date | None


def abgerufene_kurse(session: Session, wertpapier_id: uuid.UUID) -> AbgerufeneKurse:
    tage = union(
        select(KursZeile.tag).where(
            KursZeile.wertpapier_id == wertpapier_id,
            or_(KursZeile.herkunft == Kursherkunft.QUELLE.value, KursZeile.abgerufen.is_not(None)),
        ),
        select(KursOffenZeile.tag).where(KursOffenZeile.wertpapier_id == wertpapier_id),
    ).subquery()
    kurse, von, bis = session.execute(
        select(func.count(), func.min(tage.c.tag), func.max(tage.c.tag)).select_from(tage)
    ).one()
    return AbgerufeneKurse(kurse, von, bis)


def entferne_abgerufene_kurse(session: Session, wertpapier_id: uuid.UUID) -> None:
    """Alle Kurse der Quelle, auch noch nicht umgerechnete und die neben einem anderen. Kurse von
    Hand, aus einer Datei und ohne Herkunft bleiben (Kap. 5.7, E-81)."""
    session.execute(
        delete(KursZeile).where(
            KursZeile.wertpapier_id == wertpapier_id,
            KursZeile.herkunft == Kursherkunft.QUELLE.value,
        )
    )
    session.execute(
        update(KursZeile)
        .where(KursZeile.wertpapier_id == wertpapier_id, KursZeile.abgerufen.is_not(None))
        .values(abgerufen=None, vorlaeufig=False, **_umrechnungsspalten(None))
    )
    session.execute(delete(KursOffenZeile).where(KursOffenZeile.wertpapier_id == wertpapier_id))


def loesche_abgerufene_kurse(
    session: Session, *, person: Person, wertpapier_id: uuid.UUID, erwartet: int
) -> AbgerufeneKurse | None:
    """Abgerufene Kurse auf Wunsch entfernen; die Kennung bleibt (Kap. 5.7, E-81).

    ``erwartet`` ist die Zahl aus der Rückfrage. Stimmt sie nicht mehr, entfernt die Funktion
    nichts und liefert den neuen Stand, sonst ``None``.

    Raises:
        UnbekanntError: siehe ``eigenes_wertpapier``.
    """
    papier = eigenes_wertpapier(session, person, wertpapier_id, sperren=True)
    vorhanden = abgerufene_kurse(session, papier.id)
    if vorhanden.kurse != erwartet:
        return vorhanden
    entferne_abgerufene_kurse(session, papier.id)
    session.flush()
    return None


# --- Sparplan -----------------------------------------------------------------------------------


def lege_sparplan_an(
    session: Session, *, person: Person, depot_id: uuid.UUID, angaben: Sparplanangaben
) -> uuid.UUID:
    """Raises:
    UnbekanntError, NichtMoeglichError: siehe ``offenes_depot``.
    EingabeUngueltigError: wenn es das Wertpapier nicht gibt.
    """
    depot = offenes_depot(session, person, depot_id)
    plan = SparplanZeile(id=uuid.uuid4(), depot_id=depot.id)
    _schreibe_sparplan(session, person, plan, angaben)
    session.add(plan)
    session.flush()
    return plan.id


def _schreibe_sparplan(
    session: Session, person: Person, plan: SparplanZeile, angaben: Sparplanangaben
) -> None:
    try:
        plan.wertpapier_id = eigenes_wertpapier(session, person, angaben.wertpapier_id).id
    except UnbekanntError:
        msg = "Dieses Wertpapier gibt es nicht mehr. Lade die Seite neu."
        raise EingabeUngueltigError(msg) from None
    plan.betrag, plan.rhythmus = angaben.betrag, angaben.rhythmus.value
    plan.beginn, plan.ende = angaben.beginn, angaben.ende


def _eigener_sparplan(session: Session, person: Person, sparplan_id: uuid.UUID) -> SparplanZeile:
    plan = session.get(SparplanZeile, sparplan_id)
    if plan is None:
        raise UnbekanntError(str(sparplan_id))
    eigenes_depot(session, person, plan.depot_id)
    return plan


def aendere_sparplan(
    session: Session, *, person: Person, sparplan_id: uuid.UUID, angaben: Sparplanangaben
) -> None:
    """Alle Angaben ersetzen.

    Raises:
        UnbekanntError, EingabeUngueltigError: siehe ``lege_sparplan_an``.
    """
    _schreibe_sparplan(session, person, _eigener_sparplan(session, person, sparplan_id), angaben)
    session.flush()


def loesche_sparplan(session: Session, *, person: Person, sparplan_id: uuid.UUID) -> None:
    """Raises:
    UnbekanntError: siehe ``eigenes_depot``.
    """
    session.delete(_eigener_sparplan(session, person, sparplan_id))
    session.flush()
