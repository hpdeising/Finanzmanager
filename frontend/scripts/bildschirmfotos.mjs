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

/** Seiten mit Anmeldung, in dieser Reihenfolge fotografiert. */
const SEITEN = [
  { name: "uebersicht", hash: "#/", ueberschrift: "Übersicht" },
  { name: "aktenliste", hash: "#/akten", ueberschrift: "Akten" },
  { name: "akte", hash: null, ueberschrift: null },
  { name: "import", hash: "#/importe", ueberschrift: "Import von Zahlungen" },
  { name: "zugang", hash: "#/zugang", ueberschrift: "Zugang" },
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

async function pruefeUmbruch(browser, adresse, name, ueberschrift, groesse) {
  const kontext = await browser.newContext({
    viewport: { width: groesse.width, height: groesse.height },
    deviceScaleFactor: groesse.dichte ?? 1,
    storageState: groesse.zustand,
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
  const browser = await chromium.launch();
  try {
    let akte = null;
    let zustand = null;
    for (const groesse of GROESSEN) {
      const kontext = await browser.newContext({
        viewport: { width: groesse.width, height: groesse.height },
      });
      const seite = await kontext.newPage();
      const konsole = [];
      seite.on("console", (m) => m.type() === "error" && konsole.push(m.text()));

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
