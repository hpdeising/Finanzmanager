# SPDX-License-Identifier: AGPL-3.0-or-later
"""Kopf der Aktenseite über die Schnittstelle: Kurzangaben und Zahlen an den Reitern.

Die Oberfläche rechnet nichts; Wiedervorlagen, Verjährung, „Was fehlt“ und die Zahlen an den
Reitern kommen fertig aus ``GET /akten/{id}`` (Feld ``kopf``). Die Werkzeuge für Sprachmodelle
bekommen den Kopf nicht. Jeder Test läuft in einer äußeren Transaktion, die am Ende
zurückgerollt wird. Alle Namen, Texte und Beträge sind erfunden.
"""

import uuid
from datetime import date
from decimal import Decimal
from typing import Any

from fastapi.testclient import TestClient

from app.module.verbindlichkeiten.akten import markiere_stand_uebernommen
from app.module.verbindlichkeiten.api.routen import (
    _kopf_verjaehrung,  # pyright: ignore[reportPrivateUsage]
)
from app.module.verbindlichkeiten.api.schemas import (
    AkteDetail,
    BestandteilAusgabe,
    VerjaehrungAusgabe,
)
from app.module.verbindlichkeiten.domain import Bestandteilart
from app.module.verbindlichkeiten.verjaehrung import Fehlend, Verjaehrungsfall
from tests.api.test_dokumente_api import hochladen
from tests.api.test_rechte_api import neue_akte
from tests.api.test_schriftverkehr_api import Umgebung, mit_hauptforderung
from tests.api.test_wiedervorlagen_api import an_akte, client, tag, umgebung

V = "/api/verbindlichkeiten"

__all__ = ["client", "umgebung"]


def lies(client: TestClient, akte_id: str) -> Any:
    antwort = client.get(f"{V}/akten/{akte_id}")
    assert antwort.status_code == 200, antwort.text
    return antwort.json()


def kopf(client: TestClient, akte_id: str) -> Any:
    return lies(client, akte_id)["kopf"]


def test_wiedervorlagen_zaehlen_offene_und_ueberfaellige(client: TestClient) -> None:
    akte_id = neue_akte(client)
    an_akte(client, akte_id, betreff="Später nachfragen", faellig_am=tag(20))
    an_akte(client, akte_id, betreff="Eingang der ersten Rate prüfen", faellig_am=tag(-10))
    an_akte(client, akte_id, betreff="Antwort prüfen", faellig_am=tag(-2))
    an_akte(client, akte_id, betreff="Erledigt", faellig_am=tag(-30), erledigt_am=tag(-1))

    wiedervorlagen = kopf(client, akte_id)["wiedervorlagen"]

    assert wiedervorlagen == {
        "offen": 3,
        "ueberfaellig": 2,
        "erste_betreff": "Eingang der ersten Rate prüfen",
        "erste_faellig_am": tag(-10),
        "erste_stand": "ueberfaellig",
    }


def test_ohne_ueberfaellige_die_naechste(client: TestClient) -> None:
    akte_id = neue_akte(client)
    an_akte(client, akte_id, betreff="Nachfragen", faellig_am=tag(3))

    wiedervorlagen = kopf(client, akte_id)["wiedervorlagen"]

    assert (wiedervorlagen["ueberfaellig"], wiedervorlagen["erste_stand"]) == (0, "bald")
    assert wiedervorlagen["erste_betreff"] == "Nachfragen"


def test_ohne_wiedervorlagen(client: TestClient) -> None:
    wiedervorlagen = kopf(client, neue_akte(client))["wiedervorlagen"]

    assert wiedervorlagen == {
        "offen": 0,
        "ueberfaellig": 0,
        "erste_betreff": None,
        "erste_faellig_am": None,
        "erste_stand": None,
    }


def test_zahlen_an_den_reitern(client: TestClient) -> None:
    akte_id = mit_hauptforderung(client)
    for datum in ("2025-01-02", "2025-02-03"):
        antwort = client.post(
            f"{V}/akten/{akte_id}/zahlungen", json={"datum": datum, "betrag": "10.00"}
        )
        assert antwort.status_code == 201, antwort.text
    antwort = client.post(
        f"{V}/akten/{akte_id}/schriftverkehr",
        json={"datum": "2025-03-04", "richtung": "eingehend", "text": "Erfundener Brief."},
    )
    assert antwort.status_code == 201, antwort.text
    for name in ("Brief.pdf", "Auszug.pdf"):
        assert hochladen(client, akte_id, dateiname=name).status_code == 201

    akte = lies(client, akte_id)

    assert akte["kopf"]["verlauf"] == len(akte["ereignisse"]) == 3
    assert akte["kopf"]["dokumente"] == 2


