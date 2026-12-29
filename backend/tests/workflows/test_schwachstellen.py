# SPDX-License-Identifier: AGPL-3.0-or-later
"""Prüfung auf bekannte Schwachstellen vor und nach dem Release (Fachkonzept Kap. 11.2).

Statisch: Einbau in ``veroeffentlichen.yml``, Zeitplan und Rechte in ``schwachstellen.yml``.
``schwachstellen.py`` läuft mit festen Beispielausgaben von Grype, die Skripte mit Attrappen für
``grype``, ``docker``, ``gh`` und ``curl``. Ohne Netz; die echten Images prüft erst der
Probelauf.
"""

from __future__ import annotations

import hashlib
import importlib.util
import json
import re
import stat
import subprocess
import sys
import tarfile
from datetime import date
from pathlib import Path
from typing import Any, cast

import pytest
import yaml

REPO = Path(__file__).resolve().parents[3]
WORKFLOWS = REPO / ".github" / "workflows"
SKRIPTE = REPO / ".github" / "skripte"
SKRIPT = SKRIPTE / "schwachstellen.sh"
AUSNAHMEN = SKRIPTE / "schwachstellen-ausnahmen.toml"
SYSTEMPFAD = "/usr/local/bin:/usr/bin:/bin"
HEUTE = date(2026, 12, 29)
DIGEST = "@sha256:" + "ab" * 32
FEST, NEU = "sha256:" + "ab" * 32, "sha256:" + "cd" * 32
TITEL = "Sicherheit: bekannte Schwachstellen"
SCHRITT = "Auf bekannte Schwachstellen prüfen"


def _modul() -> Any:
    name = "schwachstellen"
    spec = importlib.util.spec_from_file_location(name, SKRIPTE / f"{name}.py")
    assert spec is not None
    assert spec.loader is not None
    modul = importlib.util.module_from_spec(spec)
    sys.modules[name] = modul  # dataclasses mit slots sucht das Modul dort
    spec.loader.exec_module(modul)
    return modul


schwachstellen = _modul()


# --- Workflows ---------------------------------------------------------------------------------


def _workflow(name: str) -> dict[Any, Any]:
    return cast(dict[Any, Any], yaml.safe_load((WORKFLOWS / name).read_text(encoding="utf-8")))


def _schritte(workflow: dict[Any, Any], job: str) -> list[dict[str, Any]]:
    return cast(list[dict[str, Any]], workflow["jobs"][job]["steps"])


def test_vor_dem_tag_und_im_probelauf_dieselbe_pruefung() -> None:
    workflow = _workflow("veroeffentlichen.yml")
    aufruf = '.github/skripte/schwachstellen.sh vor-release "$BACKEND:$TAG" "$FRONTEND:$TAG"'
    for job in ("probelauf", "veroeffentlichen"):
        schritte = {s["name"]: s for s in _schritte(workflow, job)}
        assert schritte[SCHRITT]["run"] == aufruf
        assert not {"if", "continue-on-error"} & set(schritte[SCHRITT])
        namen = list(schritte)
        assert namen.index("Images bauen und prüfen") < namen.index(SCHRITT)
        if job == "veroeffentlichen":
            assert namen.index(SCHRITT) < namen.index("Tag setzen")


def test_zeitplan_nicht_zur_vollen_stunde() -> None:
    # PyYAML liest den Schlüssel „on“ als True.
    ausloeser = _workflow("schwachstellen.yml")[True]
    assert set(ausloeser) == {"schedule", "workflow_dispatch"}
    [plan] = ausloeser["schedule"]
    minute, stunde, tag, monat, wochentag = plan["cron"].split()
    assert minute.isdigit()
    assert int(minute) not in {0, 30}
    assert stunde.isdigit()
    assert (tag, monat) == ("*", "*")
    assert wochentag.isdigit()


def test_schreiben_nur_auf_issues_und_nur_im_letzten_job() -> None:
    workflow = _workflow("schwachstellen.yml")
    assert workflow["permissions"] == {}
    jobs = workflow["jobs"]
    assert {name: job["permissions"] for name, job in jobs.items()} == {
        "pruefen": {"contents": "read"},
        "issue": {"contents": "read", "issues": "write"},
    }
    # Ohne vollständige Prüfung bleibt das Issue, wie es ist.
    assert jobs["issue"]["needs"] == "pruefen"
    assert jobs["issue"]["if"] == "github.ref == 'refs/heads/main'"
    assert workflow["concurrency"] == {"group": "schwachstellen", "cancel-in-progress": False}


def test_pruefung_ohne_token() -> None:
    for name, job in (
        ("veroeffentlichen.yml", "probelauf"),
        ("veroeffentlichen.yml", "veroeffentlichen"),
        ("schwachstellen.yml", "pruefen"),
    ):
        schritt = next(s for s in _schritte(_workflow(name), job) if s["name"] == SCHRITT)
        assert "secrets." not in json.dumps(schritt)
    skript = SKRIPT.read_text(encoding="utf-8")
    assert 'env -i HOME="$arbeit"' in skript
    assert "docker.sock" not in skript


def test_grype_nur_mit_fester_pruefsumme() -> None:
    skript = SKRIPT.read_text(encoding="utf-8")
    assert re.search(r"^GRYPE_FASSUNG=\d+\.\d+\.\d+$", skript, re.M)
    assert re.search(r"^GRYPE_SHA256=[0-9a-f]{64}$", skript, re.M)
    assert skript.index("sha256sum --check") < skript.index("tar -xzf")


