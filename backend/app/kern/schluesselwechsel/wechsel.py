# SPDX-License-Identifier: AGPL-3.0-or-later
"""Benutzer entfernen und Haushaltsschlüssel wechseln (Fachkonzept 11.1, E-52).

Entscheidung vom 13.12.2026: Ein Verwalter entfernt einen Benutzer; das ist immer mit einem
Schlüsselwechsel verbunden, ohne Wahl.

1. Zuerst ist der Zugang gesperrt: deaktiviert am gesetzt; Sitzungen, Umschläge, Sperren je
   Gerät und Fehlversuche gelöscht. Die Zeile in ``benutzer`` bleibt, weil
   ``buchung.erfasst_von`` und das Audit-Log auf sie verweisen.
2. Dann entsteht ein neuer DEK mit der nächsten Schlüsselversion, zugestellt an alle
   verbleibenden Benutzer, und ein neues Schlüsselpaar der Sicherung. Der alte DEK bleibt mit
   dem neuen umschlossen in ``schluesselwechsel``, bis alles neu verschlüsselt ist.
3. Dokumente und alle beim Kern angemeldeten Texte (E-62) werden in Abschnitten neu verschlüsselt
   (``setze_fort``). Weil der DEK nur in der Anfrage eines angemeldeten Benutzers zur Verfügung
   steht, treibt die Oberfläche die Abschnitte an; bricht der Wechsel ab, setzt ihn die nächste
   Anmeldung eines verbleibenden Benutzers fort.
4. Ist alles neu verschlüsselt, endet der Wechsel, die Zustellungen der alten Version
   verschwinden und es entsteht sofort ein Sicherungsauftrag.

Ist danach nur noch ein Benutzer aktiv, gilt wieder ``einzel`` (Kap. 11.1, Rechte).

Annahmen dieser Umsetzung, im Pull Request genannt: Offene Einladungen tragen den alten DEK und
verfallen mit dem Entfernen. Die übrigen Sitzungen des Haushalts halten den alten DEK und enden;
die Sitzung, die entfernt, bekommt den neuen. Solange ein Wechsel läuft, beginnt kein zweiter.

Alle Funktionen committen nicht; das tut der Aufrufer.
"""

import hashlib
import logging
import uuid
from dataclasses import dataclass
from datetime import datetime
from typing import Final

from sqlalchemy import delete, func, select, update
from sqlalchemy.orm import Session

from app.kern.dokumente.ablage import Ablage
from app.kern.dokumente.modelle import Dokument
from app.kern.dokumente.verschluesselung import entschluessele, verschluessele
from app.kern.haushalt import Haushalt
from app.kern.sicherheit.anmeldung import token_hash
from app.kern.sicherheit.entfernen import REGISTER as ENTFERNREGISTER
from app.kern.sicherheit.modelle import (
    Benutzer,
    Benutzerschluessel,
    ChatEinrichtung,
    DekUmschlag,
    Einladung,
    Fehlversuch,
    GeraeteSperre,
    SchluesselUmschlag,
    Schluesselwechsel,
    Sitzung,
    SprachmodellZugang,
)
from app.kern.sicherheit.schluessel import neuer_dek, umschliesse_fuer_sitzung
from app.kern.sicherheit.schluesselbund import (
    Schluesselbund,
    aktuelle_schluesselversion,
    laufender_wechsel,
    schluesselbund,
    umschliesse_alten_dek,
)
from app.kern.sicherheit.zugang import stelle_dek_zu
from app.kern.sicherheit.zugangsdaten import REGISTER as ZUGANGSDATEN
from app.kern.sicherung.auftrag import lege_auftrag_an
from app.kern.sicherung.schluessel import (
    ersetze_sicherungsschluessel,
    oeffne_privat,
    sicherungsschluessel,
)
from app.kern.texte import offene_texte, verschluessele_neu

ABSCHNITT: Final = 20
"""Dokumente je Abschnitt; ein Vorschlag aus dem Entwurf zu M9a, keine Rechtsregel."""

_log = logging.getLogger(__name__)


class EntfernenNichtErlaubtError(PermissionError):
    """Nur ein aktiver Verwalter entfernt Benutzer, und nicht sich selbst."""


class BenutzerUnbekanntError(LookupError):
    """Im Haushalt gibt es keinen aktiven Benutzer mit dieser ID."""


class SchluesselwechselLaeuftError(RuntimeError):
    """Ein Schlüsselwechsel läuft noch; erst danach lässt sich wieder jemand entfernen."""


class AblageNichtBereitError(RuntimeError):
    """Dokumente sind offen, aber die Ablage fehlt oder enthält keine einzige Dokumentdatei."""


class SchluesselPasstNichtError(RuntimeError):
    """Der DEK der Sitzung ist nicht der aktuelle des Haushalts."""


