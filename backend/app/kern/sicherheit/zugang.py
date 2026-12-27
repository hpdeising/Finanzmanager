# SPDX-License-Identifier: AGPL-3.0-or-later
"""Haushaltsschlüssel, Schlüsselpaar und Wiederherstellungsschlüssel eines Benutzers (Kap. 11.1).

Entscheidungen vom 08.12.2026 (E-42) und 13.12.2026 (E-51, E-56):

- Bei der Einrichtung entstehen der DEK, das Schlüsselpaar des Benutzers und ein
  Wiederherstellungsschlüssel. Passwort und Wiederherstellungsschlüssel umschließen den
  privaten Schlüssel; den DEK hält der Benutzer als HPKE-Umschlag an seinen öffentlichen.
- Umschläge aus der Zeit vor M9a umschließen noch den DEK (``inhalt = 'dek'``). Die erste
  Anmeldung nach dem Update stellt sie um: Schlüsselpaar, Zustellung des DEK, Passwort-Umschlag
  auf den privaten Schlüssel und ein neuer Wiederherstellungsschlüssel, den der Benutzer
  bestätigt. Der alte öffnet danach nur noch ältere Sicherungen (E-56).
- Benutzer aus der Zeit vor dem Schlüsselmodell (Migration 0006) bekommen alles bei der
  nächsten Anmeldung.
- Der Wiederherstellungsschlüssel wird genau einmal angezeigt; der Benutzer bestätigt die
  Sicherung, indem er ihn erneut eingibt.
- Ein Passwortwechsel umschließt nur neu, was der Umschlag schon umschloss.
- Passwort vergessen: Anmeldename und Wiederherstellungsschlüssel setzen ein neues Passwort;
  alle Sitzungen enden. Die Sperre nach Fehlversuchen gilt auch für diesen Weg.
- Ein angemeldeter Benutzer erzeugt mit seinem Passwort einen neuen
  Wiederherstellungsschlüssel; der alte gilt sofort nicht mehr.
- Ab M9c endet mit „Passwort vergessen“ der Zugang eines Sprachmodells (Fachkonzept 11.1,
  technische Festlegung im Rahmen von E-64): Dann könnte jemand anderes das Konto übernommen
  haben. Ein Passwortwechsel mit dem bisherigen Passwort lässt ihn bestehen.

Alle Funktionen committen nicht; das tut der Aufrufer (bei Fehlversuchen auch im Fehlerfall).
"""

import uuid
from dataclasses import dataclass
from datetime import datetime
from typing import cast

from argon2 import PasswordHasher
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.kern.sicherheit.anmeldung import (
    beende_alle_sitzungen,
    finde_zum_versuch,
    setze_passwort_hash,
    versuche,
)
from app.kern.sicherheit.geraet import Geraet
from app.kern.sicherheit.modelle import (
    Benutzer,
    Benutzerschluessel,
    ChatEinrichtung,
    DekUmschlag,
    SchluesselUmschlag,
    SprachmodellZugang,
)
from app.kern.sicherheit.passwort import pruefe_passwortregeln
from app.kern.sicherheit.schluessel import (
    ERSTE_SCHLUESSELVERSION,
    Art,
    Inhalt,
    KdfParameter,
    dek_info,
    kdf_parameter,
    leite_ab,
    neuer_dek,
    neuer_wiederherstellungsschluessel,
    neues_benutzerschluesselpaar,
    neues_salz,
    normalisiere_wiederherstellungsschluessel,
    oeffne,
    oeffne_dek_mit,
    umschliesse,
    umschliesse_dek_fuer,
    zusatzdaten,
)
from app.kern.sicherheit.schluesselbund import aktuelle_schluesselversion
from app.kern.sicherheit.zugangsdaten import REGISTER as ZUGANGSDATEN

SCHLUESSEL_PASST_NICHT = "Der Schlüssel passt nicht zum Passwort."


