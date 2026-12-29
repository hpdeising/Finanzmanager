#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Ein erfundener Haushalt über alle Module (CI, Job „Ende zu Ende (alle Module)“; Fachkonzept
Kap. 12, M9i).

Alles läuft über die Schnittstelle an 127.0.0.1 und die Skripte im Hauptordner, so wie Oberfläche
und Nutzer sie aufrufen. Jeder Schritt ist ein Aufruf und baut auf dem vorigen auf:

  start             Testbetrieb mit ausprobieren.sh, Haushalt mit dem Einmalcode einrichten.
  haushalt          Akte, Forderung, zwei Konten, Depot, Posten; ein Kontoauszug mit allem, was in
                    einem Monat geschieht. Jeder Umsatz wird zugeordnet, und jeder Betrag zählt in
                    jedem Modul genau einmal. Kurse kommen von Hand und über den Kursabruf von
                    einem nachgestellten Anbieter auf diesem Rechner (E-73). Ein Auszug mit der
                    Vorlage „Revolut“ kommt zweimal, beim zweiten Mal zählt nur das Neue (E-74).
                    Ein Papier in Dollar rechnet das Programm um; die Wechselkurse sind erfunden
                    und liegen schon in der Datenbank, damit nichts zur EZB geht (E-75). Auszüge
                    für Akten, Konten und Depot kommen als CSV und danach als Excel-Datei; dabei
                    ist nichts neu (E-79). Dazu ein
                    Konto in Dollar: Umtausch mit Gebühr, ein Auszug und eine Zahlung auf die Akte
                    (E-77). Zuletzt eine Datei mit zwei Konten und mehreren Töpfen, danach die
                    nächste, die sich mit ihr überschneidet (E-78).
  zweite-person     Einladung in „haushalt_gemeinsam“: Akten sehen beide, Konten, Forderungen,
                    Depot und Liquidität nur, wer sie anlegt. Ein Konto wird sichtbar geschaltet.
  getrennt          Wechsel zu „haushalt_getrennt“: Auch die Akte ist jetzt unsichtbar, das
                    sichtbare Konto bleibt lesbar.
  wiederherstellen  Sichern, danach ändern, wiederherstellen: Beide sehen genau den alten Stand.
  entfernen         Die zweite Person geht, der Schlüssel wechselt: Die Daten der ersten bleiben
                    lesbar und gleich, die der zweiten sieht niemand.
  protokolle        Kein Protokoll und kein Eintrag im Audit-Log nennt Namen, Zwecke oder IBANs.

