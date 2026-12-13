# SPDX-License-Identifier: AGPL-3.0-or-later
"""Einladung weiterer Personen in den Haushalt (Fachkonzept 11.1, E-51, E-53).

- Ein angemeldeter Verwalter lädt ein. Der Server erzeugt einen Einladungscode im Format des
  Einmalcodes (zwölf Zeichen aus 32, 60 Bit, E-50) und umschließt den DEK mit einem Schlüssel
  aus dem Code (Argon2id mit eigenem Salz, AES-256-GCM; die Zusatzdaten nennen Haushalt und
  Einladung). Gespeichert wird nur der Umschlag, nie der Code.
- Der Code gilt einmal und 24 Stunden; der Verwalter kann die Einladung zurückziehen.
- Lädt der Verwalter die zweite Person ein (Haushalt ``einzel``), wählt er die Betriebsart;
  die Annahme übernimmt sie (E-53).
- Mit dem Code legt die Person Anmeldename und Passwort fest. Der Server öffnet den Umschlag,
  legt Benutzer, Schlüsselpaar und Wiederherstellungsschlüssel an, stellt ihr den DEK zu und
  löscht die Einladung.
- Ein falscher Code antwortet immer gleich und verbraucht keine Einladung. Geprüft wird gegen
  jede offene Einladung, ohne früh abzubrechen; eine Sperre nach Fehlversuchen gibt es nicht,
  wie beim Einmalcode.

Alle Funktionen committen nicht; das tut der Aufrufer. Keine Funktion schreibt Code, DEK oder
Passwort in Logs oder Meldungen.
"""

import secrets
import uuid
from datetime import datetime, timedelta
from typing import Final, Literal, cast

from argon2 import PasswordHasher
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.kern.haushalt import Haushalt
from app.kern.sicherheit.anmeldung import lege_benutzer_an
from app.kern.sicherheit.einmalcode import normalform
from app.kern.sicherheit.modelle import Benutzer, Einladung
from app.kern.sicherheit.passwort import pruefe_passwortregeln
from app.kern.sicherheit.schluessel import (
    KdfParameter,
    kdf_parameter,
    leite_ab,
    neues_salz,
    oeffne,
    umschliesse,
)
from app.kern.sicherheit.zugang import Zugang, stelle_schluessel_aus

GUELTIGKEIT: Final = timedelta(hours=24)
"""Ein Einladungscode gilt 24 Stunden (E-51)."""

# Wie der Einmalcode der Installation (installer/gemeinsam/einmalcode.sh): ohne I, O, 0 und 1.
_ALPHABET: Final = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
_LAENGE: Final = 12
_LEERLAUF_SALZ: Final = bytes(16)

GewaehlteBetriebsart = Literal["haushalt_gemeinsam", "haushalt_getrennt"]


class EinladungNichtErlaubtError(Exception):
    """Nur ein aktiver Verwalter lädt ein und zieht Einladungen zurück (E-53)."""


class BetriebsartUngueltigError(ValueError):
    """Die Betriebsart wird genau bei der Einladung der zweiten Person gewählt (E-53)."""


class EinladungUngueltigError(Exception):
    """Der Code öffnet keine offene Einladung; die Meldung sagt nicht, warum."""


def neuer_einladungscode() -> str:
    """Zwölf Zeichen aus 32, in Gruppen zu vier wie der Einmalcode (E-50, E-51)."""
    roh = "".join(secrets.choice(_ALPHABET) for _ in range(_LAENGE))
    return f"{roh[0:4]}-{roh[4:8]}-{roh[8:12]}"


def einladung_zusatzdaten(haushalt_id: uuid.UUID, einladung_id: uuid.UUID) -> bytes:
    """Zusatzdaten des Umschlags: Haushalt und Einladung (Kap. 4.5)."""
    return f"finanzmanager/einladung/{haushalt_id}/{einladung_id}".encode("ascii")


def _pruefe_verwalter(benutzer: Benutzer) -> None:
    if not benutzer.verwalter or benutzer.deaktiviert_am is not None:
        msg = "Nur ein Verwalter lädt ein und zieht Einladungen zurück."
        raise EinladungNichtErlaubtError(msg)


def _raeume_ab(session: Session, haushalt_id: uuid.UUID, zeitpunkt: datetime) -> None:
    """Abgelaufene Einladungen löschen (Kap. 4.5). Nur mit einem Handelnden (E-55)."""
    session.execute(
        delete(Einladung).where(
            Einladung.haushalt_id == haushalt_id, Einladung.gueltig_bis <= zeitpunkt
        )
    )


def lade_ein(
    session: Session,
    *,
    verwalter: Benutzer,
    dek: bytes,
    betriebsart: GewaehlteBetriebsart | None,
    hasher: PasswordHasher,
    zeitpunkt: datetime,
) -> tuple[Einladung, str]:
    """Neue Einladung; gibt sie und den Code zurück, den nur diese Antwort kennt.

    Raises:
        EinladungNichtErlaubtError: wenn der Benutzer kein aktiver Verwalter ist.
        BetriebsartUngueltigError: wenn die Betriebsart bei der zweiten Person fehlt oder
            später angegeben ist.
    """
    _pruefe_verwalter(verwalter)
    haushalt = session.get_one(Haushalt, verwalter.haushalt_id)
    if haushalt.betriebsart == "einzel" and betriebsart is None:
        msg = "Bei der Einladung der zweiten Person wird die Betriebsart gewählt."
        raise BetriebsartUngueltigError(msg)
    if haushalt.betriebsart != "einzel" and betriebsart is not None:
        msg = "Die Betriebsart ist schon gewählt; die Einladung ändert sie nicht."
        raise BetriebsartUngueltigError(msg)
    _raeume_ab(session, haushalt.id, zeitpunkt)
    code = neuer_einladungscode()
    parameter = kdf_parameter(hasher)
    salz = neues_salz()
    einladung = Einladung(
        id=uuid.uuid4(),
        haushalt_id=haushalt.id,
        eingeladen_von=verwalter.id,
        betriebsart=betriebsart,
        salz=salz,
        kdf_speicher=parameter.speicher,
        kdf_durchlaeufe=parameter.durchlaeufe,
        kdf_parallel=parameter.parallel,
        gueltig_bis=zeitpunkt + GUELTIGKEIT,
    )
    einladung.umschlag = umschliesse(
        leite_ab(normalform(code), salz, parameter),
        dek,
        einladung_zusatzdaten(haushalt.id, einladung.id),
    )
    session.add(einladung)
    session.flush()
    return einladung, code


