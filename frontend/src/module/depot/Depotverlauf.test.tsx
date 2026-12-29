// SPDX-License-Identifier: AGPL-3.0-or-later
// „Vermögen in deinen Depots“ und sein Platz auf der Seite „Depot“ (Fachkonzept Kap. 5.7, E-83).
// Alle Werte sind erfunden.
import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { Schemas } from "../../kern/api/client";
import { widgetKomponente } from "../../kern/dashboard/register";
import { barrieren, bildeApiNach } from "../../testhilfen";
import { Depots } from "./Depots";
import { Depotverlauf } from "./Depotverlauf";
import { KURZ } from "./testdepot";
import { beschriftungen } from "./Verlaufsbild";

type Verlauf = Schemas["DepotverlaufAusgabe"];
type Linie = Schemas["VerlaufslinieAusgabe"];
type Punkt = Schemas["VerlaufspunktAusgabe"];

const DEPOTS = "/api/depot/depots";
const VERLAUF = "/api/depot/verlauf";
const KURSABRUF = "/api/depot/kursabruf";

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

function punkt(tag: string, kurswert: string | null, einstand: string | null, gewinn?: string) {
  const prozent = { genau: "10.00000000", anzeige: "10" };
  return {
    tag,
    kurswert,
    einstand,
    gewinn: gewinn ?? null,
    gewinn_prozent: gewinn === undefined ? null : prozent,
  } satisfies Punkt;
}

const JAHR = [
  punkt("2026-12-08", "900.00", "1000.00", "-100.00"),
  punkt("2026-12-14", null, null),
  punkt("2026-12-21", "1050.00", "1000.00", "50.00"),
  punkt("2026-12-28", "1100.00", "1000.00", "100.00"),
];

const linie = (zeitraum: Linie["zeitraum"], punkte: Punkt[], mehr: Partial<Linie> = {}): Linie => ({
  zeitraum,
  punkte,
  luecken: [],
  ohne_kurs: [],
  ohne_einstand: 0,
  nachladbar: false,
  ...mehr,
});

function verlauf(mehr: Partial<Verlauf> = {}, jahr: Partial<Linie> = {}): Verlauf {
  const { tag: _, ...summe } = JAHR.at(-1)!;
  return {
    stichtag: "2026-12-28",
    summe,
    je_depot: [
      { id: "d1", kurswert: "1100.00" },
      { id: "d2", kurswert: null },
      { id: "zu", kurswert: "0.00" },
    ],
    ohne_kurs: [],
    alter_kurs: 0,
    linien: [
      linie("halbjahr", JAHR.slice(2)),
      linie("jahr", JAHR, jahr),
      linie("gesamt", [punkt("2024-05-02", "10.00", "10.00", "0.00"), ...JAHR]),
    ],
    ...mehr,
  };
}

const papier = (id: string, name: string | null, art: "etf" | "anleihe" = "etf") => ({
  id,
  isin: `ZZ-${id}`,
  name,
  art,
});
const fehlend = (id: string, name: string | null, punkte: number, art?: "anleihe") => ({
  papier: papier(id, name, art),
  ab: "2026-12-14",
  punkte,
});

async function zeige(daten: Verlauf = verlauf()) {
  bildeApiNach({ [VERLAUF]: daten });
  const ansicht = render(<Depotverlauf stand={0} />);
  await screen.findByRole("slider");
  return ansicht;
}

const kopf = () => document.querySelector(".fm-depotverlauf__kopf")!.textContent!.replace(/\s/g, " ");
const linien = () =>
  [...document.querySelectorAll("polyline")].map((l) => l.getAttribute("points")!.split(" ").length);

