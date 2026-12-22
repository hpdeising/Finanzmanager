# SPDX-License-Identifier: AGPL-3.0-or-later
"""Stücklisten und Signaturen im Workflow „Veröffentlichen“ (Fachkonzept 11.3, E-16, E-20).

Statisch: Probelauf und Veröffentlichen erzeugen die Stücklisten mit demselben Skript, signiert
wird nur beim Veröffentlichen, über den Digest und vor dem Release. ``stueckliste_nativ.py`` läuft
gegen die installierten Pakete dieser Umgebung: Kommt ein Paket mit nativem Code dazu, dessen
Inhalt niemand nennt, scheitert schon die CI und nicht erst das Veröffentlichen.
``stueckliste.py`` läuft mit erfundenen Daten. Die echten Images scannt erst der Probelauf.
"""

from __future__ import annotations

import importlib.util
import json
import re
import tomllib
from importlib import metadata
from pathlib import Path
from typing import Any, cast

import pytest
import yaml

from app.kern.web.lizenzen import lizenzhinweise

REPO = Path(__file__).resolve().parents[3]
WORKFLOW = REPO / ".github" / "workflows" / "veroeffentlichen.yml"
SKRIPTE = REPO / ".github" / "skripte"
SKRIPT = SKRIPTE / "stuecklisten.sh"
DIGEST = "sha256:" + "ab" * 32
LINIE = "=" * 78


def _modul(name: str) -> Any:
    spec = importlib.util.spec_from_file_location(name, SKRIPTE / f"{name}.py")
    assert spec is not None
    assert spec.loader is not None
    modul = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modul)
    return modul


stueckliste = _modul("stueckliste")
nativ = _modul("stueckliste_nativ")


# --- Workflow ----------------------------------------------------------------------------------


def _schritte(job: str) -> dict[str, dict[str, Any]]:
    workflow = cast(dict[Any, Any], yaml.safe_load(WORKFLOW.read_text(encoding="utf-8")))
    schritte = cast(list[dict[str, Any]], workflow["jobs"][job]["steps"])
    return {cast(str, schritt["name"]): schritt for schritt in schritte}


def test_probelauf_erzeugt_dieselben_stuecklisten_und_signiert_nichts() -> None:
    probelauf = _schritte("probelauf")
    echt = _schritte("veroeffentlichen")
    aufruf = '.github/skripte/stuecklisten.sh "$TAG" "$BACKEND" "$FRONTEND" stuecklisten'
    assert probelauf["Stücklisten erzeugen"]["run"] == aufruf
    assert echt["Stücklisten erzeugen"]["run"] == aufruf
    assert not any("actions/attest" in str(s.get("uses")) for s in probelauf.values())


def test_signiert_wird_ueber_den_digest_des_hochgeladenen_images() -> None:
    schritte = _schritte("veroeffentlichen")
    ablegen = schritte["Images ablegen"]
    assert ablegen["id"] == "ablegen"
    for schritt, name, digest in (
        ("Backend signieren", "BACKEND", "backend_digest"),
        ("Oberfläche signieren", "FRONTEND", "frontend_digest"),
    ):
        assert schritte[schritt]["with"] == {
            "subject-name": f"${{{{ env.{name} }}}}",
            "subject-digest": f"${{{{ steps.ablegen.outputs.{digest} }}}}",
        }
        assert f'echo "{digest}=$' in ablegen["run"]
    assert schritte["Stücklisten signieren"]["with"] == {"subject-path": "stuecklisten/*.cdx.json"}
    assert "stuecklisten/*.cdx.json" in schritte["Release anlegen"]["run"]


def test_kein_ausweg_und_kein_schluessel() -> None:
    for schritt in _schritte("veroeffentlichen").values():
        assert "continue-on-error" not in schritt
    geheimnisse = re.findall(r"secrets\.(\w+)", WORKFLOW.read_text(encoding="utf-8"))
    assert set(geheimnisse) == {"GITHUB_TOKEN"}


