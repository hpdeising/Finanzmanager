// SPDX-License-Identifier: AGPL-3.0-or-later
// Widget „Vermögen in deinen Depots“ (Fachkonzept Kap. 5.7, 10, E-83). Alle Werte sind erfunden.
import { act, cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { Schemas } from "../../kern/api/client";
import { Dashboard } from "../../kern/dashboard/Dashboard";
import { registriereWidget, widgetKomponente } from "../../kern/dashboard/register";
import { barrieren, bildeApiNach } from "../../testhilfen";
import { beschriftungen } from "./Verlaufsbild";
import { Depotverlauf } from "./widget";

type Verlauf = Schemas["DepotverlaufAusgabe"];
type Linie = Schemas["VerlaufslinieAusgabe"];
type Punkt = Schemas["VerlaufspunktAusgabe"];

const DEPOTS = "/api/depot/dashboard/depots";
const VERLAUF = "/api/depot/dashboard/verlauf";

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

const NAMEN = [
  { id: "d1", name: "Altersvorsorge" },
  { id: "d2", name: null },
];

async function zeige(daten: Verlauf = verlauf()) {
  bildeApiNach({ [DEPOTS]: NAMEN, [VERLAUF]: daten });
  const ansicht = render(<Depotverlauf />);
  await screen.findByRole("slider");
  return ansicht;
}

const kopf = () => document.querySelector(".fm-depotverlauf__kopf")!.textContent!.replace(/\s/g, " ");
const linien = () =>
  [...document.querySelectorAll("polyline")].map((l) => l.getAttribute("points")!.split(" ").length);

describe("Widget Vermögen in deinen Depots", () => {
  it("ist beim Kern registriert", () => {
    expect(widgetKomponente("depot.verlauf")).toBe(Depotverlauf);
  });

  it("nennt heute, je Depot eine Zeile und dieselben Zahlen als Tabelle", async () => {
    const { container } = await zeige();
    expect(kopf()).toContain("Kurswert heute1.100,00 €+100,00 € (+10,0 %) nicht realisierter Gewinn");
    const zeilen = [...container.querySelectorAll(".fm-depotverlauf__depots li")];
    expect(zeilen.map((z) => z.textContent!.replace(/\s/g, " "))).toEqual([
      "Altersvorsorge1.100,00 €",
      "Nicht lesbarKein Kurs",
    ]);
    expect(screen.getByRole("link", { name: "Altersvorsorge" }).getAttribute("href")).toBe("#/depot/d1");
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

  it("meldet einen Fehler", async () => {
    bildeApiNach({ [DEPOTS]: NAMEN });
    render(<Depotverlauf />);
    expect(await screen.findByText("Nicht gefunden.")).toBeTruthy();
  });
});

describe("Übersicht mit dem Verlauf", () => {
  it("wartet nicht auf die Rechnung; der Platz steht schon fest", async () => {
    let fertig = (_: Response) => undefined as void;
    const antwort = (koerper: unknown) =>
      new Response(JSON.stringify(koerper), { headers: { "Content-Type": "application/json" } });
    const widgets = [
      { kennung: "depot.verlauf", titel: "Vermögen in deinen Depots", bereich: "verlauf" },
      { kennung: "test.raten", titel: "Raten", bereich: "tabelle" },
      { kennung: "test.frist", titel: "Fristen", bereich: "aufgaben" },
    ].map((w) => ({ ...w, pfad: "/api/x", modulname: null }));
    vi.stubGlobal("fetch", (anfrage: Request) => {
      const pfad = new URL(anfrage.url).pathname;
      if (pfad === "/api/dashboard") return Promise.resolve(antwort(widgets));
      if (pfad === DEPOTS) return Promise.resolve(antwort(NAMEN));
      return new Promise<Response>((erledigt) => {
        fertig = erledigt;
      });
    });
    registriereWidget("test.raten", () => <p>Erfundene Rate</p>);
    registriereWidget("test.frist", () => <p>Erfundene Frist</p>);
    const { container } = render(<Dashboard />);
    const link = await screen.findByRole("link", { name: "Altersvorsorge" });
    expect([...container.querySelectorAll("h2")].map((h) => h.textContent)).toEqual([
      "Fristen",
      "Vermögen in deinen Depots",
      "Raten",
    ]);
    expect(container.querySelector(".fm-wartet, .fm-laedt")).toBeNull();
    expect(screen.queryByRole("slider")).toBeNull();
    const elemente = () => container.querySelectorAll(".fm-depotverlauf__kopf > *").length;
    const vorher = elemente();
    await act(async () => {
      fertig(antwort(verlauf()));
      await Promise.resolve();
    });
    await screen.findByRole("slider");
    expect(elemente()).toBe(vorher);
    expect(within(link.closest("li")!).getByText(/1\.100,00/)).toBeTruthy();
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