@dataclass(frozen=True, slots=True)
class Zugang:
    """DEK nach erfolgreicher Prüfung mit seiner Schlüsselversion (E-52);
    ``wiederherstellungsschluessel`` nur, wenn eben neu. ``umgestellt``: Diese Anmeldung hat
    Umschläge aus der Zeit vor M9a umgestellt; der neue Wiederherstellungsschlüssel ersetzt
    einen, den ältere Sicherungen noch tragen (E-56)."""

    dek: bytes
    schluesselversion: int
    wiederherstellungsschluessel: str | None = None
    umgestellt: bool = False


@dataclass(frozen=True, slots=True)
class _Geoeffnet:
    """Inhalt eines geöffneten Umschlags: DEK oder privater Schlüssel."""

    inhalt: Inhalt
    roh: bytes


def _umschlag(session: Session, benutzer_id: uuid.UUID, art: Art) -> SchluesselUmschlag | None:
    return session.get(SchluesselUmschlag, (benutzer_id, art))


def _parameter(umschlag: SchluesselUmschlag) -> KdfParameter:
    """Parameter von Argon2id; nur Umschläge für Passwort und Wiederherstellungsschlüssel."""
    if (
        umschlag.kdf_speicher is None
        or umschlag.kdf_durchlaeufe is None
        or umschlag.kdf_parallel is None
    ):
        msg = "Der Umschlag ist nicht mit Argon2id abgeleitet."
        raise RuntimeError(msg)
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
    inhalt: _Geoeffnet,
    parameter: KdfParameter,
    zeitpunkt: datetime,
) -> None:
    """Umschlag neu anlegen oder neu umschließen, mit frischem Salz."""
    salz = neues_salz()
    zusatz = zusatzdaten(art, benutzer_id, inhalt.inhalt)
    umschlossen = umschliesse(leite_ab(geheimnis, salz, parameter), inhalt.roh, zusatz)
    umschlag = _umschlag(session, benutzer_id, art)
    if umschlag is None:
        umschlag = SchluesselUmschlag(benutzer_id=benutzer_id, art=art)
        session.add(umschlag)
    umschlag.inhalt = inhalt.inhalt
    umschlag.salz = salz
    umschlag.kdf_speicher = parameter.speicher
    umschlag.kdf_durchlaeufe = parameter.durchlaeufe
    umschlag.kdf_parallel = parameter.parallel
    umschlag.umschlag = umschlossen
    umschlag.umschlossen_am = zeitpunkt
    umschlag.bestaetigt_am = None
    session.flush()


def _oeffne_umschlag(umschlag: SchluesselUmschlag, art: Art, geheimnis: str) -> _Geoeffnet | None:
    inhalt = cast("Inhalt", umschlag.inhalt)
    schluessel = leite_ab(geheimnis, umschlag.salz, _parameter(umschlag))
    roh = oeffne(schluessel, umschlag.umschlag, zusatzdaten(art, umschlag.benutzer_id, inhalt))
    return None if roh is None else _Geoeffnet(inhalt=inhalt, roh=roh)


def _oeffne(
    session: Session, benutzer_id: uuid.UUID, art: Art, geheimnis: str
) -> _Geoeffnet | None:
    umschlag = _umschlag(session, benutzer_id, art)
    return None if umschlag is None else _oeffne_umschlag(umschlag, art, geheimnis)


def _dek(session: Session, benutzer: Benutzer, geoeffnet: _Geoeffnet) -> tuple[bytes, int]:
    """DEK und seine Version aus einem geöffneten Umschlag, über den HPKE-Umschlag der neuesten
    Schlüsselversion. Ein Umschlag aus der Zeit vor M9a hält den DEK der ersten Version.

    Raises:
        RuntimeError: wenn der Benutzer keinen passenden HPKE-Umschlag hat (Datenfehler).
    """
    if geoeffnet.inhalt == "dek":
        return geoeffnet.roh, ERSTE_SCHLUESSELVERSION
    zeile = session.scalars(
        select(DekUmschlag)
        .where(DekUmschlag.benutzer_id == benutzer.id)
        .order_by(DekUmschlag.schluesselversion.desc())
        .limit(1)
    ).one_or_none()
    dek = (
        None
        if zeile is None
        else oeffne_dek_mit(
            geoeffnet.roh,
            zeile.umschlag,
            dek_info(benutzer.haushalt_id, benutzer.id, zeile.schluesselversion),
        )
    )
    if dek is None or zeile is None:
        msg = "Der Haushaltsschlüssel des Benutzers lässt sich nicht öffnen."
        raise RuntimeError(msg)
    return dek, zeile.schluesselversion


