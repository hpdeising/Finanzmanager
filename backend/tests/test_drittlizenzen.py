# SPDX-License-Identifier: AGPL-3.0-or-later
"""Lizenzhinweise Dritter: Texte vollständig, ``THIRD-PARTY-LICENSES`` fürs Image (Kap. 11.3).

Ob die Lizenzen erlaubt sind, prüft ``test_lizenzen.py``. Hier geht es darum, dass zu jedem
Paket, das der Server zur Laufzeit nutzt, der Lizenztext mitkommt (E-20), und dass die Datei
für das Docker-Image alles enthält (E-48).
"""

import re
from dataclasses import dataclass
from importlib.metadata import distribution, version
from pathlib import Path

import pytest

from app.kern.web import lizenzdatei, lizenzen
from app.kern.web.lizenzen import Lizenzhinweis, lizenzhinweise


def normiert(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).lower()


def test_jedes_laufzeitpaket_hat_einen_lizenztext() -> None:
    ohne = [f"{h.name} {h.version}" for h in lizenzhinweise() if not h.text.strip()]
    assert ohne == [], "Lizenztext fehlt; Ergänzung unter backend/lizenzen/<paket>/ anlegen"


def test_docxtpl_bekommt_den_text_aus_dem_ursprungsprojekt() -> None:
    """Das Wheel von docxtpl enthält keinen Lizenztext; die LGPL-2.1 verlangt ihn."""
    [docxtpl] = [h for h in lizenzhinweise() if h.name.lower() == "docxtpl"]
    assert docxtpl.lizenz == "LGPL-2.1-only"
    assert "GNU LESSER GENERAL PUBLIC LICENSE" in docxtpl.text
    assert "Version 2.1, February 1999" in docxtpl.text


RELEASE = f"https://github.com/hpdeising/Finanzmanager/releases/tag/v{version('finanzmanager')}"


def test_hinweis_auf_die_quelltexte_am_release() -> None:
    """Bei jeder Bibliothek unter LGPL, mit der Adresse des Releases der laufenden Fassung."""
    texte = {normiert(h.name): h.text for h in lizenzhinweise()}
    assert {name for name, text in texte.items() if RELEASE in text} >= {
        "lxml",
        "psycopg",
        "docxtpl",
    }
    kopf = texte["lxml"].index("=== libiconv 1.18 (LGPL-2.1-or-later), statisch eingebaut ===")
    assert kopf < texte["lxml"].index(RELEASE) < texte["lxml"].index("Vermerk in lib/iconv.c")
    assert not [name for name, text in texte.items() if "{{" in text]
    # psycopg-c gibt es nur im Image (E-48); der Hinweis liegt trotzdem bereit.
    hinweis = lizenzen._ergaenzung("psycopg-c")[0]  # pyright: ignore[reportPrivateUsage]
    assert RELEASE in hinweis


def test_gpl_liegt_der_lgpl_3_bei() -> None:
    """Die LGPL 3.0 verlangt in Abschnitt 4 b neben ihrem eigenen Text auch den der GPL 3.0."""
    betroffen = {normiert(h.name): h.text for h in lizenzhinweise() if "LGPL-3" in h.lizenz}
    assert "psycopg" in betroffen
    # psycopg-c gibt es nur im Image (E-48).
    betroffen["psycopg-c"] = "\n".join(
        lizenzen._ergaenzung("psycopg-c")  # pyright: ignore[reportPrivateUsage]
    )
    for name, text in betroffen.items():
        ab = text.index("=== GNU General Public License, Version 3 ===")
        assert "GNU GENERAL PUBLIC LICENSE\n                       Version 3" in text[ab:], name
        assert "END OF TERMS AND CONDITIONS" in text[ab:], name


def test_text_zu_elementtree_in_lxml() -> None:
    """lxml verweist nur auf den Text; im Wheel fehlt er."""
    [lxml] = [h for h in lizenzhinweise() if h.name == "lxml"]
    ab = lxml.text.index("=== ElementTree: Teile davon in lxml ===")
    assert "Copyright (c) 1999-2003 by Secret Labs AB" in lxml.text[ab:]
    assert "Copyright (c) 1999-2003 by Fredrik Lundh" in lxml.text[ab:]
    assert "OF OR IN CONNECTION WITH THE USE OR PERFORMANCE OF THIS SOFTWARE." in lxml.text[ab:]