def test_actions_auf_commits_festgeschrieben() -> None:
    for job in ("pruefen", "issue"):
        for schritt in _schritte(_workflow("schwachstellen.yml"), job):
            if uses := schritt.get("uses"):
                assert re.fullmatch(r"[\w.-]+/[\w.-]+@[0-9a-f]{40}", uses), uses


@pytest.mark.parametrize("argumente", [(), ("vor-release", "nur-eins"), ("anders", "a", "b")])
def test_falscher_aufruf_laedt_nichts(argumente: tuple[str, ...]) -> None:
    lauf = subprocess.run(  # noqa: S603 - Skript aus diesem Repository, feste Argumente
        ["/bin/sh", str(SKRIPT), *argumente],
        capture_output=True,
        text=True,
        env={"PATH": "/nirgends"},
        check=False,
        timeout=30,
    )
    assert lauf.returncode == 2
    assert "Aufruf: schwachstellen.sh" in lauf.stderr


# --- Images ------------------------------------------------------------------------------------


def test_fremde_images_wie_in_der_compose_datei() -> None:
    text = (REPO / "docker-compose.yml").read_text(encoding="utf-8")
    dienste = yaml.safe_load(text)["services"].values()
    erwartet = {d["image"] for d in dienste if not d["image"].startswith("${FINANZMANAGER_")}
    images = schwachstellen.fremde_images(text)
    assert {image for _, image in images} == erwartet
    namen = {re.split("[/:]", name)[0] for name, _ in images}
    assert namen == {"postgres", "gotenberg", "caddy"}


@pytest.mark.parametrize(
    ("image", "meldung"),
    [
        ("postgres:18.7", "ohne festen Digest: postgres:18.7"),
        ("${ANDERES_BILD:-x:1}", "ohne festen Digest"),
        (f"postgres:18.7{DIGEST} # Kommentar", "ohne festen Digest"),
        # Ohne Tag gibt es nichts, womit sich der Digest vergleichen ließe.
        (f"postgres{DIGEST}", "Image ohne Tag: postgres@"),
        (f"registry.example:5000/postgres{DIGEST}", "Image ohne Tag: registry.example:5000/"),
        ("${FINANZMANAGER_BACKEND_BILD:-finanzmanager-backend:lokal}", "keine fremden Images"),
    ],
)
def test_image_ohne_digest_bricht_ab(image: str, meldung: str) -> None:
    with pytest.raises(schwachstellen.PruefungError, match=re.escape(meldung)):
        schwachstellen.fremde_images(f"services:\n  db:\n    image: {image}\n")