def dek_mit_privatem_schluessel(
    session: Session, benutzer: Benutzer, privat: bytes
) -> tuple[bytes, int]:
    """DEK der neuesten Schlüsselversion und diese Version, geöffnet mit dem privaten Schlüssel
    des Benutzers (E-51, E-52); etwa für den Zugang eines Sprachmodells (M9c).

    Raises:
        RuntimeError: wenn der Benutzer keinen passenden HPKE-Umschlag hat (Datenfehler).
    """
    return _dek(session, benutzer, _Geoeffnet(inhalt="privat", roh=privat))


def privater_schluessel_mit_passwort(
    session: Session, benutzer_id: uuid.UUID, passwort: str
) -> bytes:
    """Privater Schlüssel des Benutzers aus dem Umschlag seines Passworts.

    ``passwort`` ist das geltende Passwort; der Aufrufer prüft es vorher (``pruefe_passwort``).

    Raises:
        RuntimeError: wenn der Umschlag nicht passt oder noch den DEK aus der Zeit vor M9a
            umschließt; die Anmeldung stellt ihn um, ein angemeldeter Benutzer hat ihn also
            schon umgestellt (Datenfehler).
    """
    geoeffnet = _mit_passwort(session, benutzer_id, passwort)
    if geoeffnet.inhalt != "privat":
        raise RuntimeError(SCHLUESSEL_PASST_NICHT)
    return geoeffnet.roh


def beende_sprachmodell_zugang(session: Session, benutzer_id: uuid.UUID) -> bool:
    """Zugang eines Sprachmodells beenden: erst den Zugang samt Hash des Tokens, dann den
    Umschlag löschen. ``True``, wenn es einen Zugang gab.

    Fachkonzept 11.1, technische Festlegungen im Rahmen von E-64: Widerruf, „Passwort
    vergessen“; beim Entfernen löscht der Schlüsselwechsel alle Umschläge (E-52), und der
    Zugang geht mit (``ON DELETE CASCADE``, Migration 0038). Die Kaskade führt PostgreSQL als
    Eigentümer der Tabelle aus; das Audit-Log sähe sie nicht. Deshalb löscht diese Funktion
    den Zugang ausdrücklich, damit beide Einträge unter der Person stehen.
    """
    session.execute(delete(SprachmodellZugang).where(SprachmodellZugang.benutzer_id == benutzer_id))
    geloescht = session.execute(
        delete(SchluesselUmschlag)
        .where(
            SchluesselUmschlag.benutzer_id == benutzer_id,
            SchluesselUmschlag.art == "sprachmodell",
        )
        .returning(SchluesselUmschlag.benutzer_id)
    ).first()
    session.flush()
    return geloescht is not None


def entferne_chat_einrichtung(session: Session, benutzer_id: uuid.UUID) -> bool:
    """Einrichtung des Chats samt API-Schlüssel löschen; ``True``, wenn es sie gab (E-66)."""
    geloescht = session.execute(
        delete(ChatEinrichtung)
        .where(ChatEinrichtung.benutzer_id == benutzer_id)
        .returning(ChatEinrichtung.benutzer_id)
    ).first()
    return geloescht is not None


def stelle_dek_zu(
    session: Session,
    *,
    benutzer_id: uuid.UUID,
    haushalt_id: uuid.UUID,
    dek: bytes,
    schluesselversion: int,
) -> None:
    """DEK als HPKE-Umschlag an den öffentlichen Schlüssel des Benutzers (E-51).

    Dafür braucht der Server kein Passwort; so bekommen auch eingeladene Benutzer und nach
    einem Schlüsselwechsel alle verbleibenden den DEK.
    """
    oeffentlich = session.get_one(Benutzerschluessel, benutzer_id).oeffentlich
    session.add(
        DekUmschlag(
            benutzer_id=benutzer_id,
            schluesselversion=schluesselversion,
            umschlag=umschliesse_dek_fuer(
                oeffentlich, dek, dek_info(haushalt_id, benutzer_id, schluesselversion)
            ),
        )
    )
    session.flush()