describe("Vermögen in deinen Depots", () => {
  it("ist kein Widget der Übersicht", () => {
    expect(widgetKomponente("depot.verlauf")).toBeUndefined();
  });

  it("nennt heute und dieselben Zahlen als Tabelle, aber keine Liste der Depots", async () => {
    const { container } = await zeige();
    expect(kopf()).toContain("Kurswert heute1.100,00 €+100,00 € (+10,0 %) nicht realisierter Gewinn");
    expect(screen.getByRole("region", { name: "Vermögen in deinen Depots" })).toBeTruthy();
    expect(screen.queryByRole("list", { name: "Kurswert heute je Depot" })).toBeNull();
    const tabelle = [...container.querySelectorAll("tbody tr")].map((z) =>
      z.textContent!.replace(/\s/g, " "),
    );
    expect(tabelle).toEqual([
      "28.12.20261.100,00 €1.000,00 €+100,00 €",
      "21.12.20261.050,00 €1.000,00 €+50,00 €",
      "14.12.2026Kurs fehlt––",
      "08.12.2026900,00 €1.000,00 €−100,00 €",
    ]);
    expect(await barrieren(container)).toEqual([]);
  });

  it("zeigt ohne Wahl ein Jahr und lässt beide Linien an einer Lücke reißen", async () => {
    await zeige();
    const gewaehlt = () => screen.getByRole("button", { pressed: true }).textContent;
    expect(gewaehlt()).toBe("1 Jahr");
    // Je Linie ein einzelner Punkt vor der Lücke (doppelt gezeichnet) und zwei Punkte danach.
    expect(linien()).toEqual([2, 2, 2, 2]);
    fireEvent.click(screen.getByRole("button", { name: "Gesamt" }));
    expect(gewaehlt()).toBe("Gesamt");
    expect(linien()).toEqual([2, 2, 2, 2]);
    const achse = document.querySelector(".fm-verlaufslinie__achse")!;
    expect(achse.lastElementChild!.textContent).toBe("0 €");
    fireEvent.click(screen.getByRole("button", { name: "6 Monate" }));
    expect(linien()).toEqual([2, 2]);
    expect(achse.lastElementChild!.textContent).toBe("1.000 €");
  });

  it("wählt einen Punkt mit den Pfeiltasten und nennt seine Werte", async () => {
    await zeige();
    const regler = screen.getByRole("slider", { name: "Tag im Verlauf" });
    expect(regler.getAttribute("aria-valuetext")).toMatch(/^28\.12\.2026: Kurswert 1\.100,00/);
    fireEvent.keyDown(regler, { key: "ArrowLeft" });
    expect(kopf()).toContain("Kurswert am 21.12.20261.050,00 €+50,00 € (+10,0 %)");
    fireEvent.keyDown(regler, { key: "ArrowLeft" });
    expect(kopf()).toContain("Kurswert am 14.12.2026Kurs fehlt");
    expect(regler.getAttribute("aria-valuetext")).toBe("14.12.2026: Kurs fehlt");
    fireEvent.keyDown(regler, { key: "Home" });
    fireEvent.keyDown(regler, { key: "ArrowLeft" });
    expect(kopf()).toContain("Kurswert am 08.12.2026900,00 €−100,00 € (+10,0 %) nicht realisierter Verlust");
    fireEvent.keyDown(regler, { key: "Escape" });
    expect(kopf()).toContain("Kurswert heute");
    fireEvent.keyDown(regler, { key: "Home" });
    fireEvent.keyDown(regler, { key: "End" });
    expect(kopf()).toContain("Kurswert heute");
  });

  it("wählt mit dem Zeiger nur, solange er darauf ist, mit dem Finger auch danach", async () => {
    vi.spyOn(HTMLElement.prototype, "getBoundingClientRect").mockReturnValue({
      left: 100,
      width: 200,
    } as DOMRect);
    await zeige();
    const regler = screen.getByRole("slider");
    // 13 von 20 Tagen liegen bei 230; 235 ist dem 21.12. am nächsten.
    fireEvent.pointerMove(regler, { clientX: 235, pointerType: "mouse" });
    expect(kopf()).toContain("Kurswert am 21.12.2026");
    fireEvent.pointerLeave(regler, { pointerType: "mouse" });
    expect(kopf()).toContain("Kurswert heute");
    fireEvent.pointerDown(regler, { clientX: 90, pointerType: "touch" });
    fireEvent.pointerLeave(regler, { pointerType: "touch" });
    expect(kopf()).toContain("Kurswert am 08.12.2026");
    fireEvent.click(screen.getByRole("button", { name: "Gesamt" }));
    expect(kopf()).toContain("Kurswert heute");
  });

  it("sagt, was fehlt, und verweist auf das Nachladen", async () => {
    const { container } = await zeige(
      verlauf(
        { ohne_kurs: [papier("c", "Gamma")], alter_kurs: 1 },
        {
          luecken: [fehlend("a", "Alfa", 3), fehlend("b", null, 1)],
          ohne_kurs: [fehlend("c", "Gamma", 4)],
          ohne_einstand: 1,
          nachladbar: true,
        },
      ),
    );
    const hinweise = [...container.querySelectorAll(".fm-depotverlauf__hinweise > li")].map(
      (h) => (h.querySelector("summary") ?? h).textContent,
    );
    expect(hinweise).toEqual([
      "Für 2 Wertpapiere fehlen Kurse. An diesen Stellen ist die Linie unterbrochen.",
      "1 Wertpapier hat in diesem Zeitraum keinen Kurs und fehlt in beiden Linien.",
      "Unter Kursabruf kannst du ältere Kurse nachladen.",
      "Im Kurswert heute fehlt 1 Wertpapier, weil es keinen Kurs hat.",
      "Im Kurswert heute steckt für 1 Wertpapier ein Kurs, der älter als 31 Tage ist. Im Verlauf zählt er nicht.",
      "Für 1 Wertpapier ist der Einstand nicht vollständig bekannt. Der Kurswert zählt mit, im Gewinn fehlen diese Stücke.",
    ]);
    expect(screen.getByRole("link", { name: "Kursabruf" }).getAttribute("href")).toBe("#/depot/kursabruf");
    fireEvent.click(screen.getByRole("button", { name: "6 Monate" }));
    expect(container.textContent).not.toContain("Für 2 Wertpapiere");
  });

  /** Was unter einem Hinweis steht, Zeile für Zeile. */
  const genannt = (satz: RegExp) =>
    [...screen.getByText(satz).closest("details")!.querySelectorAll("li")].map((z) => z.textContent);

  it("nennt die Wertpapiere mit fehlenden Kursen und führt zu ihnen", async () => {
    const { container } = await zeige(
      verlauf(
        { ohne_kurs: [papier("c", "Musteranleihe", "anleihe"), papier("d", "Delta")] },
        {
          luecken: [fehlend("a", "Alfa", 3), fehlend("b", null, 1)],
          ohne_kurs: [fehlend("c", "Musteranleihe", 4, "anleihe")],
          nachladbar: true,
        },
      ),
    );
    expect(genannt(/fehlen Kurse/)).toEqual([
      "Alfa · ab 14.12.2026, 3 Punkte ohne Kurs",
      "Nicht lesbar (ZZ-b) · ab 14.12.2026, 1 Punkt ohne Kurs",
    ]);
    expect(genannt(/in diesem Zeitraum keinen Kurs/)).toEqual([
      "Musteranleihe · Anleihe · 4 Punkte ohne Kurs",
    ]);
    expect(genannt(/Im Kurswert heute fehlen 2/)).toEqual(["Musteranleihe · Anleihe", "Delta"]);
    expect(container.querySelectorAll("details[open]").length).toBe(0);
    const link = container.querySelector(".fm-depotverlauf__hinweise details a")!;
    expect(link.getAttribute("href")).toBe("#/depot/wertpapiere/a");
    // Nur wo eine Anleihe steht, sagt der Hinweis, dass es dafür keinen Abruf gibt.
    const saetze = screen.getAllByText(/^Für Anleihen gibt es keinen Abruf/);
    expect(saetze.map((s) => s.closest("details")!.querySelector("li")!.textContent)).toEqual([
      "Musteranleihe · Anleihe · 4 Punkte ohne Kurs",
      "Musteranleihe · Anleihe",
    ]);
    expect(await barrieren(container)).toEqual([]);
  });

  it("zeigt zuerst zehn Wertpapiere und den Rest auf Klick", async () => {
    const zwoelf = Array.from({ length: 12 }, (_, i) => fehlend(`p${i}`, `Papier ${i}`, 12 - i));
    await zeige(verlauf({}, { luecken: zwoelf }));
    expect(genannt(/Für 12 Wertpapiere/).length).toBe(10);
    fireEvent.click(screen.getByText("Alle 12 anzeigen"));
    expect(genannt(/Für 12 Wertpapiere/).length).toBe(12);
    expect(screen.queryByText("Alle 12 anzeigen")).toBeNull();
    expect(document.activeElement!.textContent).toBe("Papier 10");
  });

  it("lässt dem Diagramm beim Aufklappen seine Höhe", async () => {
    vi.spyOn(HTMLElement.prototype, "offsetHeight", "get").mockReturnValue(240);
    await zeige(verlauf({}, { luecken: [fehlend("a", "Alfa", 3)] }));
    const hinweis = screen.getByText(/fehlen Kurse/);
    const diagramm = document.querySelector<HTMLElement>(".fm-depotverlauf__diagramm")!;
    const schalte = (offen: boolean) => {
      fireEvent.click(hinweis);
      hinweis.closest("details")!.open = offen;
      fireEvent(hinweis.closest("details")!, new Event("toggle"));
    };
    expect(diagramm.style.minHeight).toBe("");
    schalte(true);
    expect(diagramm.style.minHeight).toBe("240px");
    schalte(false);
    expect(diagramm.style.minHeight).toBe("");
  });

  it("nennt ohne Kurs keine Null und ohne Einstand keinen Gewinn", async () => {
    const leer = { kurswert: null, einstand: null, gewinn: null, gewinn_prozent: null };
    await zeige(verlauf({ summe: leer }));
    expect(kopf()).toContain("Kurswert heuteKein Kurs");
    cleanup();
    await zeige(verlauf({ summe: { ...leer, kurswert: "5.00" } }));
    expect(kopf()).toContain("Kurswert heute5,00 €Einstand unbekannt");
  });

  it("zeichnet am ersten Tag einen Punkt", async () => {
    const heute = [punkt("2026-12-28", "1100.00", "1000.00", "100.00")];
    await zeige(verlauf({ linien: [linie("jahr", heute)] }));
    expect(linien()).toEqual([2, 2]);
    expect(document.querySelector(".fm-verlaufslinie__stellen")!.textContent).toBe("28.12.2026");
  });

  it("meldet einen Fehler und lädt dann nicht weiter", async () => {
    bildeApiNach({});
    render(<Depotverlauf stand={0} />);
    expect(await screen.findByText("Nicht gefunden.")).toBeTruthy();
    expect(kopf()).toBe("Kurswert heute– Kurswert: –Einstand: –");
  });
});

