# SPDX-License-Identifier: AGPL-3.0-or-later
"""Haushaltsschlüssel und Wiederherstellungsschlüssel eines Benutzers (Fachkonzept 11.1).

Entscheidungen vom 08.12.2026 (E-42):

- Bei der Einrichtung entsteht der DEK mit einem Wiederherstellungsschlüssel. Benutzer aus
  der Zeit vor dem Schlüsselmodell (Migration 0006) bekommen beides bei der nächsten Anmeldung.
- Der Wiederherstellungsschlüssel wird genau einmal angezeigt; der Benutzer bestätigt die
  Sicherung, indem er ihn erneut eingibt.
- Ein Passwortwechsel umschließt den DEK nur neu.
- Passwort vergessen: Anmeldename und Wiederherstellungsschlüssel setzen ein neues Passwort;
  der DEK wird neu umschlossen, alle Sitzungen enden. Die Sperre nach Fehlversuchen gilt
  auch für diesen Weg.
- Ein angemeldeter Benutzer erzeugt mit seinem Passwort einen neuen
  Wiederherstellungsschlüssel; der alte gilt sofort nicht mehr.

Alle Funktionen committen nicht; das tut der Aufrufer (bei Fehlversuchen auch im Fehlerfall).
"""

import uuid
from dataclasses import dataclass
from datetime import datetime

from argon2 import PasswordHasher
from sqlalchemy.orm import Session

from app.kern.sicherheit.anmeldung import (
    beende_alle_sitzungen,
    finde_zum_versuch,
    setze_passwort_hash,
    versuche,
)
from app.kern.sicherheit.geraet import Geraet
from app.kern.sicherheit.modelle import Benutzer, SchluesselUmschlag
from app.kern.sicherheit.passwort import pruefe_passwortregeln
from app.kern.sicherheit.schluessel import (
    Art,
    KdfParameter,
    kdf_parameter,
    leite_ab,
    neuer_dek,
    neuer_wiederherstellungsschluessel,
    neues_salz,
    normalisiere_wiederherstellungsschluessel,
    oeffne,
    umschliesse,
    zusatzdaten,
)


@dataclass(frozen=True, slots=True)
class Zugang:
    """DEK nach erfolgreicher Prüfung; ``wiederherstellungsschluessel`` nur, wenn eben neu."""

    dek: bytes
    wiederherstellungsschluessel: str | None = None


def _umschlag(session: Session, benutzer_id: uuid.UUID, art: Art) -> SchluesselUmschlag | None:
    return session.get(SchluesselUmschlag, (benutzer_id, art))


def _parameter(umschlag: SchluesselUmschlag) -> KdfParameter:
    return KdfParameter(
        speicher=umschlag.kdf_speicher,
        durchlaeufe=umschlag.kdf_durchlaeufe,
        parallel=umschlag.kdf_parallel,
    )


def _schreibe(
    session: Session,
    *,
    benutzer_id: uuid.UUID,
    art: Art,
    geheimnis: str,
    dek: bytes,
    parameter: KdfParameter,
    zeitpunkt: datetime,
) -> None:
    """Umschlag neu anlegen oder neu umschließen, mit frischem Salz."""
    salz = neues_salz()
    inhalt = umschliesse(leite_ab(geheimnis, salz, parameter), dek, zusatzdaten(art, benutzer_id))
    umschlag = _umschlag(session, benutzer_id, art)
    if umschlag is None:
        umschlag = SchluesselUmschlag(benutzer_id=benutzer_id, art=art)
        session.add(umschlag)
    umschlag.salz = salz
    umschlag.kdf_speicher = parameter.speicher
    umschlag.kdf_durchlaeufe = parameter.durchlaeufe
    umschlag.kdf_parallel = parameter.parallel
    umschlag.umschlag = inhalt
    umschlag.umschlossen_am = zeitpunkt
    umschlag.bestaetigt_am = None
    session.flush()


def _oeffne(session: Session, benutzer_id: uuid.UUID, art: Art, geheimnis: str) -> bytes | None:
    umschlag = _umschlag(session, benutzer_id, art)
    if umschlag is None:
        return None
    schluessel = leite_ab(geheimnis, umschlag.salz, _parameter(umschlag))
    return oeffne(schluessel, umschlag.umschlag, zusatzdaten(art, benutzer_id))