def test_was_fehlt_nur_mit_stand(umgebung: Umgebung, client: TestClient) -> None:
    ohne = mit_hauptforderung(client)
    mit = mit_hauptforderung(client)
    with umgebung.fabrik() as session:
        markiere_stand_uebernommen(session, akte_id=uuid.UUID(mit), tag=date(2026, 12, 19))
        session.commit()

    assert kopf(client, ohne)["fehlende_angaben"] is None
    akte = lies(client, mit)
    assert akte["kopf"]["fehlende_angaben"] == len(akte["fehlende_angaben"]) > 0


def test_verjaehrung_oeffentlich_rechtlich_nicht_berechnet(client: TestClient) -> None:
    akte_id = mit_hauptforderung(client)
    antwort = client.put(
        f"{V}/akten/{akte_id}/oeffentlich-rechtlich", json={"oeffentlich_rechtlich": True}
    )
    assert antwort.status_code == 204, antwort.text

    verjaehrung = kopf(client, akte_id)["verjaehrung"]

    assert (verjaehrung["stand"], verjaehrung["oeffentlich_rechtlich"]) == (
        "nicht_berechnet",
        True,
    )
    assert verjaehrung["ende"] is None


def test_werkzeuge_bekommen_keinen_kopf() -> None:
    """Der Kopf gehört nur zur Seite; ``AkteDetail`` der Werkzeuge bleibt, wie es ist."""
    assert "kopf" not in AkteDetail.model_fields


# --- Verjährung in einer Angabe, ohne Datenbank ------------------------------------------------


def _bestandteil(kennung: str, art: Bestandteilart) -> BestandteilAusgabe:
    return BestandteilAusgabe(
        kennung=kennung,
        art=art,
        betrag=Decimal("100.00"),
        entstanden_am=None,
        faellig_am=None,
        kenntnis_am=None,
        zinsregeln=[],
    )


def _eintrag(
    bestandteil: str, ende: date | None, *, fehlt: Fehlend | None = None
) -> VerjaehrungAusgabe:
    return VerjaehrungAusgabe(
        gegenstand=bestandteil,
        bestandteil=bestandteil,
        fall=next(iter(Verjaehrungsfall)),
        norm="§ 195 BGB",
        beginn=None,
        ende=ende,
        hemmungstage=0,
        neubeginn=None,
        warnstufen=[],
        ampel=None,
        tage_bis=None if ende is None else 10,
        fehlt=fehlt,
        hinweise=[],
    )


def _detail(
    mit: list[VerjaehrungAusgabe] | None,
    ohne: list[VerjaehrungAusgabe] | None = None,
    *,
    oeffentlich: bool = False,
) -> AkteDetail:
    return AkteDetail.model_construct(
        bestandteile=[
            _bestandteil("hf", Bestandteilart.HAUPTFORDERUNG),
            _bestandteil("kosten", Bestandteilart.KOSTEN_VORGERICHTLICH),
        ],
        verjaehrung=mit,
        verjaehrung_ohne_behauptete_titel=ohne,
        hinweis_oeffentlich_rechtlich="Hinweis" if oeffentlich else None,
    )


def test_verjaehrung_das_frueheste_ende() -> None:
    v = _kopf_verjaehrung(
        _detail(
            [
                _eintrag("hf", date(2029, 12, 31)),
                _eintrag("kosten", date(2028, 12, 31)),
            ]
        )
    )
    assert (v.stand, v.ende, v.art) == (
        "berechnet",
        date(2028, 12, 31),
        Bestandteilart.KOSTEN_VORGERICHTLICH,
    )
    assert v.fehlt is None


def test_verjaehrung_ungeklaert_nimmt_das_fruehere_beider_varianten() -> None:
    v = _kopf_verjaehrung(
        _detail([_eintrag("hf", date(2055, 12, 31))], [_eintrag("hf", date(2027, 12, 31))])
    )
    assert (v.stand, v.ende) == ("ungeklaert", date(2027, 12, 31))


def test_verjaehrung_nennt_was_fehlt() -> None:
    v = _kopf_verjaehrung(_detail([_eintrag("hf", None, fehlt=Fehlend.FAELLIGKEIT)]))
    assert (v.stand, v.fehlt, v.fehlt_art) == (
        "fehlt",
        Fehlend.FAELLIGKEIT,
        Bestandteilart.HAUPTFORDERUNG,
    )
    assert v.ende is None


def test_verjaehrung_berechnet_und_einem_teil_fehlt_etwas() -> None:
    v = _kopf_verjaehrung(
        _detail(
            [
                _eintrag("hf", None, fehlt=Fehlend.FAELLIGKEIT),
                _eintrag("kosten", date(2028, 12, 31)),
            ]
        )
    )
    assert (v.stand, v.ende, v.fehlt) == ("berechnet", date(2028, 12, 31), Fehlend.FAELLIGKEIT)


def test_verjaehrung_ohne_gegenstand_und_ohne_berechnung() -> None:
    assert _kopf_verjaehrung(_detail([])).stand == "keine"
    assert _kopf_verjaehrung(_detail(None)).stand == "nicht_berechnet"
    assert _kopf_verjaehrung(_detail(None, oeffentlich=True)).oeffentlich_rechtlich