/**
 * Die Seite „Depot“ mit einem Server, dessen Antworten sich ändern lassen. ``halte`` lässt die
 * Antwort des Verlaufs offen, bis ``weiter`` sie freigibt.
 */
function seite(antworten: Record<string, unknown>, halte = false) {
  let weiter = () => undefined as void;
  const warte = new Promise<void>((erledigt) => (weiter = erledigt));
  const gefragt: string[] = [];
  vi.stubGlobal("fetch", async (anfrage: Request) => {
    const pfad = new URL(anfrage.url).pathname;
    gefragt.push(`${anfrage.method} ${pfad}`);
    if (anfrage.method === "GET" && pfad === VERLAUF && halte) await warte;
    const koerper = antworten[`${anfrage.method} ${pfad}`] ?? antworten[pfad];
    return new Response(JSON.stringify(koerper ?? { detail: "Nicht gefunden." }), {
      status: koerper === undefined ? 404 : 200,
      headers: { "Content-Type": "application/json" },
    });
  });
  const ansicht = render(<Depots />);
  const anzahl = (was: string) => gefragt.filter((g) => g === was).length;
  return { ...ansicht, antworten, gefragt, anzahl, weiter: () => weiter() };
}

const VOLL = { ...KURZ, id: "d1", kurswert: "1100.00", ohne_kurs: 0, hat_vorgang: true };
const LEER = { ...KURZ, id: "d2", kurswert: "0.00", wertpapiere: 0, ohne_kurs: 0, hat_vorgang: false };
const diagramm = () => screen.queryByRole("region", { name: "Vermögen in deinen Depots" });
const SATZ = /^Deine Depots mit dem Wert zum jeweils letzten Kurs/;
const ABRUF = {
  eingeschaltet: true,
  faellig: false,
  braucht_kennung: false,
  ezb_zugestimmt: true,
  nicht_lesbar: false,
  papiere: [],
  letzter: { am: "2026-12-29T08:00:00Z", offen: 0, meldung: null },
};

