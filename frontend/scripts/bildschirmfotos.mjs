// SPDX-License-Identifier: AGPL-3.0-or-later
// Bildschirmfotos der wichtigsten Seiten und Prüfung der Darstellung im echten Browser
// (Chromium über Playwright). Die CI ruft das Skript im Job „Oberfläche (Bildschirmfotos)“
// gegen den Testbetrieb mit der Beispielakte auf und legt die Fotos als Artefakt ab.
//
//   node scripts/bildschirmfotos.mjs
//
// Umgebung: FM_ADRESSE (Vorgabe http://127.0.0.1:8080), FM_ANMELDENAME, FM_PASSWORT,
// FM_AUSGABE (Ordner für die Fotos, Vorgabe bildschirmfotos). Mit FM_ZWEITE_PERSON und
// FM_ZWEITES_PASSWORT (eine eingeladene Person in einem gemeinsamen Haushalt) folgt zum Schluss
// der Ablauf mit mehreren Personen bei 1366 × 768: Rückfragen zu Entfernen und Umstellen,
// Umstellen auf „getrennt“, Freigabe „lesen“, die Akte aus Sicht der zweiten Person, Übertragen,
// Entfernen mit Schlüsselwechsel und die Akten entfernter Personen. Dieser Teil ändert den
// Haushalt endgültig und läuft deshalb nur einmal, nach allen anderen Prüfungen. Vorher trägt
// das Skript Rechtsgrund, Notiz und Einschätzung an der Beispielakte ein und fotografiert
// Formular und Anzeige bei 1366 und 390 px; die zweite Person sieht sie danach nur lesend.
// Ebenso die Angaben zum Gläubiger der Beispielakte; die zweite Person sieht ihn über die Akte
// und kann ihn nicht ändern. Danach erfasst es einen Vertreterwechsel mit neuem Vertreter und
// dessen Aktenzeichen und fotografiert den Abschnitt an der Akte, die Seite des Vertreters und
// ein Schreiben, das den Vertreter als Empfänger vorschlägt; die zweite Person sieht den
// Vertreter über die Akte nur lesend. Zuletzt legt es einen behaupteten Titel an, ändert ihn
// auf „liegt vor“ und erfasst eine Zustellung, die auf ihn verweist. Über „Schriftverkehr
// eintragen“ erfasst es zwei Einträge, fotografiert Formular, Angebot nach dem Speichern, den
// Verlauf und die Suche und prüft dort Breite und Zielgrößen; die zweite Person sieht den
// Verlauf nur lesend. Die alte Adresse der Chronik leitet auf den Verlauf. Auf der Seite des
// Gläubigers erfasst es einen Schriftverkehr am Gläubiger mit einem Dokument als Beleg; im
// getrennten Haushalt sieht die zweite Person diesen Eintrag nicht.
// Zum Chat in der Akte (E-66) fotografiert es die Seite „Zugang“ mit eingerichtetem Sprachmodell
// und ein Gespräch; Einrichtung und Gespräch bildet es nur im Browser nach.
// Auf der Seite Liquidität erfasst es einen Stand und fotografiert Formular, Liste und die
// Übersicht mit dem Widget des jüngsten eigenen Stands. Auf den Kontenseiten legt es ein Konto mit
// dem Stand von heute an, zeigt einen Fehler am Feld und die Vorschau vor dem Einlesen (E-76),
// liest einen erfundenen Kontoauszug zweimal ein, damit mögliche Dubletten entstehen, und
// fotografiert Konten, Einlesen und Umsätze. Danach entscheidet es die Dubletten, legt eine Regel
// und ein Budget an, verbindet eine Umbuchung mit einem zweiten Konto und fotografiert Zuordnen,
// Aufteilen, Monat und Kategorien; der Vorschlag zur Beispielakte bleibt offen. Danach erfasst es
// Posten der Vorschau, rechnet ab dem Bestand des Kontos und fotografiert Vorschau, Grundlagen,
// Posten und „Was wäre, wenn“. Danach legt es ein Konto in Dollar an (E-77), trägt einen eigenen
// Wechselkurs ein, damit nichts zur EZB geht, liest einen Auszug in Dollar ein, verbindet einen
// Umtausch mit Gebühr und fotografiert Hinweis, Konten, Umtausch, Wechselkurse und den Vorschlag
// zu einer Datei in anderer Währung. Danach liest es ohne gewähltes Konto zwei erfundene Auszüge von
// Revolut mit mehreren Konten und Töpfen ein (E-78) und fotografiert Erkennung, Vorschau, Zuordnen,
// die gegliederten Konten, das Verteilen auf Töpfe und eine Umschichtung. Danach legt es
// zwei Konten derselben Bank von Hand an, fotografiert die Frage der Vorschau, ob eines davon das der
// Datei ist, und schließt das andere. Eine Excel-Datei mit
// zwei Blättern (E-79) sieht es nur an: Wahl des Blatts und eine Zeile, die Excel verändert hat.
// Zu den Gegenseiten (E-80) liest es danach den erfundenen Auszug eines Geldmarktfonds ein (E-84) und
// fotografiert Vorschau, fehlenden Anfang, „Stimmt“, einen späteren Auszug, der nicht dazu passt, den
// Hinweis auf das vorhandene Konto, Entwicklung und die Zinsen je Monat.
// Danach legt es eine eigene Forderung mit Zinsregel, Zahlung,
// Ratenplan, Wiedervorlage und Titel an und fotografiert ihre Seiten. Danach legt es leere Depots
// an, füllt eines und später noch eines mit fehlenden Kursen und fotografiert die Seite „Depot“ mit
// dem Verlauf aller Depots (E-83), hell und dunkel, auch mit einem gewählten Punkt und den
// Wertpapieren mit fehlenden Kursen; die Zahlen kommen dabei absichtlich spät. Auf der Übersicht
// darf der Verlauf nicht stehen. Danach legt es ein weiteres Depot an, liest Vorgänge aus einer
// erfundenen CSV-Datei ein, trägt Kurs, Einbuchung und Sparplan ein und fotografiert dessen Seiten.
// Zum Kursabruf (E-73) fotografiert es Einrichtung, Zuordnung, Erfolg
// und Fehler; die Antworten der Quelle bildet es nur im Browser nach. Danach liest es in ein zweites Depot je
// Größe einen erfundenen Auszug mit der Vorlage „Revolut“ ein (E-74) und fotografiert Vorschlag,
// Zuordnung, Vorschau und Ergebnis. Ganz zuletzt legt es eine zweite, erfundene Akte ohne
// Zinsen an und fotografiert die gelbe Ampel ihrer Verjährung zu einem Stichtag zehn Tage vor dem
// Ende.
//
// Mit FM_RUECKKEHR=1 nimmt das Skript nur die Rückkehr auf: Eine Wiederherstellung hat die
// zweite Person nach dem Entfernen zurückgebracht. Es fotografiert Banner und Markierung, die
// Rückfrage zum Behalten und die Seite danach, ohne Hinweis (E-56, Entscheidung vom 15.12.2026).
// Die CI ruft es so nach der Wiederherstellung auf.
//
// Mit FM_VORSCHLAEGE=1 nimmt das Skript nur die Vorschläge eines Sprachmodells auf (M9c, E-64):
// Ein MCP-Client hat zwei Zahlungen über 25,00 € vorgeschlagen, eine über stdio direkt und eine
// über SSH. Es fotografiert den Hinweis auf der Übersicht und die Seite „Vorschläge“ bei 1366
// und 390 px, übernimmt bei 1366 px den ersten Vorschlag, verwirft den zweiten und fotografiert
// die leere Seite. Ob die Zahlung danach erfasst ist, prüft die CI über die API. Die CI ruft es
// so im Job „Ende zu Ende (Sprachmodell)“ auf.
//
// Mit FM_MASSENFALL=1 nimmt das Skript nur die Übersicht mit echten Datenmengen auf (Kap. 10):
// Es legt über die Schnittstelle einen erfundenen Massenfall an, 42 Akten ohne Zinsregel und 46
// offene Wiedervorlagen, 40 davon überfällig, mit Betreffs bis 300 Zeichen. Bei 1920, 1440, 1366
// und 390 px prüft es die Anordnung (siehe unten), dass keine Kachel abschneidet, das Widget
// Zinszuwachs keine Akte ohne Zinsen nennt und Wiedervorlagen nur zehn zeigt, bei 1920 × 1080 px
// außerdem, dass diese zehn und die ganze rechte Spalte ohne Scrollen zu sehen sind; bei 1366 px
// klappt es alle auf und wieder zu und prüft aria-expanded und den Fokus. Die CI ruft es so
// zuletzt auf.
//
// Geprüft wird, unabhängig von den Fotos:
// - Die Wurzel hat 75 % der Schriftgröße des Browsers (bei der Vorgabe 16 px also 12 px).
// - Bei 320 CSS-Pixeln Breite scrollen Übersicht, Depot und Akte nicht waagerecht (WCAG 2.2,
//   1.4.10); breite Tabellen scrollen in ihrem eigenen Rahmen.
// - Bei 200 % Zoom (1920 × 1080 mit doppelter Pixeldichte, also 960 CSS-Pixel Breite) ebenso
//   (WCAG 2.2, 1.4.4).
// - Bedienelemente sind mindestens 24 × 24 CSS-Pixel groß (WCAG 2.2, 2.5.8); Links im Fließtext
//   sind nach der Ausnahme „Inline“ davon ausgenommen.
// - Bei 1920 und 1366 px scrollt keine Kachel der Übersicht waagerecht und keine schneidet ab
//   (scrollWidth ≤ clientWidth, auch für die Tabellen darin), und ein Aktenname in einer Kachel
//   bricht höchstens auf zwei Zeilen um.
//
// - Die Übersicht steht bei 1920, 1440 und 1366 px in zwei Spalten ohne Lücken, bei 390 px in
//   einer, in der Reihenfolge aus dem Fachkonzept (Kap. 10); beim Laden springt keine Karte. Das
//   gilt mit der Beispielakte, mit ausgebliebener Sicherung (deren Stand das Skript nur im Browser
//   nachbildet), mit Depots und im Massenfall; dort ohne die Prüfung auf Sprünge, weil die
//   Übersicht nach zehn Sekunden alles zeigt und ein langsamer Rechner so lange brauchen kann.
// - Auf der Seite „Depot“ steht die Liste da, bevor der Verlauf gerechnet ist; beim Laden springt
//   nichts, und der Verlauf ist so breit wie der Inhalt (Kap. 5.7).
//
// Der Browser läuft deutsch (Sprache de-DE, Zeitzone Europe/Berlin), damit Datumsfelder und
// Dateiauswahl so erscheinen wie bei Henry. Dafür das volle Chromium mit --lang und LANG: Die
// Sprache des Kontexts allein ändert weder das Datumsformat noch die Dateiauswahl. Die
// Dateiauswahl auf Import und Akte zeigt einen langen Dateinamen, damit die Kürzung zu sehen ist.
// Jeder Verstoß wird gemeldet; dann endet das Skript mit Exit-Code 1.
//
// Nach jeder Anmeldung wartet das Skript, bis die Übersicht alle Kacheln geladen hat, und
// öffnet erst dann die nächste Seite. Bricht es ab, nennt es die Anfragen, auf die der Browser
// noch keine Antwort hatte, mit Methode und Pfad; die CI legt dazu die Verbindungen der
// Datenbank ins Protokoll.
//
// Netzwechsel des Rechners: Ändern sich die Netzwerkschnittstellen, etwa wenn Docker Container
// neu startet, bricht Chromium laufende Anfragen mit net::ERR_NETWORK_CHANGED ab. Das ist kein
// Fehler der Oberfläche, kann aber Daten einer Seite fehlen lassen. Deshalb gilt für jede Seite
// jedes Schritts: Trifft der Abbruch eine Seite beim Laden, lädt das Skript sie neu, bis sie
// ohne Abbruch geladen ist (höchstens LADEVERSUCHE Versuche), und meldet das als Hinweis. Trifft
// er sie danach, etwa nach einem Klick, oder auch beim letzten Versuch, bleibt er ein Befund,
// spätestens vor dem nächsten Foto. Jeder andere Fehler in der Konsole bleibt ein Befund.
import { mkdirSync } from "node:fs";
import { join } from "node:path";
import { crc32 } from "node:zlib";

import { chromium } from "playwright";

const ADRESSE = process.env.FM_ADRESSE ?? "http://127.0.0.1:8080";
const ANMELDENAME = process.env.FM_ANMELDENAME ?? "erika";
const PASSWORT = process.env.FM_PASSWORT ?? "";
const AUSGABE = process.env.FM_AUSGABE ?? "bildschirmfotos";
const ZWEITE = process.env.FM_ZWEITE_PERSON ?? "";
const ZWEITES_PASSWORT = process.env.FM_ZWEITES_PASSWORT ?? "";
const NUR_RUECKKEHR = process.env.FM_RUECKKEHR === "1";
const NUR_VORSCHLAEGE = process.env.FM_VORSCHLAEGE === "1";
const NUR_MASSENFALL = process.env.FM_MASSENFALL === "1";

/** Breiten der Fotos: großer Bildschirm, Notebook, Handy. */
export const GROESSEN = [
  { name: "1920x1080", width: 1920, height: 1080 },
  { name: "1366x768", width: 1366, height: 768 },
  { name: "390x844", width: 390, height: 844 },
];

/** Sprache und Zeitzone jedes Browserkontexts. */
const DEUTSCH = { locale: "de-DE", timezoneId: "Europe/Berlin" };

/** Ein erfundener Dateiname mit mehr als 40 Zeichen für die Dateiauswahl. */
const DATEINAME = "Kontoauszug_Girokonto_2026-11_Beispielbank_Seite_1_von_2.xml";

/** Breiten, bei denen die Kacheln der Übersicht ohne Scrollen auskommen müssen. */
const KACHELN_OHNE_SCROLLEN = ["1920x1080", "1366x768"];

/** Reiter der Aktenseite außer dem Überblick, der die Adresse der Akte selbst hat. */
const REITER = ["verlauf", "wiedervorlagen", "forderung", "notizen", "dokumente", "einstellungen"];

/** Größen, in denen der Auftrag zur Aktenseite vom 21.12.2026 jeden Reiter sehen will. */
const REITERGROESSEN = [
  { name: "1920x1080", width: 1920, height: 1080 },
  { name: "1440x900", width: 1440, height: 900 },
  { name: "390x844", width: 390, height: 844 },
];

/** Seiten mit Anmeldung, in dieser Reihenfolge fotografiert. */
const SEITEN = [
  { name: "uebersicht", hash: "#/", ueberschrift: "Übersicht" },
  { name: "aktenliste", hash: "#/akten", ueberschrift: "Akten" },
  // Die Aktenseite mit jedem Reiter (Entwurf vom 21.12.2026); die Dateiauswahl im Dialog.
  { name: "akte", hash: null, ueberschrift: null },
  ...REITER.map((reiter) => ({ name: `akte-${reiter}`, hash: null, reiter })),
  // Der Chat ohne eingerichtetes Sprachmodell: Hinweis mit Link zu „Zugang“ (E-66).
  { name: "akte-chat", hash: null, reiter: "chat" },
  { name: "akte-dialog-dokument", hash: null, dialog: "Dokument hochladen", datei: "#d-datei" },
  { name: "import", hash: "#/importe", ueberschrift: "Import von Zahlungen", datei: "#i-datei" },
  { name: "zugang", hash: "#/zugang", ueberschrift: "Zugang" },
  { name: "haushalt", hash: "#/haushalt", ueberschrift: "Haushalt" },
  { name: "konten-leer", hash: "#/konten", ueberschrift: "Konten" },
  { name: "liquiditaet", hash: "#/liquiditaet/staende", ueberschrift: "Liquidität" },
  // Ohne Zugang für Sprachmodelle gibt es keine Vorschläge; die Seite zeigt den leeren Stand.
  { name: "vorschlaege", hash: "#/vorschlaege", ueberschrift: "Vorschläge" },
];

const fehler = [];

/** Anfragen des Browsers, die noch keine Antwort haben, mit Methode und Pfad. */
const offeneAnfragen = new Map();

/** Merkt sich die offenen Anfragen eines Kontexts; bei einem Abbruch nennt main sie. */
function verfolge(kontext) {
  const pfad = (anfrage) => {
    const adresse = new URL(anfrage.url());
    return `${anfrage.method()} ${adresse.pathname}`;
  };
  kontext.on("request", (anfrage) => offeneAnfragen.set(anfrage, pfad(anfrage)));
  kontext.on("requestfinished", (anfrage) => offeneAnfragen.delete(anfrage));
  kontext.on("requestfailed", (anfrage) => offeneAnfragen.delete(anfrage));
}

function melde(text) {
  fehler.push(text);
  process.stderr.write(`FEHLER: ${text}\n`);
}

/** Fehler, mit dem Chromium Anfragen abbricht, wenn sich die Netzwerkschnittstellen ändern. */
const NETZWECHSEL = "net::ERR_NETWORK_CHANGED";

/** Höchstzahl der Versuche, eine Seite ohne Abbruch durch einen Netzwechsel zu laden. */
const LADEVERSUCHE = 5;

const hinweise = [];

/** Je Seite die Pfade der Anfragen, die ein Netzwechsel abgebrochen hat und die noch offen sind. */
const abgebrochen = new WeakMap();

function hinweis(text) {
  hinweise.push(text);
  process.stdout.write(`HINWEIS: ${text}\n`);
}

/** Pfad einer Adresse für die Ausgabe, mit Abschnitt hinter # für Seiten der Oberfläche. */
function ort(adresse) {
  const teile = new URL(adresse);
  return `${teile.pathname}${teile.hash}`;
}

/**
 * Fehlerprotokoll einer Seite: liefert die Fehler der Konsole und merkt sich Anfragen, die ein
 * Netzwechsel abgebrochen hat. Diese stehen nicht in der Konsole; laden() lädt neu, sonst
 * meldet pruefeNetz() sie als Befund, spätestens wenn die Seite geschlossen wird.
 */
function protokolliere(seite) {
  const konsole = [];
  const offen = new Set();
  abgebrochen.set(seite, offen);
  seite.on("console", (m) => {
    const adresse = m.location().url;
    // /favicon.ico fragt das volle Chromium von sich aus ab; die Oberfläche hat keins.
    if (m.type() !== "error" || adresse?.endsWith("/favicon.ico")) {
      return;
    }
    if (m.text().includes(NETZWECHSEL)) {
      offen.add(adresse ? ort(adresse) : m.text());
      return;
    }
    konsole.push(`${m.text()} (${adresse || "ohne Adresse"})`);
  });
  seite.on("requestfailed", (anfrage) => {
    if (anfrage.failure()?.errorText === NETZWECHSEL) {
      offen.add(ort(anfrage.url()));
    }
  });
  seite.on("close", () => pruefeNetz(seite, "bis zum Ende des Schritts"));
  return konsole;
}

/** Vom Netzwechsel abgebrochene Anfragen, die kein neues Laden ersetzt hat, sind ein Befund. */
function pruefeNetz(seite, wann) {
  const offen = abgebrochen.get(seite);
  if (!offen || offen.size === 0) {
    return;
  }
  melde(`Netzwechsel (${NETZWECHSEL}) ${wann}, nicht neu geladen: ${[...offen].join(", ")}`);
  offen.clear();
}

/**
 * Seite laden: ``versuch(erster)`` öffnet sie (beim ersten Mal per Adresse, danach per Neuladen)
 * und wartet, bis sie bereit ist; danach wartet laden(), bis sie ruhig ist. Bricht ein
 * Netzwechsel dabei Anfragen ab, lädt es neu, als Hinweis. Nach LADEVERSUCHE Versuchen bleibt
 * der Abbruch ein Befund. Andere Fehler beim Laden reicht es unverändert weiter.
 */
async function laden(seite, wo, versuch) {
  pruefeNetz(seite, `vor dem Laden von ${wo}`);
  const offen = abgebrochen.get(seite) ?? new Set();
  for (let nummer = 1; ; nummer += 1) {
    let abbruch = null;
    try {
      await versuch(nummer === 1);
      await ruhig(seite);
    } catch (grund) {
      abbruch = grund;
    }
    if (offen.size === 0) {
      if (abbruch) {
        throw abbruch;
      }
      return;
    }
    if (nummer === LADEVERSUCHE) {
      pruefeNetz(seite, `beim Laden von ${wo}, ${LADEVERSUCHE} Versuche`);
      if (abbruch) {
        throw abbruch;
      }
      return;
    }
    hinweis(
      `Netzwechsel (${NETZWECHSEL}) beim Laden von ${wo}, Versuch ${nummer}; ` +
        `neu geladen wegen: ${[...offen].join(", ")}`,
    );
    offen.clear();
  }
}

async function anmelden(seite, name = ANMELDENAME, passwort = PASSWORT) {
  // Erst weiter, wenn die Übersicht alle Kacheln geladen hat (laden() wartet darauf). Sonst
  // überlagern sich ihre Abfragen mit denen der nächsten Seite, und die Anfragen einer Sitzung
  // laufen im Backend nacheinander (Sperre der Sitzungszeile).
  await laden(seite, "der Anmeldung", async (erster) => {
    await (erster ? seite.goto(`${ADRESSE}/#/`) : seite.reload());
    const anmeldung = seite.getByRole("heading", { name: "Anmelden" });
    const uebersicht = seite.getByRole("heading", { name: "Übersicht" });
    // Nach dem Neuladen ist die Sitzung womöglich schon angemeldet.
    await anmeldung.or(uebersicht).first().waitFor();
    if (await anmeldung.isVisible()) {
      await seite.getByLabel("Anmeldename").fill(name);
      await seite.getByLabel("Passwort").fill(passwort);
      await seite.getByRole("button", { name: "Anmelden" }).click();
    }
    await uebersicht.waitFor();
  });
}

/** Adresse der ersten Akte aus der Aktenliste (im Testbetrieb die Beispielakte GK-0001). */
async function adresseDerAkte(seite) {
  const link = seite.locator("table a.kern-link").first();
  await laden(seite, "#/akten", async (erster) => {
    await (erster ? seite.goto(`${ADRESSE}/#/akten`) : seite.reload());
    await link.waitFor();
  });
  return `${ADRESSE}/${await link.getAttribute("href")}`;
}

async function oeffne(seite, adresse, ueberschrift) {
  await laden(seite, ort(adresse), async (erster) => {
    await (erster ? seite.goto(adresse) : seite.reload());
    if (ueberschrift) {
      await seite.getByRole("heading", { level: 1, name: ueberschrift }).waitFor();
    } else {
      await seite.locator("h1").first().waitFor();
    }
  });
}

/**
 * Öffnet einen Dialog aus der Knopfleiste „Erfassen“ der Aktenseite und gibt ihn zurück. Die
 * Formulare zum Erfassen stehen seit dem Entwurf vom 21.12.2026 nur noch im Dialog.
 */
async function dialogAus(seite, knopf) {
  await seite.getByRole("group", { name: "Erfassen" }).getByRole("button", { name: knopf }).click();
  const dialog = seite.locator("dialog[open]");
  await dialog.waitFor();
  return dialog;
}

/** Formular „Ereignis“ im Dialog „Ereignis erfassen“. */
async function ereignisDialog(seite) {
  return (await dialogAus(seite, "Ereignis erfassen")).getByRole("form", { name: "Ereignis" });
}

/** Ereignis im Dialog erfassen; nach dem Speichern schließt der Dialog. */
async function erfasseEreignis(seite, formular) {
  await formular.getByRole("button", { name: "Ereignis erfassen" }).click();
  await seite.locator("dialog").waitFor({ state: "detached" });
}

/** Eintrag im Reiter „Verlauf“ löschen. */
async function loescheImVerlauf(seite, akte, texte) {
  await oeffne(seite, `${akte}/verlauf`, null);
  for (const text of texte) {
    const punkt = seite.locator(".fm-zeitstrahl__punkt").filter({ hasText: text }).first();
    await punkt.getByRole("button", { name: "Löschen" }).click();
    await seite.locator(".fm-zeitstrahl__punkt").filter({ hasText: text }).first().waitFor({
      state: "detached",
    });
  }
}

/** Bis alle Abfragen beantwortet sind und „Lädt …“ verschwunden ist. */
async function ruhig(seite) {
  await seite.waitForLoadState("networkidle");
  await seite
    .getByText("Lädt …")
    .first()
    .waitFor({ state: "detached", timeout: 10_000 })
    .catch(() => undefined);
}

/** Breite, um die die Seite über das Fenster hinausragt; 0 heißt: kein waagerechtes Scrollen. */
async function ueberstand(seite) {
  return seite.evaluate(
    () => document.documentElement.scrollWidth - document.documentElement.clientWidth,
  );
}

/** Bedienelemente unter 24 × 24 CSS-Pixeln, ohne Links im Fließtext. */
async function zuKleineZiele(seite) {
  return seite.evaluate(() => {
    const funde = [];
    const ziele = document.querySelectorAll(
      "a[href], button, input:not([type=hidden]), select, textarea, summary",
    );
    for (const ziel of ziele) {
      const box = ziel.getBoundingClientRect();
      if (box.width === 0 && box.height === 0) {
        continue;
      }
      const stil = getComputedStyle(ziel);
      if (stil.visibility === "hidden" || stil.display === "none") {
        continue;
      }
      // Ausnahme „Inline“: ein Link mitten im Text eines Absatzes oder einer Tabellenzelle.
      if (ziel.tagName === "A" && stil.display === "inline") {
        const block = ziel.closest("p, td, li, dd");
        if (block && block.textContent.trim() !== ziel.textContent.trim()) {
          continue;
        }
      }
      // Checkbox und Radio zählen mit ihrem Label: Ein Klick darauf wählt sie ebenso.
      let breite = box.width;
      let hoehe = box.height;
      if (ziel.tagName === "INPUT" && (ziel.type === "checkbox" || ziel.type === "radio")) {
        const label = ziel.id ? document.querySelector(`label[for="${ziel.id}"]`) : null;
        if (label) {
          const l = label.getBoundingClientRect();
          breite = Math.max(box.right, l.right) - Math.min(box.left, l.left);
          hoehe = Math.max(box.bottom, l.bottom) - Math.min(box.top, l.top);
        }
      }
      if (breite < 23.5 || hoehe < 23.5) {
        const text = (ziel.textContent || ziel.getAttribute("aria-label") || ziel.id || "").trim();
        funde.push(
          `${ziel.tagName.toLowerCase()} „${text.slice(0, 40)}“ ${breite.toFixed(1)} × ${hoehe.toFixed(1)}`,
        );
      }
    }
    return funde;
  });
}

/** Kacheln der Übersicht, die scrollen oder abschneiden, und Aktennamen über zwei Zeilen. */
async function kachelBefunde(seite) {
  return seite.evaluate(() => {
    const funde = [];
    for (const kachel of document.querySelectorAll(".fm-widget")) {
      const titel = kachel.querySelector("h2")?.textContent ?? "?";
      for (const teil of [kachel, ...kachel.querySelectorAll(".kern-table-responsive")]) {
        if (teil.scrollWidth > teil.clientWidth) {
          funde.push(`Kachel „${titel}“ ${teil.scrollWidth - teil.clientWidth} px zu breit`);
        }
      }
      for (const name of kachel.querySelectorAll("table a.kern-link > span")) {
        const zeilen = name.getClientRects().length;
        if (zeilen > 2) {
          funde.push(`Kachel „${titel}“: „${name.textContent}“ auf ${zeilen} Zeilen`);
        }
      }
    }
    return funde;
  });
}

async function pruefeUmbruch(browser, adresse, name, ueberschrift, groesse) {
  const kontext = await browser.newContext({
    viewport: { width: groesse.width, height: groesse.height },
    deviceScaleFactor: groesse.dichte ?? 1,
    storageState: groesse.zustand,
    ...DEUTSCH,
  });
  verfolge(kontext);
  const seite = await kontext.newPage();
  // Konsolenfehler und vom Netzwechsel abgebrochene Anfragen sind hier ein Befund wie in allen
  // anderen Schritten.
  const konsole = protokolliere(seite);
  await oeffne(seite, adresse, ueberschrift);
  pruefeNetz(seite, `vor der Umbruchprüfung ${name} bei ${groesse.beschreibung}`);
  const mehr = await ueberstand(seite);
  if (mehr > 0) {
    melde(`${name} bei ${groesse.beschreibung}: ${mehr} px waagerecht zu breit`);
  } else {
    process.stdout.write(`${name} bei ${groesse.beschreibung}: kein waagerechtes Scrollen\n`);
  }
  await kontext.close();
  for (const text of konsole) {
    melde(`Konsole bei der Umbruchprüfung ${name} (${groesse.beschreibung}): ${text}`);
  }
}

/**
 * Foto der Seite im jetzigen Zustand, mit den Prüfungen auf Zielgröße und Umbruch. „fullPage:
 * false“ nimmt nur das sichtbare Fenster auf, für Leisten, die an dessen Rand haften.
 */
async function foto(seite, groesse, name, { fullPage = true } = {}) {
  await seite.waitForLoadState("networkidle");
  pruefeNetz(seite, `vor dem Foto ${name} bei ${groesse.name}`);
  // Das Foto der ganzen Seite verschiebt in Chromium die Scrollposition, wenn ein Abschnitt am
  // Ende der Seite steht; der nächste Klick träfe dann daneben. Deshalb danach zurück.
  const y = await seite.evaluate(() => window.scrollY);
  await seite.screenshot({ path: join(AUSGABE, `${groesse.name}-${name}.png`), fullPage });
  await seite.evaluate((zurueck) => window.scrollTo(window.scrollX, zurueck), y);
  for (const fund of await zuKleineZiele(seite)) {
    melde(`${name} bei ${groesse.name}: Ziel zu klein: ${fund}`);
  }
  const mehr = await ueberstand(seite);
  if (mehr > 0) {
    melde(`${name} bei ${groesse.name}: ${mehr} px waagerecht zu breit`);
  }
}

/** Erfundener Stand der Liquidität (Fachkonzept Kap. 1.2, 4.5). */
const STAND = {
  einkommen: "450,00",
  einmalsumme: "1.500,00",
  quote: "12,5",
  notiz: "Weihnachtsgeld kommt im Dezember; die Einmalsumme stammt aus einem Bausparvertrag.",
};

/**
 * Stand der Liquidität erfassen und ansehen (Fachkonzept E-61): Formular, Liste und das Widget
 * auf der Übersicht. Den Stand legt nur der erste Durchgang an.
 */
