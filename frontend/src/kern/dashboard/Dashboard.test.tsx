// SPDX-License-Identifier: AGPL-3.0-or-later
// Übersicht (Fachkonzept Kap. 10). Alle Module und Widgets hier sind erfunden; der Rahmen kennt
// sie nur aus der Antwort des Registers.
import { act, cleanup, render, screen } from "@testing-library/react";
import { useState } from "react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { barrieren, bildeApiNach } from "../../testhilfen";
import type { Schemas } from "../api/client";
import { WARTEN_HOECHSTENS, WidgetLaedt, WidgetSatz } from "./bausteine";
import { Dashboard } from "./Dashboard";
import { registriereWidget } from "./register";

type Widget = Schemas["WidgetAusgabe"];

afterEach(() => {
  cleanup();
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

function widget(kennung: string, titel: string, bereich: Widget["bereich"], modulname?: string) {
  return { kennung, titel, bereich, modulname: modulname ?? null, pfad: `/api/${kennung}` };
}

function zeige(widgets: Widget[]) {
  bildeApiNach({ "/api/dashboard": widgets });
  return render(<Dashboard />);
}

/** Überschriften der Widgets und Gruppen, in der Reihenfolge im Dokument. */
function titel(wurzel: Element | null): (string | null)[] {
  return [...(wurzel?.querySelectorAll("h2, h3") ?? [])].map((h) => h.textContent);
}

const links = () => document.querySelector(".fm-uebersicht__links");
const rechts = () => document.querySelector(".fm-uebersicht__rechts");

const ALLE: Widget[] = [
  // Absichtlich nicht nach Bereich geordnet: Der Rahmen verteilt allein nach dem Bereich.
  widget("kern.sicherung", "Sicherung", "system"),
  widget("alt.summe", "Summe", "modul", "Altes Modul"),
  widget("alt.liste", "Liste", "tabelle"),
  widget("alt.verlauf", "Verlauf", "verlauf"),
  widget("alt.frist", "Termine", "aufgaben"),
  widget("alt.status", "Stand", "modul", "Altes Modul"),
  widget("geld.lage", "Lage", "lage"),
];

registriereWidget("test.bekannt", ({ titel: t }) => <p>Inhalt von {t}</p>);

describe("Übersicht: Verteilung und Reihenfolge", () => {
  it("links Aufgaben, Verlauf und Tabellen, rechts Lage, Module und System", async () => {
    zeige(ALLE);
    await screen.findByRole("heading", { name: "Termine" });
    expect(titel(links())).toEqual(["Termine", "Verlauf", "Liste"]);
    expect(titel(rechts())).toEqual(["Lage", "Altes Modul", "Summe", "Stand", "Sicherung"]);
    // Im Dokument steht die linke Spalte vor der rechten, wie in einer Spalte untereinander.
    expect(titel(document.body)).toEqual([...titel(links()), ...titel(rechts())]);
  });

  it("fasst die Widgets eines Moduls zu einer Karte mit Abschnitten zusammen", async () => {
    zeige(ALLE);
    const gruppe = await screen.findByRole("region", { name: "Altes Modul" });
    expect(gruppe.classList.contains("fm-widget")).toBe(true);
    // Eine Karte: Die Abschnitte darin sind keine eigenen Kacheln.
    expect(gruppe.querySelectorAll(".fm-widget")).toHaveLength(0);
    expect(gruppe.querySelectorAll("section.fm-widget__abschnitt")).toHaveLength(2);
    expect(screen.getByRole("heading", { level: 2, name: "Altes Modul" })).toBeTruthy();
    expect(screen.getByRole("heading", { level: 3, name: "Summe" })).toBeTruthy();
    expect(screen.getByRole("heading", { level: 2, name: "Sicherung" })).toBeTruthy();
  });

  it("nimmt ein neues Modul allein durch seine Anmeldung auf", async () => {
    registriereWidget("sparziele.ziele", () => <p>Drei erfundene Ziele</p>);
    zeige([
      ...ALLE,
      widget("sparziele.ziele", "Ziele", "tabelle"),
      widget("sparziele.faellig", "Einzahlungen", "aufgaben"),
      widget("sparziele.stand", "Angespart", "modul", "Sparziele"),
    ]);
    expect(await screen.findByText("Drei erfundene Ziele")).toBeTruthy();
    expect(titel(links())).toEqual(["Termine", "Einzahlungen", "Verlauf", "Liste", "Ziele"]);
    expect(titel(rechts())).toEqual([
      "Lage",
      "Altes Modul",
      "Summe",
      "Stand",
      "Sparziele",
      "Angespart",
      "Sicherung",
    ]);
  });

  it("zeigt keine leeren Bereiche, Gruppen und Spalten", async () => {
    zeige([widget("kern.sicherung", "Sicherung", "system")]);
    await screen.findByRole("heading", { name: "Sicherung" });
    expect(links()).toBeNull();
    expect(document.querySelectorAll(".fm-widget")).toHaveLength(1);
    expect(document.querySelector(".fm-widget--gruppe")).toBeNull();
    // Eine Spalte allein nimmt die ganze Breite.
    expect(document.querySelector(".fm-uebersicht__spalten--zwei")).toBeNull();
  });

  it("sagt, wenn für ein Widget die Anzeige fehlt", async () => {
    zeige([
      widget("test.bekannt", "Bekannt", "aufgaben"),
      widget("test.fremd", "Fremd", "aufgaben"),
    ]);
    expect(await screen.findByText("Inhalt von Bekannt")).toBeTruthy();
    expect(screen.getByText(/Für dieses Widget fehlt die Anzeige/)).toBeTruthy();
  });

  it("hat keine automatisch erkennbaren Barrieren", async () => {
    const { container } = zeige(ALLE);
    await screen.findByRole("heading", { name: "Termine" });
    expect(await barrieren(container)).toEqual([]);
  });
});

describe("Übersicht: leere Widgets und Laden", () => {
  it("ein Satz steht im selben Element wie der Titel, am selben Platz", async () => {
    registriereWidget("test.leer", () => <WidgetSatz>Nichts zu tun.</WidgetSatz>);
    zeige([
      widget("test.bekannt", "Davor", "aufgaben"),
      widget("test.leer", "Leer", "aufgaben"),
      widget("test.fremd", "Danach", "aufgaben"),
    ]);
    const satz = await screen.findByText("Nichts zu tun.");
    // Darauf stützt sich die flache Darstellung in schicht.css (:has(> .fm-widget__satz)).
    expect(satz.className).toContain("fm-widget__satz");
    expect(satz.previousElementSibling?.textContent).toBe("Leer");
    expect(satz.parentElement?.classList.contains("fm-widget")).toBe(true);
    expect(titel(links())).toEqual(["Davor", "Leer", "Danach"]);
  });

  /** Ein Widget, das lädt, bis der Test es beantwortet. */
  function ladendes(kennung: string): () => void {
    let fertig = () => undefined as void;
    registriereWidget(kennung, () => {
      const [da, setDa] = useState(false);
      fertig = () => setDa(true);
      return da ? <p>Geladen: {kennung}</p> : <WidgetLaedt />;
    });
    return () => act(() => fertig());
  }

  const wartet = (name: string) =>
    screen.getByText(name, { selector: "h2, h3" }).closest(".fm-wartet") !== null;

  it("was unter einem ladenden Widget steht, erscheint erst mit dessen Inhalt", async () => {
    const erstes = ladendes("test.erstes");
    const inGruppe = ladendes("test.gruppe");
    zeige([
      widget("test.erstes", "Erstes", "aufgaben"),
      widget("test.bekannt", "Zweites", "aufgaben"),
      widget("test.gruppe", "Oben", "modul", "Test"),
      widget("test.fremd", "Unten", "modul", "Test"),
      widget("kern.sicherung", "Sicherung", "system"),
    ]);
    await screen.findByText("Erstes");
    expect(["Erstes", "Zweites"].map(wartet)).toEqual([false, true]);
    // Die rechte Spalte wartet nur auf sich selbst; schmal steht sie unter der linken und
    // wartet über fm-laedt auf sie (schicht.css).
    expect(["Test", "Oben", "Unten", "Sicherung"].map(wartet)).toEqual([false, false, true, true]);
    expect(links()?.classList.contains("fm-laedt")).toBe(true);

    erstes();
    expect(wartet("Zweites")).toBe(false);
    expect(links()?.classList.contains("fm-laedt")).toBe(false);
    expect(wartet("Sicherung")).toBe(true);

    inGruppe();
    expect(document.querySelector(".fm-wartet")).toBeNull();
  });

  it("wartet nicht endlos auf ein Widget, das keine Antwort bekommt", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    ladendes("test.haengt");
    zeige([
      widget("test.haengt", "Hängt", "aufgaben"),
      widget("test.bekannt", "Danach", "aufgaben"),
    ]);
    await screen.findByText("Hängt");
    expect(wartet("Danach")).toBe(true);
    act(() => vi.advanceTimersByTime(WARTEN_HOECHSTENS));
    expect(wartet("Danach")).toBe(false);
  });
});
