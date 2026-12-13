# SPDX-License-Identifier: AGPL-3.0-or-later
"""Schlüssel im Kopf einer Sicherung, Version 1 und 2 (Fachkonzept 11.1, E-44, E-51, E-56).

Version 1 kennt nur Umschläge des DEK. Version 2 nennt je Umschlag seinen Inhalt; Umschläge des
privaten Schlüssels öffnen den HPKE-Umschlag des DEK im Kopf. Sicherungen zwischen Update und
erster Anmeldung tragen beide Sorten. Alles ohne Datenbank; alle Daten sind erfunden.
"""

import json
import uuid
from datetime import UTC, datetime

import pytest
from pydantic import ValidationError

from app.kern.sicherheit.schluessel import (
    Art,
    Inhalt,
    dek_info,
    kdf_parameter,
    leite_ab,
    neuer_dek,
    neuer_wiederherstellungsschluessel,
    neues_benutzerschluesselpaar,
    neues_salz,
    normalisiere_wiederherstellungsschluessel,
    umschliesse,
    umschliesse_dek_fuer,
    zusatzdaten,
)
from app.kern.sicherung.format import DekUmschlagKopf, Kopf, UmschlagKopf
from app.kern.sicherung.wiederherstellen import oeffne_dek
from tests.anmeldung import GUENSTIG, PASSWORT

HAUSHALT = uuid.UUID("0b6c1e9e-8a8f-4c55-9a55-1f0d6f3c2b11")
ERIKA = uuid.UUID("9a1b2c3d-4e5f-4a6b-8c7d-9e0f1a2b3c4d")
MAX = uuid.UUID("1c2d3e4f-5a6b-4c7d-8e9f-0a1b2c3d4e5f")
ANDERES_PASSWORT = "Pellkartoffeln-mit-Quark"


def umschlag(
    benutzer_id: uuid.UUID, art: Art, geheimnis: str, inhalt: Inhalt, roh: bytes
) -> UmschlagKopf:
    parameter = kdf_parameter(GUENSTIG)
    salz = neues_salz()
    if art == "wiederherstellung":
        kanonisch = normalisiere_wiederherstellungsschluessel(geheimnis)
        assert kanonisch is not None
        geheimnis = kanonisch
    return UmschlagKopf(
        benutzer_id=benutzer_id,
        art=art,
        inhalt=inhalt,
        salz=salz,
        kdf_speicher=parameter.speicher,
        kdf_durchlaeufe=parameter.durchlaeufe,
        kdf_parallel=parameter.parallel,
        umschlag=umschliesse(
            leite_ab(geheimnis, salz, parameter), roh, zusatzdaten(art, benutzer_id, inhalt)
        ),
    )


def zustellung(
    benutzer_id: uuid.UUID, oeffentlich: bytes, dek: bytes, version: int = 1
) -> DekUmschlagKopf:
    return DekUmschlagKopf(
        benutzer_id=benutzer_id,
        schluesselversion=version,
        umschlag=umschliesse_dek_fuer(oeffentlich, dek, dek_info(HAUSHALT, benutzer_id, version)),
    )


def kopf(
    umschlaege: list[UmschlagKopf],
    dek_umschlaege: list[DekUmschlagKopf] | None = None,
    version: int = 2,
) -> Kopf:
    return Kopf.model_validate(
        {
            "version": version,
            "erstellt_am": datetime(2026, 12, 13, 18, 0, tzinfo=UTC),
            "revision": "0020",
            "haushalt_id": HAUSHALT,
            "umschlaege": umschlaege,
            "dek_umschlaege": dek_umschlaege or [],
            "sicherungsschluessel": bytes(32),
            "privat": bytes(60),
            "dokumente": 0,
        }
    )


def test_version_1_oeffnet_wie_bisher() -> None:
    dek = neuer_dek()
    schluessel = neuer_wiederherstellungsschluessel()
    k = kopf(
        [
            umschlag(ERIKA, "passwort", PASSWORT, "dek", dek),
            umschlag(ERIKA, "wiederherstellung", schluessel, "dek", dek),
        ],
        version=1,
    )
    assert oeffne_dek(k, PASSWORT) == dek
    assert oeffne_dek(k, schluessel.lower()) == dek
    assert oeffne_dek(k, PASSWORT, nur_schluessel=True) is None
    assert oeffne_dek(k, ANDERES_PASSWORT) is None


