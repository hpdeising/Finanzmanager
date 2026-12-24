# SPDX-License-Identifier: AGPL-3.0-or-later
"""Vorlagen, PDF-Erzeugung und verschlüsselte Ablage von Dokumenten."""

from app.kern.dokumente.ablage import ABLAGE_VARIABLE, Ablage, ablage_aus_umgebung
from app.kern.dokumente.ablegen import (
    MEDIENTYP,
    Dateiart,
    DokumentBeschaedigtError,
    DokumentUnbekanntError,
    DokumentUngueltigError,
    dokument,
    erkenne_dateiart,
    lege_dokument_an,
    lies_dokument,
    loesche_dokument,
    normalisiere_dateiname,
)
from app.kern.dokumente.absender import (
    Absender,
    lies_absender,
    merke_absender,
    vergiss_absender,
)
from app.kern.dokumente.anschrift import (
    AngabeUngueltigError,
    Postanschrift,
    aus_freitext,
    pruefe_anschrift,
    pruefe_zeile,
)
from app.kern.dokumente.modelle import HOECHSTGROESSE, Dokument
from app.kern.dokumente.pdf import (
    GOTENBERG_URL_VARIABLE,
    Gotenberg,
    PdfError,
    gotenberg_aus_umgebung,
)
from app.kern.dokumente.register import (
    REGISTER,
    VORLAGEN_VERZEICHNIS,
    Vorlage,
    Vorlagenregister,
)
from app.kern.dokumente.vorlagen import VorlagenError, fuelle_vorlage, text_aus_word

__all__ = [
    "ABLAGE_VARIABLE",
    "GOTENBERG_URL_VARIABLE",
    "HOECHSTGROESSE",
    "MEDIENTYP",
    "REGISTER",
    "VORLAGEN_VERZEICHNIS",
    "Ablage",
    "Absender",
    "AngabeUngueltigError",
    "Dateiart",
    "Dokument",
    "DokumentBeschaedigtError",
    "DokumentUnbekanntError",
    "DokumentUngueltigError",
    "Gotenberg",
    "PdfError",
    "Postanschrift",
    "Vorlage",
    "VorlagenError",
    "Vorlagenregister",
    "ablage_aus_umgebung",
    "aus_freitext",
    "dokument",
    "erkenne_dateiart",
    "fuelle_vorlage",
    "gotenberg_aus_umgebung",
    "lege_dokument_an",
    "lies_absender",
    "lies_dokument",
    "loesche_dokument",
    "merke_absender",
    "normalisiere_dateiname",
    "pruefe_anschrift",
    "pruefe_zeile",
    "text_aus_word",
    "vergiss_absender",
]