def test_syft_nur_mit_fester_pruefsumme_und_ohne_umgebung() -> None:
    skript = SKRIPT.read_text(encoding="utf-8")
    assert re.search(r"^SYFT_SHA256=[0-9a-f]{64}$", skript, re.M)
    assert skript.index("sha256sum --check") < skript.index("tar -xzf")
    assert 'env -i HOME="$arbeit"' in skript
    assert "docker.sock" not in skript


# --- Native Bibliotheken -----------------------------------------------------------------------


def test_native_bibliotheken_der_installierten_pakete() -> None:
    gefunden = {
        (paket, baustein["name"]): baustein.get("version")
        for paket, baustein in nativ.aus_paketen(metadata.distributions())
    }
    for paket, name in (
        ("cryptography", "openssl"),
        ("cryptography", "rust-std"),
        ("pydantic-core", "pyo3"),
        ("rpds-py", "pyo3"),
        ("lxml", "libxml2"),
        ("lxml", "libxslt"),
        ("lxml", "libexslt"),
        ("lxml", "libiconv"),
        ("lxml", "zlib"),
        ("pyyaml", "libyaml"),
    ):
        assert re.fullmatch(r"\d+(\.\d+)+", gefunden[paket, name] or ""), (paket, name)
    # Diese Wheels nennen die Fassung nirgends; belegt ist sie in backend/lizenzen/.
    assert gefunden["cffi", "libffi"] == "3.4.6"
    assert gefunden["argon2-cffi-bindings", "libargon2"] == "20190702-27-gf57e61e"


def _laufzeit() -> tuple[set[str], str]:
    """Eingebaute Bibliotheken und Lizenztexte der Laufzeitpakete dieser Umgebung."""
    hinweise = lizenzhinweise()
    pakete = [metadata.distribution(hinweis.name) for hinweis in hinweise]
    purls = {str(b["purl"]).split("?")[0] for _, b in nativ.aus_paketen(pakete)}
    return purls, "\n".join(hinweis.text for hinweis in hinweise)


def test_jede_eingebaute_bibliothek_hat_ihren_lizenztext() -> None:
    """Mit den echten Paketen und Texten, in beide Richtungen und mit gleicher Fassung."""
    purls, texte = _laufzeit()
    assert {"pkg:generic/libffi@3.4.6", "pkg:generic/openssl@4.1.1"} <= purls
    stueckliste.pruefe_eingebaute(purls, texte)


@pytest.mark.parametrize(
    "name",
    [
        *("libffi", "libargon2", "OpenSSL", "libyaml"),
        *("libxml2", "libxslt", "libexslt", "zlib", "libiconv"),
    ],
)
def test_fehlender_lizenztext_einer_bibliothek_faellt_auf(name: str) -> None:
    purls, texte = _laufzeit()
    ohne = texte.replace(f"=== {name} ", "=== ")
    assert ohne != texte
    with pytest.raises(stueckliste.StuecklisteError, match=f"fehlt der Text zu: {name.lower()}@"):
        stueckliste.pruefe_eingebaute(purls, ohne)


def test_eingetragene_pakete_gibt_es_noch() -> None:
    with (REPO / "backend" / "uv.lock").open("rb") as datei:
        gesperrt = {paket["name"] for paket in tomllib.load(datei)["package"]}
    assert set(nativ.OHNE_STUECKLISTE) | set(nativ.NUR_EIGENER_CODE) <= gesperrt


def _paket(ordner: Path, *, liste: str | None = None) -> metadata.Distribution:
    """Erfundenes Wheel mit nativem Code, auf Wunsch mit eigener Stückliste."""
    info = ordner / "beispiel-1.0.dist-info"
    (info / "sboms").mkdir(parents=True)
    (info / "METADATA").write_text("Metadata-Version: 2.4\nName: Beispiel\nVersion: 1.0\n")
    (ordner / "beispiel.abi3.so").write_bytes(b"\x7fELF rustc version 1.2.3 (abc)")
    zeilen = ["beispiel.abi3.so,,", "beispiel-1.0.dist-info/METADATA,,"]
    if liste is not None:
        (info / "sboms" / "liste.json").write_text(liste, encoding="utf-8")
        zeilen.append("beispiel-1.0.dist-info/sboms/liste.json,,")
    (info / "RECORD").write_text("\n".join(zeilen), encoding="utf-8")
    return metadata.Distribution.at(info)


