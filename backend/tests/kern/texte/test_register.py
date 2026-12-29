# SPDX-License-Identifier: AGPL-3.0-or-later
"""Anmeldung verschlüsselter Texte beim Kern (Fachkonzept 11.1, E-62)."""

import subprocess
import sys
from pathlib import Path

import pytest
from sqlalchemy import Integer, LargeBinary, Text
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

import app.module
from app.kern.module import GRUPPE, lade_module
from app.kern.texte import REGISTER, Textregister, Texttabelle
from tests.kern.texte.probe import PROBE, Probe, _im_haushalt  # pyright: ignore[reportPrivateUsage]


class _Basis(DeclarativeBase):
    pass


class _ZweiSchluessel(_Basis):
    __tablename__ = "zwei_schluessel"
    a: Mapped[int] = mapped_column(Integer, primary_key=True)
    b: Mapped[int] = mapped_column(Integer, primary_key=True)
    notiz: Mapped[bytes] = mapped_column(LargeBinary)
    schluesselversion: Mapped[int] = mapped_column(Integer)


class _ZweiSchluesselEindeutig(_Basis):
    """Wie ``akte_dokument``: zusammengesetzter Schlüssel, eine Spalte davon eindeutig."""

    __tablename__ = "zwei_schluessel_eindeutig"
    a: Mapped[int] = mapped_column(Integer, primary_key=True)
    b: Mapped[int] = mapped_column(Integer, primary_key=True, unique=True)
    notiz: Mapped[bytes] = mapped_column(LargeBinary)
    schluesselversion: Mapped[int] = mapped_column(Integer)


class _TextAlsText(_Basis):
    __tablename__ = "text_als_text"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    notiz: Mapped[str] = mapped_column(Text)
    schluesselversion: Mapped[int] = mapped_column(Integer)


class _OhneVersion(_Basis):
    __tablename__ = "ohne_version"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    notiz: Mapped[bytes] = mapped_column(LargeBinary)


def test_probe_ist_gueltig() -> None:
    assert PROBE.name == "probe_text"
    assert PROBE.zeile == "id"


@pytest.mark.parametrize("kennung", ["probe", "Test.probe", "test.", "test.pro-be", ".probe"])
def test_kennung_hat_die_form_modul_punkt_name(kennung: str) -> None:
    with pytest.raises(ValueError, match="Kennung"):
        Texttabelle(kennung=kennung, modell=Probe, spalten=("notiz",), haushalt=_im_haushalt)


def test_primaerschluessel_aus_einer_spalte() -> None:
    with pytest.raises(ValueError, match="Primärschlüssel"):
        Texttabelle(
            kennung="test.zwei",
            modell=_ZweiSchluessel,
            spalten=("notiz",),
            haushalt=_im_haushalt,
        )


def test_eindeutige_spalte_statt_zusammengesetztem_schluessel() -> None:
    eintrag = Texttabelle(
        kennung="test.zwei",
        modell=_ZweiSchluesselEindeutig,
        spalten=("notiz",),
        haushalt=_im_haushalt,
        zeilenspalte="b",
    )
    assert eintrag.zeile == "b"


@pytest.mark.parametrize(
    ("modell", "spalte"),
    [(_ZweiSchluessel, "b"), (_ZweiSchluesselEindeutig, "a"), (_ZweiSchluessel, "gibt_es_nicht")],
)
def test_zeilenspalte_muss_eindeutig_sein(modell: type[DeclarativeBase], spalte: str) -> None:
    with pytest.raises(ValueError, match="keine eindeutige Spalte"):
        Texttabelle(
            kennung="test.zwei",
            modell=modell,
            spalten=("notiz",),
            haushalt=_im_haushalt,
            zeilenspalte=spalte,
        )


@pytest.mark.parametrize(
    ("modell", "spalten", "meldung"),
    [
        (Probe, (), "keine Textspalte"),
        (Probe, ("haushalt_id",), "keine Spalte für Bytes"),
        (Probe, ("gibt_es_nicht",), "keine Spalte für Bytes"),
        (_TextAlsText, ("notiz",), "keine Spalte für Bytes"),
        (_OhneVersion, ("notiz",), "fehlt die Spalte schluesselversion"),
    ],
)
def test_spalten_werden_geprueft(
    modell: type[DeclarativeBase], spalten: tuple[str, ...], meldung: str
) -> None:
    with pytest.raises(ValueError, match=meldung):
        Texttabelle(kennung="test.x", modell=modell, spalten=spalten, haushalt=_im_haushalt)