@dataclass(frozen=True, slots=True)
class Stand:
    """Stand des Schlüsselwechsels eines Haushalts."""

    laeuft: bool
    offene_dokumente: int = 0
    offene_texte: int = 0
    """Zeilen mit verschlüsselten Texten (E-62), die noch die alte Schlüsselversion tragen."""
    sicherungsauftrag: uuid.UUID | None = None
    """Auftrag an den Sicherungsdienst, wenn dieser Abschnitt den Wechsel beendet hat."""


def _offene_dokumente(session: Session, haushalt_id: uuid.UUID, wechsel: Schluesselwechsel) -> int:
    return (
        session.scalar(
            select(func.count())
            .select_from(Dokument)
            .where(
                Dokument.haushalt_id == haushalt_id,
                Dokument.schluesselversion == wechsel.alte_version,
            )
        )
        or 0
    )


def stand(session: Session, haushalt_id: uuid.UUID) -> Stand:
    wechsel = laufender_wechsel(session, haushalt_id)
    if wechsel is None:
        return Stand(laeuft=False)
    return Stand(
        laeuft=True,
        offene_dokumente=_offene_dokumente(session, haushalt_id, wechsel),
        offene_texte=offene_texte(session, haushalt_id, wechsel.alte_version),
    )


def _sperre_zugang(session: Session, benutzer: Benutzer, zeitpunkt: datetime) -> None:
    """Schritt 1 von E-52: Zugang sperren, Zeile behalten."""
    benutzer.deaktiviert_am = zeitpunkt
    benutzer.heimnetz_gesperrt_bis = None
    # Den Zugang eines Sprachmodells (M9c) ausdrücklich vor seinem Umschlag: Die Kaskade sähe
    # das Audit-Log nicht.
    for tabelle in (
        Sitzung,
        GeraeteSperre,
        Fehlversuch,
        DekUmschlag,
        SprachmodellZugang,
        SchluesselUmschlag,
        ChatEinrichtung,
    ):
        session.execute(delete(tabelle).where(tabelle.benutzer_id == benutzer.id))
    session.execute(delete(Benutzerschluessel).where(Benutzerschluessel.benutzer_id == benutzer.id))
    # Zugangsdaten für fremde Dienste in Tabellen der Module (E-73).
    ZUGANGSDATEN.loesche(session, benutzer.id)
    # Was Module mit der Person löschen, etwa den Verlauf ihrer Chats (E-66).
    ENTFERNREGISTER.loesche(session, benutzer.id)
    session.flush()


def _beginne_wechsel(
    session: Session, *, haushalt_id: uuid.UUID, alter_dek: bytes, zeitpunkt: datetime
) -> tuple[bytes, int]:
    """Schritt 2 von E-52: neuer DEK, Zustellung an alle aktiven Benutzer, neues Schlüsselpaar
    der Sicherung. Gibt den neuen DEK und seine Version."""
    alte_version = aktuelle_schluesselversion(session, haushalt_id)
    dek = neuer_dek()
    session.add(
        Schluesselwechsel(
            haushalt_id=haushalt_id,
            alte_version=alte_version,
            neue_version=alte_version + 1,
            alter_dek=umschliesse_alten_dek(
                haushalt_id=haushalt_id,
                neuer_dek=dek,
                alter_dek=alter_dek,
                alte_version=alte_version,
            ),
            begonnen_am=zeitpunkt,
        )
    )
    aktive = session.scalars(
        select(Benutzer.id).where(
            Benutzer.haushalt_id == haushalt_id, Benutzer.deaktiviert_am.is_(None)
        )
    ).all()
    mit_schluessel = set(
        session.scalars(
            select(Benutzerschluessel.benutzer_id).where(Benutzerschluessel.benutzer_id.in_(aktive))
        )
    )
    if mit_schluessel != set(aktive):
        # Ohne Schlüsselpaar bekäme jemand den neuen DEK nicht; vor M9a gab es nur einen
        # Benutzer, und wer einlädt, hat sich nach dem Update angemeldet (E-56).
        msg = "Ein aktiver Benutzer hat noch kein Schlüsselpaar."
        raise RuntimeError(msg)
    for benutzer_id in aktive:
        stelle_dek_zu(
            session,
            benutzer_id=benutzer_id,
            haushalt_id=haushalt_id,
            dek=dek,
            schluesselversion=alte_version + 1,
        )
    ersetze_sicherungsschluessel(session, haushalt_id=haushalt_id, dek=dek, zeitpunkt=zeitpunkt)
    session.flush()
    return dek, alte_version + 1


