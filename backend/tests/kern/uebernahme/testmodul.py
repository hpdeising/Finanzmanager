# SPDX-License-Identifier: AGPL-3.0-or-later
"""Ein Testmodul für den Rahmen der Übernahme (Fachkonzept Kap. 8, 12; E-63).

Es meldet zwei Abschnitte an, aber nur in einem eigenen Register der Tests, nie im Register
des Kerns: ``gruppen`` mit Belegen und ``posten``, die nach den Gruppen laufen und eine
Gruppe über ihren Schlüssel nennen. Beide schreiben in die Tabelle ``uebernahme_probe``, die
nur die Testdatenbank dieser Tests hat. Ein schon übernommener Schlüssel wird übersprungen, wie
es die Module mit ``herkunft`` tun werden. Alle Namen, Schlüssel und Werte sind erfunden.
"""

import hashlib
import io
import json
import secrets
import uuid
import zipfile
from collections.abc import Iterator, Mapping
from dataclasses import dataclass
from typing import Annotated, Any, Final

from pydantic import BaseModel, ConfigDict, RootModel, StringConstraints
from sqlalchemy import Engine, text
from sqlalchemy.orm import Session

from app.kern.audit import handle_als
from app.kern.db.bootstrap import APP_ROLE
from app.kern.haushalt import lege_haushalt_an
from app.kern.sicherheit import jetzt, lege_benutzer_an, lege_schluessel_an
from app.kern.uebernahme import (
    FASSUNG,
    FORMAT,
    Abschnitt,
    Abschnittsregister,
    Archivdatei,
    Ausgang,
    Einheit,
    EinheitGescheitertError,
    Kontext,
    zeiger,
)
from tests.anmeldung import GUENSTIG, PASSWORT

Schluessel = Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9_-]{1,64}$")]

PDF: Final = b"%PDF-1.7\n% erfundenes Testdokument\n"
PNG: Final = b"\x89PNG\r\n\x1a\n" + b"\x00" * 16
# Wert, den die Datenbank erst beim Commit ablehnt (zurückgestellte Prüfung).
ZU_SPAET_ABGELEHNT: Final = "spaet-abgelehnt"


class Beleg(Archivdatei):
    model_config = ConfigDict(extra="forbid", frozen=True)

    schluessel: Schluessel