def test_unbekannter_nativer_code_bricht_ab(tmp_path: Path) -> None:
    with pytest.raises(SystemExit, match=r"ohne Angabe, was darin steckt: beispiel 1\.0"):
        nativ.aus_paketen([_paket(tmp_path)])


def test_stueckliste_im_wheel(tmp_path: Path) -> None:
    inhalt = {
        "bomFormat": "CycloneDX",
        "components": [
            {"type": "library", "name": "beispiel", "purl": "pkg:pypi/beispiel@1.0"},
            {"type": "library", "name": "teil", "version": "2", "purl": "pkg:cargo/teil@2"},
        ],
    }
    gefunden = nativ.aus_paketen([_paket(tmp_path, liste=json.dumps(inhalt))])
    assert [(paket, b["purl"]) for paket, b in gefunden] == [
        ("beispiel", "pkg:generic/rust-std@1.2.3"),
        ("beispiel", "pkg:cargo/teil@2"),
    ]


def test_unlesbare_stueckliste_im_wheel_bricht_ab(tmp_path: Path) -> None:
    with pytest.raises(SystemExit, match="keine Stückliste im Format CycloneDX"):
        nativ.aus_paketen([_paket(tmp_path, liste='{"spdxVersion": "SPDX-2.3"}')])


# --- Ergänzen und Prüfen -----------------------------------------------------------------------


def _baustein(purl: str) -> dict[str, Any]:
    name, _, fassung = purl.split("?")[0].rpartition("/")[2].partition("@")
    return {"bom-ref": purl, "type": "library", "name": name, "version": fassung, "purl": purl}


def _syft(*purls: str) -> dict[str, Any]:
    return {
        "bomFormat": "CycloneDX",
        "specVersion": "1.6",
        "metadata": {"component": {"bom-ref": "image", "type": "container", "name": "image.tar"}},
        "components": [_baustein(purl) for purl in purls],
    }


def _titel(*titel: str) -> str:
    return "\n".join(f"{LINIE}\n{t}\n{LINIE}\n\nText\n" for t in titel)


SYFT_BACKEND = (
    "pkg:pypi/pydantic-core@2.0",
    "pkg:deb/debian/libc6@2.36?arch=amd64",
    "pkg:deb/debian/libpq5@15.1?arch=amd64",
)
LIZENZEN_BACKEND = (
    _titel("pydantic_core 2.0 (MIT)")
    + "=== Rust-Crate pyo3 0.30.1 (MIT) ===\n"
    + "=== OpenSSL 4.1.1 (Apache-2.0), statisch eingebaut ===\n"
    + _titel("PostgreSQL 18.7: libpq für pg_dump (aus dem PostgreSQL-Image)")
)
NATIV = [
    {"paket": "pydantic-core", "baustein": {"name": "pyo3", "purl": "pkg:cargo/pyo3@0.30.1"}},
    {"paket": "pydantic-core", "baustein": {"name": "o", "purl": "pkg:generic/openssl@4.1.1?x=y"}},
    *(
        {"paket": "", "baustein": {"name": name, "purl": f"pkg:generic/{name}@18.7"}}
        for name in ("pg_dump", "pg_restore", "libpq")
    ),
]
SYFT_FRONTEND = (
    "pkg:apk/alpine/musl@1.2",
    "pkg:apk/alpine/busybox@1.37",
    "pkg:apk/nginx/nginx@1.31.0",
)
LIZENZEN_FRONTEND = _titel(
    "@kern-ux/native 2.10.1 (EUPL-1.2)",
    "Fira Sans (Schrift in @kern-ux/native) aus @kern-ux/native 2.10.1 (OFL-1.1)",
    "react 19.3.1 (MIT)",
)


