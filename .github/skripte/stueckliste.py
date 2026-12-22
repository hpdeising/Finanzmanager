# SPDX-License-Identifier: AGPL-3.0-or-later
"""Stückliste eines Images ergänzen und prüfen (Fachkonzept 11.3, E-16).

Syft findet im Image die Pakete des Basis-Images und die Python-Pakete. Zwei Dinge kann kein
Scanner dort finden: die npm-Pakete, weil das Bundle sie nur noch als zusammengefassten Code
enthält, und Bibliotheken, die in Wheels eingebaut sind. Dieses Skript ergänzt sie und prüft das
Ergebnis gegen die ``THIRD-PARTY-LICENSES`` desselben Images. Fehlt etwas, endet es mit Code 1.

    stueckliste.py backend  --syft syft.json --lizenzen DATEI --nativ nativ.json …
    stueckliste.py frontend --syft syft.json --lizenzen DATEI --lock package-lock.json …
    … --name ghcr.io/…/finanzmanager-backend --fassung v1.2.3 [--digest sha256:…] --ziel DATEI

Nur Standardbibliothek; aufgerufen von ``.github/skripte/stuecklisten.sh``.
"""

import argparse
import base64
import json
import re
import sys
from pathlib import Path
from typing import Any
from urllib.parse import quote

Baustein = dict[str, Any]
Stueckliste = dict[str, Any]

# Überschriften in THIRD-PARTY-LICENSES (backend/app/kern/web/lizenzdatei.py und
# frontend/scripts/lizenzen.mjs).
UEBERSCHRIFT = re.compile(r"^={78}\n(.+)\n={78}$", re.M)
PAKET = re.compile(r"^(\S+) ([0-9]\S*) \(.+\)$")
RUST_CRATE = re.compile(r"^=== Rust-Crate (\S+) (\S+)", re.M)
EINGEBAUT = re.compile(r"^=== (\S+) (\S+) \(.+\), statisch eingebaut ===$", re.M)
LIBPQ = re.compile(r"^PostgreSQL ([0-9.]+): libpq ", re.M)
# Ohne eigenen Abschnitt „=== …, statisch eingebaut ===“, je mit Grund:
OHNE_ABSCHNITT = frozenset(
    {
        # Aus dem PostgreSQL-Image, nicht aus einem Wheel; eigene Überschriften. Die Fassung der
        # libpq prüft pruefe_backend.
        *("libpq", "pg_dump", "pg_restore"),
        # Der Interpreter aus dem Basis-Image, keine eingebaute Bibliothek. Sein Lizenztext liegt im
        # Image unter /usr/local/lib/python3.12/LICENSE.txt.
        "python",
        # Eigene Überschrift „=== Rust-Standardbibliothek …“. Ihre Fassung darf abweichen, wenn der
        # Hinweis derselbe ist (backend/lizenzen/_gemeinsam/HERKUNFT.md); das prüft
        # backend/tests/test_drittlizenzen.py.
        "rust-std",
    }
)
# Schrift in @kern-ux/native unter eigener Lizenz (frontend/lizenzen/fira-sans/HERKUNFT.md).
FIRA_SANS = "Fira Sans"


class StuecklisteError(Exception):
    """Die Stückliste ist unvollständig oder widerspricht dem Image."""


def _normal(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).lower()


def _purls(liste: Stueckliste) -> set[str]:
    """Paket-URLs ohne Zusätze (``?arch=…``)."""
    return {str(b["purl"]).split("?")[0] for b in liste["components"] if b.get("purl")}


def _anhaengen(liste: Stueckliste, traeger: str, bausteine: list[Baustein]) -> None:
    """Bausteine aufnehmen und als Abhängigkeit des Trägers eintragen."""
    liste["components"] += bausteine
    abhaengig = liste.setdefault("dependencies", [])
    eintrag = next((d for d in abhaengig if d["ref"] == traeger), None)
    if eintrag is None:
        eintrag = {"ref": traeger}
        abhaengig.append(eintrag)
    neu = {b["bom-ref"] for b in bausteine}
    eintrag["dependsOn"] = sorted(set(eintrag.get("dependsOn", [])) | neu)


def beschrifte(liste: Stueckliste, name: str, fassung: str, digest: str) -> None:
    """Trägt das Image als Gegenstand ein; Syft kennt nur den Namen der gescannten Datei."""
    image = liste["metadata"]["component"]
    image.update(name=name, version=fassung)
    if digest:
        kurz = name.rsplit("/", 1)[-1]
        image["purl"] = f"pkg:oci/{kurz}@{quote(digest, safe='')}?repository_url={name}"
        image["hashes"] = [{"alg": "SHA-256", "content": digest.removeprefix("sha256:")}]


