// SPDX-License-Identifier: AGPL-3.0-or-later
import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { Schemas } from "../../kern/api/client";
import { anfragen, barrieren, bildeApiNach } from "../../testhilfen";
import { angaben, Vorschlaege, VorschlaegeHinweis } from "./Vorschlaege";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  vi.useRealTimers();
  window.location.hash = "";
});

const LISTE = "/api/verbindlichkeiten/vorschlaege";
const AKTE = "0b6c1e9e-8a8f-4c55-9a55-1f0d6f3c2b11";
const GLAEUBIGER = "5d0c3a1e-2f4b-4a8e-9c3d-7e6f5a4b3c21";

const ZAHLUNG: Schemas["OffenerVorschlagAusgabe"] = {
  id: "v1",
  art: "zahlung",
  akte_id: AKTE,
  glaeubiger_id: null,
  glaeubiger_name: "Muster Bank",
  angelegt_am: "2026-12-20T09:15:00Z",
  inhalt: { datum: "2025-09-01", betrag: "50.00" },
};
const WIEDERVORLAGE: Schemas["OffenerVorschlagAusgabe"] = {
  id: "v2",
  art: "wiedervorlage",
  akte_id: null,
  glaeubiger_id: GLAEUBIGER,
  glaeubiger_name: "Beispiel Inkasso",
  angelegt_am: "2026-12-20T09:20:00Z",
  inhalt: { kategorie: "kontrolle", betreff: "Antwort prüfen", faellig_am: "2026-12-31" },
};
const UNLESBAR: Schemas["OffenerVorschlagAusgabe"] = {
  id: "v3",
  art: "ereignis",
  akte_id: AKTE,
  glaeubiger_id: null,
  glaeubiger_name: "Muster Bank",
  angelegt_am: "2026-12-20T09:25:00Z",
  inhalt: null,
};

describe("angaben", () => {
  it("nennt die Angaben einer Zahlung mit deutschem Datum und Betrag", () => {
    expect(angaben("zahlung", { datum: "2025-09-01", betrag: "50.00" })).toEqual([
      ["Datum", "01.09.2025"],
      ["Betrag", "50,00\u00a0€"],
    ]);
  });

  it("nennt beim Ereignis den Typ und lässt leere Felder weg", () => {
    expect(
      angaben("ereignis", { typ: "anerkenntnis", datum: "2025-09-01", betrag: null, uhrzeit: "" }),
    ).toEqual([
      ["Typ", "Anerkenntnis"],
      ["Datum", "01.09.2025"],
    ]);
  });

  it("nennt beim Schriftverkehr Richtung, Datum und Text", () => {
    expect(
      angaben("schriftverkehr", { richtung: "eingehend", datum: "2025-09-01", text: "Brief" }),
    ).toEqual([
      ["Richtung", "Eingehend"],
      ["Datum", "01.09.2025"],
      ["Text", "Brief"],
    ]);
  });
});

