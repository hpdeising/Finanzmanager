# SPDX-License-Identifier: AGPL-3.0-or-later
"""Bausteine der JSON-Schnittstelle, die Kern und Module gemeinsam nutzen."""

from app.kern.web.abhaengigkeiten import (
    AngemeldetAbh,
    BlickAbh,
    DokumentAblage,
    HaushaltId,
    OptionaleAblage,
    PdfDienst,
    PersonAbh,
    Sitzung,
    Stammdaten,
    StammdatenAbh,
    angemeldet,
    installierter_haushalt,
)
from app.kern.web.absender import PostanschriftDaten
from app.kern.web.absender import router as absender_router
from app.kern.web.anmeldung import router as anmeldung_router
from app.kern.web.benutzer import router as benutzer_router
from app.kern.web.chat import router as chat_router
from app.kern.web.dateiname import DateinameAbh
from app.kern.web.einladung import geschuetzt as einladung_router
from app.kern.web.einladung import oeffentlich as einladungsannahme_router
from app.kern.web.importe import router as import_router
from app.kern.web.router import geschuetzt, router
from app.kern.web.schluesselwechsel import router as schluesselwechsel_router
from app.kern.web.sicherung import router as sicherung_router
from app.kern.web.typen import Betragstext, Blattnummer, Dezimaltext
from app.kern.web.vermoegen import router as vermoegen_router
from app.kern.web.wechselkurse import router as wechselkurse_router
from app.kern.web.zugang import router as zugang_router

__all__ = [
    "AngemeldetAbh",
    "Betragstext",
    "Blattnummer",
    "BlickAbh",
    "DateinameAbh",
    "Dezimaltext",
    "DokumentAblage",
    "HaushaltId",
    "OptionaleAblage",
    "PdfDienst",
    "PersonAbh",
    "PostanschriftDaten",
    "Sitzung",
    "Stammdaten",
    "StammdatenAbh",
    "absender_router",
    "angemeldet",
    "anmeldung_router",
    "benutzer_router",
    "chat_router",
    "einladung_router",
    "einladungsannahme_router",
    "geschuetzt",
    "import_router",
    "installierter_haushalt",
    "router",
    "schluesselwechsel_router",
    "sicherung_router",
    "vermoegen_router",
    "wechselkurse_router",
    "zugang_router",
]