def _neuer_wiederherstellungsschluessel(
    session: Session,
    *,
    benutzer_id: uuid.UUID,
    inhalt: _Geoeffnet,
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
        inhalt=inhalt,
        parameter=parameter,
        zeitpunkt=zeitpunkt,
    )
    return schluessel


def _schluesselpaar_fuer(
    session: Session,
    *,
    benutzer: Benutzer,
    dek: bytes,
    passwort: str,
    parameter: KdfParameter,
    zeitpunkt: datetime,
) -> tuple[str, int]:
    """Schlüsselpaar anlegen, DEK zustellen, privaten Schlüssel mit Passwort und neuem
    Wiederherstellungsschlüssel umschließen (E-51). Gibt den Wiederherstellungsschlüssel und
    die Version, unter der der DEK zugestellt ist.

    ``dek`` ist der DEK der aktuellen Schlüsselversion des Haushalts (E-52).
    """
    version = aktuelle_schluesselversion(session, benutzer.haushalt_id)
    privat, oeffentlich = neues_benutzerschluesselpaar()
    session.add(Benutzerschluessel(benutzer_id=benutzer.id, oeffentlich=oeffentlich))
    session.flush()
    stelle_dek_zu(
        session,
        benutzer_id=benutzer.id,
        haushalt_id=benutzer.haushalt_id,
        dek=dek,
        schluesselversion=version,
    )
    inhalt = _Geoeffnet(inhalt="privat", roh=privat)
    _schreibe(
        session,
        benutzer_id=benutzer.id,
        art="passwort",
        geheimnis=passwort,
        inhalt=inhalt,
        parameter=parameter,
        zeitpunkt=zeitpunkt,
    )
    schluessel = _neuer_wiederherstellungsschluessel(
        session, benutzer_id=benutzer.id, inhalt=inhalt, parameter=parameter, zeitpunkt=zeitpunkt
    )
    return schluessel, version


def lege_schluessel_an(
    session: Session,
    *,
    benutzer: Benutzer,
    passwort: str,
    hasher: PasswordHasher,
    zeitpunkt: datetime,
) -> Zugang:
    """Neuer DEK für einen Haushalt ohne DEK, mit Schlüsselpaar und Wiederherstellungsschlüssel.

    Raises:
        RuntimeError: wenn ein anderer Benutzer des Haushalts schon einen Schlüssel hat; ein
            weiterer Benutzer bekommt den DEK nur über eine Einladung (E-51).
    """
    vorhanden = session.scalars(
        select(SchluesselUmschlag.benutzer_id)
        .join(Benutzer, Benutzer.id == SchluesselUmschlag.benutzer_id)
        .where(Benutzer.haushalt_id == benutzer.haushalt_id)
        .limit(1)
    ).first()
    if vorhanden is not None:
        msg = "Der Haushalt hat schon einen Haushaltsschlüssel."
        raise RuntimeError(msg)
    dek = neuer_dek()
    schluessel, version = _schluesselpaar_fuer(
        session,
        benutzer=benutzer,
        dek=dek,
        passwort=passwort,
        parameter=kdf_parameter(hasher),
        zeitpunkt=zeitpunkt,
    )
    return Zugang(dek=dek, schluesselversion=version, wiederherstellungsschluessel=schluessel)


def stelle_schluessel_aus(
    session: Session,
    *,
    benutzer: Benutzer,
    dek: bytes,
    passwort: str,
    hasher: PasswordHasher,
    zeitpunkt: datetime,
) -> Zugang:
    """Schlüsselpaar und Wiederherstellungsschlüssel für einen weiteren Benutzer, der den DEK
    des Haushalts zugestellt bekommt, etwa nach einer Einladung (E-51)."""
    schluessel, version = _schluesselpaar_fuer(
        session,
        benutzer=benutzer,
        dek=dek,
        passwort=passwort,
        parameter=kdf_parameter(hasher),
        zeitpunkt=zeitpunkt,
    )
    return Zugang(dek=dek, schluesselversion=version, wiederherstellungsschluessel=schluessel)