def test_images_des_releases(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    compose, env = tmp_path / "docker-compose.yml", tmp_path / "bilder.env"
    compose.write_text(f"services:\n  db:\n    image: postgres:18.7{DIGEST}\n", encoding="utf-8")
    env.write_text(
        "# Kommentar\nFINANZMANAGER_VERSION=v0.2.0\n"
        f"FINANZMANAGER_BACKEND_BILD=ghcr.io/beispiel/finanzmanager-backend{DIGEST}\n"
        f"FINANZMANAGER_FRONTEND_BILD=ghcr.io/beispiel/finanzmanager-frontend{DIGEST}\n",
        encoding="utf-8",
    )
    aufruf = ["bilder", "--compose", str(compose), "--env", str(env)]
    assert schwachstellen.main(aufruf) == 0
    assert capsys.readouterr().out.splitlines() == [
        f"eigen\trelease\tBackend\tghcr.io/beispiel/finanzmanager-backend{DIGEST}",
        f"eigen\trelease\tOberfläche\tghcr.io/beispiel/finanzmanager-frontend{DIGEST}",
        f"fremd\trelease\tpostgres:18.7\tpostgres:18.7{DIGEST}",
    ]
    env.write_text("FINANZMANAGER_BACKEND_BILD=finanzmanager-backend:lokal\n", encoding="utf-8")
    assert schwachstellen.main(aufruf) == 2
    assert "FINANZMANAGER_BACKEND_BILD nicht mit festem Digest" in capsys.readouterr().err


def test_fremde_images_von_release_und_main(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Gemeinsame Images stehen einmal da; verschiedene sind an der Bezeichnung zu erkennen."""
    release, main = tmp_path / "release.yml", tmp_path / "main.yml"
    caddy = f"  https:\n    image: caddy:2{DIGEST}\n"
    release.write_text(f"{caddy}  db:\n    image: postgres:18@{FEST}\n", encoding="utf-8")
    main.write_text(f"{caddy}  db:\n    image: postgres:18@{NEU}\n", encoding="utf-8")
    assert schwachstellen.main(["bilder", "--compose", str(release), "--main", str(main)]) == 0
    assert capsys.readouterr().out.splitlines() == [
        f"fremd\trelease+main\tcaddy:2\tcaddy:2{DIGEST}",
        f"fremd\trelease\tpostgres:18 (Release)\tpostgres:18@{FEST}",
        f"fremd\tmain\tpostgres:18 (main)\tpostgres:18@{NEU}",
    ]


def test_ueberall_dasselbe_image() -> None:
    """Die Service-Container der CI nehmen PostgreSQL und Gotenberg aus docker-compose.yml."""
    compose = (REPO / "docker-compose.yml").read_text(encoding="utf-8")
    fremde = {image for _, image in schwachstellen.fremde_images(compose)}
    jobs = _workflow("ci.yml")["jobs"].values()
    images = [d["image"] for job in jobs for d in job.get("services", {}).values()]
    assert {re.split("[/:]", image)[0] for image in images} == {"postgres", "gotenberg"}
    assert set(images) <= fremde


# --- Auswertung --------------------------------------------------------------------------------


def treffer(
    paket: str = "openssl",
    kennung: str = "CVE-2026-0001",
    stufe: str = "High",
    *,
    korrektur: tuple[str, ...] | None = ("3.5.9",),
    zustand: str | None = None,
    cve: str | None = None,
) -> dict[str, Any]:
    """Ein Eintrag aus ``matches``, wie Grype ihn mit ``--output json`` schreibt."""
    zustand = zustand or ("not-fixed" if korrektur is None else "fixed")
    return {
        "vulnerability": {
            "id": kennung,
            "dataSource": f"https://example.org/{kennung}",
            "namespace": "debian:distro:debian:13",
            "severity": stufe,
            "fix": {"versions": list(korrektur or ()), "state": zustand},
            "advisories": [],
        },
        "relatedVulnerabilities": [{"id": cve, "severity": stufe}] if cve else [],
        "matchDetails": [],
        "artifact": {
            "name": paket,
            "version": "3.5.1",
            "type": "deb",
            "purl": f"pkg:deb/debian/{paket}@3.5.1",
        },
    }


Bestandteil = tuple[str, str, list[dict[str, Any]]] | tuple[str, str, list[dict[str, Any]], str]
"""Bereich, Ort, Einträge; bei fremden Images dazu der Digest, den die Registry nennt."""


def _berichte(tmp_path: Path, *bestandteile: Bestandteil, pakete: int = 3) -> Path:
    ordner = tmp_path / "berichte"
    ordner.mkdir()
    zeilen: list[str] = []
    for nummer, (bereich, ort, eintraege, *aktuell) in enumerate(bestandteile, start=1):
        (ordner / f"{nummer}.json").write_text(json.dumps({"matches": eintraege}), encoding="utf-8")
        bausteine: list[dict[str, str]] = [{"type": "file", "name": "/etc/passwd"}]
        bausteine += [{"type": "library", "purl": f"pkg:deb/debian/p{i}@1"} for i in range(pakete)]
        (ordner / f"{nummer}.pakete.json").write_text(
            json.dumps({"bomFormat": "CycloneDX", "components": bausteine}), encoding="utf-8"
        )
        digests = f"\t{FEST}\t{aktuell[0]}" if aktuell else ""
        zeilen.append(f"{bereich}\t{ort}\t{nummer}{digests}\n")
    (ordner / "liste.tsv").write_text("".join(zeilen), encoding="utf-8")
    return ordner


class Auswertung:
    """Lauf von ``schwachstellen.py`` mit den Dateien, die der Workflow bereitstellt."""

    def __init__(
        self,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
        modus: str,
        *bestandteile: Bestandteil,
        ausnahmen: str = "",
        pakete: int = 3,
    ) -> None:
        zusammenfassung, ausgabe = tmp_path / "zusammenfassung.md", tmp_path / "ausgabe"
        datei = tmp_path / "ausnahmen.toml"
        datei.write_text(ausnahmen, encoding="utf-8")
        monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(zusammenfassung))
        monkeypatch.setenv("GITHUB_OUTPUT", str(ausgabe))
        berichte = _berichte(tmp_path, *bestandteile, pakete=pakete)
        self.code = schwachstellen.main(
            [modus, "--berichte", str(berichte), "--ausnahmen", str(datei)], heute=HEUTE
        )
        self.zusammenfassung = (
            zusammenfassung.read_text(encoding="utf-8") if zusammenfassung.exists() else ""
        )
        self.ausgabe = ausgabe.read_text(encoding="utf-8") if ausgabe.exists() else ""

    @property
    def issue(self) -> str:
        """Ausgabe „text“, so gelesen wie von GitHub."""
        gefunden = re.search(r"^text<<(ENDE-[0-9a-f]{32})\n(.*)\n\1\n$", self.ausgabe, re.M | re.S)
        assert gefunden is not None
        return gefunden[2]


AUSNAHME = '[[ausnahme]]\nkennung = "{}"\nbegruendung = "Betrifft uns nicht."\nablaufdatum = {}\n'


@pytest.mark.parametrize(
    ("eintrag", "code"),
    [
        (treffer(stufe="Critical"), 1),
        (treffer(stufe="High"), 1),
        # „fixed“ ohne genannte Fassung ist trotzdem behebbar.
        (treffer(korrektur=()), 1),
        (treffer(stufe="Critical", korrektur=None), 0),
        (treffer(korrektur=None, zustand="wont-fix"), 0),
        (treffer(korrektur=None, zustand="unknown"), 0),
        (treffer(stufe="Medium"), 0),
        (treffer(stufe="Low"), 0),
        (treffer(stufe="Negligible"), 0),
        (treffer(stufe="Unknown"), 0),
    ],
)
def test_nur_schwere_und_behebbare_funde_verhindern_das_release(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, eintrag: dict[str, Any], code: int
) -> None:
    lauf = Auswertung(tmp_path, monkeypatch, "vor-release", ("release", "Backend", [eintrag]))
    assert lauf.code == code
    # In der Tabelle steht jeder Fund, auch der, der das Release nicht verhindert.
    assert "| `openssl` | `3.5.1` | `CVE-2026-0001` | " in lauf.zusammenfassung


@pytest.mark.parametrize(
    ("eintrag", "aktuell", "code"),
    [
        (treffer(stufe="Critical"), NEU, 1),
        (treffer(stufe="High"), NEU, 1),
        # Kein neuer Bau: Wir können nichts einspielen.
        (treffer(stufe="Critical"), FEST, 0),
        # Neuer Bau, aber nichts Schweres und Behebbares: kein Zwang zum Aktualisieren.
        (treffer(stufe="Critical", korrektur=None), NEU, 0),
        (treffer(stufe="Medium"), NEU, 0),
    ],
)
def test_fremdes_image_verhindert_das_release_nur_mit_neuem_bau(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    eintrag: dict[str, Any],
    aktuell: str,
    code: int,
) -> None:
    lauf = Auswertung(
        tmp_path, monkeypatch, "vor-release", ("release", "postgres:18.7", [eintrag], aktuell)
    )
    assert lauf.code == code
    assert "| `openssl` | `3.5.1` | `CVE-2026-0001` | " in lauf.zusammenfassung
    meldung = (
        "postgres:18.7: Ein neuer Bau ist verfügbar; der Digest in docker-compose.yml muss "
        f"aktualisiert werden, auf {NEU}."
    )
    assert (meldung in capsys.readouterr().err) == (code == 1)
    assert (meldung in lauf.zusammenfassung) == (code == 1)


def test_derselbe_fund_in_eigenem_und_fremdem_image(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Entschieden wird je Image: Verhindert ihn nur das eigene, bleibt der fremde „übrig“."""
    lauf = Auswertung(
        tmp_path,
        monkeypatch,
        "vor-release",
        ("release", "caddy:2", [treffer()], FEST),
        ("release", "Oberfläche", [treffer()]),
    )
    assert lauf.code == 1
    verhindert, uebrig = lauf.zusammenfassung.split("### Übrige Funde")
    assert "| hoch | `3.5.9` | Oberfläche |" in verhindert
    assert "| hoch | `3.5.9` | caddy:2 |" in uebrig


@pytest.mark.parametrize("aktuell", ["", "sha256:ab", "Fehler"])
def test_ohne_digest_des_tags_nie_gruen(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    aktuell: str,
) -> None:
    lauf = Auswertung(tmp_path, monkeypatch, "woechentlich", ("release", "caddy:2", [], aktuell))
    assert lauf.code == 2
    assert lauf.ausgabe == ""
    assert "caddy:2: Der Digest des Tags ist unbekannt" in capsys.readouterr().err


def test_ohne_funde_gruen(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    lauf = Auswertung(tmp_path, monkeypatch, "vor-release", ("release", "Backend", []))
    assert lauf.code == 0
    assert (
        "- Backend: 3 Pakete, 0 Funde „hoch“ oder „kritisch“ mit korrigierter"
        in lauf.zusammenfassung
    )


def test_zusammenfassung(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    lauf = Auswertung(
        tmp_path,
        monkeypatch,
        "vor-release",
        (
            "release",
            "Backend",
            [treffer("zlib", "CVE-2026-0003", "Medium", korrektur=None), treffer(), treffer()],
        ),
        (
            "release",
            "postgres:18.7",
            [treffer(), treffer("perl", "CVE-2026-0002", "Critical")],
            NEU,
        ),
        ("release", "caddy:2", [treffer("musl", "CVE-2026-0004", "Critical")], FEST),
    )
    assert lauf.code == 1
    kopf = "| Paket | Fassung | Kennung | Stufe | Korrigierte Fassung | Gefunden in |"
    assert lauf.zusammenfassung.count(kopf) == 2
    # Erst, was das Release verhindert; darin die schwersten zuerst. Derselbe Fund in zwei Images
    # ist eine Zeile.
    zeilen = [z for z in lauf.zusammenfassung.splitlines() if z.startswith("| `")]
    assert zeilen == [
        "| `perl` | `3.5.1` | `CVE-2026-0002` | kritisch | `3.5.9` | postgres:18.7 |",
        "| `openssl` | `3.5.1` | `CVE-2026-0001` | hoch | `3.5.9` | Backend, postgres:18.7 |",
        "| `musl` | `3.5.1` | `CVE-2026-0004` | kritisch | `3.5.9` | caddy:2 |",
        "| `zlib` | `3.5.1` | `CVE-2026-0003` | mittel | keine | Backend |",
    ]
    ausgabe, fehler = capsys.readouterr()
    fund = "„hoch“ oder „kritisch“ mit korrigierter Fassung"
    assert ausgabe.splitlines() == [
        f"Backend: 3 Pakete, 1 Fund {fund}; verhindert das Release",
        f"postgres:18.7: 3 Pakete, 2 Funde {fund}, neuer Bau verfügbar; verhindert das Release",
        f"caddy:2: 3 Pakete, 1 Fund {fund}, kein neuer Bau; verhindert nichts",
    ]
    assert "openssl 3.5.1: CVE-2026-0001 (hoch), korrigiert: 3.5.9; in Backend" in fehler
    assert "postgres:18.7: Ein neuer Bau ist verfügbar" in fehler
    assert "zlib" not in fehler
    assert "caddy" not in fehler


def test_log_nennt_nur_die_ersten_funde(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    eintraege = [treffer("chromium", f"CVE-2026-{i}") for i in range(1000, 1060)]
    lauf = Auswertung(tmp_path, monkeypatch, "vor-release", ("release", "Backend", eintraege))
    assert lauf.code == 1
    fehler = capsys.readouterr().err
    assert fehler.count("chromium") == 50
    assert "und 10 weitere; alle stehen in der Zusammenfassung des Laufs." in fehler
    assert lauf.zusammenfassung.count("`chromium`") == 60


# --- Ausnahmen ---------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("ablauf", "code"), [("2026-12-28", 1), ("2026-12-29", 0), ("2026-12-30", 0)]
)
def test_ausnahme_gilt_bis_einschliesslich_ablaufdatum(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, ablauf: str, code: int
) -> None:
    lauf = Auswertung(
        tmp_path,
        monkeypatch,
        "vor-release",
        ("release", "Backend", [treffer()]),
        ausnahmen=AUSNAHME.format("CVE-2026-0001", ablauf),
    )
    assert lauf.code == code
    assert ("### Ausgenommen" in lauf.zusammenfassung) == (code == 0)
    assert ("`Betrifft uns nicht.`" in lauf.zusammenfassung) == (code == 0)
    assert ("Abgelaufene Ausnahmen" in lauf.zusammenfassung) == (code == 1)


def test_ausnahme_gilt_auch_fuer_die_andere_kennung(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Grype nennt Python-Pakete mit GHSA; die CVE dazu steht als verwandte Kennung dabei."""
    fund = treffer("lxml", "GHSA-aaaa-bbbb-cccc", cve="CVE-2026-0009")
    anderer = treffer("perl", "CVE-2026-0002")
    lauf = Auswertung(
        tmp_path,
        monkeypatch,
        "vor-release",
        ("release", "Backend", [fund, anderer]),
        ausnahmen=AUSNAHME.format("cve-2026-0009", "2027-01-31"),
    )
    assert lauf.code == 1
    offen, ausgenommen = lauf.zusammenfassung.split("### Ausgenommen")
    assert "lxml" not in offen
    assert "perl" in offen
    assert "| `lxml` | `3.5.1` | `GHSA-aaaa-bbbb-cccc` | hoch |" in ausgenommen
    assert "31.01.2027" in ausgenommen


def test_ausnahme_wirkt_nur_auf_verhindernde_funde(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    lauf = Auswertung(
        tmp_path,
        monkeypatch,
        "vor-release",
        ("release", "Backend", [treffer("perl", stufe="Medium"), treffer()]),
        ("release", "caddy:2", [treffer("musl")], FEST),
        ("release", "postgres:18.7", [treffer("zlib")], NEU),
        ausnahmen=AUSNAHME.format("CVE-2026-0001", "2027-01-31"),
    )
    assert lauf.code == 0
    uebrig, ausgenommen = lauf.zusammenfassung.split("### Ausgenommen")
    for paket, wirkt in (("openssl", True), ("zlib", True), ("perl", False), ("musl", False)):
        assert (f"| `{paket}` |" in ausgenommen) == wirkt, paket
        assert (f"| `{paket}` |" in uebrig) != wirkt, paket


def test_liste_der_ausnahmen_ist_gueltig() -> None:
    """Die Datei im Repository; auch das Beispiel in ihrem Kopf ist gültig."""
    inhalt = AUSNAHMEN.read_text(encoding="utf-8")
    schwachstellen.lies_ausnahmen(inhalt)
    beispiel = "\n".join(
        re.sub(r"^#   ", "", z) for z in inhalt.splitlines() if re.match(r"#   (\[\[|\w+ = )", z)
    )
    beispiel = re.sub(r'(?m)^((?:\w+ = )(?:"[^"]*"|[\d-]+)).*$', r"\1", beispiel)
    [ausnahme] = schwachstellen.lies_ausnahmen(beispiel)
    assert ausnahme.ablaufdatum == date(2027, 1, 31)


@pytest.mark.parametrize(
    ("inhalt", "meldung"),
    [
        ('[[ausnahme]]\nkennung = "CVE-1"\n', "genau kennung, begruendung und ablaufdatum"),
        (AUSNAHME.format("CVE-1", '"2027-01-31"'), "ablaufdatum ist kein Datum"),
        (AUSNAHME.format("CVE-1", "2027-01-31T00:00:00"), "ablaufdatum ist kein Datum"),
        (AUSNAHME.format(" ", "2027-01-31"), "Die Kennung fehlt"),
        (
            AUSNAHME.format("CVE-1", "2027-01-31").replace("Betrifft uns nicht.", ""),
            "Die Begründung fehlt",
        ),
        (AUSNAHME.format("CVE-1", "2027-01-31") * 2, "steht doppelt da"),
        ('[ausnahmen]\nkennung = "CVE-1"\n', "nur Einträge"),
        ("[[ausnahme]", "Ausnahmen: "),
    ],
)
def test_fehlerhafte_ausnahme_bricht_ab(inhalt: str, meldung: str) -> None:
    with pytest.raises(schwachstellen.PruefungError, match=re.escape(meldung)):
        schwachstellen.lies_ausnahmen(inhalt)


# --- Unvollständige Prüfung --------------------------------------------------------------------


def test_ohne_erkannte_pakete_nie_gruen(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    lauf = Auswertung(tmp_path, monkeypatch, "woechentlich", ("main", "uv.lock", []), pakete=0)
    assert lauf.code == 2
    # Ohne Ausgabe bleibt das Issue, wie es ist.
    assert lauf.ausgabe == ""
    assert "uv.lock: Grype hat keine Pakete erkannt" in capsys.readouterr().err


@pytest.mark.parametrize(
    ("bericht", "meldung"),
    [
        ({}, "nicht lesbar"),
        ({"matches": [{"vulnerability": {"id": "CVE-1"}}]}, "nicht lesbar"),
        ({"matches": [treffer(stufe="Apokalyptisch")]}, "unbekannte Stufe Apokalyptisch"),
    ],
)
def test_unbekanntes_format_bricht_ab(bericht: dict[str, Any], meldung: str) -> None:
    with pytest.raises(schwachstellen.PruefungError, match=meldung):
        schwachstellen.lies_bericht(bericht, "Backend")


# --- Issue -------------------------------------------------------------------------------------


def test_text_des_issues(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    lauf = Auswertung(
        tmp_path,
        monkeypatch,
        "woechentlich",
        (
            "release",
            "Backend",
            [treffer("lxml"), treffer("perl", stufe="Medium"), treffer("curl", korrektur=None)],
        ),
        ("release+main", "caddy:2", [treffer("musl"), treffer("go", korrektur=None)], FEST),
        ("release", "postgres:18 (Release)", [treffer("zlib"), treffer(korrektur=None)], NEU),
        ("main", "postgres:18 (main)", [], FEST),
        ("main", "uv.lock", [treffer("lxml"), treffer("@bei/spiel|x", stufe="Critical")]),
    )
    # Die wöchentliche Prüfung wird durch Funde nicht rot.
    assert lauf.code == 0
    assert lauf.ausgabe.startswith("funde=ja\n")
    kopf = "| Paket | Fassung | Kennung | Stufe | Korrigierte Fassung |\n|---|---|---|---|---|\n"
    assert lauf.issue == (
        "Das würde heute ein Release verhindern, "
        "Stand der wöchentlichen Prüfung vom 29.12.2026.\n\n"
        "### Release\n\n"
        "- postgres:18 (Release): Ein neuer Bau ist verfügbar; der Digest in docker-compose.yml "
        f"muss aktualisiert werden, auf {NEU}. Das festgeschriebene Image hat 1 Fund „hoch“ oder "
        "„kritisch“ mit korrigierter Fassung.\n\n"
        f"{kopf}| `lxml` | `3.5.1` | `CVE-2026-0001` | hoch | `3.5.9` |\n\n"
        "Ein veröffentlichtes Release ändert sich nicht; das behebt die nächste Fassung.\n\n"
        "### main\n\n"
        f"{kopf}| `@bei/spiel\\|x` | `3.5.1` | `CVE-2026-0001` | kritisch | `3.5.9` |\n"
        "| `lxml` | `3.5.1` | `CVE-2026-0001` | hoch | `3.5.9` |\n\n"
        "### Übrige Funde in fremden Images\n\n"
        "Sie verhindern kein Release.\n\n"
        "- caddy:2: 2 Funde „hoch“ oder „kritisch“\n"
        "- postgres:18 (Release): 1 Fund „hoch“ oder „kritisch“\n"
        "- postgres:18 (main): 0 Funde „hoch“ oder „kritisch“\n"
    )
    assert "perl" in lauf.zusammenfassung


def test_kein_issue_wenn_nichts_ein_release_verhindert(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    lauf = Auswertung(
        tmp_path,
        monkeypatch,
        "woechentlich",
        ("release", "Backend", [treffer(stufe="Medium"), treffer("lxml", "CVE-2026-0009")]),
        ("main", "uv.lock", [treffer(stufe="Critical", korrektur=None)]),
        ("release+main", "caddy:2", [treffer(stufe="Critical")], FEST),
        ausnahmen=AUSNAHME.format("CVE-2026-0009", "2027-01-31"),
    )
    assert lauf.code == 0
    assert lauf.ausgabe.startswith("funde=nein\n")
    assert lauf.issue == ""


def _issue(*eintraege: dict[str, Any]) -> str:
    """Dieselben Funde im Release und auf main, also zwei Tabellen."""
    funde = tuple(schwachstellen.lies_bericht({"matches": list(eintraege)}, "Backend"))
    bereiche = frozenset({"release", "main"})
    teil = schwachstellen.Bestandteil(bereiche, "Backend", 3, funde)
    return cast(str, schwachstellen.issue_text(schwachstellen.bewerte([teil], [], HEUTE), HEUTE))


def test_viele_kennungen_eines_pakets_verdraengen_kein_anderes_aus_dem_issue() -> None:
    text = _issue(*(treffer("chromium", f"CVE-2026-{i}") for i in range(1000, 2000)), treffer())
    assert "| `CVE-2026-1000`, `CVE-2026-1001`, `CVE-2026-1002`, `CVE-2026-1003`, " in text
    assert "`CVE-2026-1004` und 995 weitere | hoch |" in text
    assert "| `openssl` |" in text
    assert text.count("\n| `") == 4


def test_issue_bleibt_unter_der_grenze_von_github() -> None:
    text = _issue(*(treffer(f"paket-{i}", f"CVE-2026-{i}") for i in range(3000)))
    assert len(text) < 65_536
    zeilen = text.count("\n| `") // 2
    assert f"Gekürzt: {3000 - zeilen} weitere Zeilen stehen hier nicht." in text


def _attrappe(ordner: Path, name: str, inhalt: str) -> None:
    ordner.mkdir(exist_ok=True)
    datei = ordner / name
    datei.write_text(inhalt, encoding="utf-8")
    datei.chmod(datei.stat().st_mode | stat.S_IXUSR)


GH_ISSUES = """#!/bin/sh
printf '%s\\n' "$*" >> "$PROTOKOLL"
case "$*" in
    *"--method GET"*) printf '%s' "$ATTRAPPE_OFFEN" ;;
esac
"""


def _pflege(tmp_path: Path, funde: str, text: str, offen: str = "") -> tuple[int, list[str]]:
    _attrappe(tmp_path / "bin", "gh", GH_ISSUES)
    protokoll = tmp_path / "protokoll"
    lauf = subprocess.run(  # noqa: S603 - Skript aus diesem Repository, feste Argumente
        ["/bin/sh", str(SKRIPTE / "schwachstellen-issue.sh")],
        capture_output=True,
        text=True,
        env={
            "PATH": f"{tmp_path / 'bin'}:{SYSTEMPFAD}",
            "PROTOKOLL": str(protokoll),
            "GITHUB_REPOSITORY": "Beispiel/Finanzmanager",
            "FUNDE": funde,
            "TEXT": text,
            "ATTRAPPE_OFFEN": offen,
        },
        check=False,
        timeout=30,
    )
    aufrufe = protokoll.read_text(encoding="utf-8").splitlines() if protokoll.exists() else []
    return lauf.returncode, aufrufe


ISSUES = "repos/Beispiel/Finanzmanager/issues"


def test_issue_anlegen(tmp_path: Path) -> None:
    code, (suche, *schreiben) = _pflege(tmp_path, "ja", "Funde")
    assert code == 0
    # Nur ein offenes Issue, das der Workflow selbst angelegt hat, und kein Pull Request.
    assert f"--method GET {ISSUES} -f state=open -f creator=github-actions[bot]" in suche
    assert f'.title == "{TITEL}" and .pull_request == null' in suche
    assert schreiben == [
        f"api --method POST {ISSUES} -f title={TITEL} -f body=Funde --silent",
    ]


def test_offenes_issue_aktualisieren_statt_ein_zweites_anlegen(tmp_path: Path) -> None:
    code, (_, *schreiben) = _pflege(tmp_path, "ja", "Funde", offen="7\n9\n")
    assert code == 0
    assert schreiben == [f"api --method PATCH {ISSUES}/7 -f body=Funde --silent"]


def test_ohne_funde_mit_einem_satz_schliessen(tmp_path: Path) -> None:
    code, (_, kommentar, schliessen) = _pflege(tmp_path, "nein", "", offen="7\n")
    assert code == 0
    assert kommentar.startswith(f"api --method POST {ISSUES}/7/comments ")
    assert kommentar.count(".") == 1
    assert schliessen.startswith(f"api --method PATCH {ISSUES}/7 -f state=closed ")


def test_ohne_funde_und_ohne_issue_geschieht_nichts(tmp_path: Path) -> None:
    code, aufrufe = _pflege(tmp_path, "nein", "")
    assert code == 0
    assert len(aufrufe) == 1


@pytest.mark.parametrize(("funde", "text"), [("", ""), ("ja", "")])
def test_issue_bleibt_ohne_ergebnis_der_pruefung(tmp_path: Path, funde: str, text: str) -> None:
    code, aufrufe = _pflege(tmp_path, funde, text, offen="7\n")
    assert code == 1
    assert aufrufe == []


# --- Ablauf von schwachstellen.sh --------------------------------------------------------------


# Steht statt des Archivs von Grype in der „Lieferung“ von curl.
GRYPE = """#!/bin/sh
case "$1" in db) exit 0 ;; esac
for angabe in "$@"; do
    case "$angabe" in
        json=*) echo '{"matches": []}' > "${angabe#*=}" ;;
        cyclonedx-json=*) echo '{"components": [{"purl": "pkg:deb/a@1"}]}' > "${angabe#*=}" ;;
    esac
done
"""
DOCKER = """#!/bin/sh
printf '%s\\n' "$*" >> "$PROTOKOLL"
case "$1 $2" in
    "save --output") : > "$3" ;;
    "buildx imagetools")
        [ "$4" != "$ATTRAPPE_FEHLT" ] || { echo "ERROR: $4: not found" >&2; exit 1; }
        printf 'sha256:%064d' 0 ;;