def test_kopf_der_version_1_ohne_inhalt() -> None:
    """Dateien aus der Zeit vor M9a nennen keinen Inhalt; ihre Umschläge umschließen den DEK."""
    dek = neuer_dek()
    roh = json.loads(
        kopf([umschlag(ERIKA, "passwort", PASSWORT, "dek", dek)], version=1).als_bytes()
    )
    for u in roh["umschlaege"]:
        del u["inhalt"]
    del roh["dek_umschlaege"]
    alt = Kopf.model_validate_json(json.dumps(roh))
    assert alt.version == 1
    assert [u.inhalt for u in alt.umschlaege] == ["dek"]
    assert oeffne_dek(alt, PASSWORT) == dek


@pytest.mark.parametrize("mit_zustellung", [True, False])
def test_version_1_kennt_kein_schluesselpaar(*, mit_zustellung: bool) -> None:
    dek = neuer_dek()
    privat, oeffentlich = neues_benutzerschluesselpaar()
    inhalt: Inhalt = "dek" if mit_zustellung else "privat"
    zustellungen = [zustellung(ERIKA, oeffentlich, dek)] if mit_zustellung else []
    with pytest.raises(ValidationError):
        kopf([umschlag(ERIKA, "passwort", PASSWORT, inhalt, privat)], zustellungen, version=1)


def test_version_2_oeffnet_ueber_das_schluesselpaar() -> None:
    dek = neuer_dek()
    privat, oeffentlich = neues_benutzerschluesselpaar()
    schluessel = neuer_wiederherstellungsschluessel()
    k = kopf(
        [
            umschlag(ERIKA, "passwort", PASSWORT, "privat", privat),
            umschlag(ERIKA, "wiederherstellung", schluessel, "privat", privat),
        ],
        [zustellung(ERIKA, oeffentlich, dek)],
    )
    assert oeffne_dek(k, PASSWORT) == dek
    assert oeffne_dek(k, schluessel) == dek
    assert oeffne_dek(k, PASSWORT, nur_schluessel=True) is None
    assert oeffne_dek(k, ANDERES_PASSWORT) is None


def test_zustellung_gehoert_zu_haushalt_und_benutzer() -> None:
    """Der HPKE-Kontext nennt Haushalt, Benutzer und Version; vertauschte Zeilen öffnen nichts."""
    dek = neuer_dek()
    privat, oeffentlich = neues_benutzerschluesselpaar()
    fremd = zustellung(ERIKA, oeffentlich, dek)
    k = kopf(
        [umschlag(ERIKA, "passwort", PASSWORT, "privat", privat)],
        [DekUmschlagKopf(benutzer_id=MAX, schluesselversion=1, umschlag=fremd.umschlag)],
    )
    assert oeffne_dek(k, PASSWORT) is None
    falsche_version = DekUmschlagKopf(
        benutzer_id=ERIKA, schluesselversion=2, umschlag=fremd.umschlag
    )
    assert (
        oeffne_dek(
            kopf([umschlag(ERIKA, "passwort", PASSWORT, "privat", privat)], [falsche_version]),
            PASSWORT,
        )
        is None
    )
    anderer_haushalt = kopf(
        [umschlag(ERIKA, "passwort", PASSWORT, "privat", privat)], [fremd]
    ).model_copy(update={"haushalt_id": uuid.uuid4()})
    assert oeffne_dek(anderer_haushalt, PASSWORT) is None


def test_neueste_schluesselversion_zuerst() -> None:
    alt, neu = neuer_dek(), neuer_dek()
    privat, oeffentlich = neues_benutzerschluesselpaar()
    k = kopf(
        [umschlag(ERIKA, "passwort", PASSWORT, "privat", privat)],
        [zustellung(ERIKA, oeffentlich, alt, 1), zustellung(ERIKA, oeffentlich, neu, 2)],
    )
    assert oeffne_dek(k, PASSWORT) == neu


def test_vor_der_ersten_anmeldung_beide_sorten() -> None:
    """Zwischen Update und erster Anmeldung hält ein Benutzer noch Umschläge des DEK (E-56)."""
    dek = neuer_dek()
    privat, oeffentlich = neues_benutzerschluesselpaar()
    k = kopf(
        [
            umschlag(ERIKA, "passwort", PASSWORT, "privat", privat),
            umschlag(MAX, "passwort", ANDERES_PASSWORT, "dek", dek),
        ],
        [zustellung(ERIKA, oeffentlich, dek)],
    )
    assert oeffne_dek(k, PASSWORT) == dek
    assert oeffne_dek(k, ANDERES_PASSWORT) == dek
