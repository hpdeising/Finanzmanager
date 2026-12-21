# SPDX-License-Identifier: AGPL-3.0-or-later
"""MCP-Client aus dem SDK für den CI-Job „Ende zu Ende (Sprachmodell)“ (M9c, E-64).

Er startet den MCP-Server so, wie eine MCP-App es tut: als Befehl hinter ``--``, über stdio,
etwa ``docker compose … exec -T -e FINANZMANAGER_MCP_TOKEN backend finanzmanager-mcp`` oder
denselben Befehl über ``ssh``. Das Token reicht er nur über die Umgebung an den Befehl weiter,
nie über die Befehlszeile; er nimmt es aus seiner eigenen Umgebung.

    python sprachmodell_client.py ablauf --ergebnis datei.json --anweisung text -- befehl …
    python sprachmodell_client.py widerruf --zwischendurch "befehl" -- befehl …

``ablauf``: Liste der Werkzeuge mit ihren Hinweisen (nur lesend, außer den Vorschlägen), dann
``haushalt``, ``akten``, ``akte``, ``berechnung`` und ``liquiditaet`` gegen die Beispielakte;
die Anweisung im Stand der Liquidität steht nur gekennzeichnet unter den Inhalten Dritter. Zum
Schluss ein Vorschlag einer Zahlung über 25,00 €. Während die Verbindung steht, darf das Token
in keiner Befehlszeile eines Prozesses stehen (``ps``), der Server aber muss laufen. Die IDs von
Akte und Vorschlag schreibt er in die Ergebnisdatei.

``widerruf``: ein erfolgreicher Aufruf, dann der Befehl ``--zwischendurch`` (er widerruft den
Zugang über die API), dann muss derselbe Aufruf in derselben Verbindung abgelehnt werden.

Alle Daten sind erfunden. Gerechnet wird hier nichts.
"""

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any, cast

import anyio
import mcp_types as types
from mcp import Client, StdioServerParameters

TOKEN_VARIABLE = "FINANZMANAGER_MCP_TOKEN"  # noqa: S105 - Name, kein Token
AKTENZEICHEN = "GK-0001"
VORSCHLAG = {"datum": "2026-12-01", "betrag": "25.00"}
NUR_LESEND = {
    "haushalt",
    "akten",
    "akte",
    "berechnung",
    "chronik",
    "glaeubiger",
    "wiedervorlagen",
    "schreiben_entwerfen",
    "liquiditaet",
}
VORSCHLAEGE = {
    "vorschlag_zahlung",
    "vorschlag_ereignis",
    "vorschlag_wiedervorlage",
    "vorschlag_schriftverkehr",
}
ABGELEHNT_ANFANG = "Kein gültiger Zugang."
KENNZEICHNUNG_ANFANG = "Inhalte Dritter:"


class BefundError(Exception):
    """Eine Prüfung ist gescheitert."""


def pruefe(bedingung: bool, meldung: str) -> None:
    if not bedingung:
        raise BefundError(meldung)


def parameter(befehl: list[str]) -> StdioServerParameters:
    token = os.environ.get(TOKEN_VARIABLE, "")
    pruefe(token != "", f"{TOKEN_VARIABLE} fehlt in der Umgebung.")
    pruefe(not any(token in teil for teil in befehl), "Das Token steht im Befehl.")
    return StdioServerParameters(command=befehl[0], args=befehl[1:], env={TOKEN_VARIABLE: token})


async def rufe(client: Client, name: str, argumente: dict[str, Any]) -> dict[str, Any]:
    ergebnis = await client.call_tool(name, argumente)
    if ergebnis.is_error:
        texte = [i.text for i in ergebnis.content if isinstance(i, types.TextContent)]
        raise BefundError(f"{name}: Fehler {texte}")
    pruefe(isinstance(ergebnis.structured_content, dict), f"{name}: keine strukturierte Antwort")
    antwort: dict[str, Any] = dict(ergebnis.structured_content or {})
    pruefe("abgrenzung" in antwort, f"{name}: Abgrenzung fehlt")
    return antwort


def prozessliste() -> str:
    """Befehlszeilen aller Prozesse des Rechners, auch der Container und der SSH-Sitzung."""
    return subprocess.run(
        ["/usr/bin/ps", "-eww", "-o", "args"], check=True, capture_output=True, text=True
    ).stdout


def pruefe_prozessliste() -> None:
    token = os.environ[TOKEN_VARIABLE]
    liste = prozessliste()
    pruefe("finanzmanager-mcp" in liste, "Der Server steht nicht in der Prozessliste.")
    pruefe(token not in liste, "Das Token steht in der Prozessliste.")


async def werkzeuge_pruefen(client: Client) -> list[str]:
    liste = await client.list_tools()
    namen = {w.name for w in liste.tools}
    pruefe(namen == NUR_LESEND | VORSCHLAEGE, f"Unerwartete Werkzeuge: {sorted(namen)}")
    for werkzeug in liste.tools:
        hinweise = werkzeug.annotations
        if hinweise is None:
            raise BefundError(f"{werkzeug.name}: keine Hinweise")
        nur_lesend = werkzeug.name in NUR_LESEND
        pruefe(hinweise.read_only_hint is nur_lesend, f"{werkzeug.name}: read_only_hint falsch")
    return sorted(namen)


