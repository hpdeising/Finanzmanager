// SPDX-License-Identifier: AGPL-3.0-or-later
// Prüft die Schicht „Haushaltsbuch“: Kontraste nach WCAG 2.1 AA für helles und dunkles Thema,
// gleiche dunkle Blöcke und keine Variable der Schicht ohne Wert in tokens.css.
import { describe, expect, it } from "vitest";

import gestaltung from "../../../../docs/design/haushaltsbuch/gestaltung.md?raw";
import schicht from "./schicht.css?raw";
import tokens from "./tokens.css?raw";

type Werte = Map<string, string>;

function deklarationen(block: string): Werte {
  const werte: Werte = new Map();
  for (const treffer of block.matchAll(/(--fm-[a-z0-9-]+)\s*:\s*([^;]+);/g)) {
    const [, name, wert] = treffer;
    if (name && wert) {
      werte.set(name, wert.trim());
    }
  }
  return werte;
}

function block(muster: RegExp): string {
  const treffer = muster.exec(tokens);
  if (!treffer?.[1]) {
    throw new Error(`Block ${String(muster)} fehlt in tokens.css`);
  }
  return treffer[1];
}

const HELL = deklarationen(block(/^:root\s*\{([^}]*)\}/m));
const DUNKEL_SYSTEM = deklarationen(
  block(
    /@media \(prefers-color-scheme: dark\)\s*\{\s*:root:not\(\[data-theme="light"\]\)\s*\{([^}]*)\}/,
  ),
);
const DUNKEL_GEWAEHLT = deklarationen(block(/^:root\[data-theme="dark"\]\s*\{([^}]*)\}/m));
// Das dunkle Thema überschreibt nur die benannten Farben; Skalen und Maße kommen aus :root.
const DUNKEL: Werte = new Map([...HELL, ...DUNKEL_SYSTEM]);

function farbe(werte: Werte, name: string): string {
  let wert = werte.get(name);
  for (let tiefe = 0; wert?.startsWith("var(") && tiefe < 5; tiefe += 1) {
    wert = werte.get(wert.slice(4, -1).trim());
  }
  if (!wert || !/^#[0-9a-f]{6}$/.test(wert)) {
    throw new Error(`${name} ist keine Farbe in Hex-Schreibweise: ${String(wert)}`);
  }
  return wert;
}

/** Relative Leuchtdichte nach WCAG 2.1, Definition „relative luminance“. */
function leuchtdichte(hex: string): number {
  const kanal = (start: number): number => {
    const s = Number.parseInt(hex.slice(start, start + 2), 16) / 255;
    return s <= 0.03928 ? s / 12.92 : ((s + 0.055) / 1.055) ** 2.4;
  };
  return 0.2126 * kanal(1) + 0.7152 * kanal(3) + 0.0722 * kanal(5);
}

/** Kontrastverhältnis nach WCAG 2.1, Definition „contrast ratio“. */
function kontrast(vorne: string, hinten: string): number {
  const a = leuchtdichte(vorne);
  const b = leuchtdichte(hinten);
  return (Math.max(a, b) + 0.05) / (Math.min(a, b) + 0.05);
}

