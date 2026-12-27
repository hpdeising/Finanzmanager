// SPDX-License-Identifier: AGPL-3.0-or-later
// Bisher eingelesene Auszüge eines Kontos (Fachkonzept Kap. 8, E-68, E-76, E-78). Alle Werte sind
// erfunden.
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { anfragen, barrieren, bildeApiNach } from "../../testhilfen";
import { Importliste } from "./Importliste";
import { GIRO } from "./testkonten";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const IMPORTE = `/api/konten/bankkonten/${GIRO.id}/importe`;
const IMPORT = {
  id: "55555555-5555-4555-8555-555555555555",
  format: "camt053",
  weitere_konten: 0,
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

const zeige = () => render(<Importliste konto={GIRO} geaendert={() => {}} />);

const gesendet = (attrappe: ReturnType<typeof bildeApiNach>, methode: string) =>
  anfragen(attrappe).filter((a) => a.method === methode);

describe("Importliste", () => {
  it("übernimmt den Stand eines früheren Imports erst nach Rückfrage", async () => {
    const pfad = `/api/konten/importe/${IMPORT.id}/stand`;
    const attrappe = bildeApiNach({
      [IMPORTE]: [IMPORT],
      [pfad]: () => new Response(null, { status: 204 }),
    });
    zeige();
    fireEvent.click(await screen.findByRole("button", { name: "Stand aus der Datei übernehmen" }));
    expect(screen.getByText(/^Der Kontostand vom 03.02.2026 ist dann 87,50/)).toBeTruthy();
    expect(gesendet(attrappe, "POST")).toHaveLength(0);
    fireEvent.click(screen.getByRole("button", { name: "Ja, übernehmen" }));
    await waitFor(() => expect(gesendet(attrappe, "POST")).toHaveLength(1));
  });

  it("vergleicht den Schlusssaldo und nimmt einen Import erst nach Rückfrage zurück", async () => {
    const attrappe = bildeApiNach({
      [IMPORTE]: [IMPORT],
      [`/api/konten/importe/${IMPORT.id}/storno`]: () => new Response(null, { status: 204 }),
    });
    const { container } = zeige();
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
      [IMPORTE]: [{ ...IMPORT, moegliche_dubletten: 58, aus_frueherem_import: 57 }],
      [pfad]: () => new Response(null, { status: 204 }),
    });
    zeige();
    fireEvent.click(await screen.findByRole("button", { name: "Alle 57 als doppelt bestätigen" }));
    expect(screen.getByText(/^57 Umsätze stehen schon in einem früheren Auszug/)).toBeTruthy();
    expect(screen.getByText(/^Über einen Umsatz entscheidest du/)).toBeTruthy();
    expect(gesendet(attrappe, "POST")).toHaveLength(0);
    fireEvent.click(screen.getByRole("button", { name: "Ja, doppelt" }));
    await waitFor(() => expect(gesendet(attrappe, "POST")).toHaveLength(1));
    expect(await gesendet(attrappe, "POST")[0]!.json()).toEqual({ anzahl: 57 });
  });

  it("nennt die weiteren Konten derselben Datei, bevor alles zurückgenommen wird", async () => {
    bildeApiNach({ [IMPORTE]: [{ ...IMPORT, weitere_konten: 2 }] });
    zeige();
    expect(await screen.findByText(/Datei mit 2 weiteren Konten/)).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Import zurücknehmen" }));
    expect(screen.getByText(/auch die in 2 weiteren Konten/)).toBeTruthy();
  });
});