describe("Vorschläge", () => {
  it("zeigt die offenen Vorschläge mit Bezug und Angaben, ohne Barrieren", async () => {
    bildeApiNach({ [`GET ${LISTE}`]: [ZAHLUNG, WIEDERVORLAGE] });
    const { container } = render(<Vorschlaege />);
    expect(await screen.findByText("Muster Bank", { exact: false })).toBeTruthy();
    expect(screen.getByRole("link", { name: "Akte Muster Bank" }).getAttribute("href")).toBe(
      `#/akten/${AKTE}`,
    );
    expect(
      screen.getByRole("link", { name: "Gläubiger Beispiel Inkasso" }).getAttribute("href"),
    ).toBe(`#/glaeubiger/${GLAEUBIGER}`);
    expect(screen.getByText("50,00 €")).toBeTruthy();
    expect(screen.getByText("Antwort prüfen")).toBeTruthy();
    expect(screen.getAllByRole("button", { name: "Übernehmen" })).toHaveLength(2);
    expect(await barrieren(container)).toEqual([]);
  });

  it("sagt, wenn es keine offenen Vorschläge gibt", async () => {
    bildeApiNach({ [`GET ${LISTE}`]: [] });
    render(<Vorschlaege />);
    expect(await screen.findByText("Es gibt keine offenen Vorschläge.")).toBeTruthy();
  });

  it("übernimmt einen Vorschlag und lädt die Liste neu", async () => {
    const attrappe = bildeApiNach({
      [`GET ${LISTE}`]: [ZAHLUNG],
      [`POST ${LISTE}/v1/uebernehmen`]: { id: "e1" },
    });
    render(<Vorschlaege />);
    fireEvent.click(await screen.findByRole("button", { name: "Übernehmen" }));
    await waitFor(() =>
      expect(anfragen(attrappe).map((a) => `${a.method} ${new URL(a.url).pathname}`)).toEqual([
        `GET ${LISTE}`,
        `POST ${LISTE}/v1/uebernehmen`,
        `GET ${LISTE}`,
      ]),
    );
  });

  it("zeigt die Meldung des Erfassens, wenn das Übernehmen scheitert, und behält den Vorschlag", async () => {
    bildeApiNach({
      [`GET ${LISTE}`]: [ZAHLUNG],
      [`POST ${LISTE}/v1/uebernehmen`]: new Response(
        JSON.stringify({ detail: "Die Akte ist geschlossen." }),
        { status: 409, headers: { "Content-Type": "application/json" } },
      ),
    });
    render(<Vorschlaege />);
    fireEvent.click(await screen.findByRole("button", { name: "Übernehmen" }));
    expect(await screen.findByText("Die Akte ist geschlossen.")).toBeTruthy();
    expect(screen.getByRole("button", { name: "Übernehmen" })).toBeTruthy();
  });

  it("verwirft einen Vorschlag", async () => {
    const attrappe = bildeApiNach({
      [`GET ${LISTE}`]: [WIEDERVORLAGE],
      [`POST ${LISTE}/v2/verwerfen`]: new Response(null, { status: 204 }),
    });
    render(<Vorschlaege />);
    fireEvent.click(await screen.findByRole("button", { name: "Verwerfen" }));
    await waitFor(() =>
      expect(anfragen(attrappe).map((a) => a.method)).toEqual(["GET", "POST", "GET"]),
    );
    expect(new URL(anfragen(attrappe)[1]!.url).pathname).toBe(`${LISTE}/v2/verwerfen`);
  });

  it("bietet bei einem unlesbaren Vorschlag nur das Verwerfen an", async () => {
    bildeApiNach({ [`GET ${LISTE}`]: [UNLESBAR] });
    render(<Vorschlaege />);
    expect(await screen.findByText(/lässt sich nicht lesen/)).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Übernehmen" })).toBeNull();
    expect(screen.getByRole("button", { name: "Verwerfen" })).toBeTruthy();
  });
});

describe("Hinweis auf offene Vorschläge", () => {
  it("nennt die Zahl und verweist auf die Seite", async () => {
    bildeApiNach({ [`GET ${LISTE}`]: [ZAHLUNG, WIEDERVORLAGE] });
    const { container } = render(<VorschlaegeHinweis />);
    expect(await screen.findByText(/2 Vorschläge eines Sprachmodells warten/)).toBeTruthy();
    expect(screen.getByRole("link", { name: "Vorschläge" }).getAttribute("href")).toBe(
      "#/vorschlaege",
    );
    expect(await barrieren(container)).toEqual([]);
  });

  it("zeigt sich nicht ohne offene Vorschläge und nicht auf der Seite selbst", async () => {
    const attrappe = bildeApiNach({ [`GET ${LISTE}`]: [] });
    const { container } = render(<VorschlaegeHinweis />);
    await waitFor(() => expect(attrappe).toHaveBeenCalled());
    expect(container.textContent).toBe("");
    cleanup();
    window.location.hash = "#/vorschlaege";
    bildeApiNach({ [`GET ${LISTE}`]: [ZAHLUNG] });
    const zweiter = render(<VorschlaegeHinweis />);
    await waitFor(() => expect(fetch).toHaveBeenCalled());
    expect(zweiter.container.textContent).toBe("");
  });

  it("fragt in festem Abstand neu und verschwindet, wenn nichts mehr offen ist", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    let antwort: Schemas["OffenerVorschlagAusgabe"][] = [ZAHLUNG];
    vi.stubGlobal(
      "fetch",
      vi.fn(() =>
        Promise.resolve(
          new Response(JSON.stringify(antwort), {
            status: 200,
            headers: { "Content-Type": "application/json" },
          }),
        ),
      ),
    );
    render(<VorschlaegeHinweis abstand={1000} />);
    expect(await screen.findByText(/Ein Vorschlag eines Sprachmodells wartet/)).toBeTruthy();
    antwort = [];
    await act(async () => {
      await vi.advanceTimersByTimeAsync(1000);
    });
    await waitFor(() => expect(screen.queryByText(/Vorschlag/)).toBeNull());
  });
});
