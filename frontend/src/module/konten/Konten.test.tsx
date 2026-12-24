// SPDX-License-Identifier: AGPL-3.0-or-later
// Kontenliste und Kontoauszug (Fachkonzept Kap. 4.5, 8, E-68). Alle Werte sind erfunden.
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { anfragen, barrieren, bildeApiNach } from "../../testhilfen";
import { Kontoauszug } from "./Kontoauszug";
import { Konten } from "./Konten";
import { FREMD, GIRO } from "./testkonten";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const LISTE = "/api/konten/bankkonten";
const IMPORTE = `${LISTE}/${GIRO.id}/importe`;
const IMPORT = {
  id: "55555555-5555-4555-8555-555555555555",
  dateiformat: "camt053",
  angelegt_am: "2026-02-04T10:00:00Z",
  zeilen: 3,
  gebucht: 2,
  moegliche_dubletten: 1,
  storniert: 0,
  von: "2026-02-01",
  bis: "2026-02-03",
  schlusssaldo: "87.50",
  schlusssaldo_am: "2026-02-03",
  berechnet: "80.00",
};

const gesendet = (attrappe: ReturnType<typeof bildeApiNach>, methode: string) =>
  anfragen(attrappe).filter((a) => a.method === methode);

describe("Konten", () => {
  it("sagt ohne Konto, was zuerst zu tun ist", async () => {
    bildeApiNach({ [LISTE]: [] });
    const { container } = render(<Konten />);
    expect(await screen.findByText(/^Noch kein Konto. Lege zuerst eines an/)).toBeTruthy();
    expect(await barrieren(container)).toEqual([]);
  });

  it("zeigt Stand und Hinweise und lässt fremde Konten in Ruhe", async () => {
    bildeApiNach({ [LISTE]: [GIRO, FREMD] });
    const { container } = render(<Konten />);
    const eigen = (await screen.findByText("Alltag")).closest("li")!;
    expect(eigen.textContent).toContain("−12,50\u00a0€");
    expect(eigen.textContent).toContain("Girokonto · Musterbank · DE02 1203 0000 0000 2020 51");
    expect(within(eigen).getByText("1 Umsatz vielleicht doppelt")).toBeTruthy();
    const fremd = screen.getByText("Urlaub").closest("li")!;
    expect(within(fremd).getByText("Von einer anderen Person")).toBeTruthy();
    expect(within(fremd).queryByRole("button", { name: /Konto ändern/ })).toBeNull();
    expect(await barrieren(container)).toEqual([]);
  });

  it("legt ein Konto mit negativem Anfangsbestand an, nicht sichtbar für andere", async () => {
    const attrappe = bildeApiNach({ [LISTE]: [] });
    render(<Konten />);
    fireEvent.click(await screen.findByRole("button", { name: "Konto anlegen" }));
    fireEvent.change(screen.getByLabelText("Name"), {
      target: { value: "Karte" },
    });
    fireEvent.change(screen.getByLabelText("Anfangsbestand in Euro"), {
      target: { value: "−1.080,5" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Speichern" }));
    await waitFor(() => expect(gesendet(attrappe, "POST")).toHaveLength(1));
    const koerper = JSON.parse(await gesendet(attrappe, "POST")[0]!.clone().text()) as object;
    expect(koerper).toMatchObject({
      art: "giro",
      name: "Karte",
      bank: null,
      anfangsbestand: "-1080.5",
      sichtbar: false,
      geschlossen_am: null,
    });
  });
});

describe("Kontoauszug", () => {
  it("vergleicht den Schlusssaldo und nimmt einen Import erst nach Rückfrage zurück", async () => {
    const attrappe = bildeApiNach({
      [LISTE]: [GIRO],
      [IMPORTE]: [IMPORT],
      "/api/import/csv-profile": [],
      [`/api/konten/importe/${IMPORT.id}/storno`]: () => new Response(null, { status: 204 }),
    });
    const { container } = render(<Kontoauszug kontoId={GIRO.id} />);
    expect(await screen.findByText(/Berechnet sind 80,00/)).toBeTruthy();
    expect(await barrieren(container)).toEqual([]);
    fireEvent.click(screen.getByRole("button", { name: "Import zurücknehmen" }));
    expect(gesendet(attrappe, "POST")).toHaveLength(0);
    fireEvent.click(screen.getByRole("button", { name: "Ja, zurücknehmen" }));
    await waitFor(() => expect(gesendet(attrappe, "POST")).toHaveLength(1));
  });

  it("bestätigt überlappende Zeilen zusammen und nennt vorher ihre Zahl", async () => {
    const pfad = `/api/konten/importe/${IMPORT.id}/dubletten`;
    const attrappe = bildeApiNach({
      [LISTE]: [GIRO],
      [IMPORTE]: [{ ...IMPORT, moegliche_dubletten: 58, aus_frueherem_import: 57 }],
      "/api/import/csv-profile": [],
      [pfad]: () => new Response(null, { status: 204 }),
    });
    render(<Kontoauszug kontoId={GIRO.id} />);
    fireEvent.click(await screen.findByRole("button", { name: "Alle 57 als doppelt bestätigen" }));
    expect(screen.getByText(/^57 Umsätze stehen schon in einem früheren Auszug/)).toBeTruthy();
    expect(screen.getByText(/^Über einen Umsatz entscheidest du/)).toBeTruthy();
    expect(gesendet(attrappe, "POST")).toHaveLength(0);
    fireEvent.click(screen.getByRole("button", { name: "Ja, doppelt" }));
    await waitFor(() => expect(gesendet(attrappe, "POST")).toHaveLength(1));
    expect(await gesendet(attrappe, "POST")[0]!.json()).toEqual({ anzahl: 57 });
  });

  it("verlangt Datei und Profil und bietet für ein fremdes Konto kein Formular an", async () => {
    bildeApiNach({
      [LISTE]: [GIRO, FREMD],
      [IMPORTE]: [],
      [`${LISTE}/${FREMD.id}/importe`]: [],
      "/api/import/csv-profile": [],
    });
    render(<Kontoauszug kontoId={GIRO.id} />);
    fireEvent.click(await screen.findByRole("button", { name: "Einlesen" }));
    expect(await screen.findByText("Wähle eine Datei.")).toBeTruthy();
    cleanup();
    render(<Kontoauszug kontoId={FREMD.id} />);
    expect(await screen.findByText(/oder es gehört dir nicht/)).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Einlesen" })).toBeNull();
  });
});