def _neuer_wiederherstellungsschluessel(
    session: Session,
    *,
    benutzer_id: uuid.UUID,
    dek: bytes,
    parameter: KdfParameter,
    zeitpunkt: datetime,
) -> str:
    schluessel = neuer_wiederherstellungsschluessel()
    kanonisch = normalisiere_wiederherstellungsschluessel(schluessel)
    assert kanonisch is not None  # noqa: S101 - selbst erzeugt, immer im richtigen Format
    _schreibe(
        session,
        benutzer_id=benutzer_id,
        art="wiederherstellung",
        geheimnis=kanonisch,
        dek=dek,
        parameter=parameter,
        zeitpunkt=zeitpunkt,
    )
    return schluessel


def lege_schluessel_an(
    session: Session,
    *,
    benutzer: Benutzer,
    passwort: str,
    hasher: PasswordHasher,
    zeitpunkt: datetime,
) -> Zugang:
    """Neuer DEK, umschlossen mit Passwort und neuem Wiederherstellungsschlüssel."""
    dek = neuer_dek()
    parameter = kdf_parameter(hasher)
    _schreibe(
        session,
        benutzer_id=benutzer.id,
        art="passwort",
        geheimnis=passwort,
        dek=dek,
        parameter=parameter,
        zeitpunkt=zeitpunkt,
    )
    schluessel = _neuer_wiederherstellungsschluessel(
        session, benutzer_id=benutzer.id, dek=dek, parameter=parameter, zeitpunkt=zeitpunkt
    )
    return Zugang(dek=dek, wiederherstellungsschluessel=schluessel)


def zugang_nach_anmeldung(
    session: Session,
    *,
    benutzer: Benutzer,
    passwort: str,
    hasher: PasswordHasher,
    zeitpunkt: datetime,
) -> Zugang:
    """DEK nach geprüftem Passwort; für Benutzer ohne Schlüssel (0006) wird er angelegt.

    Haben die Umschläge ältere Parameter, wird der des Passworts neu umschlossen.

    Raises:
        RuntimeError: wenn der Umschlag zum geprüften Passwort nicht passt (Datenfehler).
    """
    umschlag = _umschlag(session, benutzer.id, "passwort")
    if umschlag is None:
        return lege_schluessel_an(
            session, benutzer=benutzer, passwort=passwort, hasher=hasher, zeitpunkt=zeitpunkt
        )
    dek = _oeffne(session, benutzer.id, "passwort", passwort)
    if dek is None:
        msg = "Der Schlüssel passt nicht zum Passwort."
        raise RuntimeError(msg)
    parameter = kdf_parameter(hasher)
    if _parameter(umschlag) != parameter:
        _schreibe(
            session,
            benutzer_id=benutzer.id,
            art="passwort",
            geheimnis=passwort,
            dek=dek,
            parameter=parameter,
            zeitpunkt=zeitpunkt,
        )
    return Zugang(dek=dek)


def wiederherstellung_bestaetigt(session: Session, benutzer_id: uuid.UUID) -> bool:
    umschlag = _umschlag(session, benutzer_id, "wiederherstellung")
    return umschlag is not None and umschlag.bestaetigt_am is not None


def bestaetige_wiederherstellung(
    session: Session, *, benutzer_id: uuid.UUID, eingabe: str, zeitpunkt: datetime
) -> bool:
    """Bestätigt die Sicherung, wenn die Eingabe den DEK öffnet; sonst ``False``."""
    kanonisch = normalisiere_wiederherstellungsschluessel(eingabe)
    if kanonisch is None or _oeffne(session, benutzer_id, "wiederherstellung", kanonisch) is None:
        return False
    umschlag = _umschlag(session, benutzer_id, "wiederherstellung")
    assert umschlag is not None  # noqa: S101 - _oeffne war erfolgreich
    if umschlag.bestaetigt_am is None:
        umschlag.bestaetigt_am = zeitpunkt
    return True