async function liquiditaetAblauf(browser) {
  let angelegt = false;
  for (const groesse of GROESSEN.filter((g) => g.name !== "1920x1080")) {
    const { kontext, seite, konsole } = await neuerKontext(browser, groesse);
    await anmelden(seite);
    await oeffne(seite, `${ADRESSE}/#/liquiditaet/staende`, "Liquidität");
    await ruhig(seite);
    if (!angelegt) {
      await seite.getByLabel("Stichtag").fill(tagAb(0));
      await seite.getByLabel(/^Pfändbares Einkommen/).fill(STAND.einkommen);
      await seite.getByLabel(/^Verfügbare Einmalsumme/).fill(STAND.einmalsumme);
      await seite.getByLabel(/^Quote eines Insolvenzplans/).fill(STAND.quote);
      await seite.getByLabel(/^Notiz/).fill(STAND.notiz);
      await foto(seite, groesse, "liquiditaet-erfassen");
      await seite.getByRole("button", { name: "Speichern" }).click();
      await seite.getByText("Gespeichert.").waitFor();
      angelegt = true;
    }
    await seite.getByText(STAND.notiz).waitFor();
    await ruhig(seite);
    await foto(seite, groesse, "liquiditaet-staende");
    await oeffne(seite, `${ADRESSE}/#/`, "Übersicht");
    await seite.getByText(/^Dein jüngster Stand/).waitFor();
    await ruhig(seite);
    await foto(seite, groesse, "uebersicht-liquiditaet");
    for (const text of konsole) {
      melde(`Konsole bei der Liquidität (${groesse.name}): ${text}`);
    }
    await kontext.close();
  }
}

/** Erfundenes Konto und Kontoauszug (Fachkonzept E-68, E-76); die Tage zählen ab heute. */
const KONTO = {
  name: "Alltagskonto",
  bank: "Musterbank",
  // Stand heute; vor den Umsätzen waren es 1.250,00 €.
  stand: "2.604,21",
  schlusssaldo: "2604.21",
  umsaetze: [
    [-20, "2100.00", "CRDT", "Beispiel GmbH", "Gehalt"],
    [-18, "480.00", "DBIT", "Hausverwaltung Muster", "Miete Wohnung 7"],
    [-9, "12.39", "DBIT", "Biomarkt Beispiel", "Kartenzahlung 4711"],
    [-3, "28.40", "DBIT", "Stadtwerke Musterstadt mit einem sehr langen Namen", "Abschlag Strom"],
    [-3, "200.00", "DBIT", "Erika Muster", "Rücklage"],
    [-3, "25.00", "DBIT", "Muster Versand", "Rate GK-0001"],
  ],
};

/** Umsatz von heute und ein falscher Saldo: Die Vorschau fragt nach und nennt die Differenz. */
const MIT_FRAGE = [
  [...KONTO.umsaetze, [0, "35.00", "DBIT", "Kiosk Muster", "Kartenzahlung 4812"]],
  "2500.00",
];

/** Posten der Vorschau: Bezeichnung, Richtung, Betrag, Rhythmus. */
const POSTEN = [
  ["Lohn", "einnahme", "2.100,00", "monatlich"],
  ["Miete", "ausgabe", "1.480,00", "monatlich"],
  ["Kfz-Versicherung", "ausgabe", "412,60", "halbjaehrlich"],
];

function kontoauszug(
  umsaetze = KONTO.umsaetze,
  schlusssaldo = KONTO.schlusssaldo,
  waehrung = "EUR",
) {
  const eintraege = umsaetze.map(([tage, betrag, art, name, zweck]) => {
    const partei = art === "DBIT" ? "Cdtr" : "Dbtr";
    return (
      `<Ntry><Amt Ccy="${waehrung}">${betrag}</Amt><CdtDbtInd>${art}</CdtDbtInd><Sts>BOOK</Sts>` +
      `<BookgDt><Dt>${tagAb(tage)}</Dt></BookgDt><NtryDtls><TxDtls>` +
      `<RltdPties><${partei}><Nm>${name}</Nm></${partei}></RltdPties>` +
      `<RmtInf><Ustrd>${zweck}</Ustrd></RmtInf></TxDtls></NtryDtls></Ntry>`
    );
  });
  return Buffer.from(
    '<?xml version="1.0" encoding="UTF-8"?>' +
      '<Document xmlns="urn:iso:std:iso:20022:tech:xsd:camt.053.001.02"><BkToCstmrStmt><Stmt>' +
      `<Bal><Tp><CdOrPrtry><Cd>CLBD</Cd></CdOrPrtry></Tp><Amt Ccy="${waehrung}">${schlusssaldo}</Amt>` +
      `<CdtDbtInd>CRDT</CdtDbtInd><Dt><Dt>${tagAb(-3)}</Dt></Dt></Bal>` +
      `${eintraege.join("")}</Stmt></BkToCstmrStmt></Document>`,
  );
}

/** Datei wählen und zur Vorschau gehen (E-76). */
async function zurVorschau(seite, inhalt, name = DATEINAME) {
  await seite.locator("#a-datei").setInputFiles({
    name,
    mimeType: name.endsWith(".csv") ? "text/csv" : "application/xml",
    buffer: inhalt,
  });
  await seite.getByRole("button", { name: "Weiter zur Vorschau" }).click();
  await seite.getByRole("heading", { name: "Vorschau" }).waitFor();
}

/**
 * Eigene Konten (Fachkonzept E-68, E-76): Konto mit dem Stand von heute anlegen, ein Tag in der
 * Zukunft, Vorschau vor dem Einlesen, denselben Auszug zweimal einlesen, Umsätze mit möglichen
 * Dubletten und ein Umsatz im Dialog.
 */
async function kontenAblauf(browser) {
  let angelegt = false;
  for (const groesse of GROESSEN) {
    const { kontext, seite, konsole } = await neuerKontext(browser, groesse);
    await anmelden(seite);
    await oeffne(seite, `${ADRESSE}/#/konten`, "Konten");
    await ruhig(seite);
    await seite.getByRole("button", { name: "Konto anlegen", exact: true }).click();
    const dialog = seite.locator("dialog[open]");
    await dialog.getByLabel("Name").fill(KONTO.name);
    await dialog.getByLabel(/^Bank/).fill(KONTO.bank);
    await dialog.getByLabel("Kontostand in Euro").fill(KONTO.stand);
    await foto(seite, groesse, "konten-anlegen");
    const heute = await dialog.getByLabel("Stand vom").inputValue();
    await dialog.getByLabel("Stand vom").fill(tagAb(5));
    await dialog.getByText(/^Der Tag darf nicht in der Zukunft liegen/).waitFor();
    await dialog.getByLabel("Stand vom").scrollIntoViewIfNeeded();
    await foto(seite, groesse, "konten-anlegen-fehler");
    await dialog.getByLabel("Stand vom").fill(heute);
    if (angelegt) await seite.keyboard.press("Escape");
    else await dialog.getByRole("button", { name: "Speichern" }).click();
    await dialog.waitFor({ state: "detached" });
    await seite.getByRole("link", { name: /^Kontoauszug einlesen für/ }).first().click();
    await zurVorschau(seite, kontoauszug(...MIT_FRAGE));
    await seite.getByText(/Das sind .* Unterschied\./).waitFor();
    await foto(seite, groesse, "konten-vorschau-frage");
    await seite.getByRole("button", { name: "Andere Datei wählen" }).click();
    await zurVorschau(seite, kontoauszug());
    await foto(seite, groesse, "konten-vorschau");
    await seite.getByRole("button", { name: "Andere Datei wählen" }).click();
    if (!angelegt) {
      for (const erwartet of [1, 2]) {
        await zurVorschau(seite, kontoauszug());
        await seite.getByRole("button", { name: "Einlesen", exact: true }).click();
        await seite.getByText(/^6 Umsätze vom/).nth(erwartet - 1).waitFor();
      }
      await foto(seite, groesse, "konten-auszug");
      angelegt = true;
    }
    await oeffne(seite, `${ADRESSE}/#/konten`, "Konten");
    await seite.getByText(/^6 Umsätze vielleicht doppelt/).waitFor();
    await foto(seite, groesse, "konten");
    await seite.getByRole("link", { name: KONTO.name, exact: true }).click();
    await seite.getByText(/^12 Umsätze/).waitFor();
    await ruhig(seite);
    await foto(seite, groesse, "konten-umsaetze");
    await seite.getByRole("button", { name: "Biomarkt Beispiel" }).first().click();
    await seite.locator("dialog[open]").waitFor();
    await foto(seite, groesse, "konten-umsatz");
    for (const text of konsole) {
      melde(`Konsole bei den Konten (${groesse.name}): ${text}`);
    }
    await kontext.close();
  }
}

/** Kategorien, Regeln, Zuordnen, Umbuchung und Monat (Fachkonzept E-68, E-72). */
async function haushaltsAblauf(browser) {
  let angelegt = false;
  for (const groesse of GROESSEN) {
    const { kontext, seite, konsole } = await neuerKontext(browser, groesse);
    await anmelden(seite);
    const dialog = seite.locator("dialog[open]");
    const geschlossen = () => dialog.waitFor({ state: "detached" });
    if (!angelegt) {
      await oeffne(seite, `${ADRESSE}/#/konten/umsaetze`, "Konten");
      const doppelt = seite.getByRole("button", { name: "Doppelt, zählt nicht" });
      for (let uebrig = KONTO.umsaetze.length; uebrig > 0; uebrig--) {
        await seite.getByText(new RegExp(`^${KONTO.umsaetze.length + uebrig} Umsätze`)).waitFor();
        await doppelt.first().click();
      }
      await seite.getByText(/^6 Umsätze/).waitFor();
      // Zweites Konto mit dem Gegenstück der Umbuchung.
      await oeffne(seite, `${ADRESSE}/#/konten`, "Konten");
      await seite.getByRole("button", { name: "Konto anlegen", exact: true }).click();
      await dialog.getByLabel("Art").selectOption("sparen");
      await dialog.getByLabel("Name").fill("Rücklagen");
      await dialog.getByLabel("Kontostand in Euro").fill("0,00");
      await dialog.getByLabel("Stand vom").fill(tagAb(-30));
      await dialog.getByRole("button", { name: "Speichern" }).click();
      await geschlossen();
      await seite.getByRole("link", { name: "Rücklagen", exact: true }).click();
      await seite.getByText("Keine Umsätze zu dieser Auswahl.").waitFor();
      await seite.getByRole("button", { name: "Umsatz erfassen" }).click();
      await dialog.getByLabel("Richtung").selectOption("einnahme");
      await dialog.getByLabel("Betrag in Euro").fill("200,00");
      await dialog.getByLabel("Tag").fill(tagAb(-2));
      await dialog.getByRole("button", { name: "Speichern" }).click();
      await geschlossen();
      await seite.getByText(/^1 Umsatz/).waitFor();
      await oeffne(seite, `${ADRESSE}/#/konten/kategorien`, "Konten");
      await seite.getByRole("button", { name: "Regel anlegen" }).click();
      await dialog.getByLabel("Enthält").fill("Stadtwerke");
      await dialog
        .getByLabel("Kategorie")
        .selectOption({ label: "Strom, Gas und Wasser (Ausgaben)" });
      await dialog.getByRole("button", { name: "Speichern" }).click();
      await geschlossen();
      await seite.getByRole("button", { name: "Auf 1 Umsatz anwenden" }).waitFor();
    }
    await oeffne(seite, `${ADRESSE}/#/konten/kategorien`, "Konten");
    await seite.getByText(/enthält „Stadtwerke“/).waitFor();
    if (!(await aktiverReiterSichtbar(seite))) {
      melde(`Konten bei ${groesse.name}: aktiver Reiter nicht sichtbar`);
    }
    await foto(seite, groesse, "konten-kategorien");
    await oeffne(seite, `${ADRESSE}/#/konten/zuordnen`, "Konten");
    await seite.getByRole("button", { name: "Zahlung übernehmen" }).waitFor();
    if (!angelegt) {
      await foto(seite, groesse, "konten-zuordnen-umbuchung");
      await seite.getByRole("button", { name: "Als Umbuchung verbinden" }).click();
      await seite.getByRole("heading", { name: "1 Vorschlag" }).waitFor();
      await oeffne(seite, `${ADRESSE}/#/konten/kategorien`, "Konten");
      await seite.getByRole("button", { name: "Alle Regeln anwenden" }).click();
      await seite.getByText("1 Umsatz ist jetzt eingeordnet.").waitFor();
    }
    await oeffne(seite, `${ADRESSE}/#/konten/zuordnen`, "Konten");
    await seite.getByRole("button", { name: "Zahlung übernehmen" }).waitFor();
    await foto(seite, groesse, "konten-zuordnen");
    await oeffne(seite, `${ADRESSE}/#/konten/umsaetze`, "Konten");
    await seite.getByText(/^7 Umsätze/).waitFor();
    await ruhig(seite);
    await foto(seite, groesse, "konten-umsaetze-zugeordnet");
    const miete = seite.locator("li").filter({ hasText: "Hausverwaltung Muster" });
    await miete.getByRole("button", { name: "Hausverwaltung Muster" }).click();
    await dialog.getByRole("button", { name: "Auf Kategorien aufteilen" }).click();
    await dialog.getByRole("button", { name: "Betrag aufteilen" }).click();
    await dialog.getByLabel("Betrag 1 in Euro").fill("400,00");
    await foto(seite, groesse, "konten-aufteilen");
    if (!angelegt) {
      await dialog.getByLabel("Betrag 2 in Euro").fill("80,00");
      await dialog.getByLabel("Kategorie 1").selectOption({ label: "Wohnen" });
      await dialog.getByLabel("Kategorie 2").selectOption({ label: "Strom, Gas und Wasser" });
      await dialog.getByRole("button", { name: "Speichern" }).click();
      await geschlossen();
      // Der Umsatz kann im Vormonat liegen; die Zeile steht dann trotzdem in der Übersicht.
      await oeffne(seite, `${ADRESSE}/#/konten/monat`, "Konten");
      const wohnen = seite.getByRole("row", { name: /^Wohnen/ });
      await wohnen.getByRole("button", { name: "Budget festlegen" }).click();
      await dialog.getByLabel("Budget je Monat in Euro").fill("450,00");
      await foto(seite, groesse, "konten-budget");
      await dialog.getByRole("button", { name: "Speichern" }).click();
      await geschlossen();
      angelegt = true;
    }
    await oeffne(seite, `${ADRESSE}/#/konten/monat`, "Konten");
    await seite.getByRole("row", { name: /^Wohnen .*450,00/ }).waitFor();
    await ruhig(seite);
    await foto(seite, groesse, "konten-monat");
    for (const text of konsole) {
      melde(`Konsole bei Kategorien und Zuordnung (${groesse.name}): ${text}`);
    }
    await kontext.close();
  }
}

/**
 * Vorschau der Liquidität (Fachkonzept E-69): Posten erfassen, Startbestand aus dem Konto des
 * Ablaufs davor wählen, „Was wäre, wenn“ ausrechnen. Angelegt wird nur im ersten Durchgang.
 */
async function vorschauAblauf(browser) {
  let angelegt = false;
  for (const groesse of GROESSEN) {
    const { kontext, seite, konsole } = await neuerKontext(browser, groesse);
    await anmelden(seite);
    const dialog = seite.locator("dialog[open]");
    const geschlossen = () => dialog.waitFor({ state: "detached" });
    if (!angelegt) {
      // Drei Monate Strom auf einem weiteren Konto: Daraus wird ein Vorschlag für einen Posten.
      await oeffne(seite, `${ADRESSE}/#/konten`, "Konten");
      await seite.getByRole("button", { name: "Konto anlegen", exact: true }).click();
      await dialog.getByLabel("Name").fill("Nebenkonto");
      await dialog.getByLabel("Kontostand in Euro").fill("300,00");
      await dialog.getByLabel("Stand vom").fill(tagAb(-90));
      await dialog.getByRole("button", { name: "Speichern" }).click();
      await geschlossen();
      await seite.getByRole("link", { name: "Nebenkonto", exact: true }).click();
      const strom = [
        [-70, "79,00"],
        [-40, "79,00"],
        [-10, "84,20"],
      ];
      for (const [nummer, [tage, betrag]] of strom.entries()) {
        await seite.getByRole("button", { name: "Umsatz erfassen" }).click();
        await dialog.getByLabel("Betrag in Euro").fill(betrag);
        await dialog.getByLabel("Tag").fill(tagAb(tage));
        await dialog.getByLabel(/^Gegenüber/).fill("Gemeindewerke Muster");
        await dialog.getByRole("button", { name: "Speichern" }).click();
        await geschlossen();
        await seite.getByText(new RegExp(`^${nummer + 1} Ums`)).waitFor();
      }
      await oeffne(seite, `${ADRESSE}/#/liquiditaet/posten`, "Liquidität");
      await seite.getByText(/^Trage zuerst ein/).waitFor();
      await seite.getByRole("heading", { name: "Aus deinen Umsätzen" }).waitFor();
      await foto(seite, groesse, "liquiditaet-posten-leer");
      for (const [name, richtung, betrag, rhythmus] of POSTEN) {
        await seite.getByRole("button", { name: "Posten anlegen" }).click();
        await dialog.getByLabel("Bezeichnung").fill(name);
        await dialog.getByLabel("Richtung").selectOption(richtung);
        await dialog.getByLabel("Betrag in Euro").fill(betrag);
        await dialog.getByLabel("Wie oft").selectOption(rhythmus);
        await dialog.getByLabel("Erstes Mal am").fill(tagAb(5));
        if (name === "Miete") await foto(seite, groesse, "liquiditaet-posten-anlegen");
        await dialog.getByRole("button", { name: "Speichern" }).click();
        await geschlossen();
        await seite.getByRole("heading", { name, exact: true }).waitFor();
      }
      await oeffne(seite, `${ADRESSE}/#/liquiditaet`, "Liquidität");
      await seite.getByRole("button", { name: "Grundlagen" }).click();
      await dialog.getByLabel("Startbestand").selectOption("konten");
      await dialog.getByLabel(new RegExp(`^${KONTO.name}, heute`)).check();
      await dialog.getByLabel("Puffer in Euro").fill("200,00");
      await foto(seite, groesse, "liquiditaet-grundlagen");
      await dialog.getByRole("button", { name: "Speichern" }).click();
      await geschlossen();
      await seite.getByText(/^Niedrigster Stand abzüglich Puffer/).waitFor();
      angelegt = true;
    }
    await oeffne(seite, `${ADRESSE}/#/liquiditaet/posten`, "Liquidität");
    await seite.getByRole("heading", { name: "Miete", exact: true }).waitFor();
    await seite.getByRole("heading", { name: "Aus deinen Umsätzen" }).waitFor();
    if (!(await aktiverReiterSichtbar(seite))) {
      melde(`Liquidität bei ${groesse.name}: aktiver Reiter nicht sichtbar`);
    }
    await foto(seite, groesse, "liquiditaet-posten");
    await oeffne(seite, `${ADRESSE}/#/liquiditaet`, "Liquidität");
    await seite.getByRole("heading", { name: "Monat für Monat" }).waitFor();
    await ruhig(seite);
    await foto(seite, groesse, "liquiditaet-vorschau");
    await seite.getByLabel("Betrag in Euro").fill("150,00");
    await seite.getByRole("button", { name: "Ausrechnen" }).click();
    await seite.getByRole("columnheader", { name: "Mit der Zahlung", exact: true }).waitFor();
    await seite.getByText("Rechenweg", { exact: true }).click();
    await ruhig(seite);
    await foto(seite, groesse, "liquiditaet-was-waere-wenn");
    for (const text of konsole) {
      melde(`Konsole bei der Vorschau (${groesse.name}): ${text}`);
    }
    await kontext.close();
  }
}

const DEPOTDATEI = `Datum;Vorgang;ISIN;Bezeichnung;Anzahl;Kurswert;Entgelt;Steuern
02.06.2025;Verkauf;ZZ00TESTWLT0;Beispielfonds Welt;4;460,00;1,50;3,10
15.05.2025;Dividende;ZZ00TESTAKT8;Muster Maschinenbau AG;;24,00;;6,33
01.04.2025;Sparplan;ZZ00TESTWLT0;Beispielfonds Welt;0,4567;50,00;;
01.03.2025;Sparplan;ZZ00TESTWLT0;Beispielfonds Welt;0,46123;50,00;;
03.02.2025;Kauf;ZZ00TESTAKT8;Muster Maschinenbau AG;12;840,00;4,90;
15.01.2025;Kauf;ZZ00TESTWLT0;Beispielfonds Welt;25;2.500,00;4,90;
10.01.2025;Zinsen;;;;1,00;;
`;

/** Erfundener Auszug in Dollar: Der Zugang gehört zum Umtausch vom Nebenkonto. */
const REISEKASSE = {
  name: "Reisekasse",
  umsaetze: [
    [-6, "106.80", "CRDT", "Erika Muster", "Umtausch"],
    [-4, "18.50", "DBIT", "Museum Beispiel", "Eintritt"],
  ],
  schlusssaldo: "88.30",
};

/**
 * Konto in fremder Währung (Fachkonzept Kap. 5.9, E-77): Hinweis vor dem ersten Laden, eigener
 * Kurs, Auszug beim falschen und beim richtigen Konto, Umtausch mit Gebühr. Bei der EZB lädt dabei
 * niemand; die Zustimmung bildet erst das letzte Foto nach, nur im Browser.
 */
async function fremdwaehrungAblauf(browser) {
  let angelegt = false;
  const inDollar = kontoauszug(REISEKASSE.umsaetze, REISEKASSE.schlusssaldo, "USD");
  for (const groesse of GROESSEN) {
    const { kontext, seite, konsole } = await neuerKontext(browser, groesse);
    await anmelden(seite);
    const dialog = seite.locator("dialog[open]");
    const geschlossen = () => dialog.waitFor({ state: "detached" });
    const zumAuszug = async (name) => {
      await oeffne(seite, `${ADRESSE}/#/konten`, "Konten");
      await seite
        .getByRole("link", { name: `Kontoauszug einlesen für ${name}`, exact: true })
        .click();
    };
    if (!angelegt) {
      await oeffne(seite, `${ADRESSE}/#/konten`, "Konten");
      await seite.getByRole("button", { name: "Konto anlegen", exact: true }).click();
      await dialog.getByLabel("Währung").selectOption("USD");
      await dialog.getByLabel("Name").fill(REISEKASSE.name);
      await dialog.getByLabel("Ich kenne den Stand nicht").check();
      await foto(seite, groesse, "waehrung-konto-anlegen");
      await dialog.getByRole("button", { name: "Speichern" }).click();
      await geschlossen();
      await seite.getByRole("link", { name: "Nebenkonto", exact: true }).click();
      await seite.getByRole("button", { name: "Umsatz erfassen" }).click();
      await dialog.getByLabel("Betrag in Euro").fill("100,00");
      await dialog.getByLabel("Tag").fill(tagAb(-6));
      await dialog.getByLabel(/^Gegenüber/).fill("Umtausch in Dollar");
      await dialog.getByRole("button", { name: "Speichern" }).click();
      await geschlossen();
      await seite.getByRole("button", { name: "Umtausch in Dollar" }).waitFor();
    }
    await oeffne(seite, `${ADRESSE}/#/konten`, "Konten");
    await seite.getByRole("button", { name: "Einverstanden" }).waitFor();
    await foto(seite, groesse, "waehrung-hinweis");
    await seite.getByRole("link", { name: "Wechselkurse ansehen und eintragen" }).click();
    await seite.getByRole("button", { name: "Kurs eintragen" }).click();
    await dialog.getByLabel("Tag").fill(tagAb(-10));
    await dialog.getByLabel("So viel USD bekommst du für 1 €").fill("1,0825");
    await foto(seite, groesse, "waehrung-kurs-eintragen");
    await dialog.getByRole("button", { name: "Speichern" }).click();
    await geschlossen();
    await seite.getByText(/1,0825/).waitFor();
    await foto(seite, groesse, "waehrung-kurse");

    await zumAuszug("Nebenkonto");
    await zurVorschau(seite, inDollar);
    // Zuerst ein neues Unterkonto; nach dem Einlesen erkennt das Programm die Umsätze wieder.
    await seite.getByText(angelegt ? "Vorschlag" : /wird Unterkonto von „Nebenkonto“/).waitFor();
    await foto(seite, groesse, "waehrung-anderes-konto");
    await zumAuszug(REISEKASSE.name);
    await seite.getByRole("heading", { name: `Kontoauszug einlesen: ${REISEKASSE.name}` }).waitFor();
    await zurVorschau(seite, inDollar);
    await foto(seite, groesse, "waehrung-vorschau");
    if (!angelegt) {
      await seite.getByRole("button", { name: "Einlesen", exact: true }).click();
      await seite.getByText(/^2 Umsätze vom/).waitFor();
      await oeffne(seite, `${ADRESSE}/#/konten/umsaetze`, "Konten");
      await seite.getByRole("button", { name: "Umtausch in Dollar" }).click();
      await dialog.getByRole("button", { name: "Zuordnen" }).click();
      await dialog.getByText(/^Umtausch auf/).waitFor();
      await dialog.getByText("Im Betrag steckt eine Gebühr").first().click();
      await dialog.getByLabel("Gebühr in Euro").first().fill("0,50");
      await dialog.getByLabel("Kategorie der Gebühr").first().selectOption({ index: 1 });
      for (const g of GROESSEN) {
        await seite.setViewportSize({ width: g.width, height: g.height });
        await foto(seite, g, "waehrung-umtausch");
      }
      await seite.setViewportSize({ width: groesse.width, height: groesse.height });
      await dialog.getByRole("button", { name: "Mit Gebühr verbinden" }).first().click();
      await geschlossen();
      angelegt = true;
    }
    await oeffne(seite, `${ADRESSE}/#/konten/umsaetze`, "Konten");
    await seite.getByText(/teils umgerechnet/).waitFor();
    await seite.getByRole("button", { name: "Umtausch in Dollar" }).click();
    await dialog.getByText(/darin 0,50/).waitFor();
    await foto(seite, groesse, "waehrung-umtausch-verbunden");
    await seite.keyboard.press("Escape");
    await geschlossen();
    await foto(seite, groesse, "waehrung-umsaetze");
    await oeffne(seite, `${ADRESSE}/#/konten/monat`, "Konten");
    await seite.getByRole("heading", { name: "Ausgaben" }).waitFor();
    await foto(seite, groesse, "waehrung-monat");
    await kontext.route("**/api/wechselkurse", (route) =>
      route.fulfill({
        json: { adresse: "", zugestimmt: true, bis: tagAb(-1), eigene: [] },
      }),
    );
    await kontext.route("**/api/konten/wechselkurse/abruf", (route) =>
      route.fulfill({ json: { neu: false, meldung: null } }),
    );
    await oeffne(seite, `${ADRESSE}/#/konten`, "Konten");
    await seite.getByText(/^Umgerechnet/).waitFor();
    await foto(seite, groesse, "waehrung-konten");
    for (const text of konsole) {
      melde(`Konsole bei fremder Währung (${groesse.name}): ${text}`);
    }
    await kontext.close();
  }
}

/** Umsätze eines Auszugs von Revolut: Tag, Art, Produkt, Beschreibung, Betrag, Gebühr, Währung. */
const TOPFUMSAETZE = [
  [-60, "Einzahlung", "Giro", "Aufladung", 80000, 0, "EUR"],
  [-58, "Kartenbezahlung", "Giro", "Museum Beispiel", -1850, 0, "EUR"],
  [-55, "Transfer", "Giro", "Um EUR Urlaub an der See von EUR einzustecken", -15000, 0, "EUR"],
  [-55, "Transfer", "Erspartes", "Um EUR Urlaub an der See von EUR einzustecken", 15000, 0, "EUR"],
  [-54, "Transfer", "Giro", "Um EUR Notgroschen von EUR einzustecken", -20000, 0, "EUR"],
  [-54, "Transfer", "Erspartes", "Um EUR Notgroschen von EUR einzustecken", 20000, 0, "EUR"],
  [-40, "Umtausch", "Giro", "Umgetauscht in USD", -10000, 0, "EUR"],
  [-40, "Umtausch", "Giro", "Umgetauscht in USD", 10825, 0, "USD"],
  [-35, "Kartenbezahlung", "Giro", "Diner Muster", -2140, 0, "USD"],
  [-30, "Geldautomat:", "Giro", "Geldautomat: Musterbank", -5000, 200, "EUR"],
  [-20, "Transfer", "Giro", "Auf Anlagekonto", -7500, 0, "EUR"],
];
const TOPFUMSAETZE_SPAETER = [
  [-10, "Transfer", "Erspartes", "Auszahlung bei Pocket", -2500, 0, "EUR"],
  [-10, "Transfer", "Giro", "Auszahlung bei Pocket", 2500, 0, "EUR"],
  [-8, "Transfer", "Erspartes", "Auszahlung bei Pocket", -1000, 0, "EUR"],
  [-8, "Transfer", "Giro", "Auszahlung bei Pocket", 1000, 0, "EUR"],
  [-5, "Transfer", "Giro", "Um EUR Neues Rad von EUR einzustecken", -4000, 0, "EUR"],
  [-5, "Transfer", "Erspartes", "Um EUR Neues Rad von EUR einzustecken", 4000, 0, "EUR"],
];

/** Erfundener Kontoauszug im Aufbau der Vorlage „Revolut“; Beträge stehen oben in Cent. */
function topfauszug(umsaetze) {
  const cent = (n) => `${n < 0 ? "-" : ""}${Math.trunc(Math.abs(n) / 100)}.${String(Math.abs(n) % 100).padStart(2, "0")}`;
  const staende = new Map();
  const zeilen = umsaetze.map(([tage, art, produkt, text, betrag, gebuehr, waehrung]) => {
    const konto = `${produkt} ${waehrung}`;
    staende.set(konto, (staende.get(konto) ?? 0) + betrag - gebuehr);
    const zeit = `${tagAb(tage)} 09:15:00`;
    return [art, produkt, zeit, zeit, text, cent(betrag), cent(gebuehr), waehrung, "ABGESCHLOSSEN", cent(staende.get(konto))].join(",");
  });
  const kopf =
    "Art,Produkt,Datum des Beginns,Datum des Abschlusses,Beschreibung,Betrag,Gebühr,Währung,Status,Kontostand";
  return Buffer.from([kopf, ...zeilen].join("\n"));
}

/**
 * Excel-Datei (.xlsx) aus Blättern mit Namen und Zeilen; eine Zahl wird eine Zelle mit einer Zahl.
 * Das Archiv ist nicht komprimiert.
 */