def test_text_zu_cpython_in_lxml(tmp_path: Path) -> None:
    """lxml enthält Code aus CPython (PSF-2.0) und verweist dafür nur auf eine Adresse. Der Text
    steht auf der Seite „Lizenzen“ und in THIRD-PARTY-LICENSES vollständig."""
    ziel = tmp_path / "THIRD-PARTY-LICENSES"
    assert lizenzdatei.main([str(ziel)]) == 0
    [lxml] = [h for h in lizenzhinweise() if h.name == "lxml"]
    for text in (lxml.text, ziel.read_text(encoding="utf-8")):
        ab = text.index("=== CPython: Teile davon in lxml ===")
        for zeile in (
            "lxml/html/_difflib.py",
            "PYTHON SOFTWARE FOUNDATION LICENSE VERSION 2",
            'i.e., "Copyright (c) 2001 Python Software Foundation; All Rights Reserved"',
            "8. By copying, installing or otherwise using Python, Licensee",
            "BEOPEN.COM LICENSE AGREEMENT FOR PYTHON 2.0",
            "CNRI LICENSE AGREEMENT FOR PYTHON 1.6.1",
            "CWI LICENSE AGREEMENT FOR PYTHON 0.9.0 THROUGH 1.2",
            "Copyright (c) 1999-2008 by Fredrik Lundh",
        ):
            assert zeile in text[ab:], zeile


@dataclass(frozen=True)
class RustTeile:
    """Was die Ergänzung unter ``backend/lizenzen/<paket>/`` abdeckt (siehe HERKUNFT.md dort)."""

    version: str
    rustc: str
    """Commit von rustc, der in der Bibliothek steht, und die Fassung dazu."""
    eigener_text: str
    crates: tuple[str, ...]
    weitere: tuple[str, ...] = ()
    standardbibliothek: str = ""
    """Fassung des Hinweises, wenn sie von der Fassung von rustc abweicht."""


RUST_PAKETE: dict[str, RustTeile] = {
    "rpds-py": RustTeile(
        version="2026.9.1",
        rustc="b940084d7eb6a299eb4bfeb8e34901bc051e7ac4 1.99.0",
        eigener_text="Copyright (c) 2023 Julian Berman",
        crates=("archery 1.2.3", "rpds 1.2.1", "pyo3 0.29.3", "triomphe 0.1.16"),
    ),
    "pydantic-core": RustTeile(
        version="2.50.5",
        rustc="0ef1bc386059596dada8fb65b50425aab2ea637a 1.100.0",
        eigener_text="Copyright (c) 2022 Samuel Colvin",
        crates=("jiter 0.19.0", "pyo3 0.30.1", "icu_normalizer 1.5.0", "zmij 1.0.6"),
    ),
    "cryptography": RustTeile(
        version="51.0.1",
        rustc="20ddd01716a87c0fcf06ae4752d85a4abc15bcdf 1.100.1",
        eigener_text="found in LICENSE.APACHE or LICENSE.BSD",
        crates=("asn1 0.25.1", "openssl 0.10.82", "pyo3 0.30.1", "self_cell 1.3.0"),
        weitere=("=== OpenSSL 4.1.1 (Apache-2.0), statisch eingebaut ===",),
        # Der Hinweis aus 1.100.1 ist Byte für Byte der aus 1.100.0.
        standardbibliothek="1.100.0",
    ),
}


def _rustc_commits(name: str) -> set[str]:
    """Commits von rustc in den nativen Bibliotheken eines installierten Pakets."""
    commits: set[str] = set()
    for datei in distribution(name).files or []:
        if datei.suffix in {".so", ".pyd"}:
            commits |= {
                m.decode()
                for m in re.findall(
                    rb"/rustc/([0-9a-f]{40})", Path(str(datei.locate())).read_bytes()
                )
            }
    return commits


@pytest.mark.parametrize("paket", sorted(RUST_PAKETE))
def test_texte_der_eingebauten_rust_teile_kommen_mit(paket: str) -> None:
    """Native Bibliotheken aus Rust enthalten Crates und Teile der Standardbibliothek.

    Ihre Texte kommen nach dem eigenen Lizenztext des Pakets (CLAUDE.md, Abschnitt Lizenzen),
    der Hinweis der Standardbibliothek in der Fassung, mit der das Wheel gebaut ist.
    """
    teile = RUST_PAKETE[paket]
    [hinweis] = [h for h in lizenzhinweise() if normiert(h.name) == paket]
    assert hinweis.version == teile.version, (
        f"{paket} ist jetzt {hinweis.version}: Texte nach backend/lizenzen/{paket}/HERKUNFT.md "
        "neu bestimmen und RUST_PAKETE anpassen"
    )
    commit, fassung = teile.rustc.split()
    assert _rustc_commits(paket) == {commit}
    eigener = hinweis.text.index(teile.eigener_text)
    for crate in teile.crates:
        assert hinweis.text.index(f"=== Rust-Crate {crate} (") > eigener
    for kopf in teile.weitere:
        assert hinweis.text.index(kopf) > eigener
    fassung = teile.standardbibliothek or fassung
    assert f"=== Rust-Standardbibliothek {fassung} (" in hinweis.text
    assert "Copyright notices for The Rust Standard Library" in hinweis.text
    assert "HERKUNFT" not in hinweis.text