def erneuere_wiederherstellungsschluessel(
    session: Session,
    *,
    benutzer_id: uuid.UUID,
    dek: bytes,
    hasher: PasswordHasher,
    zeitpunkt: datetime,
) -> str:
    """Neuer Wiederherstellungsschlüssel; der alte gilt sofort nicht mehr (unbestätigt).

    Das Passwort prüft der Aufrufer vorher (``pruefe_passwort``).
    """
    return _neuer_wiederherstellungsschluessel(
        session,
        benutzer_id=benutzer_id,
        dek=dek,
        parameter=kdf_parameter(hasher),
        zeitpunkt=zeitpunkt,
    )


def aendere_passwort(
    session: Session,
    *,
    benutzer: Benutzer,
    neues_passwort: str,
    dek: bytes,
    hasher: PasswordHasher,
    zeitpunkt: datetime,
) -> None:
    """Neues Passwort; der DEK wird nur neu umschlossen, alle Sitzungen enden.

    Das bisherige Passwort prüft der Aufrufer vorher (``pruefe_passwort``).

    Raises:
        PasswortUngueltigError: wenn das neue Passwort die Regeln nicht erfüllt.
    """
    setze_passwort_hash(benutzer, neues_passwort, hasher)
    _schreibe(
        session,
        benutzer_id=benutzer.id,
        art="passwort",
        geheimnis=neues_passwort,
        dek=dek,
        parameter=kdf_parameter(hasher),
        zeitpunkt=zeitpunkt,
    )
    beende_alle_sitzungen(session, benutzer_id=benutzer.id)


_LEERLAUF_SALZ = bytes(16)


def setze_passwort_zurueck(
    session: Session,
    *,
    anmeldename: str,
    wiederherstellungsschluessel: str,
    neues_passwort: str,
    hasher: PasswordHasher,
    zeitpunkt: datetime,
    geraet: Geraet,
) -> tuple[Benutzer, Zugang] | None:
    """Passwort vergessen: neues Passwort mit dem Wiederherstellungsschlüssel.

    ``None`` bei jedem Fehlschlag; Sperre und Zähler je Gerät wie bei der Anmeldung (E-42).
    Bei Erfolg wird der DEK mit dem neuen Passwort umschlossen, alle Sitzungen enden, und die
    Sicherung des Wiederherstellungsschlüssels gilt als bestätigt.

    Raises:
        PasswortUngueltigError: wenn das neue Passwort die Regeln nicht erfüllt; geprüft wird
            das vor dem Versuch, ein Regelverstoß zählt also nicht als Fehlversuch.
    """
    pruefe_passwortregeln(neues_passwort)
    kanonisch = normalisiere_wiederherstellungsschluessel(wiederherstellungsschluessel) or ""
    parameter = kdf_parameter(hasher)
    benutzer = finde_zum_versuch(session, anmeldename)
    geoeffnet: list[bytes] = []

    def pruefe(b: Benutzer) -> bool:
        # Genau eine Ableitung je Versuch, wie im Leerlauf: Die Antwortzeit verrät nichts.
        umschlag = _umschlag(session, b.id, "wiederherstellung")
        if umschlag is None or not kanonisch:
            leite_ab(kanonisch, _LEERLAUF_SALZ, parameter)
            return False
        schluessel = leite_ab(kanonisch, umschlag.salz, _parameter(umschlag))
        dek = oeffne(schluessel, umschlag.umschlag, zusatzdaten("wiederherstellung", b.id))
        if dek is None:
            return False
        geoeffnet.append(dek)
        return True

    if not versuche(
        session,
        benutzer,
        geraet=geraet,
        zeitpunkt=zeitpunkt,
        pruefe=pruefe,
        leerlauf=lambda: leite_ab(kanonisch, _LEERLAUF_SALZ, parameter),
    ):
        return None
    assert benutzer is not None  # noqa: S101 - versuche() ist ohne Benutzer nie erfolgreich
    dek = geoeffnet[0]
    aendere_passwort(
        session,
        benutzer=benutzer,
        neues_passwort=neues_passwort,
        dek=dek,
        hasher=hasher,
        zeitpunkt=zeitpunkt,
    )
    umschlag = _umschlag(session, benutzer.id, "wiederherstellung")
    if umschlag is not None and umschlag.bestaetigt_am is None:
        umschlag.bestaetigt_am = zeitpunkt
    return benutzer, Zugang(dek=dek)