describe("Seite Depot mit dem Verlauf", () => {
  it("stellt ihn unter die Statuszeile und über Satz, Knopf und Liste", async () => {
    const { container } = seite({
      [DEPOTS]: [{ ...LEER, name: "Leer" }, { ...VOLL, name: "Voll" }],
      [VERLAUF]: verlauf(),
      [KURSABRUF]: ABRUF,
    });
    await screen.findByRole("slider");
    const folge = [
      screen.getByText(/^Kurse zuletzt abgerufen/),
      diagramm()!,
      screen.getByText(SATZ),
      screen.getByRole("button", { name: "Depot anlegen" }),
      screen.getByRole("region", { name: "Depots" }),
    ];
    for (const [i, element] of folge.slice(1).entries()) {
      const lage = folge[i]!.compareDocumentPosition(element);
      expect(lage & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    }
    expect(screen.getAllByRole("link", { name: "Voll" })).toHaveLength(1);
    expect(await barrieren(container)).toEqual([]);
  });

  it.each([
    ["ohne Depot", []],
    ["nur mit leeren Depots", [LEER, { ...LEER, id: "d3" }]],
  ])("zeigt %s kein Diagramm und fragt nicht danach", async (_, liste) => {
    const { anzahl } = seite({ [DEPOTS]: liste, [KURSABRUF]: ABRUF });
    await screen.findByRole("button", { name: "Depot anlegen" });
    expect(diagramm()).toBeNull();
    expect(anzahl(`GET ${VERLAUF}`)).toBe(0);
  });

  it("zeigt es auch, wenn nur ein geschlossenes Depot Vorgänge hat", async () => {
    const zu = { ...VOLL, kurswert: "0.00", wertpapiere: 0, geschlossen_am: "2026-12-01" };
    seite({ [DEPOTS]: [LEER, zu], [VERLAUF]: verlauf(), [KURSABRUF]: ABRUF });
    expect(await screen.findByRole("slider")).toBeTruthy();
  });

  it("fragt zuerst nach der Liste; sie steht da, bevor gerechnet ist, und nichts verschiebt sich", async () => {
    const s = seite({ [DEPOTS]: [VOLL], [VERLAUF]: verlauf(), [KURSABRUF]: ABRUF }, true);
    expect(await screen.findByRole("link", { name: "Altersvorsorge" })).toBeTruthy();
    expect(diagramm()).toBeTruthy();
    expect(screen.queryByRole("slider")).toBeNull();
    // Der Server beantwortet die Anfragen einer Sitzung nacheinander.
    await waitFor(() => expect(s.gefragt.at(-1)).toBe(`GET ${VERLAUF}`));
    const elemente = () => s.container.querySelectorAll(".fm-depotverlauf__kopf > *").length;
    const vorher = elemente();
    await act(async () => {
      s.weiter();
      await Promise.resolve();
    });
    await screen.findByRole("slider");
    expect(elemente()).toBe(vorher);
  });

  it("wartet mit allem auf die Statuszeile, damit sie nichts nach unten schiebt", async () => {
    let weiter = (_: Response) => undefined as void;
    const json = (koerper: unknown) =>
      new Response(JSON.stringify(koerper), { headers: { "Content-Type": "application/json" } });
    vi.stubGlobal("fetch", (anfrage: Request) => {
      if (!anfrage.url.endsWith(KURSABRUF))
        return Promise.resolve(json(anfrage.url.endsWith(DEPOTS) ? [VOLL] : verlauf()));
      return new Promise<Response>((erledigt) => (weiter = erledigt));
    });
    render(<Depots />);
    await act(async () => {
      await new Promise((fertig) => setTimeout(fertig, 20));
    });
    expect(diagramm()).toBeNull();
    expect(screen.queryByText(SATZ)).toBeNull();
    await act(async () => {
      weiter(json(ABRUF));
      await Promise.resolve();
    });
    await screen.findByText(SATZ);
    expect(screen.getByText(/^Kurse zuletzt abgerufen/)).toBeTruthy();
    expect(diagramm()).toBeTruthy();
  });

  it("lässt die Liste bedienbar, wenn nur das Diagramm scheitert", async () => {
    seite({ [DEPOTS]: [VOLL], [KURSABRUF]: ABRUF });
    const meldung = await screen.findByText("Nicht gefunden.");
    expect(diagramm()!.contains(meldung)).toBe(true);
    expect(screen.getByRole("link", { name: "Altersvorsorge" }).getAttribute("href")).toBe("#/depot/d1");
    fireEvent.click(screen.getByRole("button", { name: "Depot anlegen" }));
    expect(screen.getByLabelText("Name")).toBeTruthy();
  });

  it("lädt nach einem Kursabruf Liste und Diagramm neu", async () => {
    const antworten: Record<string, unknown> = {
      [DEPOTS]: [VOLL],
      [VERLAUF]: verlauf(),
      [`GET ${KURSABRUF}`]: { ...ABRUF, faellig: true, letzter: null },
    };
    let abgerufen = () => undefined as void;
    const s = seite(antworten);
    const vorhin = globalThis.fetch;
    vi.stubGlobal("fetch", async (anfrage: Request) => {
      if (anfrage.method === "POST") await new Promise<void>((erledigt) => (abgerufen = erledigt));
      return vorhin(anfrage);
    });
    await screen.findByRole("slider");
    expect(kopf()).toContain("1.100,00 €");
    const summe = { ...verlauf().summe, kurswert: "1234.00" };
    antworten[DEPOTS] = [{ ...VOLL, kurswert: "1234.00" }];
    antworten[VERLAUF] = verlauf({ summe });
    antworten[`GET ${KURSABRUF}`] = ABRUF;
    await act(async () => {
      abgerufen();
      await Promise.resolve();
    });
    await waitFor(() => expect(kopf()).toContain("1.234,00 €"));
    const zeile = screen.getByRole("link", { name: "Altersvorsorge" }).closest("li")!;
    expect(zeile.textContent).toContain("1.234,00\u00a0€");
    expect([s.anzahl(`GET ${DEPOTS}`), s.anzahl(`GET ${VERLAUF}`)]).toEqual([2, 2]);
  });

  it("lädt nach dem Anlegen eines Depots Liste und Diagramm neu", async () => {
    const s = seite({
      [`GET ${DEPOTS}`]: [VOLL],
      [`POST ${DEPOTS}`]: { id: "neu" },
      [VERLAUF]: verlauf(),
      [KURSABRUF]: ABRUF,
    });
    await screen.findByRole("slider");
    s.antworten[`GET ${DEPOTS}`] = [VOLL, { ...LEER, name: "Neu dazu" }];
    fireEvent.click(screen.getByRole("button", { name: "Depot anlegen" }));
    fireEvent.change(screen.getByLabelText("Name"), { target: { value: "Neu dazu" } });
    fireEvent.click(screen.getByRole("button", { name: "Speichern" }));
    expect(await screen.findByRole("link", { name: "Neu dazu" })).toBeTruthy();
    await waitFor(() => expect(s.anzahl(`GET ${VERLAUF}`)).toBe(2));
    // Bis die neuen Zahlen da sind, bleiben die alten stehen.
    expect(screen.getByRole("slider")).toBeTruthy();
    expect(s.gefragt.filter((g) => g === `POST ${KURSABRUF}`)).toEqual([]);
  });
});

describe("Beschriftung der Zeitachse", () => {
  it("nennt höchstens sieben Monate oder Jahre", () => {
    const kurz = (von: string, bis: string) => beschriftungen(von, bis).map((b) => b.kurz);
    expect(kurz("2026-06-28", "2026-12-28")).toEqual([
      "Jul 26",
      "Aug 26",
      "Sep 26",
      "Okt 26",
      "Nov 26",
      "Dez 26",
    ]);
    expect(kurz("2025-12-29", "2026-12-28")).toEqual([
      "Jan 26",
      "Mär 26",
      "Mai 26",
      "Jul 26",
      "Sep 26",
      "Nov 26",
    ]);
    expect(kurz("2020-03-05", "2026-12-28")).toEqual([
      "2021",
      "2022",
      "2023",
      "2024",
      "2025",
      "2026",
    ]);
    expect(kurz("2026-12-08", "2026-12-28")).toEqual(["08.12.2026", "28.12.2026"]);
    expect(kurz("1990-01-01", "2026-12-28").length).toBeLessThanOrEqual(7);
  });
});