def zugang_nach_anmeldung(
    session: Session,
    *,
    benutzer: Benutzer,
    passwort: str,
    hasher: PasswordHasher,
    zeitpunkt: datetime,
) -> Zugang:
    """DEK nach geprüftem Passwort.

    - Benutzer ohne Schlüssel (0006) bekommen DEK, Schlüsselpaar und Wiederherstellungsschlüssel.
    - Umschläge aus der Zeit vor M9a stellt diese Anmeldung um, mit neuem
      Wiederherstellungsschlüssel (E-56).
    - Haben die Umschläge ältere Parameter, wird der des Passworts neu umschlossen.

    Raises:
        RuntimeError: wenn der Umschlag zum geprüften Passwort nicht passt (Datenfehler).
    """
    umschlag = _umschlag(session, benutzer.id, "passwort")
    if umschlag is None:
        return lege_schluessel_an(
            session, benutzer=benutzer, passwort=passwort, hasher=hasher, zeitpunkt=zeitpunkt
        )
    geoeffnet = _oeffne_umschlag(umschlag, "passwort", passwort)
    if geoeffnet is None:
        raise RuntimeError(SCHLUESSEL_PASST_NICHT)
    parameter = kdf_parameter(hasher)
    if geoeffnet.inhalt == "dek":
        schluessel, version = _schluesselpaar_fuer(
            session,
            benutzer=benutzer,
            dek=geoeffnet.roh,
            passwort=passwort,
            parameter=parameter,
            zeitpunkt=zeitpunkt,
        )
        return Zugang(
            dek=geoeffnet.roh,
            schluesselversion=version,
            wiederherstellungsschluessel=schluessel,
            umgestellt=True,
        )
    dek, version = _dek(session, benutzer, geoeffnet)
    if _parameter(umschlag) != parameter:
        _schreibe(
            session,
            benutzer_id=benutzer.id,
            art="passwort",
            geheimnis=passwort,
            inhalt=geoeffnet,
            parameter=parameter,
            zeitpunkt=zeitpunkt,
        )
    return Zugang(dek=dek, schluesselversion=version)


def wiederherstellung_bestaetigt(session: Session, benutzer_id: uuid.UUID) -> bool:
    umschlag = _umschlag(session, benutzer_id, "wiederherstellung")
    return umschlag is not None and umschlag.bestaetigt_am is not None


def bestaetige_wiederherstellung(
    session: Session, *, benutzer_id: uuid.UUID, eingabe: str, zeitpunkt: datetime
) -> bool:
    """Bestätigt die Sicherung, wenn die Eingabe den Umschlag öffnet; sonst ``False``."""
    kanonisch = normalisiere_wiederherstellungsschluessel(eingabe)
    if kanonisch is None or _oeffne(session, benutzer_id, "wiederherstellung", kanonisch) is None:
        return False
    umschlag = _umschlag(session, benutzer_id, "wiederherstellung")
    assert umschlag is not None  # noqa: S101 - _oeffne war erfolgreich
    if umschlag.bestaetigt_am is None:
        umschlag.bestaetigt_am = zeitpunkt
    return True


def _mit_passwort(session: Session, benutzer_id: uuid.UUID, passwort: str) -> _Geoeffnet:
    geoeffnet = _oeffne(session, benutzer_id, "passwort", passwort)
    if geoeffnet is None:
        raise RuntimeError(SCHLUESSEL_PASST_NICHT)
    return geoeffnet


def erneuere_wiederherstellungsschluessel(
    session: Session,
    *,
    benutzer_id: uuid.UUID,
    passwort: str,
    hasher: PasswordHasher,
    zeitpunkt: datetime,
) -> str:
    """Neuer Wiederherstellungsschlüssel; der alte gilt sofort nicht mehr (unbestätigt).

    ``passwort`` ist das geltende Passwort; der Aufrufer prüft es vorher (``pruefe_passwort``).
    Es öffnet den Umschlag, dessen Inhalt der neue Schlüssel umschließt.

    Raises:
        RuntimeError: wenn der Umschlag zum geprüften Passwort nicht passt (Datenfehler).
    """
    return _neuer_wiederherstellungsschluessel(
        session,
        benutzer_id=benutzer_id,
        inhalt=_mit_passwort(session, benutzer_id, passwort),
        parameter=kdf_parameter(hasher),
        zeitpunkt=zeitpunkt,
    )


