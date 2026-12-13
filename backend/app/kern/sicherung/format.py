# SPDX-License-Identifier: AGPL-3.0-or-later
"""Aufbau einer Sicherungsdatei (Fachkonzept 11.1, E-44).

Eine Sicherung ist ein tar-Archiv (POSIX) mit genau diesen Einträgen, in dieser Reihenfolge:

1. ``kopf.json``: Format, Version, Zeitpunkt, Stand der Migrationen, Haushalt, die Umschläge
   der aktiven Benutzer zum Zeitpunkt der Sicherung und der mit dem DEK umschlossene private
   Sicherungsschlüssel. Klartext ohne personenbezogene Daten: keine Namen, nur IDs.

   Version 1 (bis M9): Passwort und Wiederherstellungsschlüssel umschließen den DEK.
   Version 2 (ab M9a, E-56): Jeder Umschlag nennt seinen Inhalt. ``privat`` umschließt den
   privaten Schlüssel des Benutzers, der seinen HPKE-Umschlag des DEK aus
   ``dek_umschlaege`` öffnet; ``dek`` umschließt wie in Version 1 den DEK, solange sich ein
   Benutzer seit dem Update nicht angemeldet hat. Gelesen werden beide Versionen.
2. ``datenbank.hpke``: der Dump der Datenbank (``pg_dump``, Custom-Format), mit HPKE an den
   öffentlichen Sicherungsschlüssel verschlüsselt. Die Zusatzinformation von HPKE enthält den
   SHA-256 des Kopfs; ein veränderter Kopf öffnet den Dump nicht.
3. ``dokumente/<id>``: je Dokument die Datei aus der Ablage, unverändert. Sie ist schon mit
   dem DEK verschlüsselt (Kap. 11.1, Ablage).

Gelesen wird nur genau dieser Aufbau: reguläre Dateien, feste Namen, Größen mit Obergrenze.
Nichts wird mit den Entpackfunktionen von ``tarfile`` geschrieben.
"""

import hashlib
import io
import re
import tarfile
import uuid
from collections.abc import Generator, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import IO, Annotated, Final, Literal

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, ValidationError, model_validator

from app.kern.dokumente.modelle import HOECHSTGROESSE
from app.kern.dokumente.verschluesselung import NONCE_LAENGE, TAG_LAENGE

FORMAT: Final = "finanzmanager-sicherung"
VERSION: Final = 2
KOPF: Final = "kopf.json"
DATENBANK: Final = "datenbank.hpke"
DOKUMENTE: Final = "dokumente/"

DATEINAME: Final = re.compile(r"finanzmanager-(\d{8}T\d{6}Z)\.sicherung")
ZEITFORMAT: Final = "%Y%m%dT%H%M%SZ"

KOPF_HOECHSTENS: Final = 1024 * 1024
DATENBANK_HOECHSTENS: Final = 4 * 1024 * 1024 * 1024
DOKUMENT_HOECHSTENS: Final = HOECHSTGROESSE + NONCE_LAENGE + TAG_LAENGE
_KDF_SPEICHER_HOECHSTENS: Final = 4 * 1024 * 1024  # KiB, also 4 GiB


class SicherungUngueltigError(ValueError):
    """Die Datei ist keine lesbare Sicherung dieses Formats."""


def dateiname(zeitpunkt: datetime) -> str:
    return f"finanzmanager-{zeitpunkt.astimezone(UTC).strftime(ZEITFORMAT)}.sicherung"


def zeitpunkt_aus_name(name: str) -> datetime | None:
    """Zeitpunkt aus dem Namen einer Sicherung; ``None`` für jeden anderen Namen."""
    treffer = DATEINAME.fullmatch(name)
    if treffer is None:
        return None
    try:
        return datetime.strptime(treffer.group(1), ZEITFORMAT).replace(tzinfo=UTC)
    except ValueError:
        return None


class _Modell(BaseModel):
    model_config = ConfigDict(
        extra="forbid", frozen=True, ser_json_bytes="base64", val_json_bytes="base64"
    )


