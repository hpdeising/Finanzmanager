// SPDX-License-Identifier: AGPL-3.0-or-later
// Bildschirmfotos der wichtigsten Seiten und Prüfung der Darstellung im echten Browser
// (Chromium über Playwright). Die CI ruft das Skript im Job „Oberfläche (Bildschirmfotos)“
// gegen den Testbetrieb mit der Beispielakte auf und legt die Fotos als Artefakt ab.
//
//   node scripts/bildschirmfotos.mjs
//
// Umgebung: FM_ADRESSE (Vorgabe http://127.0.0.1:8080), FM_ANMELDENAME, FM_PASSWORT,
// FM_AUSGABE (Ordner für die Fotos, Vorgabe bildschirmfotos).
//
// Geprüft wird, unabhängig von den Fotos:
// - Die Wurzel hat 75 % der Schriftgröße des Browsers (bei der Vorgabe 16 px also 12 px).
// - Bei 320 CSS-Pixeln Breite scrollen Übersicht und Akte nicht waagerecht (WCAG 2.2, 1.4.10);
//   breite Tabellen scrollen in ihrem eigenen Rahmen.
// - Bei 200 % Zoom (1920 × 1080 mit doppelter Pixeldichte, also 960 CSS-Pixel Breite) ebenso
//   (WCAG 2.2, 1.4.4).
// - Bedienelemente sind mindestens 24 × 24 CSS-Pixel groß (WCAG 2.2, 2.5.8); Links im Fließtext
//   sind nach der Ausnahme „Inline“ davon ausgenommen.
// - Bei 1920 und 1366 px scrollt keine Kachel der Übersicht waagerecht und keine schneidet ab
//   (scrollWidth ≤ clientWidth, auch für die Tabellen darin), und ein Aktenname in einer Kachel
//   bricht höchstens auf zwei Zeilen um.
//
// Der Browser läuft deutsch (Sprache de-DE, Zeitzone Europe/Berlin), damit Datumsfelder und
// Dateiauswahl so erscheinen wie bei Henry. Dafür das volle Chromium mit --lang und LANG: Die
// Sprache des Kontexts allein ändert weder das Datumsformat noch die Dateiauswahl. Die
// Dateiauswahl auf Import und Akte zeigt einen langen Dateinamen, damit die Kürzung zu sehen ist.
// Jeder Verstoß wird gemeldet; dann endet das Skript mit Exit-Code 1.
import { mkdirSync } from "node:fs";
import { join } from "node:path";

import { chromium } from "playwright";

const ADRESSE = process.env.FM_ADRESSE ?? "http://127.0.0.1:8080";
const ANMELDENAME = process.env.FM_ANMELDENAME ?? "erika";
const PASSWORT = process.env.FM_PASSWORT ?? "";
const AUSGABE = process.env.FM_AUSGABE ?? "bildschirmfotos";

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

/** Seiten mit Anmeldung, in dieser Reihenfolge fotografiert. */
const SEITEN = [
  { name: "uebersicht", hash: "#/", ueberschrift: "Übersicht" },
  { name: "aktenliste", hash: "#/akten", ueberschrift: "Akten" },
  { name: "akte", hash: null, ueberschrift: null, datei: "#d-datei" },
  { name: "import", hash: "#/importe", ueberschrift: "Import von Zahlungen", datei: "#i-datei" },
  { name: "zugang", hash: "#/zugang", ueberschrift: "Zugang" },
  { name: "haushalt", hash: "#/haushalt", ueberschrift: "Haushalt" },
];

const fehler = [];

function melde(text) {
  fehler.push(text);
  process.stderr.write(`FEHLER: ${text}\n`);
}

async function anmelden(seite) {
  await seite.goto(`${ADRESSE}/#/`);
  await seite.getByRole("heading", { name: "Anmelden" }).waitFor();
  await seite.getByLabel("Anmeldename").fill(ANMELDENAME);
  await seite.getByLabel("Passwort").fill(PASSWORT);
  await seite.getByRole("button", { name: "Anmelden" }).click();
  await seite.getByRole("heading", { name: "Übersicht" }).waitFor();
}

/** Adresse der ersten Akte aus der Aktenliste (im Testbetrieb die Beispielakte GK-0001). */
async function adresseDerAkte(seite) {
  await seite.goto(`${ADRESSE}/#/akten`);
  const link = seite.locator("table a.kern-link").first();
  await link.waitFor();
  return `${ADRESSE}/${await link.getAttribute("href")}`;
}

async function oeffne(seite, adresse, ueberschrift) {
  await seite.goto(adresse);
  if (ueberschrift) {
    await seite.getByRole("heading", { level: 1, name: ueberschrift }).waitFor();
  } else {
    await seite.locator("h1").first().waitFor();
  }
  // Bis alle Abfragen beantwortet sind und „Lädt …“ verschwunden ist.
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
  const seite = await kontext.newPage();
  await oeffne(seite, adresse, ueberschrift);
  const mehr = await ueberstand(seite);
  if (mehr > 0) {
    melde(`${name} bei ${groesse.beschreibung}: ${mehr} px waagerecht zu breit`);
  } else {
    process.stdout.write(`${name} bei ${groesse.beschreibung}: kein waagerechtes Scrollen\n`);
  }
  await kontext.close();
}

async function main() {
  if (!PASSWORT) {
    throw new Error("FM_PASSWORT fehlt.");
  }
  mkdirSync(AUSGABE, { recursive: true });
  const browser = await chromium.launch({
    channel: "chromium",
    args: ["--lang=de-DE"],
    env: { ...process.env, LANG: "de_DE.UTF-8", LANGUAGE: "de" },
  });
  try {
    let akte = null;
    let zustand = null;
    for (const groesse of GROESSEN) {
      const kontext = await browser.newContext({
        viewport: { width: groesse.width, height: groesse.height },
        ...DEUTSCH,
      });
      const seite = await kontext.newPage();
      const konsole = [];
      seite.on("console", (m) => {
        // /favicon.ico fragt das volle Chromium von sich aus ab; die Oberfläche hat keins.
        if (m.type() === "error" && !m.location().url?.endsWith("/favicon.ico")) {
          konsole.push(`${m.text()} (${m.location().url || "ohne Adresse"})`);
        }
      });

      await seite.goto(`${ADRESSE}/#/`);
      await seite.getByRole("heading", { name: "Anmelden" }).waitFor();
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
        await oeffne(seite, s.hash ? `${ADRESSE}/${s.hash}` : akte, s.ueberschrift);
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

    // Umbruch bei 320 CSS-Pixeln und bei 200 % Zoom auf Übersicht und Akte.
    const pruefungen = [
      { width: 320, height: 640, beschreibung: "320 px Breite" },
      { width: 960, height: 540, dichte: 2, beschreibung: "200 % Zoom (1920 × 1080)" },
    ];
    for (const groesse of pruefungen) {
      groesse.zustand = zustand;
      await pruefeUmbruch(browser, `${ADRESSE}/#/`, "Übersicht", "Übersicht", groesse);
      await pruefeUmbruch(browser, akte, "Akte", null, groesse);
    }
  } finally {
    await browser.close();
  }
  if (fehler.length > 0) {
    process.stderr.write(`${fehler.length} Befund(e).\n`);
    process.exit(1);
  }
  process.stdout.write("Darstellung geprüft, keine Befunde.\n");
}

await main();