function excelmappe(blaetter) {
  const OFFEN = "http://schemas.openxmlformats.org";
  const verweise = (eintraege) =>
    `<Relationships xmlns="${OFFEN}/package/2006/relationships">${eintraege
      .map(
        ([art, ziel], i) =>
          `<Relationship Id="r${i + 1}" Type="${OFFEN}/officeDocument/2006/relationships/${art}" Target="${ziel}"/>`,
      )
      .join("")}</Relationships>`;
  const zelle = (wert) =>
    typeof wert === "number"
      ? `<c><v>${wert}</v></c>`
      : `<c t="inlineStr"><is><t>${wert.replaceAll("&", "&amp;")}</t></is></c>`;
  const teile = {
    "[Content_Types].xml": `<Types xmlns="${OFFEN}/package/2006/content-types"/>`,
    "_rels/.rels": verweise([["officeDocument", "xl/workbook.xml"]]),
    "xl/workbook.xml": `<workbook xmlns="${OFFEN}/spreadsheetml/2006/main" xmlns:r="${OFFEN}/officeDocument/2006/relationships"><sheets>${blaetter
      .map(([name], i) => `<sheet name="${name}" sheetId="${i + 1}" r:id="r${i + 1}"/>`)
      .join("")}</sheets></workbook>`,
    "xl/_rels/workbook.xml.rels": verweise(blaetter.map((_, i) => ["worksheet", `blatt${i + 1}.xml`])),
  };
  blaetter.forEach(([, zeilen], i) => {
    const inhalt = zeilen.map((z) => `<row>${z.map(zelle).join("")}</row>`).join("");
    teile[`xl/blatt${i + 1}.xml`] =
      `<worksheet xmlns="${OFFEN}/spreadsheetml/2006/main"><sheetData>${inhalt}</sheetData></worksheet>`;
  });
  const vorne = [];
  const verzeichnis = [];
  let ort = 0;
  for (const [name, inhalt] of Object.entries(teile)) {
    const pfad = Buffer.from(name);
    const daten = Buffer.from(inhalt);
    const angaben = Buffer.alloc(26); // Version, Schalter, Verfahren, Zeit, Tag, Prüfsumme, Längen
    angaben.writeUInt16LE(20, 0);
    angaben.writeUInt32LE(crc32(daten), 10);
    angaben.writeUInt32LE(daten.length, 14);
    angaben.writeUInt32LE(daten.length, 18);
    angaben.writeUInt16LE(pfad.length, 22);
    const eintrag = Buffer.alloc(14);
    eintrag.writeUInt32LE(ort, 10);
    vorne.push(Buffer.from("PK\x03\x04"), angaben, pfad, daten);
    verzeichnis.push(Buffer.from("PK\x01\x02\x14\x00"), angaben, eintrag, pfad);
    ort += 30 + pfad.length + daten.length;
  }
  const liste = Buffer.concat(verzeichnis);
  const ende = Buffer.alloc(22);
  ende.write("PK\x05\x06", "latin1");
  ende.writeUInt16LE(Object.keys(teile).length, 8);
  ende.writeUInt16LE(Object.keys(teile).length, 10);
  ende.writeUInt32LE(liste.length, 12);
  ende.writeUInt32LE(ort, 16);
  return Buffer.concat([...vorne, liste, ende]);
}

/**
 * Kontoauszug als Excel-Datei mit der Endung .csv (Fachkonzept Kap. 8, E-79): Zwei Blätter passen,
 * also fragt das Programm; in einem hat Excel einen Text in eine Zahl umgewandelt. Eingelesen wird
 * nichts.
 */
async function excelAblauf(browser) {
  const auszug = (umsaetze) =>
    topfauszug(umsaetze)
      .toString()
      .split("\n")
      .map((zeile) => zeile.split(","));
  const februar = auszug(TOPFUMSAETZE);
  februar[2][4] = 4711;
  const datei = {
    name: "kontoauszug.csv",
    mimeType: "text/csv",
    buffer: excelmappe([
      ["Januar", auszug(TOPFUMSAETZE)],
      ["Februar", februar],
    ]),
  };
  for (const groesse of GROESSEN) {
    const { kontext, seite, konsole } = await neuerKontext(browser, groesse);
    await anmelden(seite);
    await oeffne(seite, `${ADRESSE}/#/konten/auszug`, "Konten");
    await seite.locator("#a-datei").setInputFiles(datei);
    await seite.getByText(/Du ordnest keine Spalten zu/).waitFor();
    await seite.getByLabel("Blatt", { exact: true }).waitFor();
    await foto(seite, groesse, "excel-blatt");
    await seite.getByLabel("Blatt", { exact: true }).selectOption({ label: "Februar" });
    await seite.getByText(/Du ordnest keine Spalten zu/).waitFor();
    await seite.getByRole("button", { name: "Weiter zur Vorschau" }).click();
    await seite.getByRole("heading", { name: "Vorschau" }).waitFor();
    await seite.getByText(/Zeile 3: Spalte „Beschreibung“/).waitFor();
    await foto(seite, groesse, "excel-vorschau");
    for (const text of konsole) {
      melde(`Konsole bei Excel (${groesse.name}): ${text}`);
    }
    await kontext.close();
  }
}

/** Warnung der Liquidität, wenn sie mit einem unklaren Topf rechnet; danach wie zuvor. */
async function unklarerStartbestand(seite, inAllenGroessen) {
  const dialog = seite.locator("dialog[open]");
  const grundlagen = async () => {
    await oeffne(seite, `${ADRESSE}/#/liquiditaet`, "Liquidität");
    await seite.getByRole("button", { name: "Grundlagen" }).click();
    await dialog.getByLabel("Startbestand").waitFor();
  };
  const speichere = async () => {
    await dialog.getByRole("button", { name: "Speichern" }).click();
    await dialog.waitFor({ state: "detached" });
  };
  await grundlagen();
  const vorher = await dialog.getByLabel("Startbestand").inputValue();
  await dialog.getByLabel("Startbestand").selectOption("konten");
  const toepfe = dialog.getByLabel(/, Stand unklar$/);
  const namen = await toepfe.evaluateAll((alle) => alle.map((feld) => feld.id));
  for (const id of namen) await dialog.locator(`[id="${id}"]`).click();
  await inAllenGroessen("liquiditaet-grundlagen-unklar");
  // Mit dem ganzen Konto sind seine Teile gesperrt, und die Warnung entfällt.
  const konto = dialog.getByLabel(/, mit allen Töpfen, heute/).first();
  await konto.click();
  await dialog.getByLabel(/, im Konto enthalten$/).first().waitFor();
  await inAllenGroessen("liquiditaet-grundlagen-ganzes-konto");
  await konto.click();
  await speichere();
  await seite.getByText(/unklar\. Die Vorschau rechnet/).waitFor();
  await inAllenGroessen("liquiditaet-startbestand-unklar");
  await oeffne(seite, `${ADRESSE}/#/`, "Übersicht");
  await seite.getByText(/\(Startbestand unklar\)/).waitFor();
  await inAllenGroessen("uebersicht-startbestand-unklar");
  await grundlagen();
  for (const id of namen) await dialog.locator(`[id="${id}"]`).click();
  await dialog.getByLabel("Startbestand").selectOption(vorher);
  await speichere();
}

/**
 * Konten und Töpfe aus einer Datei erkennen (Fachkonzept Kap. 5.10, E-78): Vorlage „Revolut“ ohne
 * gewähltes Konto, ein Topf mit anderem Namen, Auszahlungen ohne Topfnamen, die gegliederte
 * Übersicht, Stände der Töpfe und eine Umschichtung. Eingelesen wird nur im ersten Durchgang.
 */
async function unterkontenAblauf(browser) {
  let angelegt = false;
  const AUSZUG = "kontoauszug.csv";
  const alles = [...TOPFUMSAETZE, ...TOPFUMSAETZE_SPAETER];
  for (const groesse of GROESSEN) {
    const { kontext, seite, konsole } = await neuerKontext(browser, groesse);
    await anmelden(seite);
    const dialog = seite.locator("dialog[open]");
    const geschlossen = () => dialog.waitFor({ state: "detached" });
    const einlesen = async () => {
      await seite.getByRole("button", { name: "Einlesen", exact: true }).click();
      await seite.getByText(/^Der Auszug ist eingelesen/).waitFor();
    };
    const inAllenGroessen = async (name) => {
      for (const g of GROESSEN) {
        await seite.setViewportSize({ width: g.width, height: g.height });
        await foto(seite, g, name);
      }
      await seite.setViewportSize({ width: groesse.width, height: groesse.height });
    };
    if (!angelegt) {
      await oeffne(seite, `${ADRESSE}/#/konten`, "Konten");
      await seite.getByRole("link", { name: "Kontoauszug einlesen", exact: true }).click();
      await seite.locator("#a-datei").setInputFiles({
        name: AUSZUG,
        mimeType: "text/csv",
        buffer: topfauszug(TOPFUMSAETZE),
      });
      await seite.getByText(/Du ordnest keine Spalten zu/).waitFor();
      await inAllenGroessen("unterkonten-erkannt");
      await zurVorschau(seite, topfauszug(TOPFUMSAETZE), AUSZUG);
      await inAllenGroessen("unterkonten-vorschau");
      await seite.getByRole("button", { name: "Ändern: Notgroschen" }).click();
      await dialog.getByLabel("Name").fill("Eiserne Reserve");
      await inAllenGroessen("unterkonten-topf-aendern");
      await dialog.getByRole("button", { name: "Übernehmen" }).click();
      await geschlossen();
      await seite.getByRole("button", { name: "Ändern: Eiserne Reserve" }).waitFor();
      await einlesen();
      await inAllenGroessen("unterkonten-eingelesen");
      await oeffne(seite, `${ADRESSE}/#/konten/auszug`, "Konten");
      await zurVorschau(seite, topfauszug(alles), AUSZUG);
      await seite.getByText("2 Umsätze passen zu keinem Topf eindeutig").click();
      await seite.getByLabel(/^Auswählen: Zeile/).first().check();
      for (const g of GROESSEN) {
        await seite.setViewportSize({ width: g.width, height: g.height });
        await seite.getByText("Auszahlung bei Pocket").first().scrollIntoViewIfNeeded();
        await foto(seite, g, "unterkonten-zuordnen", { fullPage: false });
      }
      await seite.setViewportSize({ width: groesse.width, height: groesse.height });
      const wahl = seite.getByRole("form", { name: /^Ausgewählte Umsätze/ });
      await wahl.getByRole("combobox").selectOption({ label: "Eiserne Reserve" });
      await wahl.getByRole("button", { name: "Übernehmen" }).click();
      await seite.getByText("1 Umsatz passt zu keinem Topf eindeutig").waitFor();
      // Dieser eine fehlt den Töpfen: Ihr Stand ist unklar. Die Angabe für einen reicht nicht ganz.
      await inAllenGroessen("unterkonten-stand-unklar");
      await seite.getByRole("button", { name: /^Stände angeben/ }).click();
      await dialog.getByLabel(/^Eiserne Reserve/).fill("170");
      await inAllenGroessen("unterkonten-staende-vorschau");
      await dialog.getByRole("button", { name: "Übernehmen" }).click();
      await geschlossen();
      await seite.getByText("Von dir angegeben").waitFor();
      await einlesen();
      await inAllenGroessen("unterkonten-eingelesen-unklar");
      await unklarerStartbestand(seite, inAllenGroessen);
      angelegt = true;
    }
    await oeffne(seite, `${ADRESSE}/#/konten`, "Konten");
    await seite.getByRole("link", { name: "Neues Rad", exact: true }).waitFor();
    await foto(seite, groesse, "unterkonten-konten");
    await seite.getByRole("button", { name: /^Töpfe: .*Erspartes/ }).click();
    await dialog.getByRole("form", { name: "Stände angeben" }).waitFor();
    await foto(seite, groesse, "unterkonten-toepfe");
    await seite.keyboard.press("Escape");
    await geschlossen();
    await seite.getByRole("button", { name: /^Stände angeben: .*Erspartes/ }).click();
    await dialog.getByRole("form", { name: "Stände angeben" }).waitFor();
    await foto(seite, groesse, "unterkonten-staende");
    await seite.keyboard.press("Escape");
    await geschlossen();
    await oeffne(seite, `${ADRESSE}/#/konten/umsaetze`, "Konten");
    await seite.getByRole("searchbox", { name: "Suchen" }).fill("Anlagekonto");
    await seite.getByText(/^1 Umsatz/).waitFor();
    const zeile = seite.locator("li.fm-zeile").filter({ hasText: "Auf Anlagekonto" });
    if (groesse === GROESSEN[0]) {
      await zeile.getByRole("combobox").selectOption({ label: "Umschichtung" });
      await zeile.getByRole("button", { name: /immer verwenden$/ }).click();
      await dialog.getByLabel("Enthält").waitFor();
      await inAllenGroessen("unterkonten-umschichtung-regel");
      await seite.keyboard.press("Escape");
      await geschlossen();
    }
    await seite.getByRole("button", { name: "Auf Anlagekonto", exact: true }).click();
    await dialog.waitFor();
    await foto(seite, groesse, "unterkonten-umschichtung");
    for (const text of konsole) {
      melde(`Konsole bei den Unterkonten (${groesse.name}): ${text}`);
    }
    await kontext.close();
  }
}

/** In Kronen, damit kein Konto aus den anderen Abläufen passt. */
const VON_HAND = [
  [-30, "Einzahlung", "Giro", "Aufladung", 90000, 0, "SEK"],
  [-12, "Kartenbezahlung", "Giro", "Fähre Beispiel", -25000, 0, "SEK"],
];

/**
 * Von Hand angelegte Konten derselben Bank beim Einlesen erkennen (Fachkonzept Kap. 8, E-78): die
 * Frage bei einem und bei mehreren, „Ja“, und das übrige Konto, geschlossen am Ende der Liste.
 */
async function vorhandenesKontoAblauf(browser) {
  const { kontext, seite, konsole } = await neuerKontext(browser, GROESSEN[1]);
  await anmelden(seite);
  const dialog = seite.locator("dialog[open]");
  const inAllenGroessen = async (name) => {
    for (const g of GROESSEN) {
      await seite.setViewportSize({ width: g.width, height: g.height });
      await foto(seite, g, name);
      await seite.emulateMedia({ colorScheme: "dark" });
      await foto(seite, g, `${name}-dunkel`);
      await seite.emulateMedia({ colorScheme: "light" });
    }
    await seite.setViewportSize({ width: GROESSEN[1].width, height: GROESSEN[1].height });
  };
  const legeAn = async (name) => {
    await oeffne(seite, `${ADRESSE}/#/konten`, "Konten");
    await seite.getByRole("button", { name: "Konto anlegen", exact: true }).click();
    await dialog.getByLabel("Währung").selectOption("SEK");
    await dialog.getByLabel("Name").fill(name);
    await dialog.getByLabel(/^Bank/).fill("revolut");
    await dialog.getByLabel(/^Kontostand in/).fill("600");
    await dialog.getByRole("button", { name: "Speichern" }).click();
    await dialog.waitFor({ state: "detached" });
    await seite.getByRole("link", { name, exact: true }).waitFor();
  };
  const vorschau = async () => {
    await oeffne(seite, `${ADRESSE}/#/konten/auszug`, "Konten");
    await zurVorschau(seite, topfauszug(VON_HAND), "kontoauszug.csv");
  };
  await legeAn("Mein Giro");
  await vorschau();
  await seite.getByRole("group", { name: /^Du hast schon ein Konto „Mein Giro“/ }).waitFor();
  await inAllenGroessen("vorhandenes-konto-frage");
  await legeAn("Reise nach Schweden");
  await vorschau();
  await seite.getByRole("group", { name: /Ist es eines davon\?$/ }).waitFor();
  await inAllenGroessen("vorhandenes-konto-mehrere");
  await seite.getByLabel("Ja, in „Mein Giro“ einlesen").click();
  await seite.getByText(/Das sind .* Unterschied\./).waitFor();
  await inAllenGroessen("vorhandenes-konto-ja");
  await seite.getByRole("button", { name: "Einlesen", exact: true }).click();
  await seite.getByText(/^Der Auszug ist eingelesen/).waitFor();
  await oeffne(seite, `${ADRESSE}/#/konten`, "Konten");
  await seite.getByRole("button", { name: "Konto ändern: Reise nach Schweden" }).click();
  await dialog.getByLabel(/^Geschlossen am/).fill(tagAb(0));
  await dialog.getByRole("button", { name: "Speichern" }).click();
  await dialog.waitFor({ state: "detached" });
  await seite.getByText("Geschlossene Konten", { exact: true }).waitFor();
  await inAllenGroessen("geschlossene-konten");
  await seite.getByText("Geschlossene Konten", { exact: true }).click();
  await seite.getByRole("link", { name: "Reise nach Schweden", exact: true }).waitFor();
  await inAllenGroessen("geschlossene-konten-offen");
  for (const text of konsole) {
    melde(`Konsole beim vorhandenen Konto: ${text}`);
  }
  await kontext.close();
}

/** In Franken, damit kein Konto aus den anderen Abläufen passt. */
const GEGENSEITEN = [
  [-50, "Einzahlung", "Giro", "Aufladung", 90000, 0, "CHF"],
  [-45, "Transfer", "Giro", "Nach CHF Geldmarktinvest", -30000, 0, "CHF"],
  [-38, "Transfer", "Giro", "Nach CHF Geldmarktinvest", -10000, 0, "CHF"],
  [-30, "Transfer", "Giro", "Von CHF Geldmarktinvest", 5000, 0, "CHF"],
  [-28, "Umtausch", "Giro", "Umgetauscht in GBP", -8000, 0, "CHF"],
  [-24, "Transfer", "Giro", "To CHF Personal", 4000, 0, "CHF"],
  [-21, "Kartenbezahlung", "Giro", "Bergbahn Beispiel", -4200, 0, "CHF"],
  [-14, "Transfer", "Giro", "Auf Anlagekonto", -2500, 0, "CHF"],
  [-10, "Transfer", "Giro", "To Erika Mustermann", -1500, 0, "CHF"],
  [-7, "Transfer", "Giro", "Zahlung von Erika Mustermann", 700, 0, "CHF"],
];

/**
 * Eigene Konten, die nur als Gegenseite vorkommen (Fachkonzept E-80): Vorschläge beim Einlesen, ein
 * Konto anlegen, Konto ohne Stand, Vorschläge auf „Konten“ und „Zuordnen“, frühere Antworten.
 */
async function gegenseitenAblauf(browser) {
  let angelegt = false;
  for (const groesse of GROESSEN) {
    const { kontext, seite, konsole } = await neuerKontext(browser, groesse);
    await anmelden(seite);
    const dialog = seite.locator("dialog[open]");
    const abschnitt = seite.getByRole("region", {
      name: "Vielleicht gehören dir auch diese Konten",
    });
    if (!angelegt) {
      const inAllenGroessen = async (name) => {
        for (const g of GROESSEN) {
          await seite.setViewportSize({ width: g.width, height: g.height });
          await foto(seite, g, name);
        }
        await seite.setViewportSize({ width: groesse.width, height: groesse.height });
      };
      await oeffne(seite, `${ADRESSE}/#/konten/auszug`, "Konten");
      await zurVorschau(seite, topfauszug(GEGENSEITEN), "kontoauszug.csv");
      await abschnitt.waitFor();
      // Der eigene Name lässt sich schon beim ersten Auszug angeben (E-80).
      await seite.getByText("Eigenen Namen angeben").click();
      await seite
        .getByLabel("Auf diesen Namen laufen meine Konten")
        .fill("Erika Mustermann");
      await inAllenGroessen("gegenseiten-name");
      for (const name of ["Erika Mustermann", "Erika Maria Mustermann"]) {
        await seite.getByLabel("Auf diesen Namen laufen meine Konten").fill(name);
        await seite.getByRole("button", { name: "Name speichern" }).click();
        await seite.getByRole("button", { name: `Namen vergessen „${name}“` }).waitFor();
      }
      await abschnitt.getByText("„To Erika Mustermann“", { exact: false }).first().waitFor();
      await seite.getByText("Eigenen Namen angeben").click();
      await inAllenGroessen("gegenseiten-vorschau");
      await abschnitt.getByRole("button", { name: /^Konto anlegen: .*Geldmarktinvest/ }).click();
      await dialog.waitFor();
      await inAllenGroessen("gegenseiten-anlegen");
      await dialog.getByRole("button", { name: "Konto anlegen" }).click();
      await dialog.waitFor({ state: "detached" });
      await abschnitt.getByText(/^Das Konto .* wird angelegt/).waitFor();
      await inAllenGroessen("gegenseiten-beantwortet");
      await seite.getByRole("button", { name: "Einlesen", exact: true }).click();
      await seite.getByText(/^Der Auszug ist eingelesen/).waitFor();
      angelegt = true;
    }
    await oeffne(seite, `${ADRESSE}/#/konten`, "Konten");
    await seite.getByText("Stand noch nicht bekannt").waitFor();
    await abschnitt.waitFor();
    await seite.getByText(/^Deine Antworten zu eigenen Konten/).click();
    await seite.getByText("Eigenen Namen angeben").click();
    await foto(seite, groesse, "gegenseiten-konten");
    await oeffne(seite, `${ADRESSE}/#/konten/zuordnen`, "Konten");
    await abschnitt.waitFor();
    await foto(seite, groesse, "gegenseiten-zuordnen");
    for (const text of konsole) {
      melde(`Konsole bei den Gegenseiten (${groesse.name}): ${text}`);
    }
    await kontext.close();
  }
}

/**
 * Erfundener Auszug eines Geldmarktfonds in Franken (Fachkonzept Kap. 5.11, E-84): Kauf, tägliche
 * Zinsen, Wiederanlage, Verkauf. Die Bank nennt die jüngste Zeile zuerst. `beginn` und `ende` sind
 * Tage vor heute.
 */
function fondsauszug(beginn, ende, { kauf = "BUY", weitere = [] } = {}) {
  const deutsch = (tag) => tag.split("-").reverse().join(".");
  const zeile = (tage, uhr, text, wert, anteile = false) =>
    [
      `"${deutsch(tagAb(tage))}, ${uhr}"`,
      `${text} ZZ00000FOND1`,
      `"${wert}"`,
      '"1,00"',
      "0.9400",
      anteile ? "1.00" : "",
      anteile ? `"${wert.replace("-", "")}"` : "",
    ].join(",");
  const zeilen = [zeile(beginn, "10:15:00", `${kauf} CHF Class R`, kauf === "BUY" ? "350" : "-350", true)];
  for (let tag = beginn + 1; tag <= ende; tag += 1) {
    zeilen.push(zeile(tag, "05:02:11", "Return PAID CHF Class R", "0,0312"));
    zeilen.push(zeile(tag, "05:02:12", "Service Fee Charged CHF Class R", "-0,0012"));
  }
  zeilen.push(zeile(ende, "06:30:00", "Return Reinvested Class R CHF", "-0,60"));
  zeilen.push(zeile(ende, "06:30:05", "BUY CHF Class R", "0,60", true));
  zeilen.push(zeile(ende, "11:00:00", "SELL CHF Class R", "-50", true));
  for (const text of weitere) zeilen.push(zeile(ende, "12:00:00", text, "1,00"));
  const kopf =
    'Date,Description,"Value, CHF","Value, EUR",FX Rate,Price per share,Quantity of shares';
  return Buffer.from([kopf, ...zeilen.reverse()].join("\n"));
}

/**
 * Geldmarktfonds als Konto (Fachkonzept Kap. 5.11, E-84): Vorschlag des Kontos, das die Antwort zu
 * den Gegenseiten angelegt hat, eine Datei ohne Anfang, „Stimmt“ und ein späterer Auszug, der Hinweis
 * auf das vorhandene Konto, Entwicklung mit eigenem Wechselkurs und die Zinsen je Monat.
 */
async function geldmarktAblauf(browser) {
  const DATEI = "account-statement.csv";
  let angelegt = false;
  for (const groesse of GROESSEN) {
    const { kontext, seite, konsole } = await neuerKontext(browser, groesse);
    await anmelden(seite);
    const dialog = seite.locator("dialog[open]");
    if (!angelegt) {
      const inAllenGroessen = async (name) => {
        for (const g of GROESSEN) {
          await seite.setViewportSize({ width: g.width, height: g.height });
          await foto(seite, g, name);
        }
        await seite.setViewportSize({ width: groesse.width, height: groesse.height });
      };
      await oeffne(seite, `${ADRESSE}/#/konten/auszug`, "Konten");
      await zurVorschau(seite, fondsauszug(-45, -5, { kauf: "SELL" }), DATEI);
      await seite.getByText(/fehlt der Anfang/).waitFor();
      await inAllenGroessen("geldmarkt-ohne-anfang");
      await oeffne(seite, `${ADRESSE}/#/konten`, "Konten");
      await oeffne(seite, `${ADRESSE}/#/konten/auszug`, "Konten");
      await zurVorschau(seite, fondsauszug(-45, -5, { weitere: ["Bonus Muster"] }), DATEI);
      await seite.getByText(/Vergleiche das mit der App/).waitFor();
      await seite.getByText("Vorschlag", { exact: true }).waitFor();
      await inAllenGroessen("geldmarkt-vorschau");
      await seite.getByRole("button", { name: "Stimmt", exact: true }).click();
      await seite.getByText(/^Als bekannter Stand gilt danach/).waitFor();
      await inAllenGroessen("geldmarkt-stimmt");
      await seite.getByRole("button", { name: "Einlesen", exact: true }).click();
      await seite.getByText(/^Der Auszug ist eingelesen/).waitFor();
      const vorschauVon = async (inhalt, text) => {
        await oeffne(seite, `${ADRESSE}/#/konten`, "Konten");
        await oeffne(seite, `${ADRESSE}/#/konten/auszug`, "Konten");
        await zurVorschau(seite, inhalt, DATEI);
        await seite.getByText(text).first().waitFor();
      };
      await vorschauVon(fondsauszug(-45, -5), /Gerechnet wird mit dem vom/);
      await inAllenGroessen("geldmarkt-bekannter-stand");
      await vorschauVon(fondsauszug(-45, -3), /passen nicht zum Kontostand vom/);
      await inAllenGroessen("geldmarkt-weicht-ab");
      const zumFonds = [-9, "Transfer", "Giro", "To Flexible Geldmarktfonds", -3000, 0, "CHF"];
      await vorschauVon(
        topfauszug([...GEGENSEITEN.slice(0, -1), zumFonds, ...GEGENSEITEN.slice(-1)]),
        "Ein passendes Konto gibt es schon: Revolut Geldmarkt CHF.",
      );
      await inAllenGroessen("geldmarkt-passendes-konto");
      for (const [tage, kurs] of [
        [-46, "0,9520"],
        [-1, "0,9310"],
      ]) {
        await oeffne(seite, `${ADRESSE}/#/konten/wechselkurse`, "Konten");
        await seite.getByRole("button", { name: "Kurs eintragen" }).click();
        await dialog.getByLabel("Währung").selectOption("CHF");
        await dialog.getByLabel("Tag").fill(tagAb(tage));
        await dialog.getByLabel("So viel CHF bekommst du für 1 €").fill(kurs);
        await dialog.getByRole("button", { name: "Speichern" }).click();
        await dialog.waitFor({ state: "detached" });
      }
      angelegt = true;
    }
    await oeffne(seite, `${ADRESSE}/#/konten`, "Konten");
    const entwicklung = seite.getByRole("region", { name: /^Entwicklung von/ });
    await entwicklung.getByLabel("Zeitraum").selectOption("gesamt");
    await entwicklung.getByText("Eingezahlt").waitFor();
    await foto(seite, groesse, "geldmarkt-konten");
    await entwicklung.scrollIntoViewIfNeeded();
    await foto(seite, groesse, "geldmarkt-entwicklung", { fullPage: false });
    await seite.getByRole("link", { name: "Revolut Geldmarkt CHF", exact: true }).click();
    const zinsen = seite.getByText(/^Zinsen im /);
    await zinsen.first().waitFor();
    await foto(seite, groesse, "geldmarkt-umsaetze");
    await zinsen.last().click();
    await foto(seite, groesse, "geldmarkt-zinsen-offen");
    await seite.locator(".fm-zinszeile[open] .fm-zeilenknopf").first().click();
    await dialog.getByText("Zinsen vor Gebühren").waitFor();
    await foto(seite, groesse, "geldmarkt-zinstag", { fullPage: false });
    for (const text of konsole) {
      melde(`Konsole beim Geldmarktfonds (${groesse.name}): ${text}`);
    }
    await kontext.close();
  }
}

/** Depot anlegen, Vorgänge aus einer Datei, Kurs, Einbuchung und Sparplan (Fachkonzept E-71). */
async function depotAblauf(browser) {
  let adresse = null;
  for (const groesse of GROESSEN) {
    const { kontext, seite, konsole } = await neuerKontext(browser, groesse);
    await anmelden(seite);
    await oeffne(seite, `${ADRESSE}/#/depot`, "Depot");
    await ruhig(seite);
    const dialog = seite.locator("dialog[open]");
    const speichere = async () => {
      await dialog.getByRole("button", { name: "Speichern" }).click();
      await dialog.waitFor({ state: "detached" });
    };
    if (adresse === null) {
      await foto(seite, groesse, "depot-leer");
      await seite.getByRole("button", { name: "Depot anlegen" }).click();
      await dialog.getByLabel("Name", { exact: true }).fill("Altersvorsorge");
      await dialog.getByLabel(/^Bank/).fill("Musterbank");
      await speichere();
      await seite.getByRole("link", { name: "Altersvorsorge" }).click();
      await seite.getByRole("heading", { name: "Altersvorsorge", level: 1 }).waitFor();
      adresse = seite.url();
      await oeffne(seite, `${adresse}/einlesen`, "Altersvorsorge");
      await seite.getByLabel("Datei", { exact: true }).setInputFiles({
        name: "depot.csv",
        mimeType: "text/csv",
        buffer: Buffer.from(DEPOTDATEI),
      });
      await seite.getByRole("button", { name: "Spalten lesen" }).click();
      await seite.getByRole("heading", { name: "Welche Spalte enthält was?" }).waitFor();
      await foto(seite, groesse, "depot-spalten");
      await seite.getByRole("button", { name: "Zeilen ansehen" }).click();
      await seite.getByRole("heading", { name: "Was in der Datei steht" }).waitFor();
      await foto(seite, groesse, "depot-zeilen");
      await seite.getByRole("button", { name: "6 Vorgänge übernehmen" }).click();
      await seite.getByText("6 Vorgänge sind im Depot.").waitFor();
      await oeffne(seite, `${ADRESSE}/#/depot/wertpapiere`, "Depot");
      await seite.getByRole("button", { name: "Wertpapier anlegen" }).click();
      await dialog.getByLabel(/^ISIN/).fill("ZZ00TESTANL9");
      await dialog.getByLabel("Name des Wertpapiers").fill("Musteranleihe 2030");
      await dialog.getByLabel("Art des Wertpapiers").selectOption("anleihe");
      await speichere();
      const papier = seite.getByRole("listitem").filter({ hasText: "Beispielfonds Welt" });
      await papier.getByRole("button", { name: "Kurs eintragen" }).click();
      await dialog.getByLabel("Kurs in Euro je Stück").fill("118,42");
      await dialog.getByLabel(/^Kurs vom/).fill("2025-06-30");
      await speichere();
      await oeffne(seite, `${adresse}/vorgaenge`, "Altersvorsorge");
      await seite.getByRole("button", { name: "Vorgang erfassen" }).click();
      await foto(seite, groesse, "depot-vorgang");
      await dialog.getByLabel("Was?").selectOption("einbuchung");
      await dialog.getByLabel("Tag", { exact: true }).fill("2025-02-10");
      await dialog.getByLabel("Wertpapier", { exact: true }).selectOption({
        label: "Musteranleihe 2030 (ZZ00TESTANL9)",
      });
      await dialog.getByLabel("Nennbetrag in Euro").fill("1.000,00");
      await speichere();
      await oeffne(seite, `${adresse}/sparplaene`, "Altersvorsorge");
      await seite.getByRole("button", { name: "Sparplan anlegen" }).click();
      await dialog.getByLabel("Wertpapier", { exact: true }).selectOption({
        label: "Beispielfonds Welt (ZZ00TESTWLT0)",
      });
      await dialog.getByLabel("Rate in Euro").fill("5,00");
      await dialog.getByLabel("Rhythmus").selectOption("taeglich");
      await dialog.getByLabel("Erste Rate am").fill(tagAb(5));
      await foto(seite, groesse, "depot-sparplan");
      await speichere();
    }
    await oeffne(seite, `${ADRESSE}/#/depot`, "Depot");
    await seite.getByRole("link", { name: "Altersvorsorge" }).waitFor();
    await foto(seite, groesse, "depot");
    for (const [pfad, name] of [
      ["", "bestand"],
      ["/vorgaenge", "vorgaenge"],
      ["/ergebnis", "ergebnis"],
      ["/sparplaene", "sparplaene"],
      ["/einlesen", "einlesen"],
    ]) {
      await oeffne(seite, `${adresse}${pfad}`, "Altersvorsorge");
      await ruhig(seite);
      await foto(seite, groesse, `depot-${name}`);
    }
    await oeffne(seite, `${ADRESSE}/#/depot/wertpapiere`, "Depot");
    await seite.getByText("Musteranleihe 2030").waitFor();
    await foto(seite, groesse, "depot-wertpapiere");
    await oeffne(seite, `${ADRESSE}/#/depot/kurse`, "Depot");
    await foto(seite, groesse, "depot-kurse");
    // Die täglichen Raten stehen im Rechenweg der Vorschau je Monat in einer Zeile.
    await oeffne(seite, `${ADRESSE}/#/liquiditaet`, "Liquidität");
    await seite.getByText("Rechenweg", { exact: true }).click();
    await seite.getByText(/Sparplan Beispielfonds Welt, \d+-mal/).first().waitFor();
    await foto(seite, groesse, "liquiditaet-rechenweg");
    for (const text of konsole) {
      melde(`Konsole beim Depot (${groesse.name}): ${text}`);
    }
    await kontext.close();
  }
}