// Paare aus docs/design/haushaltsbuch/gestaltung.md (Branch design/haushaltsbuch), ergänzt um
// die Paare, die KERN-UX über die umgelenkten Variablen bildet (schicht.css). Text braucht
// 4,5:1 (WCAG 1.4.3), Ränder, Symbole, Füllungen und der Fokusring 3:1 (WCAG 1.4.11).
const TEXT = 4.5;
const GRAFIK = 3;
const PAARE: [vorne: string, hinten: string, soll: number][] = [
  ["--fm-text", "--fm-grund", TEXT],
  ["--fm-text", "--fm-flaeche", TEXT],
  ["--fm-text", "--fm-flaeche-versenkt", TEXT],
  ["--fm-text-leise", "--fm-grund", TEXT],
  ["--fm-text-leise", "--fm-flaeche", TEXT],
  ["--fm-text-leise", "--fm-flaeche-versenkt", TEXT],
  ["--fm-aktion", "--fm-flaeche", TEXT],
  ["--fm-aktion", "--fm-grund", TEXT],
  ["--fm-aktion", "--fm-flaeche-versenkt", TEXT],
  ["--fm-aktion", "--fm-aktion-flaeche", TEXT],
  ["--fm-auf-aktion", "--fm-aktion", TEXT],
  ["--fm-flaeche", "--fm-aktion", TEXT],
  ["--fm-text", "--fm-aktion-flaeche", TEXT],
  ["--fm-text", "--fm-erledigt-flaeche", TEXT],
  ["--fm-text", "--fm-frist-flaeche", TEXT],
  ["--fm-text", "--fm-fehler-flaeche", TEXT],
  ["--fm-text", "--fm-hinweis-flaeche", TEXT],
  ["--fm-erledigt", "--fm-flaeche", TEXT],
  ["--fm-fehler", "--fm-flaeche", TEXT],
  ["--fm-linie-stark", "--fm-flaeche", GRAFIK],
  ["--fm-linie-stark", "--fm-grund", GRAFIK],
  ["--fm-fokus", "--fm-flaeche", GRAFIK],
  ["--fm-fokus", "--fm-grund", GRAFIK],
  ["--fm-geschafft", "--fm-bahn", GRAFIK],
  ["--fm-geschafft", "--fm-flaeche", GRAFIK],
  ["--fm-erledigt", "--fm-erledigt-flaeche", GRAFIK],
  ["--fm-frist", "--fm-frist-flaeche", GRAFIK],
  ["--fm-frist", "--fm-flaeche", GRAFIK],
  ["--fm-fehler", "--fm-fehler-flaeche", GRAFIK],
  ["--fm-hinweis", "--fm-hinweis-flaeche", GRAFIK],
  ["--fm-reihe-1", "--fm-flaeche", GRAFIK],
  ["--fm-reihe-2", "--fm-flaeche", GRAFIK],
  ["--fm-reihe-3", "--fm-flaeche", GRAFIK],
  ["--fm-offen-teil", "--fm-flaeche", GRAFIK],
];

describe.each([
  ["hell", HELL],
  ["dunkel", DUNKEL],
])("Kontraste im Thema %s", (_thema, werte) => {
  it.each(PAARE)("%s auf %s erreicht %s:1", (vorne, hinten, soll) => {
    expect(kontrast(farbe(werte, vorne), farbe(werte, hinten))).toBeGreaterThanOrEqual(soll);
  });
});

/** Kontrast auf eine Stelle abgeschnitten, wie in gestaltung.md: „15,2:1“. */
function alsText(verhaeltnis: number): string {
  return `${(Math.floor(verhaeltnis * 10) / 10).toFixed(1).replace(".", ",")}:1`;
}