def _npm(fassung: str, lizenz: str, **mehr: Any) -> dict[str, Any]:
    return {
        "version": fassung,
        "license": lizenz,
        "resolved": "https://registry.npmjs.org/beispiel.tgz",
        "integrity": "sha512-" + "A" * 86 + "==",
        **mehr,
    }


LOCK = {
    "packages": {
        "": {"name": "oberflaeche"},
        "node_modules/@kern-ux/native": _npm("2.10.1", "EUPL-1.2"),
        "node_modules/react": _npm("19.3.1", "MIT"),
        "node_modules/vite": _npm("8.0.0", "MIT", dev=True),
        "node_modules/@types/react": _npm("19.0.0", "MIT", devOptional=True),
        "node_modules/jsdom": _npm("30.0.0", "MIT", peer=True, optional=True),
    }
}


def _erzeuge(
    ordner: Path,
    image: str,
    *,
    syft: tuple[str, ...],
    lizenzen: str,
    zusatz: Any,
    digest: str = "",
) -> tuple[int, dict[str, Any] | None]:
    option = "--nativ" if image == "backend" else "--lock"
    (ordner / "syft.json").write_text(json.dumps(_syft(*syft)), encoding="utf-8")
    (ordner / "lizenzen").write_text(lizenzen, encoding="utf-8")
    (ordner / "zusatz.json").write_text(json.dumps(zusatz), encoding="utf-8")
    ziel = ordner / "ziel.json"
    code = stueckliste.main(
        [
            image,
            *("--syft", str(ordner / "syft.json"), "--lizenzen", str(ordner / "lizenzen")),
            *(option, str(ordner / "zusatz.json"), "--name", f"ghcr.io/beispiel/fm-{image}"),
            *("--fassung", "v0.2.0rc1", "--digest", digest, "--ziel", str(ziel)),
        ]
    )
    return code, json.loads(ziel.read_text(encoding="utf-8")) if ziel.exists() else None


def _haengt_an(liste: dict[str, Any], traeger: str) -> set[str]:
    refs = {d["ref"]: d["dependsOn"] for d in liste["dependencies"]}
    namen = {b["bom-ref"]: b["name"] for b in liste["components"]}
    return {namen[ref] for ref in refs[traeger]}


def test_backend_vollstaendig(tmp_path: Path) -> None:
    code, liste = _erzeuge(
        tmp_path,
        "backend",
        syft=SYFT_BACKEND,
        lizenzen=LIZENZEN_BACKEND,
        zusatz=NATIV,
        digest=DIGEST,
    )
    assert code == 0
    assert liste is not None
    image = liste["metadata"]["component"]
    assert (image["name"], image["version"]) == ("ghcr.io/beispiel/fm-backend", "v0.2.0rc1")
    assert image["hashes"] == [{"alg": "SHA-256", "content": "ab" * 32}]
    assert image["purl"].startswith("pkg:oci/fm-backend@sha256%3Aabab")
    assert _haengt_an(liste, SYFT_BACKEND[0]) == {"pyo3", "o"}
    assert _haengt_an(liste, "image") == {"pg_dump", "pg_restore", "libpq"}


def test_ohne_digest_nennt_die_stueckliste_keinen(tmp_path: Path) -> None:
    _, liste = _erzeuge(
        tmp_path, "backend", syft=SYFT_BACKEND, lizenzen=LIZENZEN_BACKEND, zusatz=NATIV
    )
    assert liste is not None
    assert not {"purl", "hashes"} & set(liste["metadata"]["component"])