/**
 * Erfundenes Depot zum Auswerten (Fachkonzept E-82): Name, Art, Stückzahl, Kaufpreis und Kurs
 * am Ende je Stück, Ausschüttung je Zahlung und die Monate, in denen gezahlt wird.
 */
const AUSWERTUNGSPAPIERE = [
  ["Beispielfonds Welt", "etf", 38, 92, 121.4, 9.5, [3, 6, 9, 12]],
  ["Beispielfonds Schwellenländer", "etf", 60, 31, 29.85, 6.2, [6, 12]],
  ["Muster Maschinenbau AG", "aktie", 22, 70, 88.1, 41.8, [5]],
  ["Beispiel Energie AG", "aktie", 45, 24.5, 31.2, 33.75, [4]],
  ["Musterwerke für Verpackungen und Papier AG", "aktie", 30, 41, 36.45, 27, [6]],
  ["Beispielfonds Dividende", "etf", 90, 18.2, 20.9, 14.4, [2, 5, 8, 11]],
  ["Muster Rückversicherung AG", "aktie", 4, 310, 402, 58, [5]],
  ["Beispielfonds Rohstoffe", "fonds", 25, 40, 37.7, 0, []],
  ["Beispiel Handel AG", "aktie", 18, 55, 61.3, 15.3, [5, 11]],
];

/** Eine ISIN mit richtiger Prüfziffer; das Länderkürzel ZZ ist nicht vergeben. */
function erfundeneIsin(nummer) {
  const rumpf = `ZZ00AUSW${String(nummer).padStart(3, "0")}`;
  const ziffern = [...rumpf].map((z) => parseInt(z, 36)).join("");
  const summe = [...ziffern].reverse().reduce((bisher, z, i) => {
    const wert = Number(z) * (i % 2 === 0 ? 2 : 1);
    return bisher + Math.floor(wert / 10) + (wert % 10);
  }, 0);
  return `${rumpf}${(10 - (summe % 10)) % 10}`;
}

/** Meldet sich an und gibt ``tue`` einen Weg, unter ``/api/depot`` etwas anzulegen. */
async function mitDepotschnittstelle(browser, tue) {
  const kontext = await browser.newContext(DEUTSCH);
  const anmeldung = await kontext.request.post(`${ADRESSE}/api/anmeldung`, {
    data: { anmeldename: ANMELDENAME, passwort: PASSWORT },
  });
  const csrf = (await anmeldung.json()).csrf_token;
  const sende = async (pfad, daten) => {
    const antwort = await kontext.request.post(`${ADRESSE}/api/depot${pfad}`, {
      data: daten,
      headers: { "X-CSRF-Token": csrf },
    });
    if (!antwort.ok()) {
      throw new Error(`POST ${pfad}: ${antwort.status()}`);
    }
    return (await antwort.json()).id;
  };
  try {
    return await tue(sende);
  } finally {
    await kontext.close();
  }
}

/** Liest Kurse ein: Zeilen aus Tag, ISIN und Kurs. */
const liesKurseEin = (sende, zeilen) =>
  sende("/kurse/csv", {
    datei: Buffer.from(["Datum;ISIN;Kurs", ...zeilen].join("\n")).toString("base64"),
    dateiformat: { datumsformat: "%Y-%m-%d" },
    spalten: { tag: "Datum", isin: "ISIN", kurs: "Kurs" },
  });

const kurszeile = (tag, isin, kurs) => `${tag};${isin};${kurs.toFixed(2).replace(".", ",")}`;

/** Legt das Depot über die Schnittstelle an und nennt seine Adresse. */
const legeAuswertungAn = (browser) => mitDepotschnittstelle(browser, auswertungsdepot);

async function auswertungsdepot(sende) {
  const depot = await sende("/depots", { name: "Ausschüttungen", bank: "Musterbank" });
  const monate = Array.from({ length: 24 }, (_, i) => tagAb(-20 - 30 * i));
  const kurse = [];
  for (const [nr, [name, art, stueck, preis, kurs, zahlung, zahlmonate]] of [
    ...AUSWERTUNGSPAPIERE.entries(),
  ]) {
    const isin = erfundeneIsin(nr);
    const wertpapier_id = await sende("/wertpapiere", { isin, name, art });
    const vorgang = (daten) => sende(`/depots/${depot}/vorgaenge`, { wertpapier_id, ...daten });
    await vorgang({
      art: "kauf",
      tag: tagAb(-760 + nr),
      stueck: String(stueck),
      betrag: (stueck * preis).toFixed(2),
      gebuehr: "4.90",
    });
    for (const tag of monate.filter((t) => zahlmonate.includes(Number(t.slice(5, 7))))) {
      const betrag = zahlung * (tag < tagAb(-365) ? 0.85 : 1);
      await vorgang({
        art: "ausschuettung",
        tag,
        betrag: betrag.toFixed(2),
        steuer: (betrag * 0.26).toFixed(2),
      });
    }
    // Eine Lücke bei einem Papier und ein Papier mit nur einem Kurs zeigen beide Sonderfälle.
    for (let tage = nr === 7 ? 0 : 364; tage >= 0; tage -= 7) {
      if (nr === 4 && tage > 120 && tage < 200) continue;
      const weg = 1 - tage / 364;
      const welle = 1 + 0.03 * Math.sin(tage / 23 + nr) * (tage > 0 ? 1 : 0);
      const wert = (preis + (kurs - preis) * weg) * welle;
      kurse.push(kurszeile(tagAb(-tage - 1), isin, wert));
    }
  }
  await liesKurseEin(sende, kurse);
  return `${ADRESSE}/#/depot/${depot}`;
}

/** Bestand als Tabelle, dann „Ertrag und Ziele“ ohne und mit Ziel und Grenze (E-82). */
async function auswertungAblauf(browser) {
  const adresse = await legeAuswertungAn(browser);
  for (const groesse of GROESSEN) {
    const { kontext, seite, konsole } = await neuerKontext(browser, groesse);
    await anmelden(seite);
    const dialog = seite.locator("dialog[open]");
    const lege = async (knopf, feld, wert) => {
      await seite.getByRole("button", { name: knopf }).click();
      await dialog.getByLabel(feld).fill(wert);
      await foto(seite, groesse, `auswertung-${knopf.split(" ")[0].toLowerCase()}`);
      await dialog.getByRole("button", { name: "Speichern" }).click();
      await dialog.waitFor({ state: "detached" });
    };
    const entferne = async (was) => {
      await seite.getByRole("button", { name: `${was} ändern` }).click();
      await dialog.getByRole("button", { name: `${was} entfernen` }).click();
      await dialog.waitFor({ state: "detached" });
    };
    await oeffne(seite, adresse, "Ausschüttungen");
    await seite.getByRole("table", { name: "Wertpapiere im Depot" }).waitFor();
    await foto(seite, groesse, "auswertung-bestand");
    await seite.getByRole("button", { name: "Muster Maschinenbau AG" }).click();
    await seite.getByText("Schnitt je Stück").waitFor();
    await foto(seite, groesse, "auswertung-einzelheiten");
    await seite.getByRole("button", { name: "Muster Maschinenbau AG" }).click();
    const spalte = seite.getByRole("columnheader", { name: "Gewinn in %" }).getByRole("button");
    if (await spalte.isVisible()) {
      await spalte.click();
      await spalte.click();
    }
    if (await seite.getByLabel("Sortieren nach").isVisible()) {
      await seite.getByLabel("Sortieren nach").selectOption("aus");
    }
    await foto(seite, groesse, "auswertung-sortiert");
    await oeffne(seite, `${adresse}/ertrag`, "Ausschüttungen");
    await seite.getByRole("table", { name: "Ertrag je Wertpapier" }).waitFor();
    await foto(seite, groesse, "auswertung-ohne-ziel");
    await lege("Ziel festlegen", "Ausschüttungen im Monat in Euro", "50,00");
    await lege("Grenze festlegen", "Grenze in Prozent", "25");
    await seite.getByText(/über deiner Grenze von 25/).waitFor();
    await foto(seite, groesse, "auswertung-ertrag");
    await entferne("Ziel");
    await entferne("Grenze");
    for (const text of konsole) {
      melde(`Konsole bei der Auswertung (${groesse.name}): ${text}`);
    }
    await kontext.close();
  }
}

/** Erfundener Stand des Kursabrufs und erfundene Antworten der Quelle (Fachkonzept E-73). */
const KURSABRUF = {
  stand: {
    eingeschaltet: true,
    feste_adressen: [{ quelle: "eodhd", adresse: "https://eodhd.com/api" }],
    quelle: "eodhd",
    adresse: null,
    nicht_lesbar: false,
    schluessel_gespeichert: true,
    fundstellen: null,
    kann_suchen: true,
    braucht_kennung: true,
    seit: "2025-06-30T08:00:00Z",
    faellig: false,
    letzter: null,
    ezb_adresse: "https://www.ecb.europa.eu/stats/eurofxref/",
    ezb_zugestimmt: false,
  },
  papiere: [
    ["1", "ZZ00TESTWLT0", "Beispielfonds Welt", null],
    ["2", "ZZ00TESTAKT8", "Muster Maschinenbau AG", "MUMA.XX"],
    ["3", "ZZ00TESTANL9", "Musteranleihe 2030", null],
  ].map(([nummer, isin, name, kennung]) => ({
    wertpapier_id: `${nummer}1111111-2222-4333-8444-666666666666`,
    isin,
    name,
    anleihe: isin === "ZZ00TESTANL9",
    kennung,
    kennung_name: kennung && "Muster Maschinenbau",
    boersenplatz: kennung && "XX",
    waehrung: kennung && "EUR",
  })),
  treffer: [
    ["BSPW.XX", "XX", "EUR"],
    ["BSPW.YY", "YY", "USD"],
  ].map(([kennung, boersenplatz, waehrung]) => ({
    kennung,
    name: "Beispielfonds Welt",
    boersenplatz,
    waehrung,
    isin: "ZZ00TESTWLT0",
    art: "ETF",
    kuerzel_wie_im_auszug: null,
    waehrung_wie_im_auszug: null,
  })),
  // Ein Kürzel aus einem Auszug in Dollar: Aktie und Hinterlegungsschein mit fast gleichem Namen.
  geordnet: [
    ["MUMA.YY", "YY", "USD", "Muster Maschinenbau AG Hinterlegungsschein", true, true],
    ["MUMA.XX", "XX", "EUR", "Muster Maschinenbau AG", true, false],
    ["MUMAF.ZZ", "ZZ", "USD", "Muster Maschinenbau AG", false, true],
  ].map(([kennung, boersenplatz, waehrung, name, kuerzel, gleicheWaehrung]) => ({
    kennung,
    name,
    boersenplatz,
    waehrung,
    isin: null,
    art: "Common Stock",
    kuerzel_wie_im_auszug: kuerzel,
    waehrung_wie_im_auszug: gleicheWaehrung,
  })),
  probe: {
    name: "Beispielfonds Welt",
    boersenplatz: "XX",
    waehrung: "EUR",
    tag: "2025-06-30",
    kurs: "118.42",
    vorlaeufig: false,
    umrechnung: null,
    andere_isin: false,
    zustimmung_noetig: false,
    ohne_wechselkurs: null,
    auffaellig: null,
  },
  auffaellig: {
    preis: "11.80",
    tag: "2025-05-12",
    art: "kauf",
    faktor: "10",
    kurs_hoeher: true,
    bereinigt: false,
  },
  ohneWechselkurs:
    "Die Europäische Zentralbank (EZB) nennt keinen Referenzkurs für Neuer Taiwan-Dollar (TWD)." +
    " Prüfe zuerst, ob es das richtige Wertpapier ist: Vergleiche ISIN und Währung mit deiner" +
    " Abrechnung. Stimmt beides, trage unter „Wechselkurse ansehen und eintragen“ deinen eigenen" +
    " Kurs ein, vom 30.06.2025 oder früher. Geschätzt wird nichts.",
  umrechnung: {
    kurs: "141",
    waehrung: "USD",
    referenzkurs: "1.175",
    tag: "2025-06-30",
    vorlaeufig: false,
    eigener: false,
  },
  abgerufen: { kurse: 99, von: "2025-02-03", bis: "2025-06-30" },
  grenze:
    "Die Grenze deines Tarifs beim Anbieter ist erreicht. Versuche es später noch einmal, bei" +
    " einer Tagesgrenze morgen.",
};

/**
 * Falsches Wertpapier erkennen (Fachkonzept E-81): Suche nach dem Namen, geordnete Treffer,
 * Warnung, „Wertpapier ändern“ im Fenster und eine Währung ohne Wechselkurs. Alle Antworten bildet
 * das Skript nur im Browser nach.
 */
async function falschesPapierAblauf(browser) {
  const [, aktie] = KURSABRUF.papiere;
  const papiere = [{ ...aktie, kennung: null, kennung_name: null, boersenplatz: null, waehrung: null }];
  for (const groesse of GROESSEN) {
    const { kontext, seite, konsole } = await neuerKontext(browser, groesse);
    await anmelden(seite);
    let probe = {
      ...KURSABRUF.probe,
      name: "Muster Maschinenbau AG Hinterlegungsschein",
      boersenplatz: "YY",
      auffaellig: KURSABRUF.auffaellig,
    };
    await kontext.route("**/api/depot/kursabruf", (route) =>
      route.fulfill({ json: { ...KURSABRUF.stand, ezb_zugestimmt: true, papiere } }),
    );
    await kontext.route("**/api/depot/kursabruf/suche", (route) =>
      route.fulfill({ json: KURSABRUF.geordnet }),
    );
    await kontext.route("**/api/depot/kursabruf/test", (route) => route.fulfill({ json: probe }));
    await kontext.route("**/api/depot/wertpapiere", (route) =>
      route.fulfill({
        json: [
          {
            id: aktie.wertpapier_id,
            isin: aktie.isin,
            name: aktie.name,
            art: "aktie",
            nicht_lesbar: false,
            kurs: null,
          },
        ],
      }),
    );
    await kontext.route("**/api/depot/wertpapiere/*", (route) =>
      route.fulfill({ json: { gespeichert: false, kennungen: 1, kurse: 12 } }),
    );
    await oeffne(seite, `${ADRESSE}/#/depot/kursabruf`, "Depot");
    await seite.getByRole("button", { name: "Zuordnen", exact: true }).click();
    const dialog = seite.locator("dialog[open]");
    await dialog.getByLabel("Kürzel oder Name").fill("Muster Maschinenbau");
    await foto(seite, groesse, "papier-suche-name", { fullPage: false });
    await dialog.getByRole("button", { name: "Nach Kürzel oder Namen suchen" }).click();
    const treffer = dialog.getByRole("region", { name: "Treffer" });
    await treffer.waitFor();
    await treffer.evaluate((e) => e.scrollIntoView({ block: "start" }));
    await foto(seite, groesse, "papier-treffer-geordnet", { fullPage: false });
    await dialog.getByRole("button", { name: "MUMA.YY wählen" }).click();
    await dialog.getByRole("button", { name: "Kurs testen" }).click();
    await dialog.getByRole("button", { name: "Trotzdem speichern" }).waitFor();
    await dialog
      .getByRole("status", { name: "Ergebnis des Tests" })
      .evaluate((e) => e.scrollIntoView({ block: "start" }));
    await foto(seite, groesse, "papier-warnung", { fullPage: false });

    probe = {
      ...probe,
      waehrung: "TWD",
      tag: null,
      kurs: null,
      auffaellig: null,
      ohne_wechselkurs: KURSABRUF.ohneWechselkurs,
    };
    await dialog.getByRole("button", { name: "Kurs testen" }).click();
    await dialog.getByRole("link", { name: "Wechselkurse ansehen und eintragen" }).waitFor();
    await dialog
      .getByRole("status", { name: "Ergebnis des Tests" })
      .evaluate((e) => e.scrollIntoView({ block: "start" }));
    await foto(seite, groesse, "papier-ohne-wechselkurs", { fullPage: false });

    await dialog.getByRole("button", { name: "Wertpapier ändern" }).click();
    await dialog.getByLabel("ISIN").fill("ZZ00ANDERES2");
    await foto(seite, groesse, "papier-aendern", { fullPage: false });
    await dialog.getByRole("button", { name: "Speichern", exact: true }).click();
    await dialog.getByRole("group", { name: "Neue ISIN" }).waitFor();
    await foto(seite, groesse, "papier-aendern-frage", { fullPage: false });
    for (const text of konsole) {
      melde(`Konsole beim falschen Wertpapier (${groesse.name}): ${text}`);
    }
    await kontext.close();
  }
}

/**
 * Kursabruf (Fachkonzept E-73): Einrichtung aus dem Testbetrieb, danach Zuordnung, Erfolg und
 * Fehler mit Antworten, die das Skript nur im Browser nachbildet. Nichts geht an einen Anbieter.
 */
async function kursabrufAblauf(browser) {
  const [fonds, aktie, anleihe] = KURSABRUF.papiere;
  const zeile = (papier, stand) => ({ ...papier, stand, meldung: null });
  for (const groesse of GROESSEN) {
    const { kontext, seite, konsole } = await neuerKontext(browser, groesse);
    await anmelden(seite);
    await oeffne(seite, `${ADRESSE}/#/depot/kursabruf`, "Depot");
    await seite.getByLabel("Quelle").selectOption("eodhd");
    await foto(seite, groesse, "kursabruf-einrichtung");
    await seite.getByLabel("Quelle").selectOption("eigene");
    await foto(seite, groesse, "kursabruf-eigene-adresse");

    let stand = { ...KURSABRUF.stand, papiere: KURSABRUF.papiere };
    let abruf = null;
    await kontext.route("**/api/depot/kursabruf", (route) =>
      route.fulfill({ json: route.request().method() === "POST" ? abruf : stand }),
    );
    await kontext.route("**/api/depot/kursabruf/suche", (route) =>
      route.fulfill({ json: KURSABRUF.treffer }),
    );
    const dollar = {
      ...KURSABRUF.probe,
      boersenplatz: "YY",
      waehrung: "USD",
      kurs: "120",
      umrechnung: KURSABRUF.umrechnung,
    };
    const ohne = { tag: null, kurs: null, umrechnung: null, zustimmung_noetig: true };
    await kontext.route("**/api/depot/kursabruf/test", (route) =>
      route.fulfill({ json: stand.ezb_zugestimmt ? dollar : { ...dollar, ...ohne } }),
    );
    await kontext.route("**/api/wechselkurse/zustimmung", (route) => {
      stand = { ...stand, ezb_zugestimmt: true };
      return route.fulfill({ json: {} });
    });
    await oeffne(seite, `${ADRESSE}/#/depot`, "Depot");
    await oeffne(seite, `${ADRESSE}/#/depot/kursabruf`, "Depot");
    await seite.getByRole("heading", { name: "Deine Wertpapiere" }).waitFor();
    await foto(seite, groesse, "kursabruf-wertpapiere");
    await seite.getByRole("button", { name: "Zuordnen", exact: true }).click();
    const dialog = seite.locator("dialog[open]");
    await dialog.getByRole("button", { name: "Über die ISIN suchen" }).click();
    await dialog.getByRole("region", { name: "Treffer" }).waitFor();
    await foto(seite, groesse, "kursabruf-suche", { fullPage: false });
    await dialog.getByRole("button", { name: "BSPW.YY wählen" }).click();
    await dialog.getByRole("button", { name: "Kurs testen" }).click();
    await dialog.getByRole("button", { name: "Einverstanden" }).scrollIntoViewIfNeeded();
    await foto(seite, groesse, "kursabruf-wechselkurse", { fullPage: false });
    await dialog.getByRole("button", { name: "Einverstanden" }).click();
    await dialog.getByText(/umgerechnet zum EZB-Kurs/).waitFor();
    await foto(seite, groesse, "kursabruf-zuordnung");
    await dialog.getByRole("button", { name: "Zuordnung speichern" }).scrollIntoViewIfNeeded();
    await foto(seite, groesse, "kursabruf-zuordnung-ergebnis", { fullPage: false });
    // Erst die Frage nach den abgerufenen Kursen (E-81), danach ist gespeichert.
    await kontext.route("**/api/depot/kursabruf/kennungen/*", (route) =>
      route.fulfill({
        json: route.request().postDataJSON().abgerufene
          ? { gespeichert: true, abgerufen: null }
          : { gespeichert: false, abgerufen: KURSABRUF.abgerufen },
      }),
    );
    const zugeordnet = {
      ...fonds,
      kennung: "BSPW.YY",
      kennung_name: fonds.name,
      boersenplatz: "YY",
      waehrung: "USD",
    };
    stand = { ...stand, papiere: [zugeordnet, aktie, anleihe] };
    await dialog.getByRole("button", { name: "Zuordnung speichern" }).click();
    await dialog.getByRole("group", { name: "Andere Zuordnung" }).waitFor();
    await foto(seite, groesse, "kursabruf-andere-zuordnung", { fullPage: false });
    await dialog.getByRole("button", { name: "Entfernen und speichern" }).click();
    await dialog.waitFor({ state: "detached" });
    await seite.getByText("Kennung BSPW.YY").waitFor();

    const am = "2025-06-30T08:05:00Z";
    stand = { ...stand, letzter: { am, offen: 0, meldung: null } };
    abruf = {
      papiere: [zeile(fonds, "neu"), zeile(aktie, "neu"), zeile(anleihe, "anleihe")],
      neue_kurse: 4,
      verworfen: 0,
      unlesbar: 0,
      meldung: null,
      ezb_meldung: null,
    };
    await seite.getByRole("button", { name: "Kurse jetzt abrufen" }).click();
    await seite.getByText("4 neue Kurse.").waitFor();
    await foto(seite, groesse, "kursabruf-erfolg");
    stand = { ...stand, letzter: { am, offen: 1, meldung: KURSABRUF.grenze } };
    abruf = {
      papiere: [zeile(fonds, "neu"), zeile(aktie, "offen"), zeile(anleihe, "anleihe")],
      neue_kurse: 1,
      verworfen: 0,
      unlesbar: 0,
      meldung: KURSABRUF.grenze,
      ezb_meldung: null,
    };
    await seite.getByRole("button", { name: "Kurse jetzt abrufen" }).click();
    await seite.getByText("Fehlt noch").waitFor();
    await foto(seite, groesse, "kursabruf-fehler");

    await oeffne(seite, `${ADRESSE}/#/depot`, "Depot");
    await seite.getByText(KURSABRUF.grenze).waitFor();
    await foto(seite, groesse, "depot-kursabruf-fehler");

    // Ein umgerechneter Kurs am ersten Wertpapier mit Kurs, nur im Browser.
    const umgerechnet = (kurs) => ({
      ...kurs,
      kurs: "120",
      herkunft: "quelle",
      abweichend: null,
      umrechnung: KURSABRUF.umrechnung,
    });
    let papier = null;
    await kontext.route("**/api/depot/wertpapiere", async (route) => {
      const liste = await (await route.fetch()).json();
      papier = liste.find((p) => p.kurs && p.art !== "anleihe");
      papier.kurs = umgerechnet(papier.kurs);
      await route.fulfill({ json: liste });
    });
    await kontext.route("**/api/depot/wertpapiere/*/kurse", async (route) => {
      const [neuester, ...rest] = await (await route.fetch()).json();
      await route.fulfill({ json: [umgerechnet(neuester), ...rest] });
    });
    await kontext.route("**/api/depot/wertpapiere/*/abgerufene-kurse", (route) =>
      route.fulfill({ json: KURSABRUF.abgerufen }),
    );
    await oeffne(seite, `${ADRESSE}/#/depot/wertpapiere`, "Depot");
    const eintrag = seite.getByRole("listitem").filter({ hasText: "umgerechnet zum EZB-Kurs" });
    await eintrag.waitFor();
    await foto(seite, groesse, "wertpapiere-fremde-waehrung");
    await eintrag.getByRole("button", { name: "Alle Kurse" }).click();
    await seite.locator("dialog[open]").getByText(/umgerechnet zum EZB-Kurs/).waitFor();
    await foto(seite, groesse, "kurse-fremde-waehrung", { fullPage: false });
    await seite.getByRole("button", { name: "Abgerufene Kurse entfernen" }).click();
    await seite.getByRole("group", { name: "Abgerufene Kurse entfernen" }).waitFor();
    await foto(seite, groesse, "kurse-abgerufene-entfernen", { fullPage: false });
    for (const text of konsole) {
      melde(`Konsole beim Kursabruf (${groesse.name}): ${text}`);
    }
    await kontext.close();
  }
}

/** Erfundene Kürzel, je Größe andere: So ist jede Zuordnung und jede Zeile neu. */
const AUSZUGSKUERZEL = [
  ["BSPW", "MMAG"],
  ["BSPV", "MMAH"],
  ["BSPU", "MMAI"],
];

const auszugsdatei = ([welt, aktie]) =>
  `Date,Ticker,Type,Quantity,Price per share,Total Amount,Currency,FX Rate
2025-03-03T08:00:00Z,,CASH TOP-UP,,,EUR 500,EUR,1.0000
2025-03-03T09:15:00.123456Z,${welt},BUY - MARKET,2.00000000,EUR 100.00,EUR 201,EUR,1.0000
2025-03-04T09:15:00.123Z,${aktie},BUY - MARKET,1.50000000,USD 88.00,USD 132,USD,1.1000
2025-04-15T10:00:00Z,${aktie},DIVIDEND,,,USD 1.32,USD,1.1000
2025-05-02T14:30:00.500Z,${welt},BUY - MARKET,1.00000000,EUR 101.00,EUR 101,EUR,1.0000
2025-05-05T07:45:00Z,${welt},SELL - MARKET,0.50000000,EUR 104.00,EUR 51,EUR,1.0000
2025-05-20T09:00:00Z,${aktie},STOCK SPLIT,1.50000000,,EUR 0,EUR,1.0000
2025-05-21T09:00:00Z,${aktie},BUY - MARKET,1.00000000,USD 90.00,USD 90,USD,
2025-06-02T09:00:00Z,,CASH WITHDRAWAL,,,EUR -20,EUR,1.0000
`;

/** Auszug mit Vorlage: Vorschlag, Zuordnung der Kürzel, Vorschau, Ergebnis (Fachkonzept E-74). */
async function auszugAblauf(browser) {
  let adresse = null;
  for (const [i, groesse] of GROESSEN.entries()) {
    const kuerzel = AUSZUGSKUERZEL[i % AUSZUGSKUERZEL.length];
    const { kontext, seite, konsole } = await neuerKontext(browser, groesse);
    await anmelden(seite);
    if (adresse === null) {
      await oeffne(seite, `${ADRESSE}/#/depot`, "Depot");
      await seite.getByRole("button", { name: "Depot anlegen" }).click();
      const dialog = seite.locator("dialog[open]");
      await dialog.getByLabel("Name", { exact: true }).fill("Einzelaktien");
      await dialog.getByRole("button", { name: "Speichern" }).click();
      await dialog.waitFor({ state: "detached" });
      await seite.getByRole("link", { name: "Einzelaktien" }).click();
      await seite.getByRole("heading", { name: "Einzelaktien", level: 1 }).waitFor();
      adresse = seite.url();
    }
    // Eine Kursquelle, die suchen kann; ihre Treffer gibt es nur im Browser.
    await kontext.route("**/api/depot/kursabruf", (route) =>
      route.fulfill({ json: { ...KURSABRUF.stand, papiere: [], kann_suchen: true } }),
    );
    await kontext.route("**/api/depot/kursabruf/suche", (route) =>
      route.fulfill({ json: KURSABRUF.treffer }),
    );
    let probe = KURSABRUF.probe;
    await kontext.route("**/api/depot/kursabruf/test", (route) => route.fulfill({ json: probe }));
    await kontext.route("**/api/depot/kursabruf/kennungen/*", (route) =>
      route.fulfill({ json: { gespeichert: true, abgerufen: null } }),
    );
    await oeffne(seite, `${adresse}/einlesen`, "Einzelaktien");
    await seite.getByLabel("Datei", { exact: true }).setInputFiles({
      name: "auszug.csv",
      mimeType: "text/csv",
      buffer: Buffer.from(auszugsdatei(kuerzel)),
    });
    const vorschlag = seite.getByRole("button", { name: "Mit der Vorlage „Revolut“ einlesen" });
    await vorschlag.waitFor();
    await foto(seite, groesse, "auszug-vorschlag");
    await vorschlag.click();
    await seite.getByRole("heading", { name: "Welches Wertpapier ist gemeint?" }).waitFor();
    await foto(seite, groesse, "auszug-kuerzel");
    const speichere = async (name) => {
      await seite.getByRole("button", { name: "Zuordnung speichern" }).click();
      await seite.getByRole("button", { name: `${name} anders zuordnen` }).waitFor();
    };
    await seite.getByRole("button", { name: `${kuerzel[0]} zuordnen` }).click();
    await seite.getByRole("button", { name: `Nach ${kuerzel[0]} suchen` }).click();
    await seite.getByRole("region", { name: "Treffer" }).waitFor();
    await foto(seite, groesse, "auszug-zuordnung-treffer");
    await seite.getByRole("button", { name: "BSPW.XX übernehmen" }).click();
    await seite.getByLabel("Auch für den Kursabruf verwenden").check();
    await foto(seite, groesse, "auszug-zuordnung");
    await speichere(kuerzel[0]);
    await seite.getByText(/^Der Kursabruf nutzt jetzt BSPW\.XX/).waitFor();
    await foto(seite, groesse, "auszug-zuordnung-kursabruf");
    // Passt der Kurs nicht zum Kauf aus der Datei, bleibt der Kursabruf ohne Kennung.
    probe = { ...probe, auffaellig: KURSABRUF.auffaellig };
    await seite.getByRole("button", { name: `${kuerzel[0]} anders zuordnen` }).click();
    await seite.getByRole("button", { name: `Nach ${kuerzel[0]} suchen` }).click();
    await seite.getByRole("button", { name: "BSPW.XX übernehmen" }).click();
    await seite.getByLabel("Auch für den Kursabruf verwenden").check();
    await speichere(kuerzel[0]);
    await seite.getByText(/Er ist etwa 10-mal so hoch/).waitFor();
    await foto(seite, groesse, "auszug-zuordnung-warnung");
    await seite.getByRole("button", { name: `${kuerzel[1]} zuordnen` }).click();
    await seite.getByLabel("Wertpapier", { exact: true }).selectOption({
      label: "Muster Maschinenbau AG (ZZ00TESTAKT8)",
    });
    await speichere(kuerzel[1]);
    await seite.getByRole("button", { name: "Weiter zur Vorschau" }).click();
    await seite.getByRole("heading", { name: "Was im Auszug steht" }).waitFor();
    await foto(seite, groesse, "auszug-vorschau");
    await seite.getByRole("button", { name: "5 Vorgänge übernehmen" }).click();
    await seite.getByText("5 Vorgänge sind im Depot.").waitFor();
    await foto(seite, groesse, "auszug-ergebnis");
    await oeffne(seite, `${adresse}/vorgaenge`, "Einzelaktien");
    await ruhig(seite);
    await foto(seite, groesse, "auszug-vorgaenge");
    const filter = seite.getByRole("button", { name: /^Filter/ });
    if (await filter.isVisible()) {
      await filter.click();
      await seite.getByLabel("Art", { exact: true }).selectOption({ label: "Kauf" });
      await foto(seite, groesse, "auszug-vorgaenge-filter");
    }
    for (const text of konsole) {
      melde(`Konsole beim Auszug (${groesse.name}): ${text}`);
    }
    await kontext.close();
  }
}