class Gruppe(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    schluessel: Schluessel
    name: str
    belege: tuple[Beleg, ...] = ()


class Gruppen(RootModel[tuple[Gruppe, ...]]):
    pass


class Posten(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    schluessel: Schluessel
    gruppe: Schluessel
    betrag: str


class PostenListe(RootModel[tuple[Posten, ...]]):
    pass


def _vorhanden(kontext: Kontext, art: str, schluessel: str) -> uuid.UUID | None:
    return kontext.session.execute(
        text(
            "SELECT id FROM uebernahme_probe"
            " WHERE haushalt_id = :h AND art = :art AND schluessel = :s"
        ),
        {"h": kontext.haushalt_id, "art": art, "s": schluessel},
    ).scalar_one_or_none()


def _lege_an(
    kontext: Kontext,
    art: str,
    schluessel: str,
    wert: str,
    *,
    eltern: uuid.UUID | None = None,
    dokument: uuid.UUID | None = None,
) -> uuid.UUID:
    return kontext.session.execute(
        text(
            "INSERT INTO uebernahme_probe"
            " (haushalt_id, eigentuemer_id, art, schluessel, wert, eltern_id, dokument_id)"
            " VALUES (:h, :e, :art, :s, :w, :eltern, :dok) RETURNING id"
        ),
        {
            "h": kontext.haushalt_id,
            "e": kontext.benutzer_id,
            "art": art,
            "s": schluessel,
            "w": wert,
            "eltern": eltern,
            "dok": dokument,
        },
    ).scalar_one()


def _gruppe(gruppe: Gruppe) -> Any:
    def uebernimm(kontext: Kontext) -> Ausgang:
        if _vorhanden(kontext, "gruppe", gruppe.schluessel) is not None:
            return Ausgang.UEBERSPRUNGEN
        gruppe_id = _lege_an(kontext, "gruppe", gruppe.schluessel, gruppe.name)
        for beleg in gruppe.belege:
            dokument = kontext.lege_dokument_an(beleg)
            _lege_an(kontext, "beleg", beleg.schluessel, "", eltern=gruppe_id, dokument=dokument.id)
        return Ausgang.UEBERNOMMEN

    return uebernimm


def _posten(posten: Posten, stelle: str) -> Any:
    def uebernimm(kontext: Kontext) -> Ausgang:
        if _vorhanden(kontext, "posten", posten.schluessel) is not None:
            return Ausgang.UEBERSPRUNGEN
        gruppe_id = _vorhanden(kontext, "gruppe", posten.gruppe)
        if gruppe_id is None:
            raise EinheitGescheitertError(
                "Die genannte Gruppe ist nicht übernommen.", stelle=stelle + "/gruppe"
            )
        _lege_an(kontext, "posten", posten.schluessel, posten.betrag, eltern=gruppe_id)
        return Ausgang.UEBERNOMMEN

    return uebernimm


def gruppen_einheiten(wert: Gruppen) -> Iterator[Einheit]:
    for nummer, gruppe in enumerate(wert.root):
        yield Einheit(zeiger("gruppen", nummer), _gruppe(gruppe), gruppe.schluessel)


def posten_einheiten(wert: PostenListe) -> Iterator[Einheit]:
    for nummer, posten in enumerate(wert.root):
        stelle = zeiger("posten", nummer)
        yield Einheit(stelle, _posten(posten, stelle), posten.schluessel)


GRUPPEN: Final = Abschnitt("gruppen", Gruppen, gruppen_einheiten, pflicht=True)
POSTEN: Final = Abschnitt("posten", PostenListe, posten_einheiten, nach=("gruppen",))


def register_des_testmoduls() -> Abschnittsregister:
    """Register nur für diese Tests; das Register des Kerns bleibt unberührt."""
    register = Abschnittsregister()
    register.melde_an(POSTEN)
    register.melde_an(GRUPPEN)
    return register


# --- Pakete bauen --------------------------------------------------------------------------


def paket_json(**abschnitte: object) -> dict[str, object]:
    return {"format": FORMAT, "fassung": FASSUNG, **abschnitte}


def archiv(
    paket: Mapping[str, object] | bytes | None,
    dateien: Mapping[str, bytes] | list[tuple[str, bytes]] | None = None,
    *,
    verfahren: int = zipfile.ZIP_DEFLATED,
) -> bytes:
    """ZIP im Speicher; ``paket`` als Objekt wird zu JSON, Bytes bleiben, wie sie sind."""
    puffer = io.BytesIO()
    with zipfile.ZipFile(puffer, "w", verfahren) as zip_:
        if paket is not None:
            roh = paket if isinstance(paket, bytes) else json.dumps(paket).encode()
            zip_.writestr("paket.json", roh)
        paare = dateien if isinstance(dateien, list) else list((dateien or {}).items())
        for name, inhalt in paare:
            zip_.writestr(name, inhalt)
    return puffer.getvalue()


def beleg(name: str, inhalt: bytes, schluessel: str = "B-1") -> dict[str, str]:
    return {
        "schluessel": schluessel,
        "datei": f"dokumente/{name}",
        "sha256": hashlib.sha256(inhalt).hexdigest(),
    }


# --- Datenbank -----------------------------------------------------------------------------

TABELLE: Final = f"""
CREATE TABLE public.uebernahme_probe (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    haushalt_id uuid NOT NULL REFERENCES haushalt (id),
    eigentuemer_id uuid NOT NULL REFERENCES benutzer (id),
    art text NOT NULL,
    schluessel text NOT NULL,
    wert text NOT NULL,
    eltern_id uuid REFERENCES uebernahme_probe (id),
    dokument_id uuid REFERENCES dokument (id),
    UNIQUE (haushalt_id, art, schluessel)
);
GRANT SELECT, INSERT ON public.uebernahme_probe TO {APP_ROLE};
CREATE CONSTRAINT TRIGGER audit_log AFTER INSERT OR UPDATE OR DELETE
    ON public.uebernahme_probe DEFERRABLE INITIALLY DEFERRED FOR EACH ROW
    EXECUTE FUNCTION public.kern_audit('id');
CREATE FUNCTION public.uebernahme_probe_spaet() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF NEW.wert = '{ZU_SPAET_ABGELEHNT}' THEN
        RAISE EXCEPTION 'abgelehnt' USING ERRCODE = 'check_violation',
            CONSTRAINT = 'uebernahme_probe_spaet';
    END IF;
    RETURN NULL;
END $$;
CREATE CONSTRAINT TRIGGER spaet AFTER INSERT ON public.uebernahme_probe
    DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION public.uebernahme_probe_spaet();
"""


def lege_tabelle_an(owner: Engine) -> None:
    with owner.begin() as verbindung:
        verbindung.exec_driver_sql(TABELLE)


@dataclass(frozen=True)
class Person:
    haushalt_id: uuid.UUID
    benutzer_id: uuid.UUID
    anmeldename: str
    dek: bytes


def neue_person(app: Engine) -> Person:
    """Haushalt mit einem Benutzer samt Schlüsseln wie nach der Einrichtung, committet."""
    anmeldename = f"person-{secrets.token_hex(4)}"
    with Session(app) as session:
        haushalt = lege_haushalt_an(session, betriebsart="einzel", bundesland="SH")
        benutzer = lege_benutzer_an(
            session,
            haushalt_id=haushalt.id,
            anmeldename=anmeldename,
            passwort=PASSWORT,
            hasher=GUENSTIG,
        )
        handle_als(session, benutzer.id)
        zugang = lege_schluessel_an(
            session, benutzer=benutzer, passwort=PASSWORT, hasher=GUENSTIG, zeitpunkt=jetzt()
        )
        session.commit()
        return Person(haushalt.id, benutzer.id, anmeldename, zugang.dek)


def stand(owner: Engine) -> dict[str, int]:
    """Zeilen je Tabelle der Datenbank, mit Audit-Log und Dokumenten."""
    with owner.connect() as verbindung:
        tabellen = verbindung.execute(
            text("SELECT tablename FROM pg_tables WHERE schemaname = 'public' ORDER BY 1")
        ).scalars()
        return {
            name: verbindung.execute(
                text(f'SELECT count(*) FROM public."{name}"')  # noqa: S608 - Namen aus pg_tables
            ).scalar_one()
            for name in tabellen
        }


def zeilen(owner: Engine, haushalt_id: uuid.UUID) -> list[tuple[str, str, str]]:
    with owner.connect() as verbindung:
        return [
            (zeile.art, zeile.schluessel, zeile.wert)
            for zeile in verbindung.execute(
                text(
                    "SELECT art, schluessel, wert FROM uebernahme_probe WHERE haushalt_id = :h"
                    " ORDER BY art, schluessel"
                ),
                {"h": haushalt_id},
            )
        ]