describe("gestaltung.md stimmt mit tokens.css überein", () => {
  const kontraste = [
    ...gestaltung.matchAll(
      /^\| `(fm-[a-z0-9-]+)` \| `(fm-[a-z0-9-]+)` \| [^|]+ \| [0-9,]+:1 \| ([0-9,]+:1) \| ([0-9,]+:1) \|$/gm,
    ),
  ];
  const benannt = [
    ...gestaltung.matchAll(
      /^\| `(--fm-[a-z0-9-]+)` \| `[a-z0-9-]+` (#[0-9a-f]{6}) \| `[a-z0-9-]+` (#[0-9a-f]{6}) \|/gm,
    ),
  ];

  it("nennt jedes geprüfte Paar und jede benannte Farbe", () => {
    expect(kontraste.length).toBe(32);
    expect(benannt.length).toBe(27);
  });

  it.each(kontraste.map((t) => [t[1] ?? "", t[2] ?? "", t[3], t[4]] as const))(
    "Kontrast %s auf %s: hell %s, dunkel %s",
    (vorne, hinten, hell, dunkel) => {
      const rechne = (werte: Werte) =>
        alsText(kontrast(farbe(werte, `--${vorne}`), farbe(werte, `--${hinten}`)));
      expect([rechne(HELL), rechne(DUNKEL)]).toEqual([hell, dunkel]);
    },
  );

  it.each(benannt.map((t) => [t[1] ?? "", t[2], t[3]] as const))(
    "%s ist hell %s und dunkel %s",
    (name, hell, dunkel) => {
      expect([farbe(HELL, name), farbe(DUNKEL, name)]).toEqual([hell, dunkel]);
    },
  );
});

// Neutrale Farben: Grund, Flächen, Text, Linien, Hinweis (Wunsch vom 21.12.2026, kein Braun).
const NEUTRAL = [
  "--fm-grund",
  "--fm-flaeche",
  "--fm-flaeche-versenkt",
  "--fm-text",
  "--fm-text-leise",
  "--fm-linie",
  "--fm-linie-stark",
  "--fm-fokus",
  "--fm-bahn",
  "--fm-hinweis",
  "--fm-hinweis-flaeche",
  "--fm-raster",
];

function kanaele(hex: string): [rot: number, gruen: number, blau: number] {
  return [1, 3, 5].map((start) => Number.parseInt(hex.slice(start, start + 2), 16)) as [
    number,
    number,
    number,
  ];
}

describe.each([
  ["hell", HELL],
  ["dunkel", DUNKEL],
])("Neutrale Farben im Thema %s", (_thema, werte) => {
  it.each(NEUTRAL)("%s ist ein kühles Grau, kein warmes Papier", (name) => {
    const [rot, gruen, blau] = kanaele(farbe(werte, name));
    // Kühl heißt: Blau mindestens so stark wie Rot und Grün; Braun hätte mehr Rot als Blau.
    expect(blau).toBeGreaterThanOrEqual(rot);
    expect(blau).toBeGreaterThanOrEqual(gruen);
  });
});

describe("Bernstein im dunklen Thema", () => {
  it("ist keine Fläche, nur Rand, Symbol und Wort", () => {
    for (const [name, wert] of DUNKEL_SYSTEM) {
      if (name.endsWith("-flaeche")) {
        expect(wert, name).not.toContain("bernstein");
      }
    }
    expect(DUNKEL_SYSTEM.get("--fm-frist")).toContain("bernstein");
  });

  it("zeigt die zweite Reihe in #e9a034", () => {
    expect(farbe(DUNKEL, "--fm-reihe-2")).toBe("#e9a034");
  });
});

describe("Aufbau der Token-Datei", () => {
  it("hat zwei gleiche dunkle Blöcke, nach System und ausdrücklich gewählt", () => {
    expect(DUNKEL_SYSTEM.size).toBeGreaterThan(0);
    expect(DUNKEL_GEWAEHLT).toEqual(DUNKEL_SYSTEM);
  });

  it("überschreibt im dunklen Thema nur Variablen, die es hell auch gibt", () => {
    for (const name of DUNKEL_SYSTEM.keys()) {
      expect(HELL.has(name), name).toBe(true);
    }
  });

  it("definiert jede Variable, die die Schicht verwendet", () => {
    const verwendet = new Set(
      [...schicht.matchAll(/var\((--fm-[a-z0-9-]+)\)/g)].map((treffer) => treffer[1]),
    );
    expect(verwendet.size).toBeGreaterThan(0);
    for (const name of verwendet) {
      expect(name && HELL.has(name), name).toBe(true);
    }
  });

  it("hält Farbwerte aus der Schicht heraus", () => {
    expect(schicht).not.toMatch(/#[0-9a-fA-F]{3,8}\b|rgba?\(|hsla?\(/);
  });
});