def ergaenze_native(liste: Stueckliste, native: list[dict[str, Any]]) -> None:
    refs = {
        str(b["purl"]).split("@")[0].removeprefix("pkg:pypi/"): str(b["bom-ref"])
        for b in liste["components"]
        if str(b.get("purl", "")).startswith("pkg:pypi/")
    }
    wurzel = str(liste["metadata"]["component"]["bom-ref"])
    je_traeger: dict[str, list[Baustein]] = {}
    for nummer, eintrag in enumerate(native):
        paket = str(eintrag["paket"])
        if paket and paket not in refs:
            raise StuecklisteError(
                f"{paket} enthält native Bibliotheken, fehlt aber in der Stückliste."
            )
        baustein: Baustein = {**eintrag["baustein"], "bom-ref": f"nativ-{nummer}"}
        je_traeger.setdefault(refs[paket] if paket else wurzel, []).append(baustein)
    for traeger, bausteine in je_traeger.items():
        _anhaengen(liste, traeger, bausteine)


def npm_bausteine(lock: dict[str, Any]) -> list[Baustein]:
    """Pakete, die im Bundle landen; dieselbe Auswahl wie frontend/scripts/lizenzen.mjs."""
    bausteine: list[Baustein] = []
    for pfad, eintrag in lock["packages"].items():
        if (
            not pfad
            or eintrag.get("dev")
            or eintrag.get("devOptional")
            or (eintrag.get("peer") and eintrag.get("optional"))
        ):
            continue
        name = pfad.rsplit("node_modules/", 1)[-1]
        fassung = eintrag["version"]
        baustein: Baustein = {
            "bom-ref": f"npm-{name}@{fassung}",
            "type": "library",
            "name": name,
            "version": fassung,
            "purl": f"pkg:npm/{quote(name, safe='/')}@{fassung}",
            "licenses": [{"expression": eintrag["license"]}],
        }
        algorithmus, _, wert = str(eintrag.get("integrity", "")).partition("-")
        if algorithmus == "sha512":
            inhalt = base64.b64decode(wert).hex()
            # Die Prüfsumme gilt dem Archiv in der npm-Registry, nicht dem Bundle.
            baustein["externalReferences"] = [
                {
                    "type": "distribution",
                    "url": eintrag["resolved"],
                    "hashes": [{"alg": "SHA-512", "content": inhalt}],
                }
            ]
        bausteine.append(baustein)
    return bausteine


def ergaenze_npm(liste: Stueckliste, lock: dict[str, Any]) -> None:
    bausteine = npm_bausteine(lock)
    _anhaengen(liste, str(liste["metadata"]["component"]["bom-ref"]), bausteine)
    kern = next((b for b in bausteine if b["name"] == "@kern-ux/native"), None)
    if kern is not None:
        schrift: Baustein = {
            "bom-ref": "schrift-fira-sans",
            "type": "library",
            "name": FIRA_SANS,
            "licenses": [{"expression": "OFL-1.1"}],
            "properties": [
                {
                    "name": "finanzmanager:quelle",
                    "value": f"in @kern-ux/native {kern['version']}, ohne eigene Fassung",
                }
            ],
        }
        _anhaengen(liste, str(kern["bom-ref"]), [schrift])


def _genannte_pakete(lizenzen: str) -> set[tuple[str, str]]:
    treffer = (PAKET.match(titel) for titel in UEBERSCHRIFT.findall(lizenzen))
    return {(t[1], t[2]) for t in treffer if t}


def _verlange(purls: set[str], erwartet: set[str], quelle: str) -> None:
    fehlend = sorted(erwartet - purls)
    if fehlend:
        raise StuecklisteError(f"In der Stückliste fehlen ({quelle}): {', '.join(fehlend)}")


def pruefe_aufbau(liste: Stueckliste) -> None:
    if liste.get("bomFormat") != "CycloneDX":
        raise StuecklisteError("Die Stückliste ist nicht im Format CycloneDX.")
    refs = [str(b["bom-ref"]) for b in liste["components"]]
    refs.append(str(liste["metadata"]["component"]["bom-ref"]))
    if len(refs) != len(set(refs)):
        raise StuecklisteError("Kennungen (bom-ref) kommen mehrfach vor.")
    bekannt = set(refs)
    for eintrag in liste.get("dependencies", []):
        offen = {eintrag["ref"], *eintrag.get("dependsOn", [])} - bekannt
        if offen:
            raise StuecklisteError(f"Abhängigkeit zeigt ins Leere: {', '.join(sorted(offen))}")


def pruefe_eingebaute(purls: set[str], lizenzen: str) -> None:
    """In Wheels eingebaute Bibliotheken: Stückliste und Lizenztexte nennen dieselben (E-20).

    Beide Richtungen: Fehlt der Lizenztext einer Bibliothek der Stückliste, bricht der Lauf
    genauso ab wie bei einem Text ohne Eintrag oder bei verschiedenen Fassungen.
    """
    generisch = (p.removeprefix("pkg:generic/") for p in purls if p.startswith("pkg:generic/"))
    in_liste = {p for p in generisch if p.split("@")[0] not in OHNE_ABSCHNITT}
    mit_text = {f"{name.lower()}@{fassung}" for name, fassung in EINGEBAUT.findall(lizenzen)}
    if ohne_text := sorted(in_liste - mit_text):
        raise StuecklisteError(f"In THIRD-PARTY-LICENSES fehlt der Text zu: {', '.join(ohne_text)}")
    if ohne_eintrag := sorted(mit_text - in_liste):
        raise StuecklisteError(f"In der Stückliste fehlen (Text da): {', '.join(ohne_eintrag)}")