class UmschlagKopf(_Modell):
    """Ein Umschlag eines Benutzers, wie in ``schluessel_umschlag`` (Kap. 11.1).

    ``inhalt`` fehlt in Version 1; dort umschließt jeder Umschlag den DEK.
    """

    benutzer_id: uuid.UUID
    art: Literal["passwort", "wiederherstellung"]
    inhalt: Literal["dek", "privat"] = "dek"
    salz: Annotated[bytes, Field(min_length=16, max_length=16)]
    kdf_speicher: Annotated[int, Field(ge=8, le=_KDF_SPEICHER_HOECHSTENS)]
    kdf_durchlaeufe: Annotated[int, Field(ge=1, le=100)]
    kdf_parallel: Annotated[int, Field(ge=1, le=64)]
    umschlag: Annotated[bytes, Field(min_length=60, max_length=60)]


class DekUmschlagKopf(_Modell):
    """Ein HPKE-Umschlag des DEK, wie in ``dek_umschlag`` (E-51); nur in Version 2."""

    benutzer_id: uuid.UUID
    schluesselversion: Annotated[int, Field(ge=1)]
    umschlag: Annotated[bytes, Field(min_length=80, max_length=80)]


class Kopf(_Modell):
    format: Literal["finanzmanager-sicherung"] = FORMAT
    version: Literal[1, 2] = VERSION
    erstellt_am: AwareDatetime
    revision: Annotated[str, Field(pattern=r"^[0-9]{4}$")]
    """Stand der Migrationen (``alembic_version``) beim Sichern."""
    haushalt_id: uuid.UUID
    umschlaege: Annotated[list[UmschlagKopf], Field(min_length=1)]
    dek_umschlaege: list[DekUmschlagKopf] = []
    sicherungsschluessel: Annotated[bytes, Field(min_length=32, max_length=32)]
    """Öffentlicher Sicherungsschlüssel (X25519, roh)."""
    privat: Annotated[bytes, Field(min_length=60, max_length=60)]
    """Privater Sicherungsschlüssel, mit dem DEK umschlossen."""
    dokumente: Annotated[int, Field(ge=0)]
    """Zahl der Dokumentdateien im Archiv."""

    @model_validator(mode="after")
    def _passt_zur_version(self) -> "Kopf":
        if self.version == 1 and (
            self.dek_umschlaege or any(u.inhalt != "dek" for u in self.umschlaege)
        ):
            msg = "Version 1 kennt nur Umschläge des DEK."
            raise ValueError(msg)
        return self

    def als_bytes(self) -> bytes:
        return self.model_dump_json().encode("utf-8")


def info(kopf: bytes) -> bytes:
    """Zusatzinformation für HPKE: bindet den Dump an genau diesen Kopf."""
    return b"finanzmanager/sicherung/1/" + hashlib.sha256(kopf).digest()


def _eintrag(name: str, groesse: int) -> tarfile.TarInfo:
    eintrag = tarfile.TarInfo(name)
    eintrag.size = groesse
    eintrag.mode = 0o600
    eintrag.mtime = 0
    return eintrag


def schreibe(
    ziel: IO[bytes], kopf: bytes, datenbank: bytes, dokumente: list[tuple[uuid.UUID, Path]]
) -> None:
    """Archiv in ``ziel`` schreiben; Dokumentdateien werden gestreamt, nicht ganz gelesen.

    Raises:
        SicherungUngueltigError: wenn eine Dokumentdatei zu groß ist.
    """
    with tarfile.open(fileobj=ziel, mode="w|", format=tarfile.PAX_FORMAT) as archiv:
        archiv.addfile(_eintrag(KOPF, len(kopf)), io.BytesIO(kopf))
        archiv.addfile(_eintrag(DATENBANK, len(datenbank)), io.BytesIO(datenbank))
        for dokument_id, pfad in dokumente:
            with pfad.open("rb") as datei:
                groesse = datei.seek(0, io.SEEK_END)
                if groesse > DOKUMENT_HOECHSTENS:
                    msg = f"Die Datei des Dokuments {dokument_id} ist zu groß."
                    raise SicherungUngueltigError(msg)
                datei.seek(0)
                archiv.addfile(_eintrag(f"{DOKUMENTE}{dokument_id}", groesse), datei)