def test_jedes_laufzeitpaket_mit_rust_ist_erfasst() -> None:
    """Kommt ein Paket mit Rust-Bibliothek hinzu, fehlen sonst unbemerkt die Texte der Crates."""
    mit_rust = {normiert(h.name) for h in lizenzhinweise() if _rustc_commits(h.name)}
    assert mit_rust == set(RUST_PAKETE)


@dataclass(frozen=True)
class CTeile:
    """Eingebaute Bibliothek in C, deren Text das Paket nicht mitliefert (siehe HERKUNFT.md)."""

    version: str
    koepfe: tuple[str, ...]
    texte: tuple[str, ...]


C_PAKETE: dict[str, CTeile] = {
    "cffi": CTeile(
        version="2.1.1",
        koepfe=("=== libffi 3.4.6 (MIT), statisch eingebaut ===",),
        texte=(
            "libffi - Copyright (c) 1996-2024  Anthony Green, Red Hat, Inc and others.",
            "The above copyright notice and this permission notice shall be",
            "Copyright (c) 2002, 2007  Bo Thorsen",
            "Doug Lea and released to the public domain",
        ),
    ),
    "argon2-cffi-bindings": CTeile(
        version="26.2.0",
        koepfe=("=== libargon2 20190702-27-gf57e61e (Apache-2.0), statisch eingebaut ===",),
        texte=(
            "Daniel Dinu, Dmitry Khovratovich, Jean-Philippe Aumasson, and Samuel Neves",
            "Apache License",
            "TERMS AND CONDITIONS FOR USE, REPRODUCTION, AND DISTRIBUTION",
        ),
    ),
    "lxml": CTeile(
        version="6.2.1",
        koepfe=(
            "=== libxml2 2.14.6 (MIT), statisch eingebaut ===",
            "=== libxslt 1.1.43 (MIT), statisch eingebaut ===",
            "=== libexslt 0.8.24 (MIT), statisch eingebaut ===",
            "=== zlib 1.4 (Zlib), statisch eingebaut ===",
            "=== libiconv 1.18 (LGPL-2.1-or-later), statisch eingebaut ===",
        ),
        texte=(
            "Copyright (C) The Libxml2 Contributors.",
            # Vermerke, auf die libxml2 nur verweist: dict.c, list.c und timsort.h.
            "Copyright (C) 2003-2012 Daniel Veillard.",
            "Copyright (C) 2000 Gary Pennington and Daniel Veillard.",
            "Copyright (c) 2010-2017 Christopher Swenson.",
            "Copyright (C) 2001-2002 Thomas Broyer, Charlie Bozeman and Daniel Veillard.",
            "(C) 1995-2026 Jean-loup Gailly and Mark Adler",
            "Copyright (C) 1999-2024 Free Software Foundation, Inc.",
            "Version 2.1, February 1999",
            "6. As an exception to the Sections above, you may also combine or",
            "END OF TERMS AND CONDITIONS",
        ),
    ),
    "pyyaml": CTeile(
        version="6.0.5",
        koepfe=("=== libyaml 0.2.6 (MIT), statisch eingebaut ===",),
        texte=("Copyright (c) 2017-2020 Ingy döt Net", "Copyright (c) 2006-2016 Kirill Simonov"),
    ),
}


@pytest.mark.parametrize("paket", sorted(C_PAKETE))
def test_texte_der_eingebauten_c_bibliotheken_kommen_mit(paket: str) -> None:
    """Die Bibliotheken stecken in den Wheels, ihre Lizenztexte nicht oder unvollständig (E-20)."""
    teile = C_PAKETE[paket]
    [hinweis] = [h for h in lizenzhinweise() if normiert(h.name) == paket]
    assert hinweis.version == teile.version, (
        f"{paket} ist jetzt {hinweis.version}: Texte nach backend/lizenzen/{paket}/HERKUNFT.md "
        "neu bestimmen und C_PAKETE anpassen"
    )
    zeilen = hinweis.text.splitlines()
    assert [zeile for zeile in zeilen if zeile.endswith("statisch eingebaut ===")] == [
        *teile.koepfe
    ]
    stelle = hinweis.text.index(teile.koepfe[0])
    # Der eigene Text des Pakets steht davor.
    assert hinweis.text[:stelle].strip()
    for text in teile.texte:
        assert text in hinweis.text[stelle:]
    assert "HERKUNFT" not in hinweis.text