@pytest.mark.parametrize(
    ("syft", "lizenzen", "zusatz", "meldung"),
    [
        (SYFT_BACKEND, LIZENZEN_BACKEND + _titel("neu 1.0 (MIT)"), NATIV, "pkg:pypi/neu@1.0"),
        (SYFT_BACKEND, LIZENZEN_BACKEND, NATIV[1:], "pkg:cargo/pyo3@0.30.1"),
        (SYFT_BACKEND, LIZENZEN_BACKEND, [NATIV[0], *NATIV[2:]], "(Text da): openssl@4.1.1"),
        (
            SYFT_BACKEND,
            LIZENZEN_BACKEND.replace("OpenSSL 4.1.1", "OpenSSL 4.1.0"),
            NATIV,
            "fehlt der Text zu: openssl@4.1.1",
        ),
        (
            SYFT_BACKEND,
            LIZENZEN_BACKEND.replace("PostgreSQL 18.7: libpq", "PostgreSQL 18: libpq"),
            NATIV,
            "pkg:generic/libpq@18",
        ),
        (
            SYFT_BACKEND,
            LIZENZEN_BACKEND.replace("PostgreSQL 18.7: libpq", "libpq"),
            NATIV,
            "nennt die libpq von pg_dump nicht",
        ),
        (SYFT_BACKEND, LIZENZEN_BACKEND, NATIV[:-1], "pkg:generic/libpq"),
        (SYFT_BACKEND[:-1], LIZENZEN_BACKEND, NATIV, "pkg:deb/debian/libpq5"),
        (SYFT_BACKEND[1:], LIZENZEN_BACKEND, NATIV, "pydantic-core enthält native Bibliotheken"),
        (SYFT_BACKEND, "", NATIV, "nennt keine Python-Pakete"),
        ((*SYFT_BACKEND, SYFT_BACKEND[0]), LIZENZEN_BACKEND, NATIV, "kommen mehrfach vor"),
    ],
)
def test_luecke_im_backend_bricht_ab(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    syft: tuple[str, ...],
    lizenzen: str,
    zusatz: Any,
    meldung: str,
) -> None:
    code, liste = _erzeuge(tmp_path, "backend", syft=syft, lizenzen=lizenzen, zusatz=zusatz)
    assert code == 1
    assert liste is None
    assert meldung in capsys.readouterr().err


def test_frontend_vollstaendig(tmp_path: Path) -> None:
    code, liste = _erzeuge(
        tmp_path, "frontend", syft=SYFT_FRONTEND, lizenzen=LIZENZEN_FRONTEND, zusatz=LOCK
    )
    assert code == 0
    assert liste is not None
    # Nur, was im Bundle landet: keine Entwicklungspakete, keine optionalen Peers.
    npm = {b["purl"] for b in liste["components"] if b.get("purl", "").startswith("pkg:npm/")}
    assert npm == {"pkg:npm/%40kern-ux/native@2.10.1", "pkg:npm/react@19.3.1"}
    assert _haengt_an(liste, "npm-@kern-ux/native@2.10.1") == {"Fira Sans"}


@pytest.mark.parametrize(
    ("syft", "lizenzen", "meldung"),
    [
        (SYFT_FRONTEND, LIZENZEN_FRONTEND + _titel("neu 1.0 (MIT)"), "verschieden: neu 1.0"),
        (SYFT_FRONTEND, _titel("react 19.3.1 (MIT)"), "verschieden: @kern-ux/native 2.10.1"),
        (SYFT_FRONTEND, "", "nennt keine npm-Pakete"),
        (SYFT_FRONTEND[1:], LIZENZEN_FRONTEND, "pkg:apk/alpine/musl"),
        (SYFT_FRONTEND[:-1], LIZENZEN_FRONTEND, "fehlt nginx"),
    ],
)
def test_luecke_in_der_oberflaeche_bricht_ab(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    syft: tuple[str, ...],
    lizenzen: str,
    meldung: str,
) -> None:
    code, liste = _erzeuge(tmp_path, "frontend", syft=syft, lizenzen=lizenzen, zusatz=LOCK)
    assert code == 1
    assert liste is None
    assert meldung in capsys.readouterr().err