/** Eigene Forderung anlegen, Zahlung und Titel erfassen (Fachkonzept E-70). */
async function forderungenAblauf(browser) {
  let adresse = null;
  for (const groesse of GROESSEN) {
    const { kontext, seite, konsole } = await neuerKontext(browser, groesse);
    await anmelden(seite);
    await oeffne(seite, `${ADRESSE}/#/forderungen`, "Eigene Forderungen");
    await ruhig(seite);
    const dialog = seite.locator("dialog[open]");
    const speichere = async () => {
      await dialog.getByRole("button", { name: "Speichern" }).click();
      await dialog.waitFor({ state: "detached" });
    };
    if (adresse === null) {
      await foto(seite, groesse, "forderungen-leer");
      await seite.getByRole("button", { name: "Geld verliehen" }).click();
      await dialog.getByLabel("An wen?").fill("Lea Beispiel");
      await dialog.getByLabel("Betrag in Euro").fill("80,00");
      await foto(seite, groesse, "forderungen-verliehen");
      await dialog.getByRole("button", { name: "Speichern" }).click();
      await seite.getByRole("heading", { name: /^Verliehen am/, level: 1 }).waitFor();
      await oeffne(seite, `${ADRESSE}/#/forderungen`, "Eigene Forderungen");
      await seite.getByRole("button", { name: "Forderung anlegen" }).click();
      await dialog.getByLabel("Wofür?").fill("Darlehen Fahrrad");
      await dialog.getByLabel("Wer schuldet dir das Geld?").selectOption("neu");
      await dialog.getByLabel("Name", { exact: true }).fill("Max Muster");
      await dialog.getByLabel(/^Anschrift/).fill("Musterweg 4\n12345 Musterstadt");
      await dialog.getByLabel("Betrag in Euro").fill("500,00");
      await dialog.getByLabel(/^Entstanden am/).fill("2025-02-01");
      await dialog.getByLabel(/^Fällig am/).fill("2025-03-01");
      await dialog.getByText("Weitere Angaben und Zinsen").click();
      await dialog.getByRole("button", { name: "Zinsregel hinzufügen" }).click();
      await dialog.getByLabel("Prozent im Jahr").fill("4,5");
      await dialog.getByLabel("Zinsen ab").fill("2025-03-01");
      await foto(seite, groesse, "forderungen-anlegen");
      await dialog.getByRole("button", { name: "Speichern" }).click();
      await seite.getByRole("heading", { name: "Darlehen Fahrrad", level: 1 }).waitFor();
      adresse = seite.url();
      await seite.getByRole("button", { name: "Zahlung erfassen" }).click();
      await dialog.getByLabel("Eingegangen am").fill("2025-05-01");
      await dialog.getByLabel("Betrag in Euro").fill("100,00");
      await speichere();
      await seite.getByRole("button", { name: "Ereignis erfassen" }).click();
      await dialog.getByLabel("Tag", { exact: true }).fill(tagAb(-20));
      await dialog.getByLabel("Rate im Monat in Euro").fill("50,00");
      await foto(seite, groesse, "forderungen-ereignis");
      await speichere();
      await oeffne(seite, `${adresse}/unterlagen`, "Darlehen Fahrrad");
      await seite.getByRole("button", { name: "Wiedervorlage anlegen" }).click();
      await dialog.getByLabel("Woran erinnern?").fill("Nachfragen, ob die Rate kommt");
      await dialog.getByLabel("Am", { exact: true }).fill(tagAb(0));
      await speichere();
      await seite.getByRole("button", { name: "Titel eintragen" }).click();
      await dialog.getByLabel(/^Gericht oder Stelle/).fill("Amtsgericht Musterstadt");
      await dialog.getByLabel(/^Aktenzeichen/).fill("11 B 1/25");
      await speichere();
      await oeffne(seite, `${ADRESSE}/#/forderungen`, "Eigene Forderungen");
    }
    await seite.getByRole("link", { name: "Darlehen Fahrrad" }).waitFor();
    await ruhig(seite);
    await foto(seite, groesse, "forderungen");
    for (const [pfad, name] of [
      ["", "ueberblick"],
      ["/rechenweg", "rechenweg"],
      ["/unterlagen", "unterlagen"],
      ["/schreiben", "schreiben"],
    ]) {
      await oeffne(seite, `${adresse}${pfad}`, "Darlehen Fahrrad");
      if (name === "schreiben") {
        // Der Empfänger kommt vom Schuldner; auf dem Foto soll er schon dastehen.
        await seite.waitForFunction(() =>
          [...document.querySelectorAll("input")].some((feld) => feld.value === "Max Muster"),
        );
      }
      await ruhig(seite);
      await foto(seite, groesse, `forderungen-${name}`);
    }
    await oeffne(seite, `${ADRESSE}/#/forderungen/schuldner`, "Eigene Forderungen");
    await seite.getByText("Max Muster").waitFor();
    await foto(seite, groesse, "forderungen-schuldner");
    for (const text of konsole) {
      melde(`Konsole bei den Forderungen (${groesse.name}): ${text}`);
    }
    await kontext.close();
  }
}

/** Rund 80 erfundene Umsätze über vier Monate, der jüngste zuerst wie in den meisten Dateien. */
function vieleUmsaetze() {
  const partner = [
    ["Biomarkt Beispiel", "Kartenzahlung", 23.45],
    ["Bäckerei Muster", "Kartenzahlung", 4.8],
    ["Tankstelle Musterstadt", "Kraftstoff", 61.2],
    ["Verkehrsbetriebe Musterstadt", "Monatskarte mit einem längeren Verwendungszweck", 49],
    ["Drogerie Beispiel", "Einkauf", 17.35],
    ["Streamingdienst Muster", "Abo", 12.99],
    ["Buchladen Beispiel", "Rechnung 2207", 19.9],
  ];
  return Array.from({ length: 80 }, (_, i) => {
    const tage = -3 - Math.floor(i * 1.4);
    if (i % 20 === 10) return [tage, "1850.00", "CRDT", "Beispiel GmbH", "Gehalt"];
    if (i % 8 === 4) return [tage, `${50 + i}.00`, "DBIT", "Erika Muster", "Rücklage"];
    const [name, zweck, betrag] = partner[i % partner.length];
    return [tage, (betrag + (i % 9)).toFixed(2), "DBIT", name, `${zweck} ${4000 + i}`];
  });
}

/**
 * Viele Umsätze (Fachkonzept Kap. 8, 10): überlappende Auszüge gemeinsam bestätigen, ein von
 * Hand erfasster Umsatz, Kategorie in der Zeile und für mehrere, dazu viele Vorschläge. Läuft
 * als letzter der Kontenabläufe, weil die Umsätze in den Zahlen der anderen fehlen.
 */
async function vieleUmsaetzeAblauf(browser) {
  let angelegt = false;
  const alle = vieleUmsaetze();
  const ruecklagen = alle.filter(([, , , , zweck]) => zweck === "Rücklage");
  for (const groesse of GROESSEN) {
    const { kontext, seite, konsole } = await neuerKontext(browser, groesse);
    await anmelden(seite);
    const dialog = seite.locator("dialog[open]");
    const geschlossen = () => dialog.waitFor({ state: "detached" });
    const legeAn = async (art, name) => {
      await oeffne(seite, `${ADRESSE}/#/konten`, "Konten");
      await seite.getByRole("button", { name: "Konto anlegen", exact: true }).click();
      await dialog.getByLabel("Art").selectOption(art);
      await dialog.getByLabel("Name").fill(name);
      await dialog.getByLabel("Kontostand in Euro").fill("500,00");
      await dialog.getByLabel("Stand vom").fill(tagAb(-130));
      await dialog.getByRole("button", { name: "Speichern" }).click();
      await geschlossen();
      await seite.getByRole("link", { name, exact: true }).waitFor();
    };
    const liesEin = async (name, umsaetze) => {
      await oeffne(seite, `${ADRESSE}/#/konten`, "Konten");
      await seite
        .getByRole("link", { name: `Kontoauszug einlesen für ${name}`, exact: true })
        .click();
      await zurVorschau(seite, kontoauszug(umsaetze, "0.00"));
      await seite.getByRole("button", { name: "Einlesen", exact: true }).click();
      await seite.getByText(/^Der Auszug ist eingelesen/).waitFor();
      await ruhig(seite);
    };
    if (!angelegt) {
      await legeAn("giro", "Familienkonto");
      await legeAn("sparen", "Reserve");
      await liesEin("Familienkonto", alle.slice(20));
      await liesEin("Familienkonto", alle);
      await seite.getByRole("button", { name: "Alle 60 als doppelt bestätigen" }).click();
      await seite.getByRole("button", { name: "Ja, doppelt" }).waitFor();
      await foto(seite, groesse, "konten-alle-doppelt");
      await seite.getByRole("button", { name: "Ja, doppelt" }).click();
      await seite.getByRole("button", { name: /als doppelt bestätigen$/ }).waitFor({ state: "detached" });
      await liesEin(
        "Reserve",
        ruecklagen.map(([tage, betrag, , , zweck]) => [tage, betrag, "CRDT", "Erika Muster", zweck]),
      );
    }
    await oeffne(seite, `${ADRESSE}/#/konten`, "Konten");
    await seite.getByRole("link", { name: "Familienkonto", exact: true }).click();
    await seite.getByText(/^80 Umsätze/).waitFor();
    await ruhig(seite);
    await foto(seite, groesse, "konten-viele-umsaetze");
    if (groesse.width >= 1120) {
      // Ohne Hinweis höchstens 48 px je Umsatz.
      const hoch = await seite
        .locator("li.fm-zeile")
        .evaluateAll((zeilen) => Math.max(...zeilen.map((z) => z.getBoundingClientRect().height)));
      if (hoch > 48) {
        melde(`Umsätze bei ${groesse.name}: eine Zeile ist ${hoch} px hoch`);
      }
    } else {
      await seite.getByRole("button", { name: /^Filter/ }).click();
      await foto(seite, groesse, "konten-filter");
      await seite.getByRole("button", { name: /^Filter/ }).click();
    }
    const markt = seite.locator("li.fm-zeile").filter({ hasText: "Biomarkt Beispiel" });
    await markt.nth(0).getByRole("combobox").selectOption({ label: "Lebensmittel" });
    await markt.nth(0).getByRole("button", { name: /immer verwenden$/ }).waitFor();
    await markt.nth(0).getByRole("checkbox").check(); // mit dem Hinweis auf das Ersetzen
    await markt.nth(1).getByRole("checkbox").check();
    await markt.nth(2).getByRole("checkbox").check();
    await ruhig(seite);
    await foto(seite, groesse, "konten-auswahl", { fullPage: false });
    await seite.getByRole("button", { name: "Auswahl aufheben" }).click();
    await markt.nth(0).getByRole("button", { name: /immer verwenden$/ }).click();
    await dialog.getByLabel("Enthält").waitFor();
    await foto(seite, groesse, "konten-immer-verwenden");
    await seite.keyboard.press("Escape");
    await geschlossen();
    await markt.nth(0).getByRole("combobox").selectOption({ label: "Ohne Kategorie" });
    await ruhig(seite);
    await oeffne(seite, `${ADRESSE}/#/konten/zuordnen`, "Konten");
    await seite.getByRole("heading", { name: /^\d+ Vorschläge$/ }).waitFor();
    await ruhig(seite);
    await foto(seite, groesse, "konten-viele-vorschlaege");
    angelegt = true;
    for (const fund of await zuKleineZiele(seite)) {
      melde(`Viele Umsätze bei ${groesse.name}: Ziel zu klein: ${fund}`);
    }
    const mehr = await ueberstand(seite);
    if (mehr > 0) {
      melde(`Viele Umsätze bei ${groesse.name}: ${mehr} px waagerecht zu breit`);
    }
    for (const text of konsole) {
      melde(`Konsole bei vielen Umsätzen (${groesse.name}): ${text}`);
    }
    await kontext.close();
  }
}

/** Neuer Kontext mit Fehlerprotokoll der Konsole; liefert Kontext, Seite und Protokoll. */
async function neuerKontext(browser, groesse) {
  const kontext = await browser.newContext({
    viewport: { width: groesse.width, height: groesse.height },
    ...DEUTSCH,
  });
  verfolge(kontext);
  const seite = await kontext.newPage();
  const konsole = protokolliere(seite);
  return { kontext, seite, konsole };
}

/**
 * Ob der aktive Reiter ganz in der sichtbaren Reiterleiste liegt. In schmalen Fenstern scrollt
 * die Leiste waagerecht; sonst sieht man nicht, in welchem Reiter man ist.
 */
async function aktiverReiterSichtbar(seite) {
  return seite.evaluate(() => {
    const leiste = document.querySelector("nav.fm-reiter");
    const aktiv = leiste?.querySelector("[aria-current='page']");
    if (!leiste || !aktiv) return false;
    const l = leiste.getBoundingClientRect();
    const a = aktiv.getBoundingClientRect();
    return a.left >= l.left - 0.5 && a.right <= l.right + 0.5;
  });
}

/**
 * Jeder Reiter der Aktenseite bei 1920, 1440 und 390 px, nach den Abläufen und damit mit
 * Verlauf, Wiedervorlagen, Dokumenten und Notizen. Prüft Zielgrößen und waagerechtes Scrollen.
 */
async function alleReiter(browser, akte) {
  for (const groesse of REITERGROESSEN) {
    const { kontext, seite, konsole } = await neuerKontext(browser, groesse);
    await anmelden(seite);
    for (const reiter of ["ueberblick", ...REITER]) {
      await oeffne(seite, reiter === "ueberblick" ? akte : `${akte}/${reiter}`, null);
      // Teile, die erst nach der Akte laden, sollen auf dem Foto stehen.
      await seite.getByText("Lädt …").first().waitFor({ state: "detached" });
      if (reiter === "einstellungen") {
        await seite.locator("section[aria-labelledby='wer-sieht'] p").first().waitFor();
      }
      await ruhig(seite);
      await foto(seite, groesse, `reiter-${reiter}`);
      for (const fund of await zuKleineZiele(seite)) {
        melde(`Reiter ${reiter} bei ${groesse.name}: Ziel zu klein: ${fund}`);
      }
      const mehr = await ueberstand(seite);
      if (mehr > 0) {
        melde(`Reiter ${reiter} bei ${groesse.name}: ${mehr} px waagerecht zu breit`);
      }
      if (!(await aktiverReiterSichtbar(seite))) {
        melde(`Reiter ${reiter} bei ${groesse.name}: aktiver Reiter nicht ganz in der Leiste`);
      }
    }
    for (const text of konsole) {
      melde(`Konsole bei den Reitern (${groesse.name}): ${text}`);
    }
    await kontext.close();
  }
}

/** Erfundene Texte der Beispielakte; die Notiz mit Absätzen und einem langen Wort. */
const AKTENTEXTE = {
  Rechtsgrund: "Kaufvertrag über ein Testgerät vom 02.01.2023, Rechnung Nr. 4711",
  Notiz:
    "Telefonat mit der Sachbearbeitung am 05.11.2026: Ratenzahlung grundsätzlich möglich.\n\n" +
    "Unterlagen nachgereicht; Zinsberechnung angefordert. " +
    "Forderungsaufstellungsnachforderungsschreiben noch offen.",
  Einschätzung: "Hauptforderung unstreitig, Inkassokosten überhöht.",
};

/** Rechtsgrund, Notiz und Einschätzung bearbeiten und ansehen (Fachkonzept E-57). */
async function aktentexte(browser, akte) {
  for (const groesse of GROESSEN.filter((g) => g.name !== "1920x1080")) {
    const { kontext, seite, konsole } = await neuerKontext(browser, groesse);
    await anmelden(seite);
    await oeffne(seite, `${akte}/notizen`, null);
    const bereich = seite.getByRole("region", { name: "Rechtsgrund, Notiz und Einschätzung" });
    await bereich.getByRole("button", { name: "Bearbeiten" }).click();
    for (const [feld, text] of Object.entries(AKTENTEXTE)) {
      await bereich.getByRole("textbox", { name: new RegExp(`^${feld}`) }).fill(text);
    }
    await bereich.scrollIntoViewIfNeeded();
    await foto(seite, groesse, "akte-texte-bearbeiten");
    await bereich.getByRole("button", { name: "Speichern" }).click();
    await bereich.getByRole("button", { name: "Bearbeiten" }).waitFor();
    await bereich.getByText(AKTENTEXTE.Rechtsgrund).waitFor();
    await foto(seite, groesse, "akte-texte");
    for (const text of konsole) {
      melde(`Konsole bei den Texten der Akte (${groesse.name}): ${text}`);
    }
    await kontext.close();
  }
}

/** Erfundene Angaben zum Gläubiger der Beispielakte; die Notiz mit Absätzen. */
const GLAEUBIGER = {
  Ansprechpartner: "Frau Beispiel, Forderungsmanagement",
  Telefon: "0123 4567890",
  "E-Mail": "forderungen@inkasso.example",
  Notiz:
    "Antwortet nur schriftlich.\n\n" +
    "Ratenangebot vom 05.11.2026 liegt dort vor; Rückmeldung zugesagt bis Monatsende.",
};

/** Angaben zum Gläubiger bearbeiten und ansehen (Fachkonzept Kap. 4.5, E-57). */
async function glaeubigerSeite(browser, akte) {
  for (const groesse of GROESSEN.filter((g) => g.name !== "1920x1080")) {
    const { kontext, seite, konsole } = await neuerKontext(browser, groesse);
    await anmelden(seite);
    await oeffne(seite, akte, null);
    await seite.getByRole("link", { name: "Angaben zum Gläubiger" }).click();
    await seite.getByRole("button", { name: "Bearbeiten" }).waitFor();
    await ruhig(seite);
    await seite.getByRole("button", { name: "Bearbeiten" }).click();
    await seite.getByLabel(/^Art/).selectOption({ label: "Inkassounternehmen" });
    for (const [feld, text] of Object.entries(GLAEUBIGER)) {
      await seite.getByRole("textbox", { name: new RegExp(`^${feld}`) }).fill(text);
    }
    await foto(seite, groesse, "glaeubiger-bearbeiten");
    await seite.getByRole("button", { name: "Speichern" }).click();
    await seite.getByRole("button", { name: "Bearbeiten" }).waitFor();
    await seite.getByText(GLAEUBIGER.Ansprechpartner).waitFor();
    await foto(seite, groesse, "glaeubiger");
    const mehr = await ueberstand(seite);
    if (mehr > 0) {
      melde(`Gläubiger bei ${groesse.name}: ${mehr} px waagerecht zu breit`);
    }
    for (const text of konsole) {
      melde(`Konsole beim Gläubiger (${groesse.name}): ${text}`);
    }
    await kontext.close();
  }
}

/** Erfundener Vertreter der Beispielakte und sein Aktenzeichen. */
const VERTRETER = {
  name: "Beispiel Forderungsdienst GmbH",
  aktenzeichen: "INK-2026/0815",
  anschrift: "Hauptstraße 9\n11111 Musterhausen",
};

/**
 * Vertreterwechsel und Aktenzeichen des Vertreters erfassen, dann Abschnitt an der Akte, Seite
 * des Vertreters und Empfänger eines Schreibens ansehen (Fachkonzept Kap. 4.5, 9; E-59). Die
 * Daten legt nur der erste Durchgang an.
 */
async function vertreterAblauf(browser, akte) {
  let angelegt = false;
  for (const groesse of GROESSEN.filter((g) => g.name !== "1920x1080")) {
    const { kontext, seite, konsole } = await neuerKontext(browser, groesse);
    await anmelden(seite);
    await oeffne(seite, `${akte}/forderung`, null);
    const abschnitt = seite.getByRole("region", { name: "Vertreter und Aktenzeichen" });
    if (!angelegt) {
      const ereignis = await ereignisDialog(seite);
      await ereignis.getByRole("combobox", { name: "Ereignis" }).selectOption("vertreterwechsel");
      await ereignis.getByLabel("Datum").fill("2025-02-01");
      await ereignis.getByLabel("Vertreter", { exact: true }).selectOption("neu");
      await ereignis.getByLabel("Name des Vertreters").fill(VERTRETER.name);
      await ereignis.getByLabel("Art des Vertreters").selectOption("inkasso");
      await ereignis.scrollIntoViewIfNeeded();
      await foto(seite, groesse, "vertreterwechsel-erfassen");
      await erfasseEreignis(seite, ereignis);
      await abschnitt.getByRole("link", { name: VERTRETER.name }).waitFor();

      const neu = seite.getByRole("form", { name: "Aktenzeichen hinzufügen" });
      await neu.getByLabel("Stelle").selectOption("vertreter");
      await neu.getByRole("option", { name: new RegExp(VERTRETER.name) }).waitFor({
        state: "attached",
      });
      await neu.getByLabel("Vertreter", { exact: true }).selectOption({
        label: `${VERTRETER.name} (Inkassounternehmen)`,
      });
      await neu.getByLabel("Aktenzeichen").fill(VERTRETER.aktenzeichen);
      await neu.getByRole("button", { name: "Aktenzeichen hinzufügen" }).click();
      await abschnitt.getByText(VERTRETER.aktenzeichen).waitFor();
      angelegt = true;
    }
    await abschnitt.scrollIntoViewIfNeeded();
    await foto(seite, groesse, "akte-vertreter");

    await abschnitt.getByRole("link", { name: VERTRETER.name }).click();
    await seite.getByRole("button", { name: "Bearbeiten" }).waitFor();
    await ruhig(seite);
    if (groesse.name === "1366x768") {
      await seite.getByRole("button", { name: "Bearbeiten" }).click();
      await seite.getByRole("textbox", { name: /^Anschrift/ }).fill(VERTRETER.anschrift);
      await foto(seite, groesse, "vertreter-bearbeiten");
      await seite.getByRole("button", { name: "Speichern" }).click();
      await seite.getByRole("button", { name: "Bearbeiten" }).waitFor();
    }
    await foto(seite, groesse, "vertreter");

    await oeffne(seite, `${akte}/schreiben`, null);
    await seite.getByLabel("Schreiben", { exact: true }).selectOption("V-01");
    await seite.getByRole("button", { name: "Entwurf herunterladen" }).waitFor();
    await ruhig(seite);
    const zeichen = await seite.getByLabel(/^Ihr Zeichen/).inputValue();
    if (zeichen !== VERTRETER.aktenzeichen) {
      melde(`Schreiben bei ${groesse.name}: „Ihr Zeichen“ ist „${zeichen}“`);
    }
    await foto(seite, groesse, "schreiben-vertreter");
    for (const text of konsole) {
      melde(`Konsole beim Vertreter (${groesse.name}): ${text}`);
    }
    await kontext.close();
  }
}

const TITEL = {
  stelle: "Amtsgericht Beispielstadt",
  aktenzeichen: "26-0000042-0-7",
};

/**
 * Titel anlegen, ändern und von einer Zustellung aus nennen (Fachkonzept Kap. 4.5, E-59). Die
 * Daten legt nur der erste Durchgang an; das Formular zum Ändern fotografiert nur 1366 × 768.
 */
async function titelAblauf(browser, akte) {
  let angelegt = false;
  for (const groesse of GROESSEN.filter((g) => g.name !== "1920x1080")) {
    const { kontext, seite, konsole } = await neuerKontext(browser, groesse);
    await anmelden(seite);
    await oeffne(seite, `${akte}/forderung`, null);
    const abschnitt = seite.getByRole("region", { name: "Titel", exact: true });
    if (!angelegt) {
      const neu = seite.getByRole("form", { name: "Titel hinzufügen" });
      await neu.getByLabel("Art").selectOption("vollstreckungsbescheid");
      await neu.getByLabel("Gericht oder Behörde").fill(TITEL.stelle);
      await neu.getByLabel(/^Land/).selectOption("BY");
      await neu.getByLabel("Aktenzeichen des Titels").fill(TITEL.aktenzeichen);
      await neu.getByLabel(/^Erlassen am/).fill("2026-03-02");
      await neu.getByLabel("Nachweis").selectOption("behauptet");
      await neu.scrollIntoViewIfNeeded();
      await foto(seite, groesse, "titel-erfassen");
      await neu.getByRole("button", { name: "Titel hinzufügen" }).click();
      await abschnitt.getByText("nur behauptet").waitFor();
      await abschnitt.scrollIntoViewIfNeeded();
      await foto(seite, groesse, "akte-titel-behauptet");
      angelegt = true;
    }
    if (groesse.name === "1366x768") {
      await abschnitt
        .getByRole("button", { name: `Titel ${TITEL.aktenzeichen} ändern` })
        .click();
      const aendern = seite.getByRole("form", { name: "Titel speichern" });
      await aendern.getByLabel("Nachweis").selectOption("liegt_vor");
      await aendern.scrollIntoViewIfNeeded();
      await foto(seite, groesse, "titel-aendern");
      await aendern.getByRole("button", { name: "Titel speichern" }).click();
      await abschnitt.getByText("liegt vor").waitFor();

      const ereignis = await ereignisDialog(seite);
      await ereignis
        .getByRole("combobox", { name: "Ereignis" })
        .selectOption("zustellung_vollstreckungsbescheid");
      await ereignis.getByLabel(/^Datum/).fill("2026-03-05");
      await ereignis.getByLabel(/^Titel/).selectOption({ index: 1 });
      await ereignis.scrollIntoViewIfNeeded();
      await foto(seite, groesse, "ereignis-mit-titel-erfassen");
      await erfasseEreignis(seite, ereignis);
    }
    await abschnitt.scrollIntoViewIfNeeded();
    await foto(seite, groesse, "akte-titel");
    if (groesse.name !== "390x844") {
      await oeffne(seite, `${akte}/verlauf`, null);
      const ereignisse = seite.getByRole("region", { name: "Verlauf", exact: true });
      await ereignisse.getByText(new RegExp(TITEL.aktenzeichen)).first().waitFor();
      await ereignisse.scrollIntoViewIfNeeded();
      await foto(seite, groesse, "ereignisse-mit-titel");
      await oeffne(seite, `${akte}/forderung`, null);
    }
    // Ist der Titel, auf den die Zustellung verweist, nur behauptet, steht die Verjährung als
    // ungeklärt da (Kap. 5.5). Danach liegt er wieder vor, damit die übrigen Fotos gleich bleiben.
    for (const [nachweis, marke] of [
      ["behauptet", "nur behauptet"],
      ["liegt_vor", "liegt vor"],
    ]) {
      await abschnitt
        .getByRole("button", { name: `Titel ${TITEL.aktenzeichen} ändern` })
        .click();
      const aendern = seite.getByRole("form", { name: "Titel speichern" });
      await aendern.getByLabel("Nachweis").selectOption(nachweis);
      await aendern.getByRole("button", { name: "Titel speichern" }).click();
      await abschnitt.getByText(marke).waitFor();
      if (nachweis === "behauptet") {
        const verjaehrung = seite.getByRole("region", { name: "Verjährung", exact: true });
        // Die Überschrift der Variante mit dem Titel steht immer da; die Tabelle ohne ihn nur,
        // wenn ein Ende abweicht (Entscheidung vom 18.12.2026).
        await verjaehrung
          .getByRole("heading", { name: /^Mit dem behaupteten Titel/ })
          .waitFor();
        await verjaehrung.scrollIntoViewIfNeeded();
        await foto(seite, groesse, "verjaehrung-ungeklaert");
      }
    }
    for (const text of konsole) {
      melde(`Konsole beim Titel (${groesse.name}): ${text}`);
    }
    await kontext.close();
  }
}

/**
 * Kennzeichen „öffentlich-rechtlich“ setzen und wieder entfernen (Fachkonzept Kap. 5.4, E-59): Statt
 * Fristen und Verjährung steht der Hinweis da. Danach ist die Akte wie vorher.
 */
async function oeffentlichAblauf(browser, akte) {
  for (const groesse of GROESSEN.filter((g) => g.name !== "1920x1080")) {
    const { kontext, seite, konsole } = await neuerKontext(browser, groesse);
    await anmelden(seite);
    await oeffne(seite, `${akte}/einstellungen`, null);
    await seite.getByRole("button", { name: "Als öffentlich-rechtlich kennzeichnen" }).click();
    await seite
      .getByRole("button", { name: "Kennzeichen „öffentlich-rechtlich“ entfernen" })
      .waitFor();
    await oeffne(seite, akte, null);
    const fristen = seite.getByRole("region", { name: "Was steht an?" });
    await fristen.getByText(/weder Verjährung noch Rechtsbehelfsfristen/).waitFor();
    await fristen.scrollIntoViewIfNeeded();
    await foto(seite, groesse, "akte-oeffentlich-rechtlich");
    await oeffne(seite, `${akte}/einstellungen`, null);
    await seite
      .getByRole("button", { name: "Kennzeichen „öffentlich-rechtlich“ entfernen" })
      .click();
    await seite.getByRole("button", { name: "Als öffentlich-rechtlich kennzeichnen" }).waitFor();
    for (const text of konsole) {
      melde(`Konsole beim Kennzeichen öffentlich-rechtlich (${groesse.name}): ${text}`);
    }
    await kontext.close();
  }
}