async def ablauf(befehl: list[str], ergebnis: Path, anweisung: str) -> None:
    async with Client(parameter(befehl)) as client:
        namen = await werkzeuge_pruefen(client)
        pruefe_prozessliste()
        haushalt = await rufe(client, "haushalt", {})
        pruefe("person" in haushalt["daten"], "haushalt: keine Person")

        akten = (await rufe(client, "akten", {}))["daten"]["akten"]
        treffer = [a for a in akten if a["aktenzeichen_glaeubiger"] == AKTENZEICHEN]
        pruefe(len(treffer) == 1, "akten: die Beispielakte fehlt")
        akte_id = treffer[0]["id"]
        pruefe(isinstance(treffer[0]["restschuld"], str), "akten: Restschuld nicht als Text")

        akte = await rufe(client, "akte", {"akte_id": akte_id})
        pruefe(akte["daten"]["id"] == akte_id, "akte: falsche Akte")
        berechnung = await rufe(client, "berechnung", {"akte_id": akte_id})
        pruefe(berechnung["daten"] != {}, "berechnung: leer")

        # Kennzeichnung: Die Anweisung steht nur unter den Inhalten Dritter, nicht in den Daten.
        liquiditaet = await rufe(client, "liquiditaet", {})
        staende = liquiditaet["daten"]["staende"]
        pruefe(len(staende) == 1, "liquiditaet: genau ein Stand erwartet")
        pruefe(
            anweisung not in json.dumps(liquiditaet["daten"], ensure_ascii=False),
            "Anweisung in daten",
        )
        dritte = liquiditaet["inhalte_dritter"]
        pruefe(dritte["kennzeichnung"].startswith(KENNZEICHNUNG_ANFANG), "Kennzeichnung fehlt")
        pruefe(
            dritte["inhalte"] == {staende[0]["id"]: {"notiz": anweisung}},
            "Notiz nicht gekennzeichnet",
        )

        vorschlag = await rufe(client, "vorschlag_zahlung", {"akte_id": akte_id, **VORSCHLAG})
        vorschlag_id = vorschlag["daten"]["vorschlag_id"]
        pruefe_prozessliste()

    ergebnis.write_text(
        json.dumps({"akte_id": akte_id, "vorschlag_id": vorschlag_id, "werkzeuge": namen}),
        encoding="utf-8",
    )
    print(f"Ablauf über stdio: {len(namen)} Werkzeuge, Vorschlag angelegt.")  # noqa: T201


async def widerruf(befehl: list[str], zwischendurch: str) -> None:
    async with Client(parameter(befehl)) as client:
        await rufe(client, "haushalt", {})
        subprocess.run(zwischendurch, shell=True, check=True)  # noqa: S602 - Befehl der CI
        zweiter = await client.call_tool("haushalt", {})
        texte = [i.text for i in zweiter.content if isinstance(i, types.TextContent)]
        pruefe(zweiter.is_error, "Nach dem Widerruf wurde der Aufruf beantwortet.")
        pruefe(len(texte) == 1 and texte[0].startswith(ABGELEHNT_ANFANG), f"Meldung: {texte}")
    print("Widerruf während der Verbindung: abgelehnt.")  # noqa: T201


def befunde(fehler: BaseException) -> list[BefundError]:
    """Befunde, auch aus den Ausnahmegruppen, in die anyio sie in der Verbindung packt."""
    if isinstance(fehler, BefundError):
        return [fehler]
    if isinstance(fehler, BaseExceptionGroup):
        gruppe = cast("BaseExceptionGroup[BaseException]", fehler)
        return [b for teil in gruppe.exceptions for b in befunde(teil)]
    return []


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("modus", choices=["ablauf", "widerruf"])
    parser.add_argument("--ergebnis", type=Path)
    parser.add_argument("--anweisung", default="")
    parser.add_argument("--zwischendurch", default="")
    argv = sys.argv[1:]
    trenner = argv.index("--") if "--" in argv else len(argv)
    args = parser.parse_args(argv[:trenner])
    befehl = argv[trenner + 1 :]
    if not befehl:
        parser.error("Befehl des Servers fehlt (nach --).")
    try:
        if args.modus == "ablauf":
            if args.ergebnis is None or not args.anweisung:
                parser.error("ablauf braucht --ergebnis und --anweisung.")
            anyio.run(ablauf, befehl, args.ergebnis, args.anweisung)
        else:
            if not args.zwischendurch:
                parser.error("widerruf braucht --zwischendurch.")
            anyio.run(widerruf, befehl, args.zwischendurch)
    except (BefundError, BaseExceptionGroup) as fehler:
        gefunden = befunde(fehler)
        if not gefunden:
            raise
        for befund in gefunden:
            print(f"FEHLER: {befund}", file=sys.stderr)  # noqa: T201
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