esac
"""


def _ablauf(tmp_path: Path, *argumente: str, fehlt: str = "") -> tuple[int, str, str, list[str]]:
    fassung = re.search(r"(?m)^GRYPE_FASSUNG=(.*)$", SKRIPT.read_text(encoding="utf-8"))
    assert fassung is not None
    lieferung = tmp_path / "lieferung"
    _attrappe(lieferung, "grype", GRYPE)
    with tarfile.open(lieferung / f"grype_{fassung[1]}_linux_amd64.tar.gz", "w:gz") as tar:
        tar.add(lieferung / "grype", arcname="grype")
    _attrappe(tmp_path / "bin", "curl", CURL)
    _attrappe(tmp_path / "bin", "docker", DOCKER)
    _attrappe(tmp_path / "bin", "sha256sum", "#!/bin/sh\n")  # Die Attrappe hat eine andere Summe.
    protokoll = tmp_path / "protokoll"
    lauf = subprocess.run(  # noqa: S603 - Skript aus diesem Repository, feste Argumente
        ["/bin/sh", str(SKRIPT), *argumente],
        capture_output=True,
        text=True,
        env={
            "PATH": f"{tmp_path / 'bin'}:{Path(sys.executable).parent}:{SYSTEMPFAD}",
            "PROTOKOLL": str(protokoll),
            "ATTRAPPE_ORDNER": str(lieferung),
            "ATTRAPPE_FEHLT": fehlt,
            "GITHUB_OUTPUT": str(tmp_path / "ausgabe"),
            "GITHUB_STEP_SUMMARY": str(tmp_path / "zusammenfassung.md"),
        },
        check=False,
        timeout=60,
    )
    return lauf.returncode, lauf.stdout, lauf.stderr, protokoll.read_text("utf-8").splitlines()


def _fremde() -> list[str]:
    text = (REPO / "docker-compose.yml").read_text(encoding="utf-8")
    return [name for name, _ in schwachstellen.fremde_images(text)]


def test_digest_nur_bei_fremden_images_abgefragt(tmp_path: Path) -> None:
    code, ausgabe, fehler, docker = _ablauf(tmp_path, "vor-release", "backend:x", "frontend:x")
    assert code == 0, fehler
    abfragen = [z.split()[3] for z in docker if z.startswith("buildx imagetools inspect")]
    assert abfragen == _fremde()
    for name in _fremde():
        assert re.search(rf"(?m)^{re.escape(name)}: .*, neuer Bau verfügbar; ", ausgabe)
    assert re.search(r"(?m)^Backend: 1 Pakete, 0 Funde .* Fassung; verhindert nichts$", ausgabe)


def test_digest_nicht_abfragbar_bricht_ab(tmp_path: Path) -> None:
    letztes = _fremde()[-1]
    code, ausgabe, fehler, _ = _ablauf(tmp_path, "vor-release", "b:x", "f:x", fehlt=letztes)
    assert code == 2
    assert f"Der Digest von {letztes} ließ sich nicht abfragen" in fehler
    assert "verhindert nichts" not in ausgabe


def test_woche_prueft_auch_die_fremden_images_von_main(tmp_path: Path) -> None:
    release = tmp_path / "release"
    (release / "frontend").mkdir(parents=True)
    compose = (REPO / "docker-compose.yml").read_text(encoding="utf-8")
    alt = re.sub(r"(image: postgres:18[^@]*@sha256:)[0-9a-f]{64}", rf"\g<1>{'ab' * 32}", compose)
    (release / "docker-compose.yml").write_text(alt, encoding="utf-8")
    (release / "frontend" / "package-lock.json").write_text("{}", encoding="utf-8")
    (release / "bilder.env").write_text(
        f"FINANZMANAGER_BACKEND_BILD=ghcr.io/beispiel/b{DIGEST}\n"
        f"FINANZMANAGER_FRONTEND_BILD=ghcr.io/beispiel/f{DIGEST}\n",
        encoding="utf-8",
    )
    code, ausgabe, fehler, _ = _ablauf(tmp_path, "woechentlich", str(release))
    assert code == 0, fehler
    namen = [z.split(": ")[0] for z in ausgabe.splitlines() if " Pakete, " in z]
    postgres, *andere = _fremde()
    assert postgres.startswith("postgres:18")
    assert namen == [
        "Backend",
        "Oberfläche",
        *andere,
        f"{postgres} (Release)",
        f"{postgres} (main)",
        "Oberfläche (npm)",
        "backend/uv.lock",
        "frontend/package-lock.json",
    ]
    assert (tmp_path / "ausgabe").read_text(encoding="utf-8").startswith("funde=nein\n")


# --- Release laden -----------------------------------------------------------------------------


GH_RELEASES = """#!/bin/sh
printf '%s\\n' "$ATTRAPPE_TAG"
"""
# Letztes Argument ist die Adresse; --output steht davor.
CURL = """#!/bin/sh
while [ "$#" -gt 1 ]; do
    [ "$1" != --output ] || ziel="$2"
    shift
