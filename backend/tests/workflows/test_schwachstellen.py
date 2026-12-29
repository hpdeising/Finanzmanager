# SPDX-License-Identifier: AGPL-3.0-or-later
"""Prüfung auf bekannte Schwachstellen vor und nach dem Release (Fachkonzept Kap. 11.2).

Statisch: Einbau in ``veroeffentlichen.yml``, Zeitplan und Rechte in ``schwachstellen.yml``.
``schwachstellen.py`` läuft mit festen Beispielausgaben von Grype, die beiden Skripte für Release
und Issue mit Attrappen für ``gh`` und ``curl``. Ohne Netz; die echten Images prüft erst der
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
        f"Backend\tghcr.io/beispiel/finanzmanager-backend{DIGEST}",
        f"Oberfläche\tghcr.io/beispiel/finanzmanager-frontend{DIGEST}",
        f"postgres:18.7\tpostgres:18.7{DIGEST}",
    ]
    env.write_text("FINANZMANAGER_BACKEND_BILD=finanzmanager-backend:lokal\n", encoding="utf-8")
    assert schwachstellen.main(aufruf) == 2
    assert "FINANZMANAGER_BACKEND_BILD nicht mit festem Digest" in capsys.readouterr().err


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


Bestandteil = tuple[str, str, list[dict[str, Any]]]


def _berichte(tmp_path: Path, *bestandteile: Bestandteil, pakete: int = 3) -> Path:
    ordner = tmp_path / "berichte"
    ordner.mkdir()
    zeilen: list[str] = []
    for nummer, (bereich, ort, eintraege) in enumerate(bestandteile, start=1):
        (ordner / f"{nummer}.json").write_text(json.dumps({"matches": eintraege}), encoding="utf-8")
        bausteine: list[dict[str, str]] = [{"type": "file", "name": "/etc/passwd"}]
        bausteine += [{"type": "library", "purl": f"pkg:deb/debian/p{i}@1"} for i in range(pakete)]
        (ordner / f"{nummer}.pakete.json").write_text(
            json.dumps({"bomFormat": "CycloneDX", "components": bausteine}), encoding="utf-8"
        )
        zeilen.append(f"{bereich}\t{ort}\t{nummer}\n")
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
        ("release", "postgres:18.7", [treffer(), treffer("perl", "CVE-2026-0002", "Critical")]),
    )
    assert lauf.code == 1
    kopf = "| Paket | Fassung | Kennung | Stufe | Korrigierte Fassung | Gefunden in |"
    assert lauf.zusammenfassung.count(kopf) == 2
    # Schwerste zuerst; derselbe Fund in zwei Images ist eine Zeile.
    zeilen = [z for z in lauf.zusammenfassung.splitlines() if z.startswith("| `")]
    assert zeilen == [
        "| `perl` | `3.5.1` | `CVE-2026-0002` | kritisch | `3.5.9` | postgres:18.7 |",
        "| `openssl` | `3.5.1` | `CVE-2026-0001` | hoch | `3.5.9` | Backend, postgres:18.7 |",
        "| `zlib` | `3.5.1` | `CVE-2026-0003` | mittel | keine | Backend |",
    ]
    ausgabe, fehler = capsys.readouterr()
    assert "Backend: 3 Pakete, 1 Funde „hoch“" in ausgabe
    assert "postgres:18.7: 3 Pakete, 2 Funde „hoch“" in ausgabe
    assert "perl 3.5.1: CVE-2026-0002 (kritisch), korrigiert: 3.5.9; in postgres:18.7" in fehler
    assert "zlib" not in fehler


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
        schwachstellen.lies_bericht(bericht, "release", "Backend")


# --- Issue -------------------------------------------------------------------------------------


def test_text_des_issues(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    lauf = Auswertung(
        tmp_path,
        monkeypatch,
        "woechentlich",
        ("release", "Backend", [treffer("lxml"), treffer("perl", "CVE-2026-0002", "Medium")]),
        ("release", "gotenberg/gotenberg:8", [treffer("curl", korrektur=None)]),
        ("main", "uv.lock", [treffer("lxml"), treffer("@bei/spiel|x", stufe="Critical")]),
    )
    # Die wöchentliche Prüfung wird durch Funde nicht rot.
    assert lauf.code == 0
    assert lauf.ausgabe.startswith("funde=ja\n")
    # Auch ohne korrigierte Fassung; nichts unter „hoch“, kein Name eines Images.
    assert lauf.issue == (
        "Bekannte Schwachstellen der Stufe „hoch“ oder „kritisch“, "
        "Stand der wöchentlichen Prüfung vom 29.12.2026:\n\n"
        "| Paket | Fassung | Kennung | Stufe | Korrigierte Fassung | Betroffen |\n"
        "|---|---|---|---|---|---|\n"
        "| `@bei/spiel\\|x` | `3.5.1` | `CVE-2026-0001` | kritisch | `3.5.9` | main |\n"
        "| `lxml` | `3.5.1` | `CVE-2026-0001` | hoch | `3.5.9` | Release und main |\n"
        "| `curl` | `3.5.1` | `CVE-2026-0001` | hoch | keine | Release |\n"
    )
    assert "perl" in lauf.zusammenfassung


def test_kein_issue_ohne_schwere_funde(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    lauf = Auswertung(
        tmp_path,
        monkeypatch,
        "woechentlich",
        ("release", "Backend", [treffer(stufe="Medium"), treffer("lxml", "CVE-2026-0009")]),
        ausnahmen=AUSNAHME.format("CVE-2026-0009", "2027-01-31"),
    )
    assert lauf.code == 0
    assert lauf.ausgabe.startswith("funde=nein\n")
    assert lauf.issue == ""


def _issue(*eintraege: dict[str, Any]) -> str:
    funde = schwachstellen.lies_bericht({"matches": list(eintraege)}, "release", "Backend")
    return cast(str, schwachstellen.issue_text(schwachstellen.bewerte(funde, [], HEUTE), HEUTE))


def test_viele_kennungen_eines_pakets_verdraengen_kein_anderes_aus_dem_issue() -> None:
    text = _issue(*(treffer("chromium", f"CVE-2026-{i}") for i in range(1000, 2000)), treffer())
    assert "| `CVE-2026-1000`, `CVE-2026-1001`, `CVE-2026-1002`, `CVE-2026-1003`, " in text
    assert "`CVE-2026-1004` und 995 weitere | hoch |" in text
    assert "| `openssl` |" in text
    assert text.count("\n| `") == 2


def test_issue_bleibt_unter_der_grenze_von_github() -> None:
    text = _issue(*(treffer(f"paket-{i}", f"CVE-2026-{i}") for i in range(3000)))
    assert len(text) < 65_536
    zeilen = text.count("\n| `")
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