def test_dieselbe_anmeldung_zweimal_ist_harmlos() -> None:
    register = Textregister()
    register.melde_an(PROBE)
    register.melde_an(PROBE)
    assert register.kennungen() == ("test.probe",)
    assert register.tabellen() == (PROBE,)


def test_andere_tabelle_unter_derselben_kennung() -> None:
    register = Textregister()
    register.melde_an(PROBE)
    anders = Texttabelle(
        kennung="test.probe", modell=Probe, spalten=("notiz",), haushalt=_im_haushalt
    )
    with pytest.raises(ValueError, match="schon eine andere"):
        register.melde_an(anders)


def test_dieselbe_tabelle_unter_zwei_kennungen() -> None:
    register = Textregister()
    register.melde_an(PROBE)
    zweite = Texttabelle(
        kennung="test.zweite", modell=Probe, spalten=("notiz",), haushalt=_im_haushalt
    )
    with pytest.raises(ValueError, match=r"schon unter test\.probe"):
        register.melde_an(zweite)


def test_die_anwendung_meldet_den_absender_an() -> None:
    """Mit den Modulen geladen: der gemerkte Absender."""
    lade_module()
    assert "verbindlichkeiten.absender" in REGISTER.kennungen()


def test_jedes_modul_hat_einen_eintrag_fuer_den_kern() -> None:
    """Jedes Paket unter ``app/module`` steht in ``pyproject.toml`` unter den Modulen;
    sonst fehlten seine Texte in der Stichprobe der Wiederherstellung."""
    pakete = sorted(
        p.name
        for p in Path(next(iter(app.module.__path__))).iterdir()
        if p.is_dir() and (p / "__init__.py").is_file()
    )
    assert lade_module() == tuple(pakete)


def test_befehle_des_kerns_laden_die_module() -> None:
    """In einem frischen Interpreter, wie im Dienst ``werkzeug``: Ohne ``lade_module`` stehen
    nur die Tabellen des Kerns im Register, danach auch die beider Module."""
    skript = (
        "from app.kern.texte import REGISTER\n"
        "from app.kern.module import lade_module\n"
        "print(REGISTER.kennungen())\n"
        "lade_module()\n"
        "print(REGISTER.kennungen())\n"
    )
    ausgabe = subprocess.run(  # noqa: S603 - fester Code aus diesem Test, kein Fremdinhalt
        [sys.executable, "-c", skript], capture_output=True, text=True, check=True
    ).stdout.splitlines()
    assert ausgabe == [
        "('kern.chat_einrichtung',)",
        "('depot.auszug_kuerzel', 'depot.depot', 'depot.depot_vorgang', "
        "'depot.kurs_kennung', 'depot.kursquelle', 'depot.wertpapier', "
        "'forderungen.bestandteil', 'forderungen.dokument', "
        "'forderungen.forderung', 'forderungen.schuldner', 'forderungen.titel', "
        "'forderungen.wiedervorlage', 'kern.chat_einrichtung', "
        "'konten.bankkonto', 'konten.eigener_name', 'konten.fonds_zeile', 'konten.gegenseite', "
        "'konten.kategorie', "
        "'konten.kategorie_regel', 'konten.konto_merkmal', 'konten.umsatz', "
        "'liquiditaet.liquiditaet_posten', 'liquiditaet.liquiditaetsstand', "
        "'verbindlichkeiten.absender', 'verbindlichkeiten.akte', "
        "'verbindlichkeiten.akte_dokument', 'verbindlichkeiten.auslesung', "
        "'verbindlichkeiten.chat_nachricht', "
        "'verbindlichkeiten.ereignis', "
        "'verbindlichkeiten.glaeubiger', 'verbindlichkeiten.glaeubiger_dokument', "
        "'verbindlichkeiten.vertreter', 'verbindlichkeiten.vorschlag', "
        "'verbindlichkeiten.wiedervorlage')",
    ]
    assert GRUPPE == "finanzmanager.module"