def pruefe_backend(liste: Stueckliste, lizenzen: str) -> None:
    purls = _purls(liste)
    pakete = _genannte_pakete(lizenzen)
    if not pakete:
        raise StuecklisteError("THIRD-PARTY-LICENSES nennt keine Python-Pakete.")
    _verlange(purls, {f"pkg:pypi/{_normal(n)}@{v}" for n, v in pakete}, "Python-Pakete")
    crates = {f"pkg:cargo/{n}@{v}" for n, v in RUST_CRATE.findall(lizenzen)}
    _verlange(purls, crates, "Rust-Crates laut THIRD-PARTY-LICENSES")
    pruefe_eingebaute(purls, lizenzen)
    namen = {p.split("@")[0] for p in purls}
    _verlange(namen, {f"pkg:generic/{n}" for n in ("pg_dump", "pg_restore", "libpq")}, "E-48")
    libpq = {f"pkg:generic/libpq@{v}" for v in LIBPQ.findall(lizenzen)}
    if not libpq:
        raise StuecklisteError("THIRD-PARTY-LICENSES nennt die libpq von pg_dump nicht.")
    _verlange(purls, libpq, "libpq laut THIRD-PARTY-LICENSES")
    _verlange(namen, {"pkg:deb/debian/libc6", "pkg:deb/debian/libpq5"}, "Basis-Image")


def pruefe_frontend(liste: Stueckliste, lizenzen: str) -> None:
    im_image = _genannte_pakete(lizenzen)
    if not im_image:
        raise StuecklisteError("THIRD-PARTY-LICENSES nennt keine npm-Pakete.")
    in_liste = {
        (str(b["name"]), str(b["version"]))
        for b in liste["components"]
        if str(b.get("purl", "")).startswith("pkg:npm/")
    }
    if in_liste != im_image:
        abweichend = ", ".join(f"{n} {v}" for n, v in sorted(in_liste ^ im_image))
        raise StuecklisteError(f"npm-Pakete in Image und Stückliste verschieden: {abweichend}")
    if FIRA_SANS in lizenzen and FIRA_SANS not in {b["name"] for b in liste["components"]}:
        raise StuecklisteError(f"In der Stückliste fehlt {FIRA_SANS}.")
    namen = {p.split("@")[0] for p in _purls(liste)}
    _verlange(namen, {"pkg:apk/alpine/musl", "pkg:apk/alpine/busybox"}, "Basis-Image")
    if "nginx" not in {b["name"] for b in liste["components"]}:
        raise StuecklisteError("In der Stückliste fehlt nginx.")


def _uebersicht(liste: Stueckliste) -> str:
    arten: dict[str, int] = {}
    for baustein in liste["components"]:
        art = str(baustein.get("purl", "ohne Paket-URL")).split("/")[0].removeprefix("pkg:")
        arten[art] = arten.get(art, 0) + 1
    return ", ".join(f"{art} {zahl}" for art, zahl in sorted(arten.items()))


def main(argumente: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="stueckliste.py")
    parser.add_argument("image", choices=("backend", "frontend"))
    parser.add_argument("--syft", type=Path, required=True)
    parser.add_argument("--lizenzen", type=Path, required=True)
    parser.add_argument("--nativ", type=Path)
    parser.add_argument("--lock", type=Path)
    parser.add_argument("--name", required=True)
    parser.add_argument("--fassung", required=True)
    parser.add_argument("--digest", default="")
    parser.add_argument("--ziel", type=Path, required=True)
    args = parser.parse_args(argumente)
    liste: Stueckliste = json.loads(args.syft.read_text(encoding="utf-8"))
    lizenzen = args.lizenzen.read_text(encoding="utf-8")
    try:
        beschrifte(liste, args.name, args.fassung, args.digest)
        if args.image == "backend":
            ergaenze_native(liste, json.loads(args.nativ.read_text(encoding="utf-8")))
            pruefe_backend(liste, lizenzen)
        else:
            ergaenze_npm(liste, json.loads(args.lock.read_text(encoding="utf-8")))
            pruefe_frontend(liste, lizenzen)
        pruefe_aufbau(liste)
    except StuecklisteError as fehler:
        sys.stderr.write(f"Stückliste {args.image}: {fehler}\n")
        return 1
    args.ziel.write_text(json.dumps(liste, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    sys.stdout.write(f"{args.ziel.name}: {_uebersicht(liste)}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