done
cp "$ATTRAPPE_ORDNER/${1##*/}" "$ziel"
"""


def _lade_release(tmp_path: Path, tag: str, summe: str | None = None) -> tuple[int, str]:
    quelle = tmp_path / "quelle"
    (quelle / "frontend").mkdir(parents=True)
    dateien = ("docker-compose.yml", "bilder.env", "frontend/package-lock.json", "LICENSE")
    for name in dateien:
        (quelle / name).write_text(name, encoding="utf-8")
    archiv = tmp_path / "finanzmanager-v0.2.0rc1.tar.gz"
    with tarfile.open(archiv, "w:gz") as tar:
        tar.add(quelle, arcname="finanzmanager-v0.2.0rc1")
    summe = summe or hashlib.sha256(archiv.read_bytes()).hexdigest()
    Path(f"{archiv}.sha256").write_text(f"{summe}  {archiv.name}\n", encoding="utf-8")
    _attrappe(tmp_path / "bin", "gh", GH_RELEASES)
    _attrappe(tmp_path / "bin", "curl", CURL)
    lauf = subprocess.run(  # noqa: S603 - Skript aus diesem Repository, feste Argumente
        ["/bin/sh", str(SKRIPTE / "schwachstellen-release.sh"), str(tmp_path / "ziel")],
        capture_output=True,
        text=True,
        env={
            "PATH": f"{tmp_path / 'bin'}:{SYSTEMPFAD}",
            "GITHUB_REPOSITORY": "Beispiel/Finanzmanager",
            "GITHUB_SERVER_URL": "https://github.com",
            "ATTRAPPE_TAG": tag,
            "ATTRAPPE_ORDNER": str(tmp_path),
        },
        check=False,
        timeout=30,
    )
    return lauf.returncode, lauf.stderr


def test_release_laden(tmp_path: Path) -> None:
    code, fehler = _lade_release(tmp_path, "v0.2.0rc1")
    assert code == 0, fehler
    ziel = tmp_path / "ziel"
    dateien = {d.relative_to(ziel).as_posix() for d in ziel.rglob("*") if d.is_file()}
    assert dateien == {"docker-compose.yml", "bilder.env", "frontend/package-lock.json"}


@pytest.mark.parametrize(
    ("tag", "summe", "meldung"),
    [
        ("", None, "kein veröffentlichtes Release"),
        ("../../anderswo", None, "trägt keine Fassung"),
        ("v0.2.0rc1", "0" * 64, "did NOT match"),
    ],
)
def test_release_nicht_brauchbar(tmp_path: Path, tag: str, summe: str | None, meldung: str) -> None:
    code, fehler = _lade_release(tmp_path, tag, summe)
    assert code == 1
    assert meldung in fehler
    assert not (tmp_path / "ziel").exists()


# --- SECURITY.md -------------------------------------------------------------------------------


def test_sicherheitsrichtlinie_nennt_die_pruefung() -> None:
    text = (REPO / "SECURITY.md").read_text(encoding="utf-8")
    assert "noch keine Releases" not in text
    assert "jeweils jüngste veröffentlichte Fassung" in text
    assert "## Prüfung der Abhängigkeiten" in text
    # Der Unterschied zwischen eigenen und mitgenutzten Images.
    assert "- **Eigene Images:**" in text
    assert "- **Mitgenutzte Images:**" in text