def test_verweis_fuehrt_nur_nach_gemeinsam(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    gemeinsam = tmp_path / "_gemeinsam"
    gemeinsam.mkdir()
    (gemeinsam / "text.txt").write_text("geteilter Text\n", encoding="utf-8")
    (tmp_path / "geheim.txt").write_text("nicht erreichbar\n", encoding="utf-8")
    paket = tmp_path / "paket"
    paket.mkdir()
    monkeypatch.setattr(lizenzen, "ERGAENZUNGEN", tmp_path)
    monkeypatch.setattr(lizenzen, "GEMEINSAM", gemeinsam)

    (paket / "1.verweis").write_text("_gemeinsam/text.txt\n", encoding="utf-8")
    assert lizenzen._ergaenzung("paket") == ["geteilter Text\n"]  # pyright: ignore[reportPrivateUsage]

    (paket / "1.verweis").write_text("_gemeinsam/../geheim.txt\n", encoding="utf-8")
    with pytest.raises(ValueError, match="_gemeinsam"):
        lizenzen._ergaenzung("paket")  # pyright: ignore[reportPrivateUsage]


def test_binary_wheel_gehoert_nicht_zur_laufzeit() -> None:
    """E-48: psycopg-binary gibt es nur für Entwicklung und Tests (Gruppe dev)."""
    namen = {h.name.lower() for h in lizenzhinweise()}
    assert "psycopg" in namen
    assert "psycopg-binary" not in namen


def test_datei_enthaelt_pakete_und_native_komponenten(tmp_path: Path) -> None:
    nativ = tmp_path / "copyright"
    nativ.write_text("Portions Copyright (c) 1996-2026, PostgreSQL Global Development Group\n")
    ziel = tmp_path / "THIRD-PARTY-LICENSES"

    assert lizenzdatei.main([str(ziel), "--nativ", f"PostgreSQL 18 (pg_dump)={nativ}"]) == 0

    inhalt = ziel.read_text(encoding="utf-8")
    assert inhalt.startswith("Lizenzhinweise Dritter im Backend des Finanzmanagers.")
    hinweise = lizenzhinweise()
    for hinweis in hinweise:
        assert f"\n{hinweis.name} {hinweis.version} ({hinweis.lizenz})\n" in inhalt
    assert "GNU LESSER GENERAL PUBLIC LICENSE" in inhalt
    assert "\nPostgreSQL 18 (pg_dump)\n" in inhalt
    assert "PostgreSQL Global Development Group" in inhalt
    # Entwicklungswerkzeuge gehören nicht dazu.
    for werkzeug in ("pytest", "ruff", "pyright", "hypothesis"):
        assert f"\n{werkzeug} " not in inhalt
    # Pakete in der Reihenfolge der Seite „Lizenzen“, native Komponenten danach.
    stellen = [inhalt.index(f"\n{h.name} {h.version} (") for h in hinweise]
    assert stellen == sorted(stellen)
    assert inhalt.index("\nPostgreSQL 18 (pg_dump)\n") > stellen[-1]


def test_fehlender_lizenztext_bricht_den_bau_ab(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def ohne_text() -> list[Lizenzhinweis]:
        return [Lizenzhinweis(name="ohne-text", version="1.0", lizenz="MIT", text="")]

    monkeypatch.setattr(lizenzdatei, "lizenzhinweise", ohne_text)

    with pytest.raises(SystemExit, match=r"ohne-text 1\.0"):
        lizenzdatei.main([str(tmp_path / "THIRD-PARTY-LICENSES")])
    assert not (tmp_path / "THIRD-PARTY-LICENSES").exists()


@pytest.mark.parametrize("angabe", ["ohne-gleichheitszeichen", "Name=/gibt/es/nicht"])
def test_falsche_native_angabe_bricht_ab(tmp_path: Path, angabe: str) -> None:
    with pytest.raises(SystemExit):
        lizenzdatei.main([str(tmp_path / "THIRD-PARTY-LICENSES"), "--nativ", angabe])