@dataclass(frozen=True, slots=True)
class Inhalt:
    """Kopf und verschlüsselter Dump; die Dokumente liest ``dokumente()`` danach einzeln."""

    kopf: Kopf
    kopf_bytes: bytes
    datenbank: bytes
    _archiv: tarfile.TarFile

    def dokumente(self) -> Iterator[tuple[uuid.UUID, IO[bytes]]]:
        """Die Dokumentdateien in der Reihenfolge des Archivs; danach darf nichts folgen.

        Raises:
            SicherungUngueltigError: bei einem anderen Eintrag, doppelter ID oder einer anderen
                Zahl von Dokumenten als im Kopf.
        """
        gesehen: set[uuid.UUID] = set()
        # next() statt Iteration: Der Iterator von TarFile liefert schon gelesene Einträge
        # (Kopf, Dump) noch einmal.
        while (eintrag := self._archiv.next()) is not None:
            dokument_id = _dokument_id(eintrag)
            if dokument_id in gesehen:
                msg = "Ein Dokument steht zweimal in der Sicherung."
                raise SicherungUngueltigError(msg)
            gesehen.add(dokument_id)
            datei = self._archiv.extractfile(eintrag)
            if datei is None:  # pragma: no cover - reguläre Datei geprüft
                raise SicherungUngueltigError(KAPUTT)
            yield dokument_id, datei
        if len(gesehen) != self.kopf.dokumente:
            msg = "Die Zahl der Dokumente passt nicht zum Kopf der Sicherung."
            raise SicherungUngueltigError(msg)


KAPUTT: Final = "Die Datei ist keine Sicherung des Finanzmanagers oder beschädigt."


def _regulaer(eintrag: tarfile.TarInfo | None, name: str, hoechstens: int) -> tarfile.TarInfo:
    if eintrag is None or eintrag.name != name or not eintrag.isreg() or eintrag.size > hoechstens:
        raise SicherungUngueltigError(KAPUTT)
    return eintrag


def _dokument_id(eintrag: tarfile.TarInfo) -> uuid.UUID:
    name = eintrag.name
    if not name.startswith(DOKUMENTE) or not eintrag.isreg():
        raise SicherungUngueltigError(KAPUTT)
    try:
        dokument_id = uuid.UUID(name.removeprefix(DOKUMENTE))
    except ValueError:
        raise SicherungUngueltigError(KAPUTT) from None
    if str(dokument_id) != name.removeprefix(DOKUMENTE) or eintrag.size > DOKUMENT_HOECHSTENS:
        raise SicherungUngueltigError(KAPUTT)
    return dokument_id


def _lies(archiv: tarfile.TarFile, eintrag: tarfile.TarInfo) -> bytes:
    datei = archiv.extractfile(eintrag)
    if datei is None:  # pragma: no cover - reguläre Datei geprüft
        raise SicherungUngueltigError(KAPUTT)
    daten = datei.read()
    if len(daten) != eintrag.size:
        raise SicherungUngueltigError(KAPUTT)
    return daten


@contextmanager
def oeffne(pfad: Path) -> Generator[Inhalt]:
    """Sicherung lesen: erst Kopf und Dump, die Dokumente danach über ``Inhalt.dokumente()``.

    Raises:
        SicherungUngueltigError: bei jedem Abweichen vom Aufbau oben.
    """
    try:
        with tarfile.open(pfad, mode="r|") as archiv:
            kopf_eintrag = _regulaer(archiv.next(), KOPF, KOPF_HOECHSTENS)
            kopf_bytes = _lies(archiv, kopf_eintrag)
            try:
                kopf = Kopf.model_validate_json(kopf_bytes)
            except ValidationError:
                raise SicherungUngueltigError(KAPUTT) from None
            datenbank_eintrag = _regulaer(archiv.next(), DATENBANK, DATENBANK_HOECHSTENS)
            datenbank = _lies(archiv, datenbank_eintrag)
            yield Inhalt(kopf=kopf, kopf_bytes=kopf_bytes, datenbank=datenbank, _archiv=archiv)
    except (tarfile.TarError, EOFError):
        raise SicherungUngueltigError(KAPUTT) from None