def _beende_alte_sitzungen(
    session: Session, *, haushalt_id: uuid.UUID, token: str, dek: bytes, schluesselversion: int
) -> None:
    """Sitzungen mit dem alten DEK enden; die handelnde bekommt den neuen.

    Eine Sitzung, die eine gleichzeitige Anmeldung erst nach diesem Schritt festschreibt, sieht
    das Löschen nicht. Sie trägt aber die alte Version und endet bei ihrer ersten Anfrage
    (``pruefe_sitzung``).
    """
    eigene = token_hash(token)
    benutzer = select(Benutzer.id).where(Benutzer.haushalt_id == haushalt_id)
    session.execute(
        delete(Sitzung).where(Sitzung.benutzer_id.in_(benutzer), Sitzung.token_hash != eigene)
    )
    session.execute(
        update(Sitzung)
        .where(Sitzung.token_hash == eigene)
        .values(
            dek=umschliesse_fuer_sitzung(token, eigene, dek), schluesselversion=schluesselversion
        )
    )


def _pruefe_aktuellen_dek(session: Session, haushalt_id: uuid.UUID, dek: bytes) -> None:
    """``dek`` muss der aktuelle DEK sein, sonst würde ein falscher als „alter“ umschlossen und
    der echte ginge verloren. Prüfstein ist der private Schlüssel der Sicherung: Er ist mit dem
    aktuellen DEK umschlossen (E-44, E-52).
    """
    schluessel = sicherungsschluessel(session, haushalt_id)
    if schluessel is None or oeffne_privat(haushalt_id, dek, schluessel.privat) is None:
        msg = "Der Schlüssel der Sitzung ist nicht der aktuelle des Haushalts."
        raise SchluesselPasstNichtError(msg)


def entferne_benutzer(
    session: Session,
    *,
    handelnder: Benutzer,
    benutzer_id: uuid.UUID,
    dek: bytes,
    token: str,
    zeitpunkt: datetime,
) -> Stand:
    """Benutzer entfernen und den Schlüsselwechsel beginnen (E-52).

    ``dek`` und ``token`` stammen aus der Sitzung des Verwalters; sie bekommt den neuen DEK.

    Raises:
        EntfernenNichtErlaubtError: wenn ``handelnder`` kein aktiver Verwalter ist oder sich
            selbst entfernen will.
        BenutzerUnbekanntError: wenn es im Haushalt keinen aktiven Benutzer ``benutzer_id`` gibt.
        SchluesselwechselLaeuftError: wenn noch ein Schlüsselwechsel läuft.
        SchluesselPasstNichtError: wenn ``dek`` nicht der aktuelle DEK des Haushalts ist;
            geändert ist dann nichts.
    """
    if not handelnder.verwalter or handelnder.deaktiviert_am is not None:
        msg = "Benutzer entfernen darf nur ein Verwalter."
        raise EntfernenNichtErlaubtError(msg)
    if benutzer_id == handelnder.id:
        msg = "Sich selbst kann niemand entfernen."
        raise EntfernenNichtErlaubtError(msg)
    haushalt_id = handelnder.haushalt_id
    haushalt = session.scalars(
        select(Haushalt).where(Haushalt.id == haushalt_id).with_for_update()
    ).one()
    ziel = session.get(Benutzer, benutzer_id)
    if ziel is None or ziel.haushalt_id != haushalt_id or ziel.deaktiviert_am is not None:
        raise BenutzerUnbekanntError(str(benutzer_id))
    if laufender_wechsel(session, haushalt_id, sperren=True) is not None:
        msg = "Ein Schlüsselwechsel läuft noch."
        raise SchluesselwechselLaeuftError(msg)
    _pruefe_aktuellen_dek(session, haushalt_id, dek)

    _sperre_zugang(session, ziel, zeitpunkt)
    session.execute(delete(Einladung).where(Einladung.haushalt_id == haushalt_id))
    aktive = session.scalar(
        select(func.count())
        .select_from(Benutzer)
        .where(Benutzer.haushalt_id == haushalt_id, Benutzer.deaktiviert_am.is_(None))
    )
    if aktive == 1 and haushalt.betriebsart != "einzel":
        haushalt.betriebsart = "einzel"
    neuer, version = _beginne_wechsel(
        session, haushalt_id=haushalt_id, alter_dek=dek, zeitpunkt=zeitpunkt
    )
    _beende_alte_sitzungen(
        session, haushalt_id=haushalt_id, token=token, dek=neuer, schluesselversion=version
    )
    session.flush()
    return stand(session, haushalt_id)