def offene_einladungen(
    session: Session, haushalt_id: uuid.UUID, zeitpunkt: datetime
) -> list[Einladung]:
    """Einladungen, die noch gelten; die zuerst ablaufende zuerst."""
    return list(
        session.scalars(
            select(Einladung)
            .where(Einladung.haushalt_id == haushalt_id, Einladung.gueltig_bis > zeitpunkt)
            .order_by(Einladung.gueltig_bis, Einladung.id)
        )
    )


def ziehe_zurueck(
    session: Session, *, verwalter: Benutzer, einladung_id: uuid.UUID, zeitpunkt: datetime
) -> bool:
    """Einladung löschen; ``False``, wenn es sie im Haushalt nicht (mehr) gibt.

    Raises:
        EinladungNichtErlaubtError: wenn der Benutzer kein aktiver Verwalter ist.
    """
    _pruefe_verwalter(verwalter)
    _raeume_ab(session, verwalter.haushalt_id, zeitpunkt)
    geloescht = session.execute(
        delete(Einladung)
        .where(Einladung.id == einladung_id, Einladung.haushalt_id == verwalter.haushalt_id)
        .returning(Einladung.id)
    ).first()
    return geloescht is not None


def _parameter(einladung: Einladung) -> KdfParameter:
    return KdfParameter(
        speicher=einladung.kdf_speicher,
        durchlaeufe=einladung.kdf_durchlaeufe,
        parallel=einladung.kdf_parallel,
    )


def _oeffne(
    offene: list[Einladung], code: str, hasher: PasswordHasher
) -> tuple[Einladung, bytes] | None:
    """Die Einladung, die der Code öffnet, mit ihrem DEK.

    Jede offene Einladung wird geprüft, auch nach einem Treffer; ohne offene Einladung läuft
    eine Ableitung ins Leere. Die Antwortzeit verrät so nicht, ob oder welche passt.
    """
    eingabe = normalform(code)
    if not offene:
        leite_ab(eingabe, _LEERLAUF_SALZ, kdf_parameter(hasher))
        return None
    treffer: tuple[Einladung, bytes] | None = None
    for einladung in offene:
        dek = oeffne(
            leite_ab(eingabe, einladung.salz, _parameter(einladung)),
            einladung.umschlag,
            einladung_zusatzdaten(einladung.haushalt_id, einladung.id),
        )
        if dek is not None and treffer is None:
            treffer = (einladung, dek)
    return treffer


def nimm_an(
    session: Session,
    *,
    code: str,
    anmeldename: str,
    passwort: str,
    hasher: PasswordHasher,
    zeitpunkt: datetime,
) -> tuple[Benutzer, Zugang]:
    """Einladung annehmen: Benutzer, Schlüssel und Zustellung des DEK; die Einladung entfällt.

    Der neue Benutzer ist kein Verwalter. Ist der Haushalt noch ``einzel``, gilt danach die
    Betriebsart, die der Verwalter beim Einladen gewählt hat (E-53). Ab hier muss der Aufrufer
    den neuen Benutzer als Handelnden setzen, sonst lehnt das Audit-Log den Commit ab (E-55).

    Raises:
        PasswortUngueltigError: wenn das Passwort die Regeln nicht erfüllt; geprüft wird das vor
            dem Code, eine Einladung wird dabei nicht verbraucht.
        EinladungUngueltigError: wenn der Code keine offene Einladung öffnet, auch wenn eine
            gleichzeitige Annahme sie gerade verbraucht hat.
        BenutzerUngueltigError: bei unzulässigem oder schon vergebenem Anmeldenamen.
    """
    pruefe_passwortregeln(passwort)
    offene = list(session.scalars(select(Einladung).where(Einladung.gueltig_bis > zeitpunkt)))
    geoeffnet = _oeffne(offene, code, hasher)
    if geoeffnet is None:
        raise EinladungUngueltigError
    einladung, dek = geoeffnet
    # Verbraucht genau einmal: Eine gleichzeitige Annahme wartet hier und findet nichts mehr.
    verbraucht = session.execute(
        delete(Einladung).where(Einladung.id == einladung.id).returning(Einladung.id)
    ).first()
    if verbraucht is None:
        raise EinladungUngueltigError
    benutzer = lege_benutzer_an(
        session,
        haushalt_id=einladung.haushalt_id,
        anmeldename=anmeldename,
        passwort=passwort,
        hasher=hasher,
    )
    haushalt = session.get_one(Haushalt, einladung.haushalt_id)
    if haushalt.betriebsart == "einzel" and einladung.betriebsart is not None:
        haushalt.betriebsart = cast("GewaehlteBetriebsart", einladung.betriebsart)
    _raeume_ab(session, einladung.haushalt_id, zeitpunkt)
    zugang = stelle_schluessel_aus(
        session, benutzer=benutzer, dek=dek, passwort=passwort, hasher=hasher, zeitpunkt=zeitpunkt
    )
    return benutzer, zugang