def _setze_passwort(
    session: Session,
    *,
    benutzer: Benutzer,
    neues_passwort: str,
    inhalt: _Geoeffnet,
    hasher: PasswordHasher,
    zeitpunkt: datetime,
) -> None:
    setze_passwort_hash(benutzer, neues_passwort, hasher)
    _schreibe(
        session,
        benutzer_id=benutzer.id,
        art="passwort",
        geheimnis=neues_passwort,
        inhalt=inhalt,
        parameter=kdf_parameter(hasher),
        zeitpunkt=zeitpunkt,
    )
    beende_alle_sitzungen(session, benutzer_id=benutzer.id)


def aendere_passwort(
    session: Session,
    *,
    benutzer: Benutzer,
    passwort: str,
    neues_passwort: str,
    hasher: PasswordHasher,
    zeitpunkt: datetime,
) -> None:
    """Neues Passwort; der Umschlag wird nur neu umschlossen, alle Sitzungen enden.

    ``passwort`` ist das bisherige Passwort; der Aufrufer prüft es vorher (``pruefe_passwort``).

    Raises:
        PasswortUngueltigError: wenn das neue Passwort die Regeln nicht erfüllt.
        RuntimeError: wenn der Umschlag zum geprüften Passwort nicht passt (Datenfehler).
    """
    pruefe_passwortregeln(neues_passwort)
    _setze_passwort(
        session,
        benutzer=benutzer,
        neues_passwort=neues_passwort,
        inhalt=_mit_passwort(session, benutzer.id, passwort),
        hasher=hasher,
        zeitpunkt=zeitpunkt,
    )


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
    Bei Erfolg umschließt das neue Passwort, was der Wiederherstellungsschlüssel umschloss (den
    privaten Schlüssel, vor der ersten Anmeldung nach M9a noch den DEK). Alle Sitzungen enden,
    die Sicherung des Wiederherstellungsschlüssels gilt als bestätigt, der Zugang eines
    Sprachmodells endet (M9c), und die Einrichtung des Chats samt API-Schlüssel ist weg (E-66).

    Raises:
        PasswortUngueltigError: wenn das neue Passwort die Regeln nicht erfüllt; geprüft wird
            das vor dem Versuch, ein Regelverstoß zählt also nicht als Fehlversuch.
    """
    pruefe_passwortregeln(neues_passwort)
    kanonisch = normalisiere_wiederherstellungsschluessel(wiederherstellungsschluessel) or ""
    parameter = kdf_parameter(hasher)
    benutzer = finde_zum_versuch(session, anmeldename)
    geoeffnet: list[_Geoeffnet] = []

    def pruefe(b: Benutzer) -> bool:
        # Genau eine Ableitung je Versuch, wie im Leerlauf: Die Antwortzeit verrät nichts.
        umschlag = _umschlag(session, b.id, "wiederherstellung")
        if umschlag is None or not kanonisch:
            leite_ab(kanonisch, _LEERLAUF_SALZ, parameter)
            return False
        inhalt = _oeffne_umschlag(umschlag, "wiederherstellung", kanonisch)
        if inhalt is None:
            return False
        geoeffnet.append(inhalt)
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
    inhalt = geoeffnet[0]
    dek, version = _dek(session, benutzer, inhalt)
    _setze_passwort(
        session,
        benutzer=benutzer,
        neues_passwort=neues_passwort,
        inhalt=inhalt,
        hasher=hasher,
        zeitpunkt=zeitpunkt,
    )
    umschlag = _umschlag(session, benutzer.id, "wiederherstellung")
    if umschlag is not None and umschlag.bestaetigt_am is None:
        umschlag.bestaetigt_am = zeitpunkt
    beende_sprachmodell_zugang(session, benutzer.id)
    entferne_chat_einrichtung(session, benutzer.id)
    ZUGANGSDATEN.loesche(session, benutzer.id)
    return benutzer, Zugang(dek=dek, schluesselversion=version)