/** Erfundene zweite Akte für die Ampel der Verjährung: ohne Zinsen, Ende am 31.12.2024. */
const AMPEL_AKTE = {
  aktenzeichen: "GK-0002",
  betrag: "1000,00",
  faellig: "2021-05-10",
  ende: "31.12.2024",
  stichtag: "2024-12-21",
};

/**
 * Ampel an der Verjährung (Fachkonzept Kap. 5.4, Kap. 10): zehn Tage vor dem Ende steht sie auf
 * Gelb. Die Enden der Beispielakte liegen nach dem letzten Basiszinssatz in den Stammdaten; zu
 * einem Stichtag kurz davor rechnet die Akte nicht. Deshalb legt der erste Durchgang eine zweite
 * Akte ohne Zinsen an, fällig 2021, Ende der regelmäßigen Verjährung am 31.12.2024. Das läuft
 * zuletzt, damit die übrigen Fotos nur die Beispielakte zeigen.
 */
async function verjaehrungAmpelAblauf(browser) {
  let adresse = null;
  for (const groesse of GROESSEN.filter((g) => g.name !== "1920x1080")) {
    const { kontext, seite, konsole } = await neuerKontext(browser, groesse);
    await anmelden(seite);
    if (adresse === null) {
      await oeffne(seite, `${ADRESSE}/#/akten`, "Akten");
      await ruhig(seite);
      await seite.locator("#glaeubiger").selectOption({ index: 1 });
      await seite.getByLabel(/^Aktenzeichen des Gläubigers/).fill(AMPEL_AKTE.aktenzeichen);
      await seite.getByRole("button", { name: "Akte anlegen" }).click();
      await seite.waitForURL(/#\/akten\/[^/]+$/);
      adresse = `${seite.url()}/forderung`;
      await oeffne(seite, adresse, null);
      const bestandteil = seite.getByRole("form", { name: "Bestandteil" });
      await bestandteil.getByLabel("Betrag in Euro").fill(AMPEL_AKTE.betrag);
      await bestandteil.getByLabel(/^Entstanden am/).fill(AMPEL_AKTE.faellig);
      await bestandteil.getByLabel(/^Fällig am/).fill(AMPEL_AKTE.faellig);
      await bestandteil.getByRole("button", { name: "Bestandteil hinzufügen" }).click();
    } else {
      await oeffne(seite, adresse, null);
    }
    const verjaehrung = seite.getByRole("region", { name: "Verjährung", exact: true });
    await verjaehrung.getByText(AMPEL_AKTE.ende).first().waitFor();
    await seite.getByRole("button", { name: "Anderen Stichtag wählen" }).click();
    await seite.getByLabel("Stichtag", { exact: true }).fill(AMPEL_AKTE.stichtag);
    await verjaehrung.getByText(`${AMPEL_AKTE.ende}, noch 10 Tage`).waitFor();
    await verjaehrung.getByText("Gelb", { exact: true }).waitFor();
    await ruhig(seite);
    await verjaehrung.scrollIntoViewIfNeeded();
    await foto(seite, groesse, "verjaehrung-ampel-gelb");
    for (const text of konsole) {
      melde(`Konsole bei der Ampel der Verjährung (${groesse.name}): ${text}`);
    }
    await kontext.close();
  }
}

const SCHRIFTVERKEHR = [
  {
    datum: "2026-03-10",
    uhrzeit: "10:15",
    richtung: "eingehend",
    art: "Brief",
    text:
      "Schreiben des Inkassobüros: Forderung nebst Zinsen, Zahlung binnen zwei Wochen erbeten." +
      "\nBeigefügt: Forderungsaufstellung.",
  },
  {
    datum: "2026-03-12",
    uhrzeit: "",
    richtung: "ausgehend",
    art: "Telefonat",
    text: "Ratenzahlung von 50 Euro monatlich angeboten; Rückruf zugesagt.",
  },
];

/**
 * Schriftverkehr im Verlauf der Akte (Fachkonzept Kap. 4.5, E-57, E-62). Die Einträge legt nur
 * der erste Durchgang über „Schriftverkehr eintragen“ an; das Angebot nach dem Speichern bleibt
 * unbenutzt, damit Fristen und Verjährung der Beispielakte für die übrigen Fotos gleich bleiben.
 * Der erste Durchgang öffnet die alte Adresse der Chronik und prüft die Weiterleitung.
 */
async function chronikAblauf(browser, akte) {
  let angelegt = false;
  for (const groesse of GROESSEN.filter((g) => g.name !== "1920x1080")) {
    const { kontext, seite, konsole } = await neuerKontext(browser, groesse);
    await anmelden(seite);
    if (!angelegt) {
      await seite.goto(`${akte}/chronik`);
      await seite.waitForURL(/\/verlauf$/);
      await seite.getByRole("heading", { name: "Verlauf", exact: true }).waitFor();
      for (const [i, eintrag] of SCHRIFTVERKEHR.entries()) {
        const formular = await dialogAus(seite, "Schriftverkehr eintragen");
        await formular.getByLabel("Datum").fill(eintrag.datum);
        await formular.getByLabel(/^Uhrzeit/).fill(eintrag.uhrzeit);
        await formular.getByLabel("Richtung").selectOption(eintrag.richtung);
        await formular.getByLabel(/^Art/).fill(eintrag.art);
        await formular.getByLabel(/^Text/).fill(eintrag.text);
        if (i === 0) {
          await foto(seite, groesse, "schriftverkehr-erfassen");
        }
        await formular.getByRole("button", { name: "Speichern" }).click();
        await formular.getByRole("button", { name: "Als Anerkenntnis erfassen" }).waitFor();
        if (i === 0) {
          await foto(seite, groesse, "schriftverkehr-angebot");
        }
        await formular.getByRole("button", { name: "Fertig" }).click();
        await seite.locator("dialog").waitFor({ state: "detached" });
      }
      angelegt = true;
    } else {
      await oeffne(seite, `${akte}/verlauf`, null);
    }
    const liste = seite.getByRole("region", { name: "Verlauf", exact: true });
    const filter = seite.getByRole("region", { name: "Suchen und filtern" });
    await liste.getByText(SCHRIFTVERKEHR[1].text).waitFor();
    await ruhig(seite);
    await foto(seite, groesse, "akte-verlauf");
    for (const fund of await zuKleineZiele(seite)) {
      melde(`Verlauf bei ${groesse.name}: Ziel zu klein: ${fund}`);
    }
    const mehr = await ueberstand(seite);
    if (mehr > 0) {
      melde(`Verlauf bei ${groesse.name}: ${mehr} px waagerecht zu breit`);
    }
    if (groesse.name === "1366x768") {
      await filter.getByLabel("Ausgehend").check();
      await filter.getByLabel(/^Suche im Schriftverkehr/).fill("raten");
      await filter.getByRole("button", { name: "Anzeigen" }).click();
      await filter.getByRole("button", { name: "Alle zeigen" }).waitFor();
      await ruhig(seite);
      // „Alle zeigen“ erscheint schon beim Absenden; die Antwort kann danach kommen.
      const brief = liste.getByText(/Schreiben des Inkassobüros/);
      await brief.waitFor({ state: "detached", timeout: 10_000 }).catch(() => undefined);
      if ((await brief.count()) > 0) {
        melde("Verlauf: Die Suche zeigt auch den Brief");
      }
      await foto(seite, groesse, "verlauf-suche");
      await filter.getByRole("button", { name: "Alle zeigen" }).click();
      await ruhig(seite);
      await filter.getByRole("button", { name: /^Zahlungen/ }).click();
      if ((await liste.getByText(SCHRIFTVERKEHR[1].text).count()) > 0) {
        melde("Verlauf: Die Auswahl „Zahlungen“ zeigt Schriftverkehr");
      }
      await foto(seite, groesse, "verlauf-zahlungen");
    }
    for (const text of konsole) {
      melde(`Konsole beim Verlauf (${groesse.name}): ${text}`);
    }
    await kontext.close();
  }
}

/**
 * Bestreiten mit Umfang und Ruhen an der Beispielakte (Fachkonzept Kap. 6, E-57). Der erste
 * Durchgang erfasst beides, der letzte löscht es wieder, damit die Fotos danach die Akte wie
 * vorher zeigen.
 */
async function ruhenBestreitenAblauf(browser, akte) {
  const groessen = GROESSEN.filter((g) => g.name !== "1920x1080");
  for (const [i, groesse] of groessen.entries()) {
    const { kontext, seite, konsole } = await neuerKontext(browser, groesse);
    await anmelden(seite);
    await oeffne(seite, akte, null);
    if (i === 0) {
      let formular = await ereignisDialog(seite);
      await formular.getByLabel("Ereignis").selectOption("forderung_bestritten");
      await formular.getByLabel("Datum", { exact: true }).fill("2026-11-02");
      await formular.getByLabel("Umfang").selectOption("teilweise");
      await formular.getByLabel(/^Bestrittener Betrag/).fill("120,00");
      await formular.scrollIntoViewIfNeeded();
      await foto(seite, groesse, "ereignis-bestreiten");
      await erfasseEreignis(seite, formular);
      formular = await ereignisDialog(seite);
      await formular.getByLabel("Ereignis").selectOption("akte_ruht");
      await formular.getByLabel("Datum", { exact: true }).fill("2026-11-10");
      await erfasseEreignis(seite, formular);
    }
    await seite.getByText(/Die Akte ruht/).waitFor();
    await seite.getByText(/Bestritten \(teilweise bestritten: 120,00/).waitFor();
    await seite.getByRole("heading", { name: "Woraus besteht die Restschuld?" }).scrollIntoViewIfNeeded();
    await foto(seite, groesse, "akte-ruht-bestritten");
    await oeffne(seite, `${ADRESSE}/#/akten`, "Akten");
    await seite.locator("table .kern-badge").filter({ hasText: "ruht" }).waitFor();
    await foto(seite, groesse, "aktenliste-ruht");
    if (i === groessen.length - 1) {
      await loescheImVerlauf(seite, akte, ["Akte ruht", "teilweise bestritten"]);
      await oeffne(seite, akte, null);
      await ruhig(seite);
      if ((await seite.getByText(/Die Akte ruht/).count()) > 0) {
        melde("Ruhen: Nach dem Löschen ruht die Akte noch");
      }
    }
    for (const text of konsole) {
      melde(`Konsole bei Ruhen und Bestreiten (${groesse.name}): ${text}`);
    }
    await kontext.close();
  }
}

/**
 * Angebot und Vereinbarung eines außergerichtlichen Vergleichs an der Beispielakte (Fachkonzept
 * Kap. 6, E-58). Der erste Durchgang erfasst beides, der letzte löscht es wieder, damit die Fotos
 * danach die Akte wie vorher zeigen.
 */
async function vergleichAblauf(browser, akte) {
  const groessen = GROESSEN.filter((g) => g.name !== "1920x1080");
  for (const [i, groesse] of groessen.entries()) {
    const { kontext, seite, konsole } = await neuerKontext(browser, groesse);
    await anmelden(seite);
    await oeffne(seite, akte, null);
    if (i === 0) {
      let formular = await ereignisDialog(seite);
      await formular.getByLabel("Ereignis").selectOption("vergleich_angeboten");
      await formular.getByLabel("Datum", { exact: true }).fill(tagAb(-10));
      await formular.getByLabel("Angeboten von").selectOption("schuldner");
      await formular.getByLabel("Betrag des Vergleichs in Euro").fill("450,00");
      await formular.getByLabel(/^Gültig bis/).fill(tagAb(20));
      await formular.scrollIntoViewIfNeeded();
      await foto(seite, groesse, "ereignis-vergleich-angeboten");
      await erfasseEreignis(seite, formular);
      await seite.getByText(/Vergleich angeboten \(450,00\s€, vom Schuldner/).waitFor();
      await seite.getByRole("heading", { name: "Woraus besteht die Restschuld?" }).scrollIntoViewIfNeeded();
      await foto(seite, groesse, "akte-vergleich-angeboten");
      formular = await ereignisDialog(seite);
      await formular.getByLabel("Ereignis").selectOption("vergleich_vereinbart");
      await formular.getByLabel("Datum", { exact: true }).fill(tagAb(-3));
      await formular.getByLabel("Betrag des Vergleichs in Euro").fill("500,00");
      await formular.getByLabel("Zahlbar bis").fill(tagAb(180));
      await formular.getByLabel(/^Rate in Euro/).fill("25,00");
      await formular.scrollIntoViewIfNeeded();
      await foto(seite, groesse, "ereignis-vergleich-vereinbart");
      await erfasseEreignis(seite, formular);
    }
    await seite.getByText(/Vergleich vereinbart \(500,00\s€, zahlbar bis/).waitFor();
    if ((await seite.getByText(/Vergleich angeboten \(/).count()) > 0) {
      melde("Vergleich: Nach der Vereinbarung steht das Angebot noch als Merkmal da");
    }
    await seite.getByRole("heading", { name: "Woraus besteht die Restschuld?" }).scrollIntoViewIfNeeded();
    await foto(seite, groesse, "akte-vergleich-vereinbart");
    await oeffne(seite, `${ADRESSE}/#/`, "Übersicht");
    await seite.getByText("Vergleich: 25,00 €").waitFor();
    await foto(seite, groesse, "uebersicht-vergleichsrate");
    if (i === groessen.length - 1) {
      await loescheImVerlauf(seite, akte, ["Vergleich vereinbart", "Vergleich angeboten"]);
      await oeffne(seite, akte, null);
      await ruhig(seite);
      if ((await seite.getByText(/Vergleich (angeboten|vereinbart) \(/).count()) > 0) {
        melde("Vergleich: Nach dem Löschen steht noch ein Merkmal des Vergleichs da");
      }
    }
    for (const text of konsole) {
      melde(`Konsole beim Vergleich (${groesse.name}): ${text}`);
    }
    await kontext.close();
  }
}

/**
 * Erlass (Fachkonzept Kap. 5.2, Kap. 6, E-58): ein Teilerlass auf einen Bestandteil, dann ein
 * vereinbarter Vergleich, den die Zahlung der Beispielakte schon deckt, mit dem Vorschlag, den
 * Rest zu erlassen, und der Erlass des Rests auf Klick. Der letzte Durchgang löscht alles wieder,
 * damit die folgenden Abläufe die Akte wie vorher sehen.
 */
async function erlassAblauf(browser, akte) {
  const groessen = GROESSEN.filter((g) => g.name !== "1920x1080");
  for (const [i, groesse] of groessen.entries()) {
    const { kontext, seite, konsole } = await neuerKontext(browser, groesse);
    await anmelden(seite);
    await oeffne(seite, akte, null);
    if (i === 0) {
      let formular = await ereignisDialog(seite);
      await formular.getByLabel("Ereignis").selectOption("erlass");
      await formular.getByLabel("Datum", { exact: true }).fill(tagAb(-20));
      await formular.getByLabel("Erlassen wird").selectOption("betrag");
      await formular.getByLabel("Erlassener Betrag in Euro").fill("50,00");
      // Die Kosten der Beispielakte sind schon bezahlt; der Teilerlass wirkt auf die Hauptforderung.
      await formular.getByLabel("Hauptforderung", { exact: true }).check();
      await formular.scrollIntoViewIfNeeded();
      await foto(seite, groesse, "ereignis-erlass-betrag");
      await erfasseEreignis(seite, formular);
      formular = await ereignisDialog(seite);
      await formular.getByLabel("Ereignis").selectOption("vergleich_vereinbart");
      await formular.getByLabel("Datum", { exact: true }).fill("2025-03-01");
      await formular.getByLabel("Betrag des Vergleichs in Euro").fill("700,00");
      await formular.getByLabel("Zahlbar bis").fill("2025-12-31");
      await erfasseEreignis(seite, formular);
      const vorschlag = seite.getByText(/Vorschlag: den Rest erlassen/);
      await vorschlag.waitFor();
      await seite.getByRole("heading", { name: "Woraus besteht die Restschuld?" }).scrollIntoViewIfNeeded();
      await foto(seite, groesse, "akte-erlass-vorschlag");
      await seite.getByLabel("Tag des Erlasses").fill(tagAb(-1));
      await seite.getByRole("button", { name: "Rest erlassen" }).click();
      await vorschlag.waitFor({ state: "detached" });
    }
    await ruhig(seite);
    if ((await seite.getByText(/Vergleich vereinbart \(/).count()) > 0) {
      melde("Erlass: Nach dem Erlass des Rests steht die Vereinbarung noch als Merkmal da");
    }
    await seite.getByRole("heading", { name: "Woraus besteht die Restschuld?" }).scrollIntoViewIfNeeded();
    await foto(seite, groesse, "akte-erlass-rest");
    await oeffne(seite, `${akte}/verlauf`, null);
    const rest = seite
      .getByRole("region", { name: "Verlauf", exact: true })
      .getByText(/der ganze Rest/);
    await rest.waitFor();
    await rest.scrollIntoViewIfNeeded();
    await foto(seite, groesse, "akte-erlass-ereignisse");
    if (i === groessen.length - 1) {
      await loescheImVerlauf(seite, akte, [
        "der ganze Rest",
        "Vergleich vereinbart",
        "ein Betrag, nur auf",
      ]);
      await oeffne(seite, akte, null);
      await ruhig(seite);
      if ((await seite.getByText(/Vorschlag: den Rest erlassen/).count()) > 0) {
        melde("Erlass: Nach dem Löschen steht noch der Vorschlag da");
      }
    }
    for (const text of konsole) {
      melde(`Konsole beim Erlass (${groesse.name}): ${text}`);
    }
    await kontext.close();
  }
}

/** Erfundener Schriftverkehr am Gläubiger, der keine einzelne Akte betrifft. */
const AM_GLAEUBIGER = {
  datum: "2026-11-20",
  richtung: "ausgehend",
  art: "Brief",
  text: "Bitte um Auskunft über gespeicherte Daten und eine Aufstellung aller Forderungen.",
  datei: "Auskunftsersuchen.pdf",
};

/**
 * Schriftverkehr und Dokumente am Gläubiger (Fachkonzept Kap. 4.5, E-57). Den Eintrag und sein
 * Dokument legt nur der erste Durchgang an.
 */
async function glaeubigerEintraegeAblauf(browser, akte) {
  let angelegt = false;
  for (const groesse of GROESSEN.filter((g) => g.name !== "1920x1080")) {
    const { kontext, seite, konsole } = await neuerKontext(browser, groesse);
    await anmelden(seite);
    await oeffne(seite, akte, null);
    await seite.getByRole("link", { name: "Angaben zum Gläubiger" }).click();
    const bereich = seite.getByRole("region", { name: "Schriftverkehr am Gläubiger" });
    await bereich.waitFor();
    if (!angelegt) {
      await bereich.getByLabel("Datum").fill(AM_GLAEUBIGER.datum);
      await bereich.getByLabel("Richtung").selectOption(AM_GLAEUBIGER.richtung);
      await bereich.getByLabel(/^Art/).fill(AM_GLAEUBIGER.art);
      await bereich.getByLabel(/^Text/).fill(AM_GLAEUBIGER.text);
      await bereich
        .getByRole("heading", { name: "Schriftverkehr erfassen" })
        .scrollIntoViewIfNeeded();
      await foto(seite, groesse, "glaeubiger-schriftverkehr-erfassen");
      await bereich.getByRole("button", { name: "Speichern" }).click();
      await bereich.getByText("Gespeichert.").waitFor();
      const dokumente = seite.getByRole("region", { name: "Dokumente am Gläubiger" });
      await dokumente.getByLabel("Datei").setInputFiles({
        name: AM_GLAEUBIGER.datei,
        mimeType: "application/pdf",
        buffer: Buffer.from("%PDF-1.7\n% Beispiel\n"),
      });
      await dokumente.getByLabel(/^Beleg zu Ereignis/).selectOption({ index: 1 });
      await dokumente.getByRole("button", { name: "Hochladen" }).click();
      await dokumente.getByText("Das Dokument ist gespeichert.").waitFor();
      angelegt = true;
    }
    await bereich.getByText(AM_GLAEUBIGER.text).waitFor();
    await seite.getByRole("link", { name: AM_GLAEUBIGER.datei }).waitFor();
    await ruhig(seite);
    await bereich.scrollIntoViewIfNeeded();
    await foto(seite, groesse, "glaeubiger-schriftverkehr");
    for (const fund of await zuKleineZiele(seite)) {
      melde(`Gläubiger bei ${groesse.name}: Ziel zu klein: ${fund}`);
    }
    const mehr = await ueberstand(seite);
    if (mehr > 0) {
      melde(`Schriftverkehr am Gläubiger bei ${groesse.name}: ${mehr} px waagerecht zu breit`);
    }
    if (groesse.name === "1366x768") {
      await bereich.getByLabel("Eingehend").check();
      await bereich.getByRole("button", { name: "Anzeigen" }).click();
      await bereich.getByText("Keine Einträge zu dieser Auswahl.").waitFor();
      await bereich.getByRole("button", { name: "Alle zeigen" }).click();
      await bereich.getByText(AM_GLAEUBIGER.text).waitFor();
    }
    for (const text of konsole) {
      melde(`Konsole beim Schriftverkehr am Gläubiger (${groesse.name}): ${text}`);
    }
    await kontext.close();
  }
}

/** Erfundenes Schreiben an der Akte mit den Angaben zu seinem Stand (E-60). */
const SCHRIFTSTUECK = {
  datei: "Antwort an den Gläubiger.pdf",
  bezeichnung: "Widerspruch gegen die Kostenaufstellung, Bitte um Belege",
};

/**
 * Angaben zum Stand eines Schriftstücks an der Akte (Fachkonzept E-60, Kap. 9): Bezeichnung,
 * Daten und das Angebot, den Versand als Schriftverkehr zu erfassen. Das Dokument und seine
 * Angaben legt nur der erste Durchgang an.
 */
async function schriftstueckAblauf(browser, akte) {
  let angelegt = false;
  for (const groesse of GROESSEN.filter((g) => g.name !== "1920x1080")) {
    const { kontext, seite, konsole } = await neuerKontext(browser, groesse);
    await anmelden(seite);
    await oeffne(seite, `${akte}/dokumente`, null);
    const dokumente = seite.getByRole("region", { name: "Dokumente", exact: true });
    await dokumente.waitFor();
    if (!angelegt) {
      const dialog = await dialogAus(seite, "Dokument hochladen");
      await dialog.getByLabel("Datei").setInputFiles({
        name: SCHRIFTSTUECK.datei,
        mimeType: "application/pdf",
        buffer: Buffer.from("%PDF-1.7\n% Beispiel\n"),
      });
      await dialog.getByRole("button", { name: "Hochladen" }).click();
      await dialog.waitFor({ state: "detached" });
      await dokumente
        .getByRole("button", { name: `Angaben ändern: ${SCHRIFTSTUECK.datei}` })
        .click();
      await dokumente.getByLabel(/^Bezeichnung/).fill(SCHRIFTSTUECK.bezeichnung);
      await dokumente.getByLabel(/^Datum des Schreibens/).fill(tagAb(-3));
      await dokumente.getByLabel(/^Versendet am/).fill(tagAb(-2));
      await ruhig(seite);
      await dokumente.getByRole("heading", { name: /^Angaben zu/ }).scrollIntoViewIfNeeded();
      await foto(seite, groesse, "schriftstueck-angaben");
      await dokumente.getByRole("button", { name: "Angaben speichern" }).click();
      await dokumente.getByText("Die Angaben sind gespeichert.").waitFor();
      await dokumente.getByRole("link", { name: "Zum Verlauf" }).waitFor();
      await ruhig(seite);
      await dokumente.scrollIntoViewIfNeeded();
      await foto(seite, groesse, "schriftstueck-versand-angebot");
      await dokumente.getByRole("button", { name: "Nicht erfassen" }).click();
      angelegt = true;
    }
    await dokumente.getByText(SCHRIFTSTUECK.bezeichnung).waitFor();
    await ruhig(seite);
    await dokumente.scrollIntoViewIfNeeded();
    await foto(seite, groesse, "akte-dokumente-stand");
    for (const text of konsole) {
      melde(`Konsole bei den Angaben zum Schriftstück (${groesse.name}): ${text}`);
    }
    await kontext.close();
  }
}

/** Tag relativ zu heute als JJJJ-MM-TT, in der Zeitzone des Browsers wie die Oberfläche. */
function tagAb(tage) {
  const tag = new Date();
  tag.setDate(tag.getDate() + tage);
  const monat = String(tag.getMonth() + 1).padStart(2, "0");
  return `${tag.getFullYear()}-${monat}-${String(tag.getDate()).padStart(2, "0")}`;
}

/** Erfundene Wiedervorlagen; die Fälligkeiten relativ zu heute, damit der Stand passt. */
const WIEDERVORLAGEN = [
  {
    ort: "akte",
    betreff: "Antwort auf das Ratenangebot",
    kategorie: "frist_gegenseite",
    tage: -2,
    notiz: "Zusage kam telefonisch; schriftliche Bestätigung fehlt noch.",
  },
  { ort: "akte", betreff: "Unterlagen nachreichen", kategorie: "eigene_frist", tage: 3 },
  // Wird gleich erledigt, damit der Reiter die zugeklappten erledigten zeigt.
  {
    ort: "akte",
    betreff: "Forderungsaufstellung anfordern",
    kategorie: "wiedervorlage",
    tage: -9,
    erledigen: true,
  },
  {
    ort: "glaeubiger",
    betreff: "Auskunft über gespeicherte Daten abwarten",
    kategorie: "wiedervorlage",
    tage: 20,
  },
];

async function trageEin(bereich, w, liste = bereich) {
  await bereich.getByLabel("Betreff").fill(w.betreff);
  await bereich.getByLabel("Kategorie").selectOption(w.kategorie);
  await bereich.getByLabel("Fällig am").fill(tagAb(w.tage));
  await bereich.getByLabel(/^Notiz/).fill(w.notiz ?? "");
  await bereich.getByRole("button", { name: "Speichern" }).click();
  if (liste === bereich) {
    await bereich.getByText("Gespeichert.").waitFor();
  }
  await liste.getByText(w.betreff, { exact: true }).first().waitFor();
}

/**
 * Bestandteil berichtigen und stornieren (Fachkonzept Kap. 4.1). Der erste Durchgang legt einen
 * Bestandteil an und berichtigt ihn, der letzte storniert ihn; danach rechnet die Akte wie vorher.
 */
async function berichtigenAblauf(browser, akte) {
  for (const [i, groesse] of GROESSEN.entries()) {
    const { kontext, seite, konsole } = await neuerKontext(browser, groesse);
    await anmelden(seite);
    await oeffne(seite, `${akte}/forderung`, null);
    const bereich = seite.getByRole("region", { name: "Bestandteile", exact: true });
    const zeile = bereich.getByRole("row", { name: /auskunftskosten/ });
    if (i === 0) {
      const neu = seite.getByRole("form", { name: "Bestandteil", exact: true });
      await neu.getByLabel("Kennung").fill("auskunftskosten");
      await neu.getByLabel("Art").selectOption("kosten_vorgerichtlich");
      await neu.getByLabel("Betrag in Euro").fill("15,00");
      await neu.getByLabel(/^Entstanden am/).fill(tagAb(-1));
      await neu.getByRole("button", { name: "Bestandteil hinzufügen" }).click();
      await zeile.waitFor();
    }
    await zeile.getByRole("button", { name: "Berichtigen" }).click();
    const formular = seite.getByRole("form", { name: "Bestandteil berichtigen" });
    await formular.waitFor();
    await foto(seite, groesse, "bestandteil-berichtigen");
    if (i === 0) {
      await formular.getByLabel("Betrag in Euro").fill("12,50");
      await formular.getByRole("button", { name: "Berichtigen" }).click();
      await zeile.getByText(/12,50/).waitFor();
    } else {
      await seite.keyboard.press("Escape");
    }
    await zeile.getByRole("button", { name: "Stornieren" }).click();
    await zeile.getByRole("button", { name: "Ja, stornieren" }).waitFor();
    await ruhig(seite);
    await foto(seite, groesse, "bestandteil-stornieren");
    if (i === GROESSEN.length - 1) {
      await zeile.getByRole("button", { name: "Ja, stornieren" }).click();
      await zeile.getByText(/storniert am/).waitFor();
      await ruhig(seite);
      await foto(seite, groesse, "bestandteil-storniert");
    }
    const mehr = await ueberstand(seite);
    if (mehr > 0) {
      melde(`Bestandteile bei ${groesse.name}: ${mehr} px waagerecht zu breit`);
    }
    for (const text of konsole) {
      melde(`Konsole beim Berichtigen (${groesse.name}): ${text}`);
    }
    await kontext.close();
  }
}

/**
 * Festschreibung an der Akte (Fachkonzept Kap. 4.5, 5.2 Schritt 7; E-25): Der erste Durchgang
 * schreibt zum vorgeschlagenen Stichtag fest, dem Vortag; danach zeigt die Akte die
 * Festschreibung mit ihren Buchungen.
 */
async function festschreibungAblauf(browser, akte) {
  for (const [i, groesse] of GROESSEN.entries()) {
    const { kontext, seite, konsole } = await neuerKontext(browser, groesse);
    await anmelden(seite);
    await oeffne(seite, `${akte}/forderung`, null);
    const bereich = seite.getByRole("region", { name: "Festschreibungen", exact: true });
    if (i === 0) {
      await bereich.getByRole("button", { name: "Festschreiben", exact: true }).click();
      await bereich.getByRole("button", { name: /^Bis .* festschreiben$/ }).click();
      await bereich.getByText(/^Festgeschrieben bis /).waitFor();
    }
    await bereich.getByText(/^Zeitraum /).first().waitFor();
    await ruhig(seite);
    await bereich.scrollIntoViewIfNeeded();
    await foto(seite, groesse, "akte-festschreibung");
    for (const text of konsole) {
      melde(`Konsole bei der Festschreibung (${groesse.name}): ${text}`);
    }
    await kontext.close();
  }
}

/**
 * Wiedervorlagen an Akte und Gläubiger und ihr Widget in der Übersicht (Fachkonzept Kap. 4.5,
 * 10; E-57). Der erste Durchgang trägt sie ein; die Kacheln dürfen nicht scrollen.
 */
async function wiedervorlagenAblauf(browser, akte) {
  for (const [i, groesse] of GROESSEN.entries()) {
    const { kontext, seite, konsole } = await neuerKontext(browser, groesse);
    await anmelden(seite);
    await oeffne(seite, `${akte}/wiedervorlagen`, null);
    const anAkte = seite.getByRole("region", { name: "Wiedervorlagen", exact: true });
    if (i === 0) {
      for (const w of WIEDERVORLAGEN.filter((w) => w.ort === "akte")) {
        const dialog = await dialogAus(seite, "Wiedervorlage anlegen");
        if (w.notiz) {
          await dialog.getByLabel("Betreff").waitFor();
          await foto(seite, groesse, "akte-wiedervorlage-anlegen");
        }
        await trageEin(dialog, w, anAkte);
        await dialog.waitFor({ state: "detached" });
      }
      for (const w of WIEDERVORLAGEN.filter((w) => w.erledigen)) {
        await anAkte
          .locator("li")
          .filter({ hasText: w.betreff })
          .getByRole("button", { name: "Erledigt" })
          .click();
        await seite
          .getByRole("region", { name: /^Erledigte Wiedervorlagen/ })
          .getByText(w.betreff, { exact: true })
          .waitFor({ state: "attached" });
      }
    }
    await anAkte.getByText("Überfällig", { exact: true }).waitFor();
    await anAkte.scrollIntoViewIfNeeded();
    await foto(seite, groesse, "akte-wiedervorlagen");

    await seite.getByRole("link", { name: "Angaben zum Gläubiger" }).click();
    const amGlaeubiger = seite.getByRole("region", { name: "Wiedervorlagen am Gläubiger" });
    await amGlaeubiger.waitFor();
    if (i === 0) {
      for (const w of WIEDERVORLAGEN.filter((w) => w.ort === "glaeubiger")) {
        await trageEin(amGlaeubiger, w);
      }
    }
    await ruhig(seite);
    await amGlaeubiger.scrollIntoViewIfNeeded();
    await foto(seite, groesse, "glaeubiger-wiedervorlagen");

    await oeffne(seite, `${ADRESSE}/#/`, "Übersicht");
    const kachel = seite.getByRole("region", { name: "Wiedervorlagen", exact: true });
    await kachel.getByText("Überfällig", { exact: true }).waitFor();
    await ruhig(seite);
    for (const fund of [
      ...(await anordnungsBefunde(seite)),
      ...(KACHELN_OHNE_SCROLLEN.includes(groesse.name) ? await kachelBefunde(seite) : []),
    ]) {
      melde(`Übersicht mit Wiedervorlagen bei ${groesse.name}: ${fund}`);
    }
    await foto(seite, groesse, "uebersicht-wiedervorlagen");
    for (const text of konsole) {
      melde(`Konsole bei Wiedervorlagen (${groesse.name}): ${text}`);
    }
    await kontext.close();
  }
}

/** Ablauf mit zwei Personen (Fachkonzept 11.1, Rechte und Schlüsselwechsel); endgültig. */
async function mehrerePersonen(browser, akte) {
  const groesse = GROESSEN.find((g) => g.name === "1366x768");
  const erste = await neuerKontext(browser, groesse);
  const seite = erste.seite;
  await anmelden(seite);

  // Gemeinsamer Haushalt mit zwei Personen und die beiden Rückfragen.
  await oeffne(seite, `${ADRESSE}/#/haushalt`, "Haushalt");
  await foto(seite, groesse, "haushalt-zwei-personen");
  await seite.getByRole("button", { name: `${ZWEITE} entfernen` }).click();
  await seite.getByRole("group", { name: `${ZWEITE} entfernen?` }).waitFor();
  await foto(seite, groesse, "haushalt-entfernen-rueckfrage");
  await seite.getByRole("button", { name: "Abbrechen" }).click();
  await seite.getByRole("button", { name: "Auf „getrennt“ umstellen" }).click();
  await seite.getByLabel("Mir ist klar, dass es nicht zurück auf „gemeinsam“ geht.").check();
  await foto(seite, groesse, "haushalt-umstellen-rueckfrage");
  await seite.getByRole("button", { name: "Endgültig umstellen" }).click();
  await seite.getByRole("heading", { name: "Betriebsart: Getrennt" }).waitFor();

  // Freigabe „lesen“ an der Beispielakte.
  await oeffne(seite, `${akte}/einstellungen`, null);
  await seite.getByLabel("Person", { exact: true }).selectOption({ label: ZWEITE });
  await seite.getByRole("button", { name: "Freigeben", exact: true }).click();
  await seite.getByRole("rowheader", { name: ZWEITE }).waitFor();
  await foto(seite, groesse, "akte-wer-sieht");

  // Die zweite Person sieht die Akte nur lesend: keine Formulare, kein Stornieren.
  const zweite = await neuerKontext(browser, groesse);
  await anmelden(zweite.seite, ZWEITE, ZWEITES_PASSWORT);
  await oeffne(zweite.seite, akte, null);
  await zweite.seite.getByText(/Du darfst sie nur lesen/).waitFor();
  // Ohne Recht zum Bearbeiten keine Knopfleiste und in keinem Reiter ein Formular.
  if ((await zweite.seite.getByRole("group", { name: "Erfassen" }).count()) > 0) {
    melde("Akte mit „lesen“: Knopfleiste „Erfassen“ sichtbar");
  }
  await foto(zweite.seite, groesse, "akte-nur-lesen");
  await oeffne(zweite.seite, `${akte}/forderung`, null);
  if ((await zweite.seite.getByRole("form", { name: "Bestandteil" }).count()) > 0) {
    melde("Akte mit „lesen“: Formular „Bestandteil“ sichtbar");
  }
  await oeffne(zweite.seite, `${akte}/verlauf`, null);
  await ruhig(zweite.seite);
  if ((await zweite.seite.getByRole("button", { name: "Stornieren" }).count()) > 0) {
    melde("Akte mit „lesen“: „Stornieren“ sichtbar");
  }
  await oeffne(zweite.seite, `${akte}/dokumente`, null);
  await zweite.seite.getByText(SCHRIFTSTUECK.bezeichnung).waitFor();
  if ((await zweite.seite.getByRole("button", { name: /^Angaben ändern/ }).count()) > 0) {
    melde("Akte mit „lesen“: Angaben eines Schriftstücks änderbar");
  }
  await oeffne(zweite.seite, `${akte}/notizen`, null);
  const texte = zweite.seite.getByRole("region", { name: "Rechtsgrund, Notiz und Einschätzung" });
  await texte.getByText(AKTENTEXTE.Rechtsgrund).waitFor();
  if ((await texte.getByRole("button", { name: "Bearbeiten" }).count()) > 0) {
    melde("Akte mit „lesen“: Texte der Akte bearbeitbar");
  }
  await foto(zweite.seite, groesse, "akte-nur-lesen-notizen");
  // Den Verlauf liest sie mit den Texten, erfassen und ändern kann sie nichts.
  await oeffne(zweite.seite, `${akte}/verlauf`, null);
  await zweite.seite.getByText(SCHRIFTVERKEHR[1].text).waitFor();
  for (const name of ["Ändern", "Löschen", "Stornieren", "Speichern"]) {
    if ((await zweite.seite.getByRole("button", { name }).count()) > 0) {
      melde(`Verlauf mit „lesen“: „${name}“ sichtbar`);
    }
  }
  await foto(zweite.seite, groesse, "verlauf-nur-lesen");
  // Von der Forderung aus, damit nach dem Zurück der Vertreter verlinkt ist.
  await oeffne(zweite.seite, `${akte}/forderung`, null);
  // Den Gläubiger sieht sie über die Akte, ändern kann sie ihn nicht.
  await zweite.seite.getByRole("link", { name: "Angaben zum Gläubiger" }).click();
  await zweite.seite.getByText(/Ändern kann ihn nur, wer ihn angelegt hat/).waitFor();
  await zweite.seite.getByText(GLAEUBIGER.Ansprechpartner).waitFor();
  if ((await zweite.seite.getByRole("button", { name: "Bearbeiten" }).count()) > 0) {
    melde("Gläubiger über eine Akte: bearbeitbar");
  }
  // Im getrennten Haushalt sieht nur, wer ihn angelegt hat, den Schriftverkehr am Gläubiger.
  await zweite.seite
    .getByRole("region", { name: "Schriftverkehr am Gläubiger" })
    .getByText("Am Gläubiger steht noch kein Schriftverkehr.")
    .waitFor();
  if ((await zweite.seite.getByText(AM_GLAEUBIGER.text).count()) > 0) {
    melde("Getrennter Haushalt: Schriftverkehr am Gläubiger einer anderen Person sichtbar");
  }
  if ((await zweite.seite.getByRole("link", { name: AM_GLAEUBIGER.datei }).count()) > 0) {
    melde("Getrennter Haushalt: Dokument am Gläubiger einer anderen Person sichtbar");
  }
  await foto(zweite.seite, groesse, "glaeubiger-nur-lesen");
  // Ebenso den Vertreter.
  await zweite.seite.goBack();
  await zweite.seite.getByRole("link", { name: VERTRETER.name }).click();
  await zweite.seite.getByText(/Ändern kann ihn nur, wer ihn angelegt hat/).waitFor();
  if ((await zweite.seite.getByRole("button", { name: "Bearbeiten" }).count()) > 0) {
    melde("Vertreter über eine Akte: bearbeitbar");
  }
  await foto(zweite.seite, groesse, "vertreter-nur-lesen");
  for (const text of zweite.konsole) {
    melde(`Konsole der zweiten Person: ${text}`);
  }
  await zweite.kontext.close();

  // Übertragen an die zweite Person; die erste behält „bearbeiten“.
  await seite.getByLabel("Neue Eigentümerin oder neuer Eigentümer").selectOption({ label: ZWEITE });
  await seite.getByLabel("Bearbeiten", { exact: true }).check();
  await seite.getByRole("button", { name: "Übertragen", exact: true }).click();
  await seite.getByRole("group", { name: `Akte an ${ZWEITE} übertragen?` }).waitFor();
  await foto(seite, groesse, "akte-uebertragen-rueckfrage");
  await seite.getByRole("button", { name: "Endgültig übertragen" }).click();
  await seite.getByText(/Du darfst sie lesen und bearbeiten/).waitFor();
  await foto(seite, groesse, "akte-fremd-bearbeiten");

  // Entfernen: Schlüsselwechsel, neue Sicherung, Akten der entfernten Person.
  // Der echte Wechsel ist zu schnell für ein Foto. Deshalb beantwortet das Skript den ersten
  // Abschnitt selbst mit gestellten Zahlen und hält den zweiten an, bis das Foto der Anzeige
  // gemacht ist; danach laufen alle Abschnitte unverändert zum Server (E-52, E-62).
  const ABSCHNITT = "**/api/schluesselwechsel/abschnitt";
  let gestellt = false;
  let freigeben = () => {};
  const freigegeben = new Promise((weiter) => {
    freigeben = weiter;
  });
  await seite.route(ABSCHNITT, async (route) => {
    if (!gestellt) {
      gestellt = true;
      await route.fulfill({
        json: { laeuft: true, offene_dokumente: 2, offene_texte: 3, sicherungsauftrag: null },
      });
      return;
    }
    await freigegeben;
    await route.continue();
  });
  await oeffne(seite, `${ADRESSE}/#/haushalt`, "Haushalt");
  await seite.getByRole("button", { name: `${ZWEITE} entfernen` }).click();
  await seite.getByRole("button", { name: "Endgültig entfernen" }).click();
  await seite.getByText("Noch 2 Dokumente und 3 Texte.").waitFor();
  await foto(seite, groesse, "schluesselwechsel-laeuft");
  freigeben();
  await seite.getByRole("heading", { name: "Akten entfernter Personen" }).waitFor();
  await seite
    .getByRole("region", { name: "Schlüsselwechsel" })
    .waitFor({ state: "detached", timeout: 60_000 });
  await seite.unroute(ABSCHNITT);
  await foto(seite, groesse, "haushalt-nach-dem-entfernen");
  await seite.getByLabel(`Akten von ${ZWEITE} (1) übertragen an`).selectOption({ index: 1 });
  await seite.getByRole("button", { name: "Übertragen", exact: true }).click();
  await foto(seite, groesse, "akten-entfernter-rueckfrage");
  await seite.getByRole("button", { name: "Endgültig übertragen" }).click();
  await seite.getByText(`1 Akte von ${ZWEITE} gehört jetzt ${ANMELDENAME}.`).waitFor();

  for (const text of erste.konsole) {
    melde(`Konsole bei mehreren Personen: ${text}`);
  }
  await erste.kontext.close();
  process.stdout.write("Ablauf mit mehreren Personen aufgenommen.\n");
}

/** Rückkehr nach einer Wiederherstellung und Behalten (Fachkonzept 11.1, E-56). */
async function rueckkehr(browser) {
  const groesse = GROESSEN.find((g) => g.name === "1366x768");
  const { kontext, seite, konsole } = await neuerKontext(browser, groesse);
  await anmelden(seite);
  await oeffne(seite, `${ADRESSE}/#/haushalt`, "Haushalt");
  const hinweis = seite.getByRole("region", { name: "Zurückgekehrte Personen" });
  await hinweis.waitFor();
  await seite
    .getByText(`${ZWEITE} – nach einer Wiederherstellung zurück, bitte entfernen oder behalten`)
    .waitFor();
  await foto(seite, groesse, "haushalt-zurueckgekehrt");
  await seite.getByRole("button", { name: `${ZWEITE} behalten` }).click();
  await seite.getByRole("group", { name: `${ZWEITE} behalten?` }).waitFor();
  await foto(seite, groesse, "haushalt-behalten-rueckfrage");
  await seite.getByRole("button", { name: "Behalten", exact: true }).click();
  await hinweis.waitFor({ state: "detached" });
  await seite.getByRole("button", { name: `${ZWEITE} behalten` }).waitFor({ state: "detached" });
  await foto(seite, groesse, "haushalt-nach-dem-behalten");
  for (const text of konsole) {
    melde(`Konsole bei der Rückkehr: ${text}`);
  }
  await kontext.close();
  process.stdout.write("Rückkehr und Behalten aufgenommen.\n");
}

/**
 * Vorschläge eines Sprachmodells (Fachkonzept 11.1, E-64): Hinweis, Liste, Übernehmen und
 * Verwerfen. Erwartet genau zwei offene Vorschläge einer Zahlung über 25,00 €.
 */
async function vorschlaege(browser) {
  const titel = /^Zahlung, vorgeschlagen am /;
  // Erst das Handy, nur ansehen; danach entscheidet die Person bei 1366 px.
  for (const groesse of GROESSEN.filter((g) => g.name !== "1920x1080").reverse()) {
    const { kontext, seite, konsole } = await neuerKontext(browser, groesse);
    await anmelden(seite);
    await seite
      .getByRole("region", { name: "Offene Vorschläge" })
      .getByText("2 Vorschläge eines Sprachmodells warten auf deine Entscheidung.")
      .waitFor();
    await ruhig(seite);
    await foto(seite, groesse, "uebersicht-vorschlaege-hinweis");
    await oeffne(seite, `${ADRESSE}/#/vorschlaege`, "Vorschläge");
    await ruhig(seite);
    const eintraege = seite.getByRole("region", { name: titel });
    const anzahl = await eintraege.count();
    if (anzahl !== 2) {
      melde(`Vorschläge (${groesse.name}): ${anzahl} statt 2 offene Vorschläge`);
    }
    for (const eintrag of await eintraege.all()) {
      if ((await eintrag.getByText("25,00 €").count()) === 0) {
        melde(`Vorschläge (${groesse.name}): Betrag 25,00 € fehlt`);
      }
    }
    await foto(seite, groesse, "vorschlaege");
    if (groesse.name === "1366x768") {
      await eintraege.first().getByRole("button", { name: "Übernehmen" }).click();
      await eintraege.nth(1).waitFor({ state: "detached" });
      await ruhig(seite);
      await foto(seite, groesse, "vorschlaege-nach-dem-uebernehmen");
      await eintraege.first().getByRole("button", { name: "Verwerfen" }).click();
      await seite.getByText("Es gibt keine offenen Vorschläge.").waitFor();
      await ruhig(seite);
      await foto(seite, groesse, "vorschlaege-leer");
    }
    for (const text of konsole) {
      melde(`Konsole bei den Vorschlägen (${groesse.name}): ${text}`);
    }
    await kontext.close();
  }
  process.stdout.write("Vorschläge übernommen und verworfen, aufgenommen.\n");
}

/** Erfundene Depots für den Verlauf (E-83): eines füllt sich, die anderen bleiben leer. */
const LEERE_DEPOTS = ["Fürs Alter", "Spielgeld mit einem längeren Namen für das Depot", "Kinder"];

/** Name, Stückzahl, Preis und Kurs. */
const VERLAUFSPAPIERE = [
  ["Verlaufsfonds Welt", 120, 88, 119.4],
  ["Verlaufsfonds Europa", 210, 41, 46.2],
  ["Verlaufswerke AG", 35, 64, 57.3],
  ["Verlauf Energie AG", 80, 22.5, 34.1],
];

/** Je Wertpapier zwei Käufe und ein Verkauf; Kurse je Woche über gut zwei Jahre. */
async function fuelleDepot(sende, depot) {
  const kurse = [];
  for (const [i, [papier, stueck, preis, kurs]] of VERLAUFSPAPIERE.entries()) {
    const nr = 200 + i;
    const isin = erfundeneIsin(nr);
    const wertpapier_id = await sende("/wertpapiere", { isin, name: papier, art: "etf" });
    const kursAm = (tage) => {
      const weg = 1 - tage / 800;
      return (preis + (kurs - preis) * weg) * (1 + 0.05 * Math.sin(tage / 40 + nr));
    };
    for (const [art, tage, anteil] of [
      ["kauf", 770, 1],
      ["kauf", 330 - (nr % 4) * 20, 0.5],
      ["verkauf", 90, 0.3],
    ]) {
      const menge = Math.round(stueck * anteil);
      await sende(`/depots/${depot}/vorgaenge`, {
        art,
        wertpapier_id,
        tag: tagAb(-tage),
        stueck: String(menge),
        betrag: (menge * kursAm(tage)).toFixed(2),
      });
    }
    for (let tage = 798; tage >= 0; tage -= 7) {
      kurse.push(kurszeile(tagAb(-tage), isin, kursAm(tage)));
    }
  }
  await liesKurseEin(sende, kurse);
}

/**
 * Ein Depot mit fehlenden Kursen: zwei Wertpapiere mit Lücken und eine Anleihe ganz ohne Kurs.
 * Name, Art, Kaufpreis und die Tage vor heute, für die es einen Kurs gibt.
 */
const LUECKENPAPIERE = [
  ["Verlauf Lücke AG", "aktie", 75, [235, 228, 221, 214, 100, 93, 86, 79, 72, 40, 30, 20, 10, 0]],
  ["Verlaufsfonds mit kurzer Lücke", "etf", 20, [240, 210, 180, 150, 120, 90, 45, 30, 0]],
  ["Musteranleihe ohne Kurs", "anleihe", 1, []],
];

async function verlaufsluecke(sende) {
  const depot = await sende("/depots", { name: "Neu dazu" });
  const kurse = [];
  for (const [nr, [name, art, preis, tage]] of LUECKENPAPIERE.entries()) {
    const isin = erfundeneIsin(290 + nr);
    const wertpapier_id = await sende("/wertpapiere", { isin, name, art });
    const stueck = art === "anleihe" ? 1000 : 40;
    await sende(`/depots/${depot}/vorgaenge`, {
      art: "kauf",
      wertpapier_id,
      tag: tagAb(-240),
      stueck: String(stueck),
      betrag: (stueck * preis).toFixed(2),
    });
    kurse.push(...tage.map((t) => kurszeile(tagAb(-t), isin, preis * (1.1 - t / 1500))));
  }
  await liesKurseEin(sende, kurse);
}

/** Wo der Verlauf und die Liste der Depots auf der Seite „Depot“ stehen, ohne zu warten. */
const verlaufskarte = (seite) => seite.getByRole("region", { name: "Vermögen in deinen Depots" });
const depotliste = (seite) => seite.getByRole("region", { name: "Depots", exact: true });

/**
 * Seite „Depot“ im jetzigen Datenstand in allen Größen, hell und dunkel. Mit ``verlauf`` kommen
 * dessen Zahlen absichtlich spät: Die Liste muss vorher da sein und stehen bleiben. ``danach``
 * bekommt die helle Seite nach den Fotos.
 */
async function depotseite(browser, name, verlauf, danach = async () => {}) {
  for (const groesse of GROESSEN) {
    const { kontext, seite, konsole } = await neuerKontext(browser, groesse);
    await kontext.route("**/api/depot/verlauf", async (route) => {
      await new Promise((weiter) => setTimeout(weiter, 1_000));
      await route.continue();
    });
    await anmelden(seite);
    await merkeSpruenge(seite, ".fm-reiterinhalt");
    await laden(seite, "#/depot", async () => {
      await seite.goto(`${ADRESSE}/#/depot`);
      await seite.reload();
      await depotliste(seite).waitFor();
      if (verlauf && (await seite.getByRole("slider").count()) > 0) {
        melde(`${name} bei ${groesse.name}: Die Liste der Depots wartet auf den Verlauf`);
      }
    });
    const karten = await verlaufskarte(seite).count();
    if (karten !== (verlauf ? 1 : 0)) {
      melde(`${name} bei ${groesse.name}: ${karten} Diagramme`);
    }
    if (verlauf) {
      await seite.getByRole("slider").waitFor();
      const breite = async (ort) => (await ort.boundingBox()).width;
      const [karte, inhalt] = [verlaufskarte(seite), seite.locator(".fm-reiterinhalt")];
      if (Math.abs((await breite(karte)) - (await breite(inhalt))) > 1) {
        melde(`${name} bei ${groesse.name}: Das Diagramm ist nicht so breit wie der Inhalt`);
      }
    }
    for (const sprung of await seite.evaluate(() => window.fmSpruenge)) {
      melde(`${name} bei ${groesse.name}: Beim Laden gesprungen: ${sprung}`);
    }
    await foto(seite, groesse, name);
    await seite.emulateMedia({ colorScheme: "dark" });
    await foto(seite, groesse, `${name}-dunkel`);
    await seite.emulateMedia({ colorScheme: "light" });
    await danach(seite, groesse);
    for (const text of konsole) {
      melde(`Konsole bei ${name} (${groesse.name}): ${text}`);
    }
    await kontext.close();
  }
}

/**
 * Verlauf aller Depots auf der Seite „Depot“ (E-83): ohne Vorgang, mit einem gefüllten Depot neben
 * zwei leeren und mit einer Lücke; danach die Übersicht, auf der er nicht steht.
 */
async function verlaufAblauf(browser) {
  /** Ein gewählter Punkt, dann „Gesamt“ mit der Tabelle. */
  const waehle = (name) => async (seite, groesse) => {
    const karte = verlaufskarte(seite);
    const regler = karte.getByRole("slider");
    await regler.focus();
    for (let i = 0; i < 14; i += 1) await regler.press("ArrowLeft");
    await karte.getByText(/^Kurswert am /).waitFor();
    await foto(seite, groesse, `${name}-punkt`);
    await regler.press("Escape");
    await karte.getByRole("button", { name: "Gesamt" }).click();
    await karte.getByText("Als Tabelle").click();
    await karte.getByRole("table").waitFor();
    await foto(seite, groesse, `${name}-gesamt`);
  };
  /** Hinweise aufgeklappt, das Diagramm gleich hoch; ein Name führt zu seinem Wertpapier. */
  const zeigeFehlendeKurse = async (seite, groesse) => {
    const karte = verlaufskarte(seite);
    await karte.getByText("Als Tabelle").click();
    await karte.getByRole("button", { name: "1 Jahr" }).click();
    const hoehe = async () => (await karte.getByRole("slider").boundingBox()).height;
    const vorher = await hoehe();
    await karte.getByText(/fehlen Kurse/).click();
    await karte.getByText(/in diesem Zeitraum keinen Kurs/).click();
    if (Math.abs((await hoehe()) - vorher) > 1) {
      melde(`Verlauf bei ${groesse.name}: Diagramm ${await hoehe()} statt ${vorher} px hoch`);
    }
    await foto(seite, groesse, "depot-verlauf-papiere");
    await karte.getByRole("link", { name: "Verlauf Lücke AG" }).click();
    await seite.locator("li:focus", { hasText: "Verlauf Lücke AG" }).waitFor();
    // Die Seite gleitet zu dem Eintrag.
    await seite.waitForTimeout(800);
    await foto(seite, groesse, "wertpapiere-ziel", { fullPage: false });
  };
  const depots = await mitDepotschnittstelle(browser, async (sende) => {
    const angelegt = [];
    for (const name of LEERE_DEPOTS) angelegt.push(await sende("/depots", { name }));
    return angelegt;
  });
  await depotseite(browser, "depot-ohne-vorgang", false);
  await mitDepotschnittstelle(browser, (sende) => fuelleDepot(sende, depots[0]));
  await depotseite(browser, "depot-verlauf", true, waehle("depot-verlauf"));
  await mitDepotschnittstelle(browser, verlaufsluecke);
  await depotseite(browser, "depot-verlauf-luecke", true, async (seite, groesse) => {
    await waehle("depot-verlauf-luecke")(seite, groesse);
    await zeigeFehlendeKurse(seite, groesse);
  });
  await uebersichtAblauf(browser, "uebersicht-mit-depots", false);
  process.stdout.write("Verlauf der Depots aufgenommen.\n");
}

/** Größen für die Übersicht: zwei Spalten in drei Breiten, darunter eine (Fachkonzept Kap. 10). */
const UEBERSICHTSGROESSEN = [
  { name: "1920x1080", width: 1920, height: 1080 },
  { name: "1440x900", width: 1440, height: 900 },
  { name: "1366x768", width: 1366, height: 768 },
  { name: "390x844", width: 390, height: 844 },
];

/** Karten der Übersicht je Spalte und Abschnitte darin, in ihrer Reihenfolge (Kap. 10). */
const ANORDNUNG = {
  links: "Fristen|Wiedervorlagen|Nachwirkung|Raten",
  rechts: "Vermögen und Schulden|Liquidität|Verbindlichkeiten|Restschuld|Zinszuwachs|Status|Sicherung",
};

/** Ein Stand, bei dem die Sicherung seit Tagen ausbleibt; nur im Browser nachgebildet. */
function ausgebliebeneSicherung() {
  const vorTagen = new Date(Date.now() - 4 * 24 * 60 * 60 * 1000).toISOString();
  return {
    letzte_sicherung: vorTagen,
    letzter_versuch: vorTagen,
    ergebnis: "erfolg",
    warnung: "veraltet",
  };
}

/**
 * Befunde zur Anordnung der Übersicht (Fachkonzept Kap. 10, Festlegung vom 22.12.2026):
 * Verteilung und Reihenfolge, zwei Spalten ab 70rem, beide oben beginnend und ohne Lücken, sonst
 * links über rechts; keine Karte gestreckt; leere Widgets links in einer Zeile mit dem Titel;
 * Zeilen der Wiedervorlagen höchstens zwei Textzeilen hoch; gekürzte Texte mit title; die
 * Warnung zur Sicherung über beiden Spalten in voller Breite.
 */
async function anordnungsBefunde(seite) {
  return seite.evaluate((soll) => {
    const funde = [];
    const rem = parseFloat(getComputedStyle(document.documentElement).fontSize);
    const box = (e) => e.getBoundingClientRect();
    const titel = (e) => [...e.querySelectorAll("h2, h3")].map((h) => h.textContent).join("|");
    const inhalt = document.querySelector(".fm-uebersicht__spalten");
    const [links, rechts] = inhalt.children;
    if (titel(links) !== soll.links || titel(rechts) !== soll.rechts) {
      funde.push(`Reihenfolge ${titel(links)} und ${titel(rechts)}`);
    }
    const zwei = box(inhalt).width >= 70 * rem;
    if (zwei) {
      const anteil = box(links).width / box(inhalt).width;
      if (Math.abs(box(links).top - box(rechts).top) > 1 || box(rechts).left < box(links).right) {
        funde.push("Die Spalten stehen nicht nebeneinander und oben bündig");
      }
      if (anteil < 0.6 || anteil > 0.7) {
        funde.push(`Die linke Spalte nimmt ${Math.round(anteil * 100)} % statt rund zwei Drittel`);
      }
    } else if (box(rechts).top < box(links).bottom) {
      funde.push("Schmal steht die rechte Spalte nicht unter der linken");
    }
    for (const spalte of [links, rechts]) {
      let ende = box(spalte).top;
      for (const [i, karte] of [...spalte.children].entries()) {
        const name = karte.querySelector("h2").textContent;
        const luecke = box(karte).top - ende;
        if (luecke < 0 || luecke > (i === 0 ? 1 : 2 * rem)) {
          funde.push(`Lücke von ${Math.round(luecke)} px über „${name}“`);
        }
        ende = box(karte).bottom;
        const stil = getComputedStyle(karte);
        const unten = Math.max(...[...karte.children].map((k) => box(k).bottom));
        const leer = ende - unten - parseFloat(stil.paddingBottom);
        if (leer > 2) {
          funde.push(`Karte „${name}“ um ${Math.round(leer)} px gestreckt`);
        }
      }
    }
    if (zwei) {
      for (const satz of links.querySelectorAll(".fm-widget__satz")) {
        if (box(satz).top >= box(satz.previousElementSibling).bottom) {
          funde.push(`Leeres Widget nicht in einer Zeile: ${satz.textContent}`);
        }
      }
      const wiedervorlagen = document.getElementById("widget-verbindlichkeiten-wiedervorlagen");
      for (const zeile of wiedervorlagen.parentElement.querySelectorAll("tbody tr")) {
        const zelle = getComputedStyle(zeile.cells[1]);
        const hoehe =
          box(zeile).height - parseFloat(zelle.paddingTop) - parseFloat(zelle.paddingBottom);
        if (hoehe > 2 * parseFloat(zelle.lineHeight) + 1) {
          funde.push(`Wiedervorlage ${hoehe.toFixed(1)} px hoch: ${zeile.cells[1].textContent}`);
        }
      }
    }
    for (const text of document.querySelectorAll(".fm-widget .fm-zwei-zeilen, .fm-eine-zeile")) {
      const erlaubt = text.classList.contains("fm-eine-zeile") ? 1 : 2;
      if (box(text).height > erlaubt * parseFloat(getComputedStyle(text).lineHeight) + 1) {
        funde.push(`Mehr als ${erlaubt} Zeile(n): ${text.textContent.slice(0, 40)}`);
      }
      // Gekürzt wird am Rand, nicht am letzten Wort davor: Die erste Zeile füllt die Breite.
      if (erlaubt === 1 && text.scrollHeight > text.clientHeight + 1) {
        const auswahl = document.createRange();
        auswahl.selectNodeContents(text);
        const frei = box(text).right - auswahl.getClientRects()[0].right;
        if (frei > 1.5 * parseFloat(getComputedStyle(text).fontSize)) {
          funde.push(`Zu früh gekürzt, ${Math.round(frei)} px frei: ${text.textContent.slice(0, 40)}`);
        }
      }
      if (!text.closest("[title]")?.title.includes(text.textContent)) {
        funde.push(`title fehlt: ${text.textContent.slice(0, 40)}`);
      }
    }
    const warnung = document.querySelector(".fm-sicherungswarnung .kern-alert");
    if (warnung) {
      const versatz = Math.max(
        Math.abs(box(warnung).left - box(inhalt).left),
        Math.abs(box(warnung).right - box(inhalt).right),
      );
      if (versatz > 1 || box(warnung).bottom > box(inhalt).top) {
        funde.push("Die Warnung zur Sicherung steht nicht über beiden Spalten in voller Breite");
      }
    }
    return funde;
  }, ANORDNUNG);
}

/** Was in ``bereich`` nach dem Erscheinen noch gerutscht ist (Layout Shift). */
async function merkeSpruenge(seite, bereich = ".fm-uebersicht") {
  await seite.addInitScript((auswahl) => {
    window.fmSpruenge = [];
    new PerformanceObserver((liste) => {
      for (const quelle of liste.getEntries().flatMap((eintrag) => eintrag.sources)) {
        const element = quelle.node instanceof Element ? quelle.node : quelle.node?.parentElement;
        const weg = quelle.currentRect.y - quelle.previousRect.y;
        if (element?.closest(auswahl) && quelle.currentRect.height > 0 && weg !== 0) {
          window.fmSpruenge.push(`${element.textContent.slice(0, 30)}: ${weg} px`);
        }
      }
    }).observe({ type: "layout-shift", buffered: true });
  }, bereich);
}

/**
 * Übersicht im jetzigen Datenstand in allen Größen: Anordnung, nichts springt beim Laden, Foto.
 * Mit ``ausgeblieben`` bleibt die Sicherung aus, dann muss die Warnung zu sehen sein.
 */
async function uebersichtAblauf(browser, name, ausgeblieben) {
  for (const groesse of UEBERSICHTSGROESSEN) {
    const { kontext, seite, konsole } = await neuerKontext(browser, groesse);
    if (ausgeblieben) {
      await kontext.route("**/api/sicherungsstand", (route) =>
        route.fulfill({ json: ausgebliebeneSicherung() }),
      );
    }
    await anmelden(seite);
    await merkeSpruenge(seite);
    await laden(seite, "der Übersicht", async () => {
      await seite.reload();
      await seite.getByRole("heading", { name: "Übersicht" }).waitFor();
    });
    const warnungen = await seite.getByRole("region", { name: "Warnung zur Sicherung" }).count();
    if (warnungen !== (ausgeblieben ? 1 : 0)) {
      melde(`${name} bei ${groesse.name}: ${warnungen} Warnungen zur Sicherung`);
    }
    for (const fund of [
      ...(await anordnungsBefunde(seite)),
      ...(await kachelBefunde(seite)),
      ...(await seite.evaluate(() => window.fmSpruenge.map((s) => `Beim Laden gesprungen: ${s}`))),
    ]) {
      melde(`${name} bei ${groesse.name}: ${fund}`);
    }
    await foto(seite, groesse, name);
    for (const text of konsole) {
      melde(`Konsole bei ${name} (${groesse.name}): ${text}`);
    }
    await kontext.close();
  }
}

/** Erfundene Einrichtung und erfundenes Gespräch; ein Sprachmodell gibt es in der CI nicht. */
const CHAT = {
  id: "11111111-2222-4333-8444-555555555555",
  einrichtung: {
    eingerichtet: true,
    anbieter: "anderer",
    adresse: "http://host.docker.internal:11434/v1",
    modell: "beispielmodell",
    denkaufwand: "high",
    schluessel_gespeichert: false,
    seit: "2026-12-24T09:00:00Z",
    feste_adressen: [],
  },
  nachrichten: [
    { rolle: "person", text: "Wie setzt sich die Restschuld zusammen?" },
    {
      rolle: "modell",
      text:
        "Laut **Berechnung** besteht sie aus zwei Teilen:\n\n| Teil | Stand |\n|---|---|\n" +
        "| Hauptforderung | offen |\n| Zinsen | laufen weiter |\n\n- Kosten sind keine offen.",
      werkzeuge: ["akte", "berechnung"],
      vorschlaege: ["21111111-2222-4333-8444-555555555555"],
      eingabe_token: 5580,
      ausgabe_token: 252,
    },
  ],
};

/**
 * Chat in der Akte mit eingerichtetem Sprachmodell (E-66): die Seite „Zugang“ und ein Gespräch.
 * Die Antworten der Schnittstelle dazu bildet das Skript nur im Browser nach.
 */
async function chatAblauf(browser) {
  for (const groesse of GROESSEN) {
    const { kontext, seite, konsole } = await neuerKontext(browser, groesse);
    await kontext.route("**/api/zugang/chat", (route) => route.fulfill({ json: CHAT.einrichtung }));
    await kontext.route("**/api/verbindlichkeiten/akten/*/chat", (route) =>
      route.fulfill({
        json: {
          eingerichtet: true,
          modell: CHAT.einrichtung.modell,
          erlaubt: true,
          abgrenzung: "Antworten eines Sprachmodells sind keine Rechtsberatung.",
          gespraeche: [
            { id: CHAT.id, begonnen_am: CHAT.einrichtung.seit, titel: CHAT.nachrichten[0].text },
          ],
        },
      }),
    );
    await kontext.route(`**/chat/${CHAT.id}`, (route) =>
      route.fulfill({
        json: CHAT.nachrichten.map((nachricht, i) => ({
          id: `${i}1111111-2222-4333-8444-555555555555`,
          stand: "vollstaendig",
          angelegt_am: CHAT.einrichtung.seit,
          werkzeuge: [],
          vorschlaege: [],
          eingabe_token: null,
          ausgabe_token: null,
          ...nachricht,
        })),
      }),
    );
    await anmelden(seite);
    await oeffne(seite, `${ADRESSE}/#/zugang`, "Zugang");
    await seite.getByText(CHAT.einrichtung.modell).first().waitFor();
    await foto(seite, groesse, "zugang-chat-eingerichtet");
    await oeffne(seite, `${await adresseDerAkte(seite)}/chat`, null);
    await seite.getByRole("link", { name: "Vorschlag ansehen" }).waitFor();
    await foto(seite, groesse, "akte-chat-gespraech");
    for (const text of konsole) {
      melde(`Konsole beim Chat (${groesse.name}): ${text}`);
    }
    await kontext.close();
  }
}

/** Erfundenes Schreiben mit seinem ausgelesenen Ergebnis (E-67); nur im Browser nachgebildet. */
const AUSLESEN = {
  dokument: {
    id: "31111111-2222-4333-8444-555555555555",
    art: "png",
    dateiname: "Schreiben Muster Inkasso.png",
    groesse: 184320,
    angelegt_am: "2026-12-24T09:00:00Z",
    belegt: [],
    entwurf: false,
    bezeichnung: null,
    bezeichnung_nicht_lesbar: false,
    datum_schreiben: null,
    versendet_am: null,
    gegenstandslos: false,
  },
  auslesung: {
    id: "41111111-2222-4333-8444-555555555555",
    dokument_id: "31111111-2222-4333-8444-555555555555",
    angelegt_am: "2026-12-24T09:05:00Z",
  },
  vorschau: {
    dateiname: "Schreiben Muster Inkasso.png",
    seiten: 1,
    weise: "text",
    ohne_text: [],
    zeichen: 312,
    texte: ["Muster Inkasso GmbH\nBeispielweg 1, 12345 Musterstadt\nHauptforderung 1.000,00 EUR"],
    ganze_datei: true,
    anbieter: "anderer",
    adresse: "http://host.docker.internal:11434/v1",
    modell: "beispielmodell",
    hindernis: null,
    einrichten: false,
    abgrenzung: "Antworten eines Sprachmodells sind keine Rechtsberatung.",
  },
  brief: `<body style="font:18px serif;margin:48px;line-height:1.5"><p>Muster Inkasso GmbH<br>
    Beispielweg 1, 12345 Musterstadt</p><p>Aktenzeichen: MI 4711/26<br>1. Februar 2026</p>
    <h2>Forderungsaufstellung</h2><p>Hauptforderung 1.000,00 EUR<br>Mahnkosten 20,00 EUR<br>
    Gesamt 1.030,00 EUR</p><p>Zinsen: 5 Prozentpunkte über dem Basiszinssatz seit 03.04.2025</p>
    <p>Bitte zahlen Sie bis zum 31.03.2026.</p></body>`,
  folge:
    "Die Akte hat schon eine Hauptforderung von 900,00 €. Mit dieser sind es zusammen 1.900,00 €." +
    " Der vorhandene Betrag ändert sich dadurch nicht.",
  werte: [
    ["absender", "Muster Inkasso GmbH", "gleich", "Muster Inkasso GmbH", null],
    [
      "aktenzeichen",
      "MI 4711/26",
      "neu",
      "Aktenzeichen: MI 4711/26",
      { art: "aktenzeichen", stelle: "vertreter", aktenzeichen: "MI 4711/26" },
    ],
    [
      "hauptforderung",
      "1.000,00 €",
      "abweichend",
      "Hauptforderung 1.000,00 EUR",
      {
        art: "bestandteil",
        kennung: "Hauptforderung (2)",
        bestandteilart: "hauptforderung",
        betrag: "1000.00",
      },
    ],
    [
      "kosten",
      "20,00 €",
      "neu",
      "Mahnkosten 20,00 EUR",
      { art: "bestandteil", kennung: "Mahnkosten", betrag: "20.00" },
    ],
    [
      "zinssatz",
      "5 Prozentpunkte über dem Basiszinssatz",
      "neu",
      "5 Prozentpunkte über dem Basiszinssatz seit 03.04.2025",
      {
        art: "zinsregel",
        kennung: "Hauptforderung (2)",
        zinsregeltyp: "basiszins_plus",
        satz: "5",
        ab: "2025-04-03",
      },
    ],
    [
      "frist",
      "31.03.2026",
      "neu",
      "Bitte zahlen Sie bis zum 31.03.2026.",
      {
        art: "wiedervorlage",
        kategorie: "frist_gegenseite",
        betreff: "Frist aus dem Schreiben vom 01.02.2026",
        tag: "2026-03-31",
        notiz: "Zahlung",
      },
    ],
  ],
};

/** Vorbelegung, wie sie die Schnittstelle liefert: alle Felder, ohne Angabe null. */
const VORBELEGUNG_LEER = Object.fromEntries(
  [
    ...["kennung", "bestandteilart", "betrag", "tag", "zinsregeltyp", "satz", "ab", "bis"],
    ...["stelle", "aktenzeichen", "kategorie", "betreff", "notiz"],
  ].map((feld) => [feld, null]),
);

/**
 * Schreiben auslesen (E-67): Knopf am Dokument, Freigabe und Prüfansicht mit zwei gewählten
 * Werten. Ein Sprachmodell gibt es in der CI nicht; die Antworten der Schnittstelle dazu bildet
 * das Skript nur im Browser nach.
 */
async function auslesenAblauf(browser) {
  const { dokument, auslesung, vorschau, werte } = AUSLESEN;
  for (const groesse of GROESSEN) {
    const { kontext, seite, konsole } = await neuerKontext(browser, groesse);
    await seite.setContent(AUSLESEN.brief);
    const bild = await seite.screenshot();
    let ausgelesen = false;
    const antworte = (muster, json) =>
      kontext.route(muster, (route) => route.fulfill({ json: json() }));
    await antworte("**/api/verbindlichkeiten/akten/*/dokumente", () => [dokument]);
    await antworte("**/api/verbindlichkeiten/akten/*/auslesungen", () =>
      ausgelesen ? [auslesung] : [],
    );
    await antworte(`**/dokumente/${dokument.id}/auslesen`, () => vorschau);
    await kontext.route(`**/dokumente/${dokument.id}/inhalt`, (route) =>
      route.fulfill({ body: bild, contentType: "image/png" }),
    );
    await antworte(`**/auslesungen/${auslesung.id}`, () => ({
      ...auslesung,
      bestandteile: [],
      summe: {
        teile: "1020.00",
        zahlungen: "0.00",
        genannt: "1030.00",
        differenz: "10.00",
        stimmt: false,
      },
      werte: werte.map(([gruppe, wert, stand, fundstelle, vorbelegung]) => ({
        gruppe,
        wert,
        zusatz: null,
        seite: 1,
        fundstelle,
        beleg: "ungeprueft",
        stand,
        in_akte: stand === "abweichend" ? ["Hauptforderung: 900,00 €"] : [],
        vorbelegung: vorbelegung && { ...VORBELEGUNG_LEER, ...vorbelegung },
      })),
    }));
    await antworte(`**/auslesungen/${auslesung.id}/folgen`, () => ({ hinweise: [AUSLESEN.folge] }));
    await anmelden(seite);
    const akte = await adresseDerAkte(seite);
    await oeffne(seite, `${akte}/dokumente`, null);
    await seite.getByRole("link", { name: /^Mit Sprachmodell auslesen/ }).waitFor();
    await foto(seite, groesse, "akte-dokumente-auslesen");
    await oeffne(seite, `${akte}/auslesen/${dokument.id}`, "Schreiben auslesen");
    await seite.getByRole("button", { name: "Freigeben und auslesen" }).waitFor();
    await seite.getByText("Ausgelesenen Text ansehen").click();
    await foto(seite, groesse, "auslesen-freigabe");
    ausgelesen = true;
    await seite.reload(); // gleiche Adresse: Öffnen allein lädt nicht neu
    const wahl = seite.getByRole("checkbox");
    await wahl.nth(1).check();
    await wahl.nth(3).check();
    await seite.getByRole("button", { name: "2 Werte übernehmen" }).waitFor();
    await seite.getByText(AUSLESEN.folge).waitFor();
    await foto(seite, groesse, "auslesen-pruefen");
    for (const text of konsole) {
      melde(`Konsole beim Auslesen (${groesse.name}): ${text}`);
    }
    await kontext.close();
  }
}

/** Größe des erfundenen Massenfalls: Akten ohne Zinsregel und offene Wiedervorlagen. */
const MASSENFALL = { akten: 42, wiedervorlagen: 46, ueberfaellig: 40 };

/** Erfundene Gläubiger des Massenfalls, darunter ein sehr langer Name. */
const MASSENGLAEUBIGER = [
  "Beispiel Forderungsmanagement GmbH",
  "Muster Inkasso AG",
  "Erste Beispielhafte Forderungsmanagement- und Inkassogesellschaft für Testzwecke mbH & Co. KG",
  "Testversand Beispielstadt",
  "Musterwerke Energie und Wasser",
  "Beispielbank Kreditabteilung",
  "Fantasie Mobilfunk Deutschland",
];

/** Bausteine erfundener Betreffs; einer mit einem sehr langen Wort ohne Trennstelle. */
const BAUSTEINE = [
  "Antwort auf das Schreiben zur Forderungsaufstellung abwarten",
  "Nachweis über die Abtretung der Forderung angefordert, ohne Nachweis keine Zahlung",
  "Kontoauszüge für den Zeitraum der Ratenzahlung heraussuchen und belegen",
  "Forderungsaufstellungsnachforderungsschreibenzustellungsnachweisanforderung",
  "Rückruf der Sachbearbeitung zur Höhe der Inkassokosten",
];

/** Erfundener Betreff; jeder vierte ist genau 300 Zeichen lang, die Grenze des Felds. */
function massenbetreff(nummer) {
  if (nummer % 4 === 0) {
    let text = `${nummer + 1}. `;
    for (let i = nummer; text.length < 300; i++) {
      text += `${BAUSTEINE[i % BAUSTEINE.length]}; `;
    }
    return text.slice(0, 300).trimEnd();
  }
  const anzahl = (nummer % 4) - 1;
  return [nummer, nummer + 1, nummer + 2]
    .slice(0, anzahl + 1)
    .map((i) => BAUSTEINE[i % BAUSTEINE.length])
    .join("; ");
}

/**
 * Legt den erfundenen Massenfall über die Schnittstelle an, wie die Oberfläche es täte: Akten
 * ohne Zinsregel, deren Zinszuwachs 0,00 € ist, und offene, meist überfällige Wiedervorlagen
 * mit Betreffs bis 300 Zeichen.
 */
async function legeMassenfallAn(browser) {
  const kontext = await browser.newContext(DEUTSCH);
  const anfrage = kontext.request;
  const anmeldung = await anfrage.post(`${ADRESSE}/api/anmeldung`, {
    data: { anmeldename: ANMELDENAME, passwort: PASSWORT },
  });
  if (!anmeldung.ok()) {
    throw new Error(`Anmeldung für den Massenfall: ${anmeldung.status()}`);
  }
  const csrf = (await anmeldung.json()).csrf_token;
  const sende = async (pfad, daten) => {
    const antwort = await anfrage.post(`${ADRESSE}${pfad}`, {
      data: daten,
      headers: { "X-CSRF-Token": csrf },
    });
    if (!antwort.ok()) {
      throw new Error(`POST ${pfad}: ${antwort.status()}`);
    }
    return (await antwort.json()).id;
  };
  const V = "/api/verbindlichkeiten";
  const glaeubiger = [];
  for (const name of MASSENGLAEUBIGER) {
    glaeubiger.push(await sende(`${V}/glaeubiger`, { name }));
  }
  const akten = [];
  for (let i = 0; i < MASSENFALL.akten; i++) {
    const akte = await sende(`${V}/akten`, {
      glaeubiger_id: glaeubiger[i % glaeubiger.length],
      aktenzeichen_glaeubiger: `MF-${String(i + 1).padStart(4, "0")}/2026`,
    });
    await sende(`${V}/akten/${akte}/bestandteile`, {
      kennung: "hauptforderung",
      art: "hauptforderung",
      betrag: (120 + i * 37.5).toFixed(2),
      zinsregeln: [],
    });
    akten.push(akte);
  }
  const kategorien = ["wiedervorlage", "frist_gegenseite", "eigene_frist", "kontrolle"];
  // Die meisten überfällig, die übrigen heute, bald oder später fällig.
  const spaeter = [0, 2, 5, 12, 30, 60];
  for (let i = 0; i < MASSENFALL.wiedervorlagen; i++) {
    const tage =
      i < MASSENFALL.ueberfaellig ? -(1 + 3 * i) : spaeter[i - MASSENFALL.ueberfaellig];
    await sende(`${V}/akten/${akten[i % akten.length]}/wiedervorlagen`, {
      betreff: massenbetreff(i),
      kategorie: kategorien[i % kategorien.length],
      faellig_am: tagAb(tage),
    });
  }
  await kontext.close();
  process.stdout.write(
    `Massenfall angelegt: ${MASSENFALL.akten} Akten, ${MASSENFALL.wiedervorlagen} Wiedervorlagen.\n`,
  );
}

/**
 * Übersicht mit dem Massenfall (Fachkonzept Kap. 10): Anordnung, nur zehn Wiedervorlagen mit
 * Knopf zum Aufklappen und Zinszuwachs ohne die Akten ohne Zinsen. Bei 1920 × 1080 px sind zehn
 * Wiedervorlagen und die ganze rechte Spalte ohne Scrollen zu sehen. Fotos in allen Größen der
 * Übersicht; aufgeklappt bei 1366 px.
 */
async function massenfall(browser) {
  await legeMassenfallAn(browser);
  for (const groesse of UEBERSICHTSGROESSEN) {
    const { kontext, seite, konsole } = await neuerKontext(browser, groesse);
    await anmelden(seite);
    await ruhig(seite);
    const kachel = seite.getByRole("region", { name: "Wiedervorlagen", exact: true });
    const knopf = kachel.getByRole("button", { name: /^Alle \d+ anzeigen$/ });
    await knopf.waitFor();
    const zeilen = kachel.locator("tbody tr");
    if ((await zeilen.count()) !== 10) {
      melde(`Massenfall bei ${groesse.name}: ${await zeilen.count()} statt 10 Wiedervorlagen`);
    }
    if ((await knopf.getAttribute("aria-expanded")) !== "false") {
      melde(`Massenfall bei ${groesse.name}: aria-expanded vor dem Aufklappen nicht false`);
    }
    const zins = seite.getByRole("region", { name: "Zinszuwachs", exact: true });
    if ((await zins.getByText(/MF-\d{4}/).count()) > 0) {
      melde(`Massenfall bei ${groesse.name}: Zinszuwachs nennt Akten ohne Zinsen`);
    }
    for (const fund of [...(await anordnungsBefunde(seite)), ...(await kachelBefunde(seite))]) {
      melde(`Massenfall bei ${groesse.name}: ${fund}`);
    }
    if (groesse.name === "1920x1080") {
      const ende = {
        "die zehnte Wiedervorlage": await zeilen.last().boundingBox(),
        "die rechte Spalte": await seite.locator(".fm-uebersicht__rechts").boundingBox(),
      };
      for (const [was, box] of Object.entries(ende)) {
        const unten = Math.round(box.y + box.height);
        process.stdout.write(`Massenfall bei ${groesse.name}: ${was} endet bei ${unten} px\n`);
        if (unten > groesse.height) {
          melde(`Massenfall bei ${groesse.name}: ${was} ragt aus dem Fenster (${unten} px)`);
        }
      }
    }
    await foto(seite, groesse, "uebersicht-massenfall");
    if (groesse.name === "1366x768") {
      const anzahl = Number((await knopf.textContent()).match(/\d+/)[0]);
      await knopf.click();
      const zu = kachel.getByRole("button", { name: "Weniger anzeigen" });
      await zu.waitFor();
      const alle = await zeilen.count();
      if (alle !== anzahl || alle < MASSENFALL.wiedervorlagen) {
        melde(`Massenfall: aufgeklappt ${alle} statt ${anzahl} Wiedervorlagen`);
      }
      const fokus = await seite.evaluate(() => document.activeElement?.textContent ?? "");
      if (fokus !== "Weniger anzeigen" || (await zu.getAttribute("aria-expanded")) !== "true") {
        melde(`Massenfall: nach dem Aufklappen Fokus auf „${fokus}“`);
      }
      await foto(seite, groesse, "uebersicht-massenfall-alle");
      await zu.click();
      await knopf.waitFor();
      const danach = await seite.evaluate(() => document.activeElement?.textContent ?? "");
      if (!/^Alle \d+ anzeigen$/.test(danach) || (await zeilen.count()) !== 10) {
        melde(`Massenfall: nach dem Zuklappen Fokus auf „${danach}“`);
      }
    }
    for (const text of konsole) {
      melde(`Konsole beim Massenfall (${groesse.name}): ${text}`);
    }
    await kontext.close();
  }
  process.stdout.write("Übersicht mit dem Massenfall aufgenommen.\n");
}

/**
 * Die Content-Security-Policy gilt und greift (Fachkonzept 11.1): Ein eingeschleustes Skript
 * läuft nicht, eine fremde Adresse ist nicht erreichbar. Verstöße der Oberfläche selbst stehen
 * als Fehler in der Konsole und sind in jedem Ablauf ein Befund.
 */
async function pruefeRichtlinie(browser) {
  const seite = await browser.newPage();
  const antwort = await seite.goto(ADRESSE);
  const richtlinie = antwort?.headers()["content-security-policy"] ?? "";
  if (!richtlinie.includes("default-src 'none'")) {
    melde(`Content-Security-Policy fehlt oder ist zu weit: „${richtlinie}“`);
  }
  const { skript, verstoesse } = await seite.evaluate(async () => {
    const gemeldet = [];
    document.addEventListener("securitypolicyviolation", (e) =>
      gemeldet.push(e.effectiveDirective),
    );
    const eingeschleust = document.createElement("script");
    eingeschleust.textContent = "window.eingeschleust = true";
    document.body.append(eingeschleust);
    await fetch("https://fremd.example/").catch(() => undefined);
    await new Promise((weiter) => setTimeout(weiter, 100));
    return { skript: "eingeschleust" in window, verstoesse: gemeldet };
  });
  if (skript || !verstoesse.includes("connect-src")) {
    melde(`Content-Security-Policy greift nicht: ${verstoesse.join(", ") || "kein Verstoß"}`);
  }
  await seite.close();
}

async function main() {
  if (!PASSWORT) {
    throw new Error("FM_PASSWORT fehlt.");
  }
  if (NUR_RUECKKEHR && !ZWEITE) {
    throw new Error("FM_ZWEITE_PERSON fehlt.");
  }
  mkdirSync(AUSGABE, { recursive: true });
  const browser = await chromium.launch({
    channel: "chromium",
    args: ["--lang=de-DE"],
    env: { ...process.env, LANG: "de_DE.UTF-8", LANGUAGE: "de" },
  });
  try {
    if (NUR_RUECKKEHR) {
      await rueckkehr(browser);
    } else if (NUR_VORSCHLAEGE) {
      await vorschlaege(browser);
    } else if (NUR_MASSENFALL) {
      await massenfall(browser);
    } else {
      await pruefeRichtlinie(browser);
      await alleSeiten(browser);
    }
  } catch (abbruch) {
    // Bleibt eine Seite hängen, steht hier, welche Anfrage keine Antwort bekommen hat.
    const offen = [...offeneAnfragen.values()];
    process.stderr.write(`Offene Anfragen beim Abbruch: ${offen.join(", ") || "keine"}\n`);
    throw abbruch;
  } finally {
    await browser.close();
  }
  if (hinweise.length > 0) {
    process.stdout.write(`${hinweise.length} Hinweis(e) zum Netzwechsel, Seiten neu geladen.\n`);
  }
  if (fehler.length > 0) {
    process.stderr.write(`${fehler.length} Befund(e).\n`);
    process.exit(1);
  }
  process.stdout.write("Darstellung geprüft, keine Befunde.\n");
}

/** Alle Seiten in allen Größen, Umbruch, danach der Ablauf mit mehreren Personen. */
async function alleSeiten(browser) {
  let akte = null;
  let zustand = null;
  for (const groesse of GROESSEN) {
    const kontext = await browser.newContext({
      viewport: { width: groesse.width, height: groesse.height },
      ...DEUTSCH,
    });
    verfolge(kontext);
    const seite = await kontext.newPage();
    const konsole = protokolliere(seite);

    await laden(seite, "der Anmeldeseite", async (erster) => {
      await (erster ? seite.goto(`${ADRESSE}/#/`) : seite.reload());
      await seite.getByRole("heading", { name: "Anmelden" }).waitFor();
    });
    pruefeNetz(seite, `vor dem Foto anmeldung bei ${groesse.name}`);
    await seite.screenshot({
      path: join(AUSGABE, `${groesse.name}-anmeldung.png`),
      fullPage: true,
    });
    const schrift = await seite.evaluate(() => getComputedStyle(document.documentElement).fontSize);
    if (schrift !== "12px") {
      melde(`Schriftgröße der Wurzel ${schrift} statt 12px (75 % von 16 px)`);
    }
    await anmelden(seite);
    akte ??= await adresseDerAkte(seite);
    zustand ??= await kontext.storageState();

    for (const s of SEITEN) {
      await oeffne(
        seite,
        s.hash ? `${ADRESSE}/${s.hash}` : s.reiter ? `${akte}/${s.reiter}` : akte,
        s.ueberschrift,
      );
      if (s.dialog) {
        await dialogAus(seite, s.dialog);
      }
      if (s.datei) {
        await seite.locator(s.datei).setInputFiles({
          name: DATEINAME,
          mimeType: "application/octet-stream",
          buffer: Buffer.from("Beispiel"),
        });
      }
      if (s.name === "uebersicht" && KACHELN_OHNE_SCROLLEN.includes(groesse.name)) {
        for (const fund of await kachelBefunde(seite)) {
          melde(`Übersicht bei ${groesse.name}: ${fund}`);
        }
      }
      pruefeNetz(seite, `vor dem Foto ${s.name} bei ${groesse.name}`);
      await seite.screenshot({
        path: join(AUSGABE, `${groesse.name}-${s.name}.png`),
        fullPage: true,
      });
      for (const fund of await zuKleineZiele(seite)) {
        melde(`${s.name} bei ${groesse.name}: Ziel zu klein: ${fund}`);
      }
      const mehr = await ueberstand(seite);
      if (mehr > 0) {
        melde(`${s.name} bei ${groesse.name}: ${mehr} px waagerecht zu breit`);
      }
    }
    for (const text of konsole) {
      melde(`Konsole bei ${groesse.name}: ${text}`);
    }
    await kontext.close();
    process.stdout.write(`Fotos bei ${groesse.name} aufgenommen.\n`);
  }

  await chatAblauf(browser);
  await auslesenAblauf(browser);
  await uebersichtAblauf(browser, "uebersicht", false);
  await uebersichtAblauf(browser, "uebersicht-ohne-sicherung", true);
  await aktentexte(browser, akte);
  await glaeubigerSeite(browser, akte);
  await vertreterAblauf(browser, akte);
  await titelAblauf(browser, akte);
  await oeffentlichAblauf(browser, akte);
  await chronikAblauf(browser, akte);
  await glaeubigerEintraegeAblauf(browser, akte);
  await schriftstueckAblauf(browser, akte);
  await ruhenBestreitenAblauf(browser, akte);
  await vergleichAblauf(browser, akte);
  await erlassAblauf(browser, akte);
  await wiedervorlagenAblauf(browser, akte);
  await berichtigenAblauf(browser, akte);
  await liquiditaetAblauf(browser);
  await kontenAblauf(browser);
  await haushaltsAblauf(browser);
  await vorschauAblauf(browser);
  await fremdwaehrungAblauf(browser);
  await unterkontenAblauf(browser);
  await vorhandenesKontoAblauf(browser);
  await gegenseitenAblauf(browser);
  await geldmarktAblauf(browser);
  await excelAblauf(browser);
  await forderungenAblauf(browser);
  // Zuerst: Die Depots danach haben kaum Kurse; mit ihnen bestünde der Verlauf nur aus Lücken.
  await verlaufAblauf(browser);
  await depotAblauf(browser);
  await auswertungAblauf(browser);
  await kursabrufAblauf(browser);
  await falschesPapierAblauf(browser);
  await auszugAblauf(browser);
  await alleReiter(browser, akte);

  // Umbruch bei 320 CSS-Pixeln und bei 200 % Zoom auf Übersicht, Depot und Akte.
  const pruefungen = [
    { width: 320, height: 640, beschreibung: "320 px Breite" },
    { width: 960, height: 540, dichte: 2, beschreibung: "200 % Zoom (1920 × 1080)" },
  ];
  for (const groesse of pruefungen) {
    groesse.zustand = zustand;
    await pruefeUmbruch(browser, `${ADRESSE}/#/`, "Übersicht", "Übersicht", groesse);
    await pruefeUmbruch(browser, `${ADRESSE}/#/depot`, "Depot", "Depot", groesse);
    await pruefeUmbruch(browser, akte, "Akte", null, groesse);
    for (const reiter of REITER) {
      await pruefeUmbruch(browser, `${akte}/${reiter}`, `Akte, Reiter ${reiter}`, null, groesse);
    }
  }

  if (ZWEITE && ZWEITES_PASSWORT) {
    await mehrerePersonen(browser, akte);
  }
  await verjaehrungAmpelAblauf(browser);
  // Zuletzt: Die Festschreibung sperrt die Konten der Akte bis zum Stichtag.
  await festschreibungAblauf(browser, akte);
  await vieleUmsaetzeAblauf(browser);
}

await main();