``haushalt`` läuft im Job „Update vom letzten Release“ auch gegen die aktualisierte Installation;
dafür gibt es FM_ANMELDENAME, FM_PASSWORT, FM_ARBEIT und FM_ORDNER. Nur Standardbibliothek; alle
Daten sind erfunden, die erwarteten Beträge sind von Hand gerechnet.
"""

import base64
import csv
import io
import json
import os
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
import zipfile
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import date, timedelta
from decimal import Decimal
from http.cookiejar import CookieJar
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import urlencode
from xml.sax.saxutils import escape

QUELLE = Path(__file__).resolve().parents[2]
ADRESSE = os.environ.get("FM_ADRESSE", "http://127.0.0.1:8080")
ARBEIT = Path(os.environ.get("FM_ARBEIT") or Path(os.environ["RUNNER_TEMP"]) / "alle-module")
ORDNER = Path(os.environ.get("FM_ORDNER") or QUELLE)  # dort liegt die docker-compose.yml
ERSTE = os.environ.get("FM_ANMELDENAME", "erika")
ERSTES_PASSWORT = os.environ.get("FM_PASSWORT", "Alle-Module-Passwort-1")
ZWEITE = "jonas"
ZWEITES_PASSWORT = "Alle-Module-Passwort-2"

GLAEUBIGER = "Westwind Inkasso GmbH"
AKTENZEICHEN = "WW-24680"
SCHULDNER = "Theo Beispielmann"
ARBEITGEBER = "Beispielwerke Nord"
VERMIETER = "Hausverwaltung Lindenhof"
IBAN_GLAEUBIGER = "DE02120300000000202051"
ISIN = "ZZ00TESTWLT0"
GEHEIM = "Sparstrumpf Geheimfach"
INHABERIN = "Beate Beispielhaft"
KURSSCHLUESSEL = "erfundener-kursschluessel-5T"
KUERZEL = "QXKTZW"
AUSZUGS_ISIN = "ZZ00TESTAKT8"
ANDERE_ISIN = "ZZ00ANDERES2"
# Was in keinem Protokoll und keiner Sicherung im Klartext stehen darf.
PERSOENLICH = (
    ERSTE, ZWEITE, ERSTES_PASSWORT, ZWEITES_PASSWORT, GLAEUBIGER, "Westwind", AKTENZEICHEN,
    SCHULDNER, "Beispielmann", ARBEITGEBER, "Beispielwerke", VERMIETER, "Lindenhof",
    IBAN_GLAEUBIGER, ISIN, GEHEIM, "Sparstrumpf", "Haushaltskonto", "Altersvorsorge Lang",
    "Weltfonds", "Depotbank", "Umzug", KURSSCHLUESSEL, KUERZEL, AUSZUGS_ISIN, "Maschinenbau",
    ANDERE_ISIN,
    "Auszugsdepot", "Reisekasse", "Straßencafé", "Wintermantel", "Zahnarzt", "Lastenrad",
    INHABERIN, "Beispielhaft", "Geldmarktinvest", "Anlagekonto",
)  # fmt: skip

HEUTE = date.today()
# Alles geschieht an einem Tag des Vormonats, damit die Monatsübersicht genau diesen Monat zeigt.
VORMONAT = (HEUTE.replace(day=1) - timedelta(days=1)).replace(day=15)
ANFANG = (VORMONAT.replace(day=1) - timedelta(days=1)).isoformat()
TAG = VORMONAT.isoformat()
# Lange vor dem Tag, für den der Kontostand angegeben ist
AELTER = (VORMONAT.replace(day=1) - timedelta(days=300)).isoformat()
SPAETER = f"{TAG}T13:15:00Z,{KUERZEL},BUY - MARKET,0.25000000,EUR 12.00,EUR 3,EUR,1.0000"


def fehler(text: str) -> None:
    sys.exit(f"FEHLER: {text}")


def gleich(ist: object, soll: object, was: str) -> None:
    if ist != soll:
        fehler(f"{was}: {ist!r} statt {soll!r}")


class Person:
    """Eine angemeldete Person mit ihrer Sitzung."""

    def __init__(self, name: str, passwort: str) -> None:
        self.name = name
        self.passwort = passwort
        self._csrf = ""
        self._offen = urllib.request.build_opener(
            urllib.request.HTTPCookieProcessor(CookieJar()), urllib.request.ProxyHandler({})
        )

    def anfrage(
        self, methode: str, pfad: str, koerper: object = None, **parameter: str
    ) -> tuple[int, Any]:
        adresse = f"{ADRESSE}{pfad}" + (f"?{urlencode(parameter)}" if parameter else "")
        roh = isinstance(koerper, bytes)
        daten = koerper if roh else None if koerper is None else json.dumps(koerper).encode()
        anfrage = urllib.request.Request(adresse, data=daten, method=methode)
        anfrage.add_header("X-CSRF-Token", self._csrf)
        anfrage.add_header("content-type", f"application/{'octet-stream' if roh else 'json'}")
        try:
            with self._offen.open(anfrage, timeout=120) as antwort:
                status, inhalt = antwort.status, antwort.read()
        except urllib.error.HTTPError as abgelehnt:
            status, inhalt = abgelehnt.code, abgelehnt.read()
        try:
            return status, json.loads(inhalt) if inhalt else None
        except ValueError:
            return status, inhalt

    def tue(self, methode: str, pfad: str, koerper: object = None, **parameter: str) -> Any:
        status, antwort = self.anfrage(methode, pfad, koerper, **parameter)
        if not 200 <= status < 300:
            fehler(f"{self.name}: {methode} {pfad} antwortet {status}: {antwort}")
        return antwort

    def lies(self, pfad: str, **parameter: str) -> Any:
        return self.tue("GET", pfad, **parameter)

    def lege_an(self, pfad: str, **werte: object) -> str:
        return self.tue("POST", pfad, werte)["id"]

    def uebernimm_sitzung(self, antwort: Any) -> Any:
        self._csrf = antwort["csrf_token"]
        return antwort

    def melde_an(self) -> "Person":
        self.uebernimm_sitzung(
            self.tue(
                "POST", "/api/anmeldung", {"anmeldename": self.name, "passwort": self.passwort}
            )
        )
        return self

    def bestaetige_schluessel(self, antwort: Any) -> None:
        """Wiederherstellungsschlüssel bestätigen und die Sicherung danach abwarten (E-44)."""
        schluessel = antwort["wiederherstellungsschluessel"]
        bestaetigt = self.tue(
            "POST",
            "/api/zugang/wiederherstellungsschluessel/bestaetigung",
            {"wiederherstellungsschluessel": schluessel},
        )
        self.warte_auf_sicherung(bestaetigt["sicherungsauftrag"])

    def warte_auf_sicherung(self, auftrag: str) -> None:
        for _ in range(90):
            status = self.lies(f"/api/sicherungsauftraege/{auftrag}")["status"]
            if status == "fertig":
                return
            if status == "fehlgeschlagen":
                fehler("Der Sicherungsdienst ist gescheitert.")
            time.sleep(1)
        fehler("Der Sicherungsdienst hat den Auftrag nicht erledigt.")


def erste() -> Person:
    return Person(ERSTE, ERSTES_PASSWORT).melde_an()


def zweite() -> Person:
    return Person(ZWEITE, ZWEITES_PASSWORT).melde_an()


def merke(name: str, wert: object) -> None:
    (ARBEIT / f"{name}.json").write_text(
        json.dumps(wert, indent=1, sort_keys=True, ensure_ascii=False), encoding="utf-8"
    )


def gemerkt(name: str) -> Any:
    return json.loads((ARBEIT / f"{name}.json").read_text(encoding="utf-8"))


def lage(person: Person) -> dict[str, str]:
    return {z["name"]: z["betrag"] for z in person.lies("/api/vermoegen")["zeilen"]}


def als_excel(daten: bytes, *zahlen: str) -> bytes:
    """Dieselbe Tabelle, wie Excel sie speichert (E-79): mit den Spalten ``zahlen`` als Zahlen, ohne
    Angabe jede Zeile als ein Text in Spalte A."""
    text = daten.decode()
    zeilen = list(csv.reader(io.StringIO(text))) if zahlen else [[z] for z in text.splitlines()]
    blatt = ""
    for nummer, zeile in enumerate(zeilen, 1):
        blatt += f'<row r="{nummer}">'
        for spalte, (name, wert) in enumerate(zip(zeilen[0], zeile, strict=True)):
            ort = f'r="{chr(ord("A") + spalte)}{nummer}"'
            if nummer > 1 and wert and name in zahlen:
                blatt += f"<c {ort}><v>{Decimal(wert).normalize():f}</v></c>"
            elif wert:
                blatt += f'<c {ort} t="inlineStr"><is><t>{escape(wert)}</t></is></c>'
        blatt += "</row>"
    offen = "http://schemas.openxmlformats.org"
    verweise = f'<Relationships xmlns="{offen}/package/2006/relationships"><Relationship Id="r1" Type="{offen}/officeDocument/2006/relationships/'
    haupt = f'xmlns="{offen}/spreadsheetml/2006/main"'
    ziel = io.BytesIO()
    with zipfile.ZipFile(ziel, "w", zipfile.ZIP_DEFLATED) as archiv:
        for pfad, inhalt in {
            "[Content_Types].xml": f'<Types xmlns="{offen}/package/2006/content-types"/>',
            "_rels/.rels": f'{verweise}officeDocument" Target="xl/workbook.xml"/></Relationships>',
            "xl/workbook.xml": f'<workbook {haupt} xmlns:r="{offen}/officeDocument/2006/relationships">'
            '<sheets><sheet name="Tabelle1" sheetId="1" r:id="r1"/></sheets></workbook>',
            "xl/_rels/workbook.xml.rels": f'{verweise}worksheet" Target="worksheets/sheet1.xml"/>'
            "</Relationships>",
            "xl/worksheets/sheet1.xml": f"<worksheet {haupt}><sheetData>{blatt}</sheetData></worksheet>",
        }.items():
            archiv.writestr(pfad, inhalt)
    return ziel.getvalue()


def kontoauszug(
    *umsaetze: tuple[str, str, str], tag: str = TAG, saldo: str = "", waehrung: str = "EUR"
) -> bytes:
    """CAMT.053 von einem Tag: Betrag mit Vorzeichen, Gegenüber, Zweck; mit Schlusssaldo."""
    eintraege = ""
    if saldo:
        eintraege = (
            "<Bal><Tp><CdOrPrtry><Cd>CLBD</Cd></CdOrPrtry></Tp>"
            f'<Amt Ccy="{waehrung}">{saldo}</Amt><CdtDbtInd>CRDT</CdtDbtInd><Dt><Dt>{tag}</Dt></Dt></Bal>'
        )
    for betrag, gegenueber, zweck in umsaetze:
        art, partei = ("DBIT", "Cdtr") if betrag.startswith("-") else ("CRDT", "Dbtr")
        eintraege += (
            f'<Ntry><Amt Ccy="{waehrung}">{betrag.lstrip("-")}</Amt><CdtDbtInd>{art}</CdtDbtInd>'
            f"<Sts>BOOK</Sts><BookgDt><Dt>{tag}</Dt></BookgDt><NtryDtls><TxDtls><RltdPties>"
            f"<{partei}><Nm>{gegenueber}</Nm></{partei}></RltdPties>"
            f"<RmtInf><Ustrd>{zweck}</Ustrd></RmtInf></TxDtls></NtryDtls></Ntry>"
        )
    return (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<Document xmlns="urn:iso:std:iso:20022:tech:xsd:camt.053.001.02"><BkToCstmrStmt><Stmt>'
        f"{eintraege}</Stmt></BkToCstmrStmt></Document>"
    ).encode()


def lies_ein(
    person: Person,
    inhalt: bytes,
    konto: str | None = None,
    *,
    vorschau: bool = False,
    gegenseiten: tuple[dict[str, object], ...] = (),
) -> Any:
    """Kontoauszug einlesen oder nur ansehen, wie die Oberfläche es tut; welches Konto er enthält,
    erkennt das Programm (E-78)."""
    return person.tue(
        "POST",
        "/api/konten/auszuege" + ("/vorschau" if vorschau else ""),
        {
            "datei": base64.b64encode(inhalt).decode(),
            "konto_id": konto,
            "gegenseiten": list(gegenseiten),
        },
    )


# Art, Produkt, Beschreibung, Betrag, Gebühr, Kontostand. Umbuchungen stehen auf beiden Seiten.
TOPFUMSAETZE = (
    ("Einzahlung", "Giro", "Aufladung", "500.00", "0.00", "500.00"),
    ("Kartenbezahlung", "Giro", "Straßencafé Muster", "-12.50", "2.00", "485.50"),
    ("Transfer", "Giro", "Um EUR Wintermantel von EUR einzustecken", "-50.00", "0.00", "435.50"),
    ("Transfer", "Erspartes", "Um EUR Wintermantel von EUR einzustecken", "50.00", "0.00", "50.00"),
    ("Transfer", "Giro", "Um EUR Zahnarzt von EUR einzustecken", "-30.00", "0.00", "405.50"),
    ("Transfer", "Erspartes", "Um EUR Zahnarzt von EUR einzustecken", "30.00", "0.00", "80.00"),
    # Nur in einem Topf liegen 40 Euro.
    ("Transfer", "Giro", "Auszahlung bei Pocket", "40.00", "0.00", "445.50"),
    ("Transfer", "Erspartes", "Auszahlung bei Pocket", "-40.00", "0.00", "40.00"),
)
TOPFUMSAETZE_SPAETER = (
    # 5 Euro könnten aus beiden Töpfen kommen (10 und 30 Euro).
    ("Transfer", "Giro", "Auszahlung bei Pocket", "5.00", "0.00", "450.50"),
    ("Transfer", "Erspartes", "Auszahlung bei Pocket", "-5.00", "0.00", "35.00"),
    ("Transfer", "Giro", "Um EUR Lastenrad von EUR einzustecken", "-20.00", "0.00", "430.50"),
    ("Transfer", "Erspartes", "Um EUR Lastenrad von EUR einzustecken", "20.00", "0.00", "55.00"),
)


# Auf Konten, deren andere Seite nicht in der Datei steht (E-80).
GEGENSEITEN = (
    ("Transfer", "Giro", "Nach EUR Geldmarktinvest", "-10.00", "0.00", "420.50"),
    ("Transfer", "Giro", "Auf Anlagekonto", "-15.50", "0.00", "405.00"),
    ("Transfer", "Giro", f"To {INHABERIN}", "-5.00", "0.00", "400.00"),
)


def topfauszug(*umsaetze: tuple[str, str, str, str, str, str]) -> bytes:
    """Ein erfundener Kontoauszug im Aufbau der Vorlage „Revolut“; je Umbuchung eine Minute."""
    zeilen = [
        "Art,Produkt,Datum des Beginns,Datum des Abschlusses,Beschreibung,Betrag,Gebühr,Währung,"
        "Status,Kontostand"
    ]
    minute, zuvor = 0, ""
    for art, produkt, text, betrag, gebuehr, saldo in umsaetze:
        if produkt == "Giro" or text != zuvor:
            minute += 1
        zuvor = text
        zeit = f"{TAG} 09:{minute:02}:00"
        zeilen.append(
            f"{art},{produkt},{zeit},{zeit},{text},{betrag},{gebuehr},EUR,ABGESCHLOSSEN,{saldo}"
        )
    return "\n".join(zeilen).encode()


@contextmanager
def kursanbieter(
    kurse: dict[str, str | None], isin: str = ISIN, waehrung: str = "EUR"
) -> Iterator[str]:
    """Nachgestellter Anbieter auf diesem Rechner; liefert seine Adresse aus Sicht des Backends.

    Er lauscht nur an der Adresse, die Docker den Containern als ``host.docker.internal`` nennt,
    und antwortet nur auf diese ISIN mit dem erfundenen Schlüssel.
    """

    class Bedienung(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            bekannt = self.path == f"/kurse/{isin}"
            erlaubt = self.headers.get("Authorization") == f"Bearer {KURSSCHLUESSEL}"
            zeilen = [{"tag": t, "schluss": k} for t, k in kurse.items()]
            inhalt = json.dumps({"waehrung": waehrung, "kurse": zeilen}).encode()
            self.send_response(404 if not bekannt else 200 if erlaubt else 401)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(inhalt)))
            self.end_headers()
            self.wfile.write(inhalt)

        def log_message(self, format: str, *args: object) -> None:
            """Kein Protokoll."""

    netz = ["docker", "network", "inspect", "bridge", "-f", "{{(index .IPAM.Config 0).Gateway}}"]
    gastgeber = subprocess.run(netz, check=True, capture_output=True, text=True).stdout.strip()
    server = HTTPServer((gastgeber, 0), Bedienung)
    faden = threading.Thread(target=server.serve_forever)
    faden.start()
    try:
        yield f"http://host.docker.internal:{server.server_port}/kurse/{{isin}}"
    finally:
        server.shutdown()
        server.server_close()
        faden.join()


def schalte_kursabruf_ein(person: Person, adresse: str) -> None:
    fundstellen = {"tag": "kurse.*.tag", "kurs": "kurse.*.schluss", "waehrung": "waehrung"}
    person.tue(
        "PUT",
        "/api/depot/kursabruf",
        {
            "passwort": person.passwort,
            "quelle": "eigene",
            "adresse": adresse,
            "schluessel": KURSSCHLUESSEL,
            "fundstellen": fundstellen,
        },
    )


def _rufe_kurse_ab(person: Person, papier: str) -> None:
    """Der Kurs von Hand bleibt, ein neuer Tag kommt dazu, einer aus der Zukunft und einer ohne
    Wert nicht. Der Kurs von heute ist vorläufig; der nächste Abruf ersetzt ihn (E-73)."""
    gestern, morgen = ((HEUTE + timedelta(days=n)).isoformat() for n in (-1, 1))
    kurse: dict[str, str | None] = {
        TAG: "53.00",
        gestern: None,
        HEUTE.isoformat(): "51.00",
        morgen: "99.00",
    }
    with kursanbieter(kurse) as adresse:
        schalte_kursabruf_ein(person, adresse)
        abruf = person.tue("POST", "/api/depot/kursabruf", {"anlass": "nachladen"})
        ergebnis = (abruf["neue_kurse"], abruf["verworfen"], abruf["meldung"])
        gleich(ergebnis, (1, 1, None), "Kursabruf")
        kurse[HEUTE.isoformat()] = "52.00"
        abruf = person.tue("POST", "/api/depot/kursabruf", {"anlass": "knopf"})
        gleich(abruf["neue_kurse"], 1, "Ersetzter vorläufiger Kurs")
    gespeichert = person.lies(f"/api/depot/wertpapiere/{papier}/kurse")
    gleich(
        [
            (k["tag"], k["kurs"], k["herkunft"], k["abweichend"], k["vorlaeufig"])
            for k in gespeichert
        ],
        [(HEUTE.isoformat(), "52", "quelle", None, True), (TAG, "52", "hand", "53", False)],
        "Kurse",
    )


def psql(befehl: str) -> str:
    """Einen Befehl in der Datenbank der laufenden Installation ausführen."""
    return subprocess.run(
        ["docker", "compose", "exec", "-T", "db", "psql", "-U", "postgres", "-d", "finanzmanager",
         "-v", "ON_ERROR_STOP=1", "-tAc", befehl],
        check=True, capture_output=True, text=True, cwd=ORDNER,
    ).stdout  # fmt: skip


def _rufe_dollarkurs_ab(person: Person, papier: str) -> None:
    """22 USD zum erfundenen Referenzkurs 1,1 sind 20 Euro. Weil Wechselkurse bis heute vorliegen,
    fragt das Backend die EZB nicht."""
    psql(
        "INSERT INTO wechselkurs (tag, waehrung, kurs)"
        f" VALUES ('{TAG}', 'USD', 1.1), ('{HEUTE}', 'USD', 1.2);"
        " INSERT INTO wechselkurs_stand (id, von, bis, geladen_tag)"
        f" VALUES (1, date '{TAG}' - 30, '{HEUTE}', '{HEUTE}')"
    )
    pfad = "/api/depot/kursabruf"
    person.tue("PUT", "/api/wechselkurse/zustimmung")
    person.tue("PUT", f"{pfad}/kennungen/{papier}", {"kennung": None, "waehrung": "USD"})
    with kursanbieter({TAG: "22.00"}, AUSZUGS_ISIN, "USD") as adresse:
        schalte_kursabruf_ein(person, adresse)
        abruf = person.tue("POST", pfad, {"anlass": "nachladen"})
    staende = {p["wertpapier_id"]: p["stand"] for p in abruf["papiere"]}
    gleich((staende[papier], abruf["ezb_meldung"]), ("neu", None), "Abruf in Dollar")
    [kurs] = person.lies(f"/api/depot/wertpapiere/{papier}/kurse")
    gleich(
        (kurs["kurs"], kurs["umrechnung"]),
        (
            "20",
            {
                "kurs": "22",
                "waehrung": "USD",
                "referenzkurs": "1.1",
                "tag": TAG,
                "vorlaeufig": False,
                "eigener": False,
            },
        ),
        "Umgerechneter Kurs",
    )


def _erkennt_falsches_papier(person: Person, papier: str) -> None:
    """Der letzte Kauf lag bei 12 Euro je Stück: 36 Euro fallen auf, 20 zum eigenen Wechselkurs
    nicht. Eine neue ISIN wird erst nach der Antwort auf die Frage gespeichert (E-81)."""
    test, wertpapier = "/api/depot/kursabruf/test", f"/api/depot/wertpapiere/{papier}"
    probe = {"wertpapier_id": papier, "kennung": None}
    with kursanbieter({HEUTE.isoformat(): "43.20"}, AUSZUGS_ISIN, "USD") as adresse:
        schalte_kursabruf_ein(person, adresse)
        auffaellig = person.tue("POST", test, probe)["auffaellig"]
        # Ein neuerer Kauf, der erst in der Datei steht, zählt beim Einlesen schon mit.
        spaeter = f"{HEUTE}T09:15:00Z,{KUERZEL},BUY - MARKET,1,EUR 30.00,EUR 30.00,EUR,1.0000"
        im_auszug = {**auszug(spaeter), "kuerzel": KUERZEL}
        mit_datei = person.tue("POST", test, {**probe, "auszug": im_auszug})["auffaellig"]
    gleich((auffaellig["preis"], auffaellig["faktor"]), ("12", "3"), "Auffälliger Kurs")
    gleich(mit_datei, None, "Vergleich mit dem Kauf aus dem Auszug")
    eigener = {"waehrung": "KWD", "tag": TAG, "kurs": "0.3215"}
    person.tue("POST", "/api/wechselkurse/eigene", eigener)
    with kursanbieter({HEUTE.isoformat(): "6.43"}, AUSZUGS_ISIN, "KWD") as adresse:
        schalte_kursabruf_ein(person, adresse)
        ergebnis = person.tue("POST", test, probe)
    gleich(
        (ergebnis["kurs"], ergebnis["umrechnung"]["eigener"], ergebnis["auffaellig"]),
        ("20", True, None),
        "Kurs zum eigenen Wechselkurs",
    )
    angaben = {"isin": ANDERE_ISIN, "name": "Muster Maschinenbau", "art": "aktie"}
    gleich(
        person.tue("PUT", wertpapier, angaben),
        {"gespeichert": False, "kennungen": 1, "kurse": 1},
        "Frage zur neuen ISIN",
    )
    # Dieselbe Frage bei einer anderen Zuordnung, mit Zahl und Zeitraum.
    gleich(
        person.tue(
            "PUT", f"/api/depot/kursabruf/kennungen/{papier}", {"kennung": None, "waehrung": "EUR"}
        ),
        {"gespeichert": False, "abgerufen": {"kurse": 1, "von": TAG, "bis": TAG}},
        "Frage zur anderen Zuordnung",
    )
    vergeben = person.anfrage("PUT", wertpapier, {**angaben, "isin": ISIN})
    gleich(vergeben[0], 409, "Schon vergebene ISIN")
    isins = {p["id"]: p["isin"] for p in person.lies("/api/depot/wertpapiere")}
    gleich(isins[papier], AUSZUGS_ISIN, "ISIN nach der Frage")


def auszug(*weitere: str) -> dict[str, str]:
    """Ein erfundener Auszug im Aufbau der Vorlage „Revolut“ (E-74)."""
    zeilen = [
        "Date,Ticker,Type,Quantity,Price per share,Total Amount,Currency,FX Rate",
        f"{TAG}T08:00:00Z,,CASH TOP-UP,,,EUR 100,EUR,1.0000",
        f"{TAG}T09:15:00.123456Z,{KUERZEL},BUY - MARKET,2.00000000,EUR 10.00,EUR 21,EUR,1.0000",
        f"{TAG}T10:15:00.123Z,{KUERZEL},SELL - MARKET,0.50000000,USD 22.00,USD 11,USD,1.1000",
        f"{TAG}T11:15:00Z,{KUERZEL},DIVIDEND,,,USD 1.10,USD,1.1000",
        f"{TAG}T12:15:00Z,{KUERZEL},STOCK SPLIT,1.00000000,,EUR 0,EUR,1.0000",
        *weitere,
    ]
    return {
        "vorlage": "revolut",
        "datei": base64.b64encode("\n".join(zeilen).encode()).decode(),
    }


def _uebernimm_auszug(person: Person, depot: str, daten: dict[str, str], soll: list[str]) -> None:
    """Vorschau mit den erwarteten Ständen der Zeilen, danach alle neuen übernehmen."""
    pfad = f"/api/depot/depots/{depot}/auszug"
    vorschau = person.tue("POST", f"{pfad}/vorschau", daten)
    gleich([z["stand"] for z in vorschau["zeilen"]], soll, "Zeilen des Auszugs")
    gleich(vorschau["ein_auszahlungen"], 1, "Ein- und Auszahlungen im Auszug")
    gleich(vorschau["unbekannt"], [{"art": "STOCK SPLIT", "anzahl": 1}], "Unbekannte Arten")
    neu = [{"nummer": z["nummer"]} for z in vorschau["zeilen"] if z["stand"] == "neu"]
    antwort = person.tue("POST", pfad, {**daten, "zeilen": neu})
    gleich(antwort["anzahl"], len(neu), "Übernommene Zeilen")


def _lies_auszug_ein(person: Person) -> dict[str, str]:
    """Zweimal eingelesen, einmal gezählt; auch ein stornierter Vorgang kommt nicht zurück."""
    d = "/api/depot"
    depot = person.lege_an(f"{d}/depots", name="Auszugsdepot")
    daten = auszug()
    erkannt = person.tue("POST", f"{d}/auszuege/erkennen", {"datei": daten["datei"]})
    gleich(erkannt, {"vorlage": "revolut"}, "Erkannte Vorlage")
    papier = person.tue(
        "PUT",
        f"{d}/auszuege/kuerzel",
        {
            "vorlage": "revolut",
            "kuerzel": KUERZEL,
            "neu": {"isin": AUSZUGS_ISIN, "name": "Muster Maschinenbau", "art": "aktie"},
        },
    )["wertpapier_id"]
    _uebernimm_auszug(person, depot, daten, ["neu"] * 3)
    excel = als_excel(base64.b64decode(daten["datei"]), "Quantity", "FX Rate")
    nochmal = person.tue(
        "POST",
        f"{d}/depots/{depot}/auszug/vorschau",
        {**daten, "datei": base64.b64encode(excel).decode()},
    )
    gleich([z["stand"] for z in nochmal["zeilen"]], ["vorhanden"] * 3, "Auszug aus Excel")
    vorgaenge = person.lies(f"{d}/depots/{depot}")["vorgaenge"]
    # Kauf 20 und Gebühr 1; Verkauf 11 USD und Ausschüttung 1,10 USD, je durch 1,1.
    gleich(
        {v["art"]: v["geldfluss"] for v in vorgaenge},
        {"kauf": "-21.00", "verkauf": "10.00", "ausschuettung": "1.00"},
        "Vorgänge aus dem Auszug",
    )
    [ertrag] = [v["id"] for v in vorgaenge if v["art"] == "ausschuettung"]
    person.tue("POST", f"{d}/vorgaenge/{ertrag}/storno")
    _uebernimm_auszug(person, depot, auszug(SPAETER), ["vorhanden"] * 3 + ["neu"])
    [position] = person.lies(f"{d}/depots/{depot}")["positionen"]
    gleich(position["stueck"], "1.75", "Bestand aus dem Auszug")
    return {"auszugsdepot": depot, "auszugspapier": papier}


def _nutzt_dollarkonto(ich: Person, sparen: str, akte: str) -> None:
    """Umtausch mit Gebühr, Einkauf und Zahlung auf die Akte in Dollar (E-77). Gebucht wird nur,
    was die Bank nennt; umgerechnet wird mit 1,1 am Tag der Umsätze und mit 1,2 heute."""
    k = "/api/konten"
    dollar = ich.lege_an(f"{k}/bankkonten", art="giro", name="Reisekasse", waehrung="USD")
    datei = kontoauszug(
        ("108.90", ERSTE, "Umtausch"),
        ("-11.00", "Straßencafé Muster", "Kaffee"),
        ("-22.00", GLAEUBIGER, f"Rate {AKTENZEICHEN}"),
        saldo="75.90",
        waehrung="USD",
    )
    # In ein Konto in Euro geht die Datei nicht; vorgeschlagen wird ein neues Unterkonto.
    [vorschlag] = lies_ein(ich, datei, sparen, vorschau=True)["konten"]
    gleich(
        (vorschlag["wahl"], vorschlag["waehrung"], vorschlag["unter_id"]),
        ("neu", "USD", sparen),
        "Auszug in anderer Währung",
    )
    lies_ein(ich, datei, dollar)
    umsatz = {
        u["betrag"]: u["id"]
        for u in ich.tue("POST", f"{k}/umsaetze/suche", {"konto_id": dollar})["umsaetze"]
    }
    abgang = ich.lege_an(f"{k}/bankkonten/{sparen}/umsaetze", buchungstag=TAG, betrag="-100.00")
    # 108,90 USD sind 99 Euro, also höchstens 5 % neben den 100 Euro: der einzige Vorschlag.
    [gegen] = ich.lies(f"{k}/umsaetze/{abgang}/vorschlaege")["umbuchungen"]
    gleich((gegen["umsatz_id"], gegen["empfohlen"]), (umsatz["108.90"], True), "Umtausch")
    kategorie = next(x["id"] for x in ich.lies(f"{k}/kategorien") if x["name"] == "Wohnen")
    ich.tue(
        "POST",
        f"{k}/umsaetze/{abgang}/umbuchung",
        {
            "gegenumsatz_id": umsatz["108.90"],
            "gebuehr": {"betrag": "1.00", "kategorie_id": kategorie},
        },
    )
    # Laut Abrechnung 20,15 Euro, zum EZB-Kurs wären es 20.
    rate = f"{k}/umsaetze/{umsatz['-22.00']}"
    [vorschlag] = ich.tue("POST", f"{rate}/vorschlaege", {"euro_betrag": "20.15"})["zahlungen"]
    teil = {"ziel": vorschlag["ziel"], "betrag": "20.15", "buchung_id": None}
    gleich(vorschlag["ziel"], akte, "Akte zur Zahlung in Dollar")
    ich.tue(
        "POST",
        f"{rate}/verknuepfung",
        {"quelle": vorschlag["quelle"], "euro_betrag": "20.15", "teile": [teil]},
    )
    [konto] = [x for x in ich.lies(f"{k}/bankkonten") if x["id"] == dollar]
    # 108,90 - 11 - 22 = 75,90 USD, durch 1,2 = 63,25 Euro
    gleich((konto["stand"], konto["umrechnung"]["betrag"]), ("75.90", "63.25"), "Dollarkonto")
    # 800 Miete + 1 Gebühr + 11 / 1,1; der Umtausch selbst zählt nicht.
    monat = ich.lies(f"{k}/monat", stichtag=TAG)
    gleich((monat["einnahmen"], monat["ausgaben"]), ("2000.00", "811.00"), "Monat mit Dollar")
    # Für Währungen ohne Kurs der EZB trägt die Person einen ein; nur sie sieht ihn.
    ich.tue("POST", "/api/wechselkurse/eigene", {"waehrung": "KWD", "tag": TAG, "kurs": "0.3215"})


def _liest_toepfe_ein(ich: Person) -> None:
    """Eine Datei legt Konten und Töpfe an; die nächste überschneidet sich und bringt einen neuen
    Topf. Ein Abgang, der zu zwei Töpfen passt, bleibt offen, und die Summe stimmt (E-78)."""
    k = "/api/konten"
    datei = topfauszug(*TOPFUMSAETZE)
    plan = lies_ein(ich, datei, vorschau=True)
    gleich(
        [(x["wahl"], x["plan"]["nachher"]["stand_heute"]) for x in plan["konten"]],
        [("neu", "445.50"), ("neu", "40.00")],
        "Erkannte Konten",
    )
    gleich((plan["umbuchungen"], plan["luecken"]), (3, []), "Umbuchungen in einer Datei")
    lies_ein(ich, datei)
    for excel in (als_excel(datei), als_excel(datei, "Betrag", "Gebühr", "Kontostand")):
        gleich(lies_ein(ich, excel)["neu"], 0, "Neue Umsätze aus Excel")
    alles = topfauszug(*TOPFUMSAETZE, *TOPFUMSAETZE_SPAETER)
    plan = lies_ein(ich, alles, vorschau=True)
    gleich(
        [(x["weg"], x["plan"]["neu"], x["plan"]["bekannt"]) for x in plan["konten"]],
        [("bekannt", 2, 5), ("bekannt", 2, 3)],
        "Überschneidung mit dem früheren Auszug",
    )
    toepfe = {t["name"]: (t["wahl"], t["stand"]) for t in plan["konten"][1]["plan"]["toepfe"]}
    gleich(
        toepfe,
        {
            "Wintermantel": ("vorhanden", "10.00"),
            "Zahnarzt": ("vorhanden", "30.00"),
            "Lastenrad": ("neu", "20.00"),
        },
        "Töpfe des zweiten Auszugs",
    )
    lies_ein(ich, alles)
    konten = ich.lies(f"{k}/bankkonten")
    [erspartes] = [x for x in konten if x["stand_mit_toepfen"] == "55.00"]
    [giro] = [x for x in konten if x["id"] == erspartes["hauptkonto_id"]]
    # 10 + 30 + 20 in den Töpfen, 5 weniger noch nicht zugeordnet
    gleich(
        (erspartes["stand"], giro["stand"], giro["summe"]["betrag"]),
        ("-5.00", "430.50", "485.50"),
        "Konto mit Töpfen",
    )


def _nennt_gegenseiten(ich: Person) -> None:
    """Eigene Konten, die nur als Gegenseite vorkommen: eines beim Einlesen anlegen, eines danach
    beantworten, zurücknehmen und anders beantworten. Kein Kontostand ändert sich dadurch (E-80)."""
    k, g = "/api/konten", "/api/konten/gegenseiten"
    namen = [INHABERIN, f"{INHABERIN} Erfunden"]
    for name in namen:
        ich.tue("POST", f"{g}/namen", {"name": name})
    datei = topfauszug(*TOPFUMSAETZE, *TOPFUMSAETZE_SPAETER, *GEGENSEITEN)
    monat = ich.lies(f"{k}/monat", stichtag=TAG)
    vorschlaege = {v["texte"][0]: v for v in lies_ein(ich, datei, vorschau=True)["gegenseiten"]}
    gleich(set(vorschlaege), {x[2] for x in GEGENSEITEN}, "Vorschläge beim Einlesen")
    geldmarkt = vorschlaege["Nach EUR Geldmarktinvest"]
    neu = {x: geldmarkt[x] for x in ("name", "art", "waehrung", "hauptkonto_id")}
    lies_ein(
        ich,
        datei,
        gegenseiten=({"kennung": geldmarkt["kennung"], "antwort": "konto", "neu": neu},),
    )
    [konto] = [x for x in ich.lies(f"{k}/bankkonten") if x["stand_fehlt"]]
    gleich(
        (konto["name"], konto["umschichtungen"]),
        (geldmarkt["name"], [{"waehrung": "EUR", "hinein": "10.00", "heraus": "0.00"}]),
        "Konto ohne bekannten Stand",
    )
    offene = {v["texte"][0]: v for v in ich.lies(g)["vorschlaege"]}
    gleich(set(offene), {"Auf Anlagekonto", f"To {INHABERIN}"}, "Vorschläge nach dem Einlesen")
    selbst, offen = offene[f"To {INHABERIN}"], offene["Auf Anlagekonto"]
    # Dieselbe Bank, Art und Währung, trotzdem eine andere Geldanlage.
    gleich(offen["passende_konten"], [], "Passendes Konto zum Anlagekonto")
    gleich((selbst["grund"], selbst["passende_konten"]), ("name", []), "Name mit Vorsilbe")
    ich.tue("POST", g, {"kennung": selbst["kennung"], "antwort": "umschichtung"})
    antwort = {"kennung": offen["kennung"], "antwort": "umschichtung"}
    eintrag = ich.tue("POST", g, antwort)
    gleich(eintrag["eingeordnet"], 1, "Eingeordnete Umsätze")
    gleich(ich.lies(f"{k}/monat", stichtag=TAG), monat, "Monat mit Umschichtungen")
    ich.tue("POST", f"{g}/{eintrag['id']}/rueckgaengig")
    ich.tue("POST", g, {**antwort, "antwort": "fremd"})
    danach = ich.lies(g)
    gleich(
        ({n["name"] for n in danach["namen"]}, danach["vorschlaege"]), (set(namen), []), "Danach"
    )
    gleich(
        {b["antwort"] for b in danach["beantwortet"]},
        {"konto", "umschichtung", "fremd"},
        "Antworten",
    )


def _importiert_fuer_akten(ich: Person) -> None:
    """Dieselben Zahlungen als CSV und als Excel-Datei (E-79)."""
    i = "/api/import"
    profil = ich.lege_an(
        f"{i}/csv-profile",
        name="Musterbank", spalte_buchungstag="Tag", spalte_betrag="Betrag",
        spalten_verwendungszweck=["Zweck"], spalte_gegen_name="Name", trennzeichen=",",
        datumsformat="%Y-%m-%d", dezimaltrennzeichen=".", tausendertrennzeichen=None,
    )  # fmt: skip
    datei = f"Tag,Betrag,Name,Zweck\n{TAG},-12.50,{VERMIETER},Müll\n{TAG},-3.40,Laden,Brot\n"
    zahlungen = [
        [
            (z["position"], z["datum"], z["betrag"], z["gegen_name"], z["verwendungszweck"])
            for z in lauf["zeilen"]
        ]
        for lauf in (
            ich.tue("POST", f"{i}/laeufe", inhalt, dateiformat="csv", profil_id=profil)
            for inhalt in (datei.encode(), als_excel(datei.encode(), "Betrag"))
        )
    ]
    gleich(len(zahlungen[0]), 2, "Zahlungen aus der CSV-Datei")
    gleich(zahlungen[1], zahlungen[0], "Zahlungen aus Excel")


def stand(person: Person) -> dict[str, Any]:
    """Alles, was die Person in den Modulen sieht; zum Vergleich vor und nach einem Schritt."""
    v, f, d = "/api/verbindlichkeiten", "/api/forderungen/forderungen", "/api/depot/depots"
    papiere = person.lies("/api/depot/wertpapiere")
    return {
        "akten": person.lies(f"{v}/akten"),
        "akte": [person.lies(f"{v}/akten/{a['id']}") for a in person.lies(f"{v}/akten")],
        "konten": person.lies("/api/konten/bankkonten"),
        "umsaetze": person.tue("POST", "/api/konten/umsaetze/suche", {}),
        "kategorien": person.lies("/api/konten/kategorien"),
        "gegenseiten": person.lies("/api/konten/gegenseiten"),
        "wechselkurse": person.lies("/api/wechselkurse"),
        "monat": person.lies("/api/konten/monat", stichtag=TAG),
        "forderungen": [person.lies(f"{f}/{x['id']}") for x in person.lies(f)],
        "depots": [person.lies(f"{d}/{x['id']}") for x in person.lies(d)],
        # Mit Ziel und Grenze (E-82)
        "auswertungen": [
            person.lies(f"{d}/{x['id']}/auswertung", stichtag=HEUTE.isoformat())
            for x in person.lies(d)
        ],
        "verlauf": person.lies("/api/depot/verlauf"),
        "widgets": person.lies("/api/dashboard"),
        # Zeigt, welche Zeilen das Programm wiedererkennt und welches Kürzel es kennt (E-74).
        "auszuege": [
            person.tue("POST", f"{d}/{x['id']}/auszug/vorschau", auszug(SPAETER))
            for x in person.lies(d)
        ],
        "wertpapiere": papiere,
        "kurse": [person.lies(f"/api/depot/wertpapiere/{p['id']}/kurse") for p in papiere],
        "posten": person.lies("/api/liquiditaet/posten"),
        "vorschau": person.lies("/api/liquiditaet/vorschau"),
        "staende": person.lies("/api/liquiditaet/staende"),
        "vermoegen": person.lies("/api/vermoegen"),
    }


def unveraendert(name: str, person: Person) -> None:
    jetzt, vorher = stand(person), gemerkt(name)
    for teil, wert in vorher.items():
        if jetzt[teil] != wert:
            fehler(f"{person.name}: {teil} hat sich geändert.\nvorher {wert}\njetzt  {jetzt[teil]}")


# --- Schritte ------------------------------------------------------------------------------------


def start() -> None:
    if (QUELLE / ".env").exists():
        fehler("Es gibt schon eine .env; der Ablauf beginnt mit einem neuen Testbetrieb.")
    subprocess.run(["./ausprobieren.sh"], cwd=QUELLE, check=True, stdout=subprocess.DEVNULL)
    [code] = [
        zeile.partition("=")[2]
        for zeile in (QUELLE / ".env").read_text(encoding="utf-8").splitlines()
        if zeile.startswith("FINANZMANAGER_EINMALCODE=")
    ]
    richte_ein(code)


def richte_ein(einmalcode: str) -> None:
    person = Person(ERSTE, ERSTES_PASSWORT)
    angaben = {"bundesland": "SH", "anmeldename": ERSTE, "passwort": ERSTES_PASSWORT}
    antwort = person.tue("POST", "/api/haushalt", {**angaben, "einmalcode": einmalcode})
    person.uebernimm_sitzung(antwort)
    person.bestaetige_schluessel(antwort)


def haushalt() -> None:
    """Beträge von Hand gerechnet, siehe die Kommentare an den Prüfungen."""
    ich = erste()
    v, k, f, d = "/api/verbindlichkeiten", "/api/konten", "/api/forderungen", "/api/depot"
    # Schon vorhandene Akten und Konten (Job „Update vom letzten Release“) zählen in der Lage mit.
    schulden_vorher = Decimal(lage(ich).get("Verbindlichkeiten", "0"))
    konten_vorher = {x["id"]: x["stand"] for x in ich.lies(f"{k}/bankkonten")}
    guthaben_vorher = Decimal(lage(ich).get("Konten", "0"))

    glaeubiger = ich.lege_an(f"{v}/glaeubiger", name=GLAEUBIGER, iban=IBAN_GLAEUBIGER)
    akte = ich.lege_an(f"{v}/akten", glaeubiger_id=glaeubiger, aktenzeichen_glaeubiger=AKTENZEICHEN)
    ich.lege_an(
        f"{v}/akten/{akte}/bestandteile",
        kennung="HF-1", art="hauptforderung", betrag="1000.00", entstanden_am=ANFANG,
    )  # fmt: skip
    forderung = ich.lege_an(
        f"{f}/forderungen",
        schuldner={"name": SCHULDNER},
        bezeichnung="Darlehen Umzug",
        bestandteile=[
            {
                "art": "hauptforderung",
                "betrag": "300.00",
                "entstanden_am": ANFANG,
                "faellig_am": ANFANG,
            }
        ],
    )
    giro = ich.lege_an(
        f"{k}/bankkonten",
        art="giro", name="Haushaltskonto", bekannter_stand="1000.00", bekannt_am=ANFANG,
    )  # fmt: skip
    sparen = ich.lege_an(
        f"{k}/bankkonten", art="sparen", name=GEHEIM, bekannter_stand="0.00", bekannt_am=ANFANG
    )
    depot = ich.lege_an(f"{d}/depots", name="Altersvorsorge Lang")
    papier = ich.lege_an(f"{d}/wertpapiere", isin=ISIN, name="Weltfonds", art="etf")
    ich.lege_an(
        f"{d}/depots/{depot}/vorgaenge",
        art="kauf", tag=TAG, wertpapier_id=papier, stueck="10", betrag="490.00", gebuehr="10.00",
    )  # fmt: skip
    ich.tue("POST", f"{d}/wertpapiere/{papier}/kurse", {"tag": TAG, "kurs": "52.00"})
    _rufe_kurse_ab(ich, papier)

    # Der Auszug enthält alles, was die Module angeht, und zwei gewöhnliche Umsätze.
    lies_ein(
        ich,
        kontoauszug(
            ("2000.00", ARBEITGEBER, "Gehalt"),
            ("-800.00", VERMIETER, "Miete"),
            ("-50.00", GLAEUBIGER, f"Rate {AKTENZEICHEN}"),
            ("-200.00", ERSTE, "Rücklage"),
            ("100.00", SCHULDNER, "Rückzahlung Umzug"),
            ("-500.00", "Depotbank Muster", "Wertpapierabrechnung"),
            ("5.00", "Depotbank Muster", f"Ertrag {ISIN}"),
        ),
        giro,
    )
    ruecklage = ich.lege_an(
        f"{k}/bankkonten/{sparen}/umsaetze", buchungstag=TAG, betrag="200.00", gegenueber=ERSTE
    )
    liste = ich.tue("POST", f"{k}/umsaetze/suche", {"konto_id": giro})["umsaetze"]
    umsatz = {u["betrag"]: u["id"] for u in liste}
    gleich(len(umsatz), 7, "Umsätze im Auszug")

    def ordne_zu(betrag: str, quelle: str, empfohlen: bool) -> None:
        """Den einzigen Vorschlag der Quelle übernehmen, wie die Oberfläche es tut."""
        alle = ich.lies(f"{k}/umsaetze/{umsatz[betrag]}/vorschlaege")["zahlungen"]
        passend = [z for z in alle if z["quelle"] == quelle]
        gleich([z["empfohlen"] for z in passend], [empfohlen], f"Vorschläge für {betrag}")
        teil = {
            "ziel": passend[0]["ziel"],
            "betrag": betrag.lstrip("-"),
            "buchung_id": passend[0]["buchung_id"],
        }
        ich.tue(
            "POST",
            f"{k}/umsaetze/{umsatz[betrag]}/verknuepfung",
            {"quelle": quelle, "teile": [teil]},
        )

    ordne_zu("-50.00", "verbindlichkeiten.akte", True)
    ordne_zu("100.00", "forderungen.forderung", True)
    ordne_zu("-500.00", "depot.vorgang", True)
    ordne_zu("5.00", "depot.vorgang", False)
    ich.tue("POST", f"{k}/umsaetze/{umsatz['-200.00']}/umbuchung", {"gegenumsatz_id": ruecklage})
    kategorien = {x["name"]: x["id"] for x in ich.lies(f"{k}/kategorien")}
    ich.tue(
        "PUT",
        f"{k}/umsaetze/{umsatz['-800.00']}/kategorien",
        {"teile": [{"kategorie_id": kategorien["Wohnen"], "betrag": "-800.00"}]},
    )
    beginn = (HEUTE.replace(day=1) + timedelta(days=32)).replace(day=1).isoformat()
    for bezeichnung, richtung, betrag in (
        ("Gehalt", "einnahme", "2000.00"),
        ("Miete", "ausgabe", "800.00"),
    ):
        ich.lege_an(
            "/api/liquiditaet/posten",
            bezeichnung=bezeichnung, richtung=richtung, betrag=betrag, rhythmus="monatlich",
            beginn=beginn,
        )  # fmt: skip
    ich.lege_an(
        "/api/liquiditaet/staende", stichtag=TAG, einmalsumme="400.00", notiz="Reserve Umzug"
    )
    ich.lege_an(
        f"{d}/depots/{depot}/sparplaene",
        wertpapier_id=papier, betrag="25.00", rhythmus="monatlich", beginn=beginn,
    )  # fmt: skip
    # Vier Wochen lang täglich: zwanzig Raten, immer von Montag bis Freitag.
    ende = (date.fromisoformat(beginn) + timedelta(days=27)).isoformat()
    ich.lege_an(
        f"{d}/depots/{depot}/sparplaene",
        wertpapier_id=papier, betrag="1.00", rhythmus="taeglich", beginn=beginn, ende=ende,
    )  # fmt: skip

    _liest_aeltere_umsaetze_ein(ich, giro)
    # 1000 + 2000 - 800 - 50 - 200 + 100 - 500 + 5 = 1555
    konten = {x["id"]: x["stand"] for x in ich.lies(f"{k}/bankkonten")}
    gleich(konten, {**konten_vorher, giro: "1555.00", sparen: "200.00"}, "Kontostände")
    # Nur Gehalt und Miete zählen als Einnahme und Ausgabe; alles andere gehört woandershin.
    monat = ich.lies(f"{k}/monat", stichtag=TAG)
    gleich((monat["einnahmen"], monat["ausgaben"]), ("2000.00", "800.00"), "Monat")
    # 1000 - 50, 300 - 100, 10 Stück zu 52
    soll = {
        "Konten": guthaben_vorher + 1755,
        "Verbindlichkeiten": schulden_vorher - 950,
        "Eigene Forderungen": Decimal("200.00"),
        "Depot": Decimal("520.00"),
    }
    gleich(
        {n: Decimal(b) for n, b in lage(ich).items() if n in soll}, soll, "Vermögen und Schulden"
    )
    # Kauf mit Gebühr 500, Kurswert 520; die Ausschüttung ist erfasst.
    stand_depot = ich.lies(f"{d}/depots/{depot}")
    gleich(stand_depot["positionen"][0]["gewinn"], "20.00", "Gewinn im Depot")
    gleich([a["netto"] for a in stand_depot["ausschuettungen"]], ["5.00"], "Ausschüttungen")
    _wertet_depot_aus(ich, f"{d}/depots/{depot}")
    _zeigt_verlauf(ich)
    # Die Vorschau rechnet Posten und Sparplan: 2000 - 800 - 25, ohne Raten der Akte.
    vorschau = ich.lies("/api/liquiditaet/vorschau")
    voll = [m for m in vorschau["monate"] if m["voll"]]
    gleich({m["ueberschuss"] for m in voll[1:3]}, {"1175.00"}, "Vorschau")
    raten = [
        (s["anzahl"], s["betrag"]) for s in vorschau["schritte"] if "Sparplan" in s["herkunft"]
    ]
    gleich(raten[:2], [(21, "45.00"), (1, "25.00")], "Raten der Sparpläne")
    gleich(ich.lies(f"{k}/vorschlaege"), [], "Offene Vorschläge")
    aus_auszug = _lies_auszug_ein(ich)
    _rufe_dollarkurs_ab(ich, aus_auszug["auszugspapier"])
    _erkennt_falsches_papier(ich, aus_auszug["auszugspapier"])
    _nutzt_dollarkonto(ich, sparen, akte)
    # Wie oben, dazu 100 Euro weniger gespart, 63,25 Euro in Dollar und 20,15 auf die Akte gezahlt
    neu = lage(ich)
    gleich(
        (Decimal(neu["Konten"]), Decimal(neu["Verbindlichkeiten"])),
        (soll["Konten"] - 100 + Decimal("63.25"), soll["Verbindlichkeiten"] + Decimal("20.15")),
        "Vermögen und Schulden mit Dollar",
    )
    _liest_toepfe_ein(ich)
    gleich(
        Decimal(lage(ich)["Konten"]),
        Decimal(neu["Konten"]) + Decimal("485.50"),
        "Vermögen mit Töpfen",
    )
    _nennt_gegenseiten(ich)
    gleich(Decimal(lage(ich)["Konten"]), Decimal(neu["Konten"]) + 455, "Vermögen mit Gegenseiten")
    _importiert_fuer_akten(ich)
    merke("ids", {**aus_auszug, "giro": giro, "sparen": sparen, "akte": akte,
                  "forderung": forderung, "depot": depot, "papier": papier, "miete": umsatz["-800.00"]})  # fmt: skip
    print("Haushalt über alle Module angelegt; jeder Betrag zählt einmal.")


def _wertet_depot_aus(ich: Person, depot: str) -> None:
    """Auswertung mit eigenem Ziel und eigener Grenze (Fachkonzept E-82)."""
    ich.tue("PUT", f"{depot}/ziel", {"betrag": "1.00"})
    ich.tue("PUT", f"{depot}/grenze", {"prozent": "40"})
    werte = ich.lies(f"{depot}/auswertung")
    [zeile] = werte["zeilen"]
    gleich(
        (zeile["anteil"]["anzeige"], zeile["gewinn_prozent"]["anzeige"], zeile["ueber_grenze"]),
        ("100", "4", True),
        "Zeile der Auswertung",
    )
    # 5 Euro in zwölf Monaten sind 0,42 im Monat und 0,96 % von 520 Euro Kurswert.
    ziel = werte["ziel_angekommen"]
    gleich(
        (werte["im_monat"]["angekommen"], ziel["erreicht"], ziel["ueberschlag"]),
        ("0.42", 41, "1200.00"),
        "Ertrag und Ziel",
    )


def _zeigt_verlauf(ich: Person) -> None:
    """Wertverlauf der Depots (Fachkonzept E-83): heute dieselbe Summe wie im Vermögen und in der
    Liste der Depots; auf der Übersicht steht er nicht."""
    kennungen = [w["kennung"] for w in ich.lies("/api/dashboard")]
    gleich([k for k in kennungen if k.startswith("depot.")], [], "Depot auf der Übersicht")
    verlauf = ich.lies("/api/depot/verlauf")
    depots = ich.lies("/api/depot/depots")
    gleich(any(d["hat_vorgang"] for d in depots), True, "Vorgang in einem Depot")
    gleich(verlauf["summe"]["kurswert"], lage(ich)["Depot"], "Kurswert im Verlauf")
    gleich(
        sum(Decimal(d["kurswert"]) for d in depots),
        Decimal(verlauf["summe"]["kurswert"]),
        "Kurswert je Depot im Verlauf",
    )
    for linie in verlauf["linien"]:
        gleich(linie["punkte"][-1]["tag"], HEUTE.isoformat(), "Letzter Punkt im Verlauf")


def _liest_aeltere_umsaetze_ein(ich: Person, giro: str) -> None:
    """Umsätze lange vor dem angegebenen Kontostand: Nur Beginn und Anfangsbestand ändern sich."""
    alt = ("-120.00", "Stadtwerke Muster", "Abschlag")
    datei = kontoauszug(alt, tag=AELTER, saldo="990.00")
    [falsch] = lies_ein(ich, datei, giro, vorschau=True)["konten"]
    gleich(
        falsch["plan"]["abweichung"]["differenz"],
        "-10.00",
        "Differenz zum falschen Saldo der Datei",
    )
    datei = kontoauszug(alt, tag=AELTER, saldo="1000.00")
    plan = lies_ein(ich, datei, giro, vorschau=True)["konten"][0]["plan"]
    # 1000 + 120; der Stand heute bleibt
    soll = {"anfang_am": AELTER, "anfangsbestand": "1120.00", "stand_heute": "1555.00"}
    gleich((plan["nachher"], plan["abweichung"]), (soll, None), "Vorschau des älteren Auszugs")
    lies_ein(ich, datei, giro)
    [konto] = [x for x in ich.lies("/api/konten/bankkonten") if x["id"] == giro]
    ist = {"anfang_am": konto["anfang_am"], "anfangsbestand": konto["anfangsbestand"]}
    gleich({**ist, "stand_heute": konto["stand"]}, soll, "Konto nach dem älteren Auszug")


def zweite_person() -> None:
    ich, ids = erste(), gemerkt("ids")
    einladung = ich.tue("POST", "/api/einladungen", {"betriebsart": "haushalt_gemeinsam"})
    andere = Person(ZWEITE, ZWEITES_PASSWORT)
    angaben = {"anmeldename": ZWEITE, "passwort": ZWEITES_PASSWORT}
    antwort = andere.tue(
        "POST",
        "/api/einladung/annahme",
        {"einladungscode": einladung["einladungscode"], **angaben},
    )
    andere.uebernimm_sitzung(antwort)
    andere.bestaetige_schluessel(antwort)
    gleich(ich.lies("/api/haushalt")["betriebsart"], "haushalt_gemeinsam", "Betriebsart")

    # Akten gehören allen, alles Neue nur, wer es anlegt.
    gleich([a["id"] for a in andere.lies("/api/verbindlichkeiten/akten")], [ids["akte"]], "Akten")
    _sieht_nichts_neues(andere, ids)
    # Liquiditätsstände folgen weiter E-61: außerhalb des getrennten Haushalts sehen sie alle.
    gleich([x["eigen"] for x in andere.lies("/api/liquiditaet/staende")], [False], "Stände")
    # 1000 - 50 - 20,15
    gleich(lage(andere), {"Verbindlichkeiten": "-929.85"}, "Vermögen der zweiten Person")

    # „Für alle im Haushalt sichtbar“: lesen ja, ändern nein. Das zweite Konto bleibt verborgen.
    [konto] = [x for x in ich.lies("/api/konten/bankkonten") if x["id"] == ids["giro"]]
    felder = ("art", "name", "bank", "iban", "bekannter_stand", "bekannt_am")
    ich.tue(
        "PUT",
        f"/api/konten/bankkonten/{ids['giro']}",
        {**{x: konto[x] for x in felder}, "sichtbar": True},
    )
    _liest_nur_das_sichtbare_konto(andere, ids)

    # Eigenes der zweiten Person; die erste, obwohl Verwalterin, sieht davon nichts.
    vorher = stand(ich)
    andere.lege_an(
        "/api/konten/bankkonten",
        art="bargeld", name=GEHEIM, bekannter_stand="70.00", bekannt_am=ANFANG,
    )  # fmt: skip
    andere.lege_an(
        "/api/forderungen/forderungen",
        schuldner={"name": SCHULDNER},
        bezeichnung="Fahrrad",
        bestandteile=[{"art": "hauptforderung", "betrag": "80.00", "faellig_am": ANFANG}],
    )
    eigenes = andere.lege_an("/api/depot/depots", name="Altersvorsorge Lang")
    fremd = andere.tue("POST", f"/api/depot/depots/{eigenes}/auszug/vorschau", auszug())
    gleich([k["wertpapier_id"] for k in fremd["kuerzel"]], [None], "Fremde Zuordnung")
    fremd = lies_ein(andere, topfauszug(*TOPFUMSAETZE), vorschau=True)["konten"]
    gleich([(k["weg"], k["konto_id"]) for k in fremd], [("neu", None)] * 2, "Fremde Konten")
    merke("erste", vorher)
    unveraendert("erste", ich)
    print("Zwei Personen, gemeinsamer Haushalt: Jede sieht nur, was sie sehen darf.")


def _sieht_nichts_neues(person: Person, ids: dict[str, str]) -> None:
    for pfad in (
        "/api/konten/bankkonten",
        "/api/konten/vorschlaege",
        "/api/konten/gegenseiten/namen",
        "/api/forderungen/forderungen",
        "/api/depot/depots",
        "/api/depot/wertpapiere",
        "/api/liquiditaet/posten",
    ):
        gleich(person.lies(pfad), [], f"{pfad} für {person.name}")
    verlauf = person.lies("/api/depot/verlauf")
    gleich([verlauf[x] for x in ("je_depot", "linien", "ohne_kurs")], [[]] * 3, "Fremder Verlauf")
    gegenseiten = person.lies("/api/konten/gegenseiten")
    gleich([x for liste in gegenseiten.values() for x in liste], [], "Fremde Gegenseiten")
    gleich(person.lies("/api/depot/kursabruf")["eingeschaltet"], False, "Fremder Kursabruf")
    kurse = person.lies("/api/wechselkurse")
    gleich((kurse["zugestimmt"], kurse["eigene"]), (False, []), "Fremde Wechselkurse")
    gleich(person.tue("POST", "/api/konten/umsaetze/suche", {})["anzahl"], 0, "Fremde Umsätze")
    for pfad in (
        f"/api/forderungen/forderungen/{ids['forderung']}",
        f"/api/depot/depots/{ids['depot']}",
        f"/api/depot/depots/{ids['depot']}/auswertung",
        f"/api/depot/wertpapiere/{ids['papier']}/kurse",
        f"/api/konten/umsaetze/{ids['miete']}/vorschlaege",
    ):
        gleich(person.anfrage("GET", pfad)[0], 404, f"{pfad} für {person.name}")
    fremd = f"/api/depot/depots/{ids['auszugsdepot']}/auszug"
    zuordnung = {"vorlage": "revolut", "kuerzel": KUERZEL, "wertpapier_id": ids["auszugspapier"]}
    for methode, pfad, koerper in (
        ("POST", f"{fremd}/vorschau", auszug()),
        ("POST", f"{fremd}/bestand", {**auszug(), "zeilen": [{"nummer": 3}]}),
        ("POST", fremd, {**auszug(), "zeilen": [{"nummer": 3}]}),
        ("PUT", "/api/depot/auszuege/kuerzel", zuordnung),
        ("PUT", f"/api/depot/depots/{ids['depot']}/ziel", {"betrag": "2.00"}),
        ("PUT", f"/api/depot/depots/{ids['depot']}/grenze", {"prozent": "10"}),
    ):
        gleich(person.anfrage(methode, pfad, koerper)[0], 404, f"{pfad} für {person.name}")


def _liest_nur_das_sichtbare_konto(person: Person, ids: dict[str, str]) -> None:
    konten = [x for x in person.lies("/api/konten/bankkonten") if not x["eigen"]]
    gleich([(x["id"], x["stand"]) for x in konten], [(ids["giro"], "1555.00")], "Sichtbares Konto")
    umsaetze = person.tue("POST", "/api/konten/umsaetze/suche", {"konto_id": ids["giro"]})
    gleich(umsaetze["anzahl"], 8, "Umsätze im sichtbaren Konto")
    status, _ = person.anfrage("POST", f"/api/konten/umsaetze/{ids['miete']}/storno")
    if status not in (403, 404):
        fehler(f"Ein fremder Umsatz ließ sich stornieren oder antwortet {status}.")


def getrennt() -> None:
    ich, andere, ids = erste(), zweite(), gemerkt("ids")
    ich.tue("PUT", "/api/haushalt/betriebsart", {"betriebsart": "haushalt_getrennt"})
    gleich(andere.lies("/api/verbindlichkeiten/akten"), [], "Akten nach dem Wechsel")
    gleich(
        andere.anfrage("GET", f"/api/verbindlichkeiten/akten/{ids['akte']}")[0], 404, "Fremde Akte"
    )
    gleich(andere.lies("/api/liquiditaet/staende"), [], "Stände nach dem Wechsel")
    _liest_nur_das_sichtbare_konto(andere, ids)
    gleich(len(andere.lies("/api/forderungen/forderungen")), 1, "Eigene Forderungen")
    unveraendert("erste", ich)
    print("Getrennter Haushalt: Die Akte ist verborgen, das sichtbare Konto lesbar.")


def _aendere(ich: Person, andere: Person, ids: dict[str, str]) -> None:
    """In jedem neuen Modul etwas ändern, das die Wiederherstellung zurücknehmen muss."""
    ich.tue("PUT", f"/api/depot/depots/{ids['depot']}/ziel", {"betrag": None})
    ich.tue("POST", f"/api/konten/umsaetze/{ids['miete']}/storno")
    ich.tue(
        "POST",
        f"/api/forderungen/forderungen/{ids['forderung']}/zahlungen",
        {"betrag": "20.00", "datum": HEUTE.isoformat()},
    )
    ich.lege_an(
        f"/api/depot/depots/{ids['depot']}/vorgaenge", art="gebuehr", tag=TAG, gebuehr="3.00"
    )
    andere.lege_an(
        "/api/liquiditaet/posten",
        bezeichnung="Kurs", richtung="ausgabe", betrag="9.00", rhythmus="monatlich", beginn=TAG,
    )  # fmt: skip


def wiederherstellen() -> None:
    ich, andere, ids = erste(), zweite(), gemerkt("ids")
    merke("erste", stand(ich))
    merke("zweite", stand(andere))
    subprocess.run(["./sichern.sh"], check=True, stdin=subprocess.DEVNULL)
    datei = max(Path("sicherungen").glob("finanzmanager-*.sicherung"))
    inhalt = datei.read_bytes().lower()
    for wert in PERSOENLICH:
        if wert.lower().encode() in inhalt:
            fehler("Die Sicherung enthält Klartext.")
    _aendere(ich, andere, ids)
    subprocess.run(
        ["./wiederherstellen.sh", str(datei)],
        check=True,
        input=f"{ERSTES_PASSWORT}\nja\n",
        text=True,
    )
    unveraendert("erste", erste())
    unveraendert("zweite", zweite())
    # Was schon im Depot war, erkennt das Programm auch nach der Wiederherstellung.
    pfad = f"/api/depot/depots/{ids['auszugsdepot']}/auszug/vorschau"
    zeilen = erste().tue("POST", pfad, auszug(SPAETER))["zeilen"]
    gleich({z["stand"] for z in zeilen}, {"vorhanden"}, "Auszug nach der Wiederherstellung")
    konten = lies_ein(erste(), topfauszug(*TOPFUMSAETZE), vorschau=True)["konten"]
    gleich([k["plan"]["neu"] for k in konten], [0, 0], "Töpfe nach der Wiederherstellung")
    # Zugangsdaten bringt eine Sicherung nicht zurück; die Kurse sind da.
    gleich(erste().lies("/api/depot/kursabruf")["eingeschaltet"], False, "Kursabruf danach")
    print("Nach der Wiederherstellung sehen beide genau den gesicherten Stand.")


def entfernen() -> None:
    ich, andere = erste(), zweite()
    for person in (ich, andere):
        schalte_kursabruf_ein(person, "https://kurse.example/{isin}")
    [ziel] = [b["id"] for b in ich.lies("/api/benutzer") if b["anmeldename"] == ZWEITE]
    antwort = ich.tue("POST", f"/api/benutzer/{ziel}/entfernung")
    for _ in range(100):
        if not antwort["laeuft"]:
            break
        antwort = ich.tue("POST", "/api/schluesselwechsel/abschnitt")
    gleich(antwort["laeuft"], False, "Schlüsselwechsel")
    ich.warte_auf_sicherung(antwort["sicherungsauftrag"])
    gleich(andere.anfrage("GET", "/api/konten/bankkonten")[0], 401, "Sitzung der Entfernten")
    # Mit dem neuen Schlüssel gelesen: alles wie vorher, und nichts von der zweiten Person.
    unveraendert("erste", ich)
    kursabruf = ich.lies("/api/depot/kursabruf")
    gleich(
        (kursabruf["eingeschaltet"], kursabruf["nicht_lesbar"], kursabruf["adresse"]),
        (True, False, "https://kurse.example/{isin}"),
        "Kursabruf nach dem Schlüsselwechsel",
    )
    print("Zweite Person entfernt; nach dem Schlüsselwechsel ist alles lesbar und gleich.")


def protokolle() -> None:
    protokoll = subprocess.run(
        ["docker", "compose", "logs", "--no-color"],
        check=True, capture_output=True, text=True, cwd=ORDNER,
    ).stdout  # fmt: skip
    audit = psql("COPY (SELECT * FROM audit_log) TO STDOUT")
    for name, text in (("Protokolle", protokoll), ("Audit-Log", audit)):
        if not text.strip():
            fehler(f"{name}: leer")
        for wert in PERSOENLICH:
            if wert.lower() in text.lower():
                fehler(f"{name}: enthält „{wert}“.")
    print("Protokolle und Audit-Log ohne Personendaten.")


SCHRITTE = {
    "start": start,
    "haushalt": haushalt,
    "zweite-person": zweite_person,
    "getrennt": getrennt,
    "wiederherstellen": wiederherstellen,
    "entfernen": entfernen,
    "protokolle": protokolle,
}

if __name__ == "__main__":
    ARBEIT.mkdir(parents=True, exist_ok=True)
    if len(sys.argv) != 2 or sys.argv[1] not in SCHRITTE:
        sys.exit(f"Aufruf: {sys.argv[0]} {'|'.join(SCHRITTE)}")
    os.chdir(QUELLE)
    SCHRITTE[sys.argv[1]]()