def _neu_verschluesseln(ablage: Ablage, dokument: Dokument, bund: Schluesselbund) -> bool:
    """Datei eines Dokuments mit dem neuen DEK; ``False``, wenn sie fehlt oder nicht passt.

    Ein abgebrochener Abschnitt kann die Datei schon ersetzt haben, ohne dass die Datenbank es
    weiß; dann öffnet sie der neue DEK, und es bleibt nur die Version nachzutragen.
    """
    assert bund.alte_version is not None  # noqa: S101 - nur während eines Wechsels
    inhalt = ablage.lies(dokument.id)
    if inhalt is None:
        return False
    alter = bund.dek_fuer(bund.alte_version)
    klartext = (
        None if alter is None else entschluessele(alter, dokument.id, bund.alte_version, inhalt)
    )
    if klartext is None:
        schon_neu = entschluessele(bund.dek, dokument.id, bund.version, inhalt)
        return schon_neu is not None and _passt(dokument, schon_neu)
    if not _passt(dokument, klartext):
        return False
    ablage.ersetze(dokument.id, verschluessele(bund.dek, dokument.id, bund.version, klartext))
    return True


def _passt(dokument: Dokument, klartext: bytes) -> bool:
    return (
        len(klartext) == dokument.groesse and hashlib.sha256(klartext).digest() == dokument.sha256
    )


def setze_fort(
    session: Session,
    ablage: Ablage | None,
    *,
    haushalt_id: uuid.UUID,
    dek: bytes,
    zeitpunkt: datetime,
    anzahl: int = ABSCHNITT,
) -> Stand:
    """Einen Abschnitt des Schlüsselwechsels: einen Abschnitt der angemeldeten Texte (E-62) und
    bis zu ``anzahl`` Dokumente neu verschlüsseln; ist nichts mehr offen, den Wechsel beenden
    (E-52).

    Gleichzeitige Abschnitte warten aufeinander (Sperre auf dem Wechsel). Ein Dokument, dessen
    Datei fehlt oder sich mit keinem der beiden Schlüssel öffnen lässt, war schon vorher
    beschädigt; es bekommt die neue Version, damit der Wechsel enden kann, und bleibt beim
    Lesen als beschädigt erkennbar. Protokolliert wird nur seine ID.

    Sind Dokumente offen und fehlt die Ablage oder enthält sie keine einzige Dokumentdatei, ist
    das Verzeichnis vermutlich nicht eingebunden. Dann bricht der Abschnitt vor jeder Änderung
    ab, statt alle Dokumente als beschädigt hochzuzählen.

    Raises:
        SchluesselPasstNichtError: wenn ``dek`` nicht der neue DEK ist.
        AblageNichtBereitError: wenn Dokumente offen sind und die Ablage fehlt oder leer ist;
            geändert ist dann nichts.
    """
    wechsel = laufender_wechsel(session, haushalt_id, sperren=True)
    if wechsel is None:
        return Stand(laeuft=False)
    bund = schluesselbund(session, haushalt_id, dek)
    if bund.version != wechsel.neue_version or bund.alter_dek is None:
        msg = "Der Schlüssel der Sitzung passt nicht zum laufenden Wechsel."
        raise SchluesselPasstNichtError(msg)
    if _offene_dokumente(session, haushalt_id, wechsel) and (
        ablage is None or not ablage.enthaelt_dokumente()
    ):
        msg = "Die Ablage der Dokumente fehlt oder ist leer."
        raise AblageNichtBereitError(msg)
    verschluessele_neu(session, haushalt_id, bund)
    if ablage is not None:  # sonst ist kein Dokument offen (oben geprüft)
        dokumente = session.scalars(
            select(Dokument)
            .where(
                Dokument.haushalt_id == haushalt_id,
                Dokument.schluesselversion == wechsel.alte_version,
            )
            .order_by(Dokument.id)
            .limit(anzahl)
        ).all()
        for dokument in dokumente:
            if not _neu_verschluesseln(ablage, dokument, bund):
                _log.warning(
                    "Dokument %s ließ sich beim Schlüsselwechsel nicht öffnen.", dokument.id
                )
            dokument.schluesselversion = wechsel.neue_version
        session.flush()
    offen = _offene_dokumente(session, haushalt_id, wechsel)
    texte = offene_texte(session, haushalt_id, wechsel.alte_version)
    if offen or texte:
        return Stand(laeuft=True, offene_dokumente=offen, offene_texte=texte)
    wechsel.alter_dek = None
    wechsel.beendet_am = zeitpunkt
    benutzer = select(Benutzer.id).where(Benutzer.haushalt_id == haushalt_id)
    session.execute(
        delete(DekUmschlag).where(
            DekUmschlag.benutzer_id.in_(benutzer),
            DekUmschlag.schluesselversion < wechsel.neue_version,
        )
    )
    auftrag = lege_auftrag_an(session, haushalt_id=haushalt_id, anlass="schluesselwechsel_beendet")
    session.flush()
    return Stand(laeuft=False, sicherungsauftrag=auftrag)
