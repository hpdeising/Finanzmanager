// SPDX-License-Identifier: AGPL-3.0-or-later
// Kategorien, Regeln und Monatsübersicht (Fachkonzept E-68). Alle Werte sind erfunden.
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { heute } from "../../kern/datum";
import { anfragen, barrieren, bildeApiNach } from "../../testhilfen";
import { Kategorien } from "./Kategorien";
import { Monat, verschoben } from "./Monat";
import { MIETE, STROM } from "./testkonten";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const LEER = () => new Response(null, { status: 204 });
const REGEL = {
  id: "77777777-7777-4777-8777-777777777771",
  kategorie_id: STROM.id,
  suchtext: "Stadtwerke",
  nicht_lesbar: false,
  sucht_in: "beides",
  reihenfolge: 1,
  treffer: 2,
};
const ZWEITE = {
  ...REGEL,
  id: "77777777-7777-4777-8777-777777777772",
  suchtext: "Miete",
  kategorie_id: MIETE.id,
  sucht_in: "zweck",
  treffer: 0,
};

async function koerper(attrappe: ReturnType<typeof bildeApiNach>, methode: string, pfad: string) {
  const treffer = anfragen(attrappe).filter(
    (a) => a.method === methode && new URL(a.url).pathname === pfad,
  );
  return Promise.all(treffer.map(async (a) => JSON.parse(await a.clone().text()) as unknown));
}

describe("Kategorien", () => {
  it("zeigt Regeln mit Treffern, wendet sie an und ordnet sie", async () => {
    const attrappe = bildeApiNach({
      "/api/konten/kategorien": [STROM, MIETE],
      "/api/konten/regeln": [REGEL, ZWEITE],
      "/api/konten/regeln/anwendung": { zugeordnet: 2 },
      "/api/konten/regeln/reihenfolge": LEER,
    });
    const { container } = render(<Kategorien />);
    const zeile = (await screen.findByText(/enthält „Stadtwerke“/)).closest("li")!;
    expect(await barrieren(container)).toEqual([]);
    fireEvent.click(within(zeile).getByRole("button", { name: "Auf 2 Umsätze anwenden" }));
    expect(await screen.findByText("2 Umsätze haben jetzt eine Kategorie.")).toBeTruthy();
    expect(await koerper(attrappe, "POST", "/api/konten/regeln/anwendung")).toEqual([
      { regel_id: REGEL.id },
    ]);
    fireEvent.click(within(zeile).getByRole("button", { name: "Nach unten" }));
    await waitFor(async () =>
      expect(await koerper(attrappe, "PUT", "/api/konten/regeln/reihenfolge")).toEqual([
        { regel_ids: [ZWEITE.id, REGEL.id] },
      ]),
    );
  });

  it("bietet Löschen nur für unbenutzte Kategorien an und fragt nach", async () => {
    const pfad = `/api/konten/kategorien/${STROM.id}`;
    const attrappe = bildeApiNach({
      "/api/konten/kategorien": [STROM, MIETE],
      "/api/konten/regeln": [],
      [pfad]: LEER,
    });
    render(<Kategorien />);
    const benutzt = (await screen.findByText("Wohnen")).closest("li")!;
    fireEvent.click(within(benutzt).getByRole("button", { name: "Ändern" }));
    expect(screen.getByText(/steht an Umsätzen und lässt sich deshalb nicht löschen/)).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: /Schließen/ }));
    const frei = screen.getByText("Strom").closest("li")!;
    fireEvent.click(within(frei).getByRole("button", { name: "Ändern" }));
    fireEvent.click(screen.getByRole("button", { name: "Kategorie löschen" }));
    expect(anfragen(attrappe).some((a) => a.method === "DELETE")).toBe(false);
    fireEvent.click(screen.getByRole("button", { name: "Ja, löschen" }));
    await waitFor(() =>
      expect(anfragen(attrappe).some((a) => a.method === "DELETE" && a.url.endsWith(pfad))).toBe(
        true,
      ),
    );
  });
});

describe("Monat", () => {
  const IN_EURO = { umgerechnet: false, ohne_kurs: [], vormonat_unvollstaendig: false };
  const UEBERSICHT = {
    monat: verschoben(heute(), 0),
    zeilen: [
      {
        kategorie_id: STROM.id,
        name: "Strom",
        richtung: "ausgabe",
        betrag: "80.00",
        vormonat: "75.00",
        ...IN_EURO,
        budget: { betrag: "70.00", rest: "-10.00", gilt_ab: "2026-01-01" },
      },
      {
        kategorie_id: null,
        name: null,
        richtung: "ausgabe",
        betrag: "5.00",
        vormonat: "0.00",
        ...IN_EURO,
        budget: null,
      },
    ],
    einnahmen: "0.00",
    ausgaben: "85.00",
    einnahmen_vormonat: "0.00",
    ausgaben_vormonat: "75.00",
    umgerechnet: false,
    unvollstaendig: false,
    vormonat_unvollstaendig: false,
    verknuepft: [
      {
        quelle: "verbindlichkeiten.akte",
        name: "Zahlungen auf Akten",
        richtung: "ausgabe",
        betrag: "50.00",
        vormonat: "25.00",
      },
    ],
  };

  it("stellt Kategorien dem Vormonat gegenüber und Zahlungen auf Akten daneben", async () => {
    const pfad = `/api/konten/kategorien/${STROM.id}/budget`;
    const attrappe = bildeApiNach({ "/api/konten/monat": UEBERSICHT, [pfad]: LEER });
    const { container } = render(<Monat />);
    const ausgaben = await screen.findByRole("table", { name: /^Ausgaben je Kategorie/ });
    const zeilen = within(ausgaben)
      .getAllByRole("row")
      .slice(1)
      .map((z) => z.textContent?.replaceAll("\u00a0", " "));
    expect(zeilen).toEqual([
      "Strom80,00 €75,00 €70,00 €−10,00 €Ändern",
      "Ohne Kategorie5,00 €0,00 €––",
      "Zusammen85,00 €75,00 €",
    ]);
    const andere = screen.getByRole("table", { name: "Umsätze aus anderen Bereichen" });
    expect(within(andere).getByText("Zahlungen auf Akten, Ausgang")).toBeTruthy();
    expect(await barrieren(container)).toEqual([]);

    fireEvent.click(within(ausgaben).getByRole("button", { name: "Ändern" }));
    fireEvent.change(screen.getByLabelText("Budget je Monat in Euro"), { target: { value: "90" } });
    fireEvent.click(screen.getByRole("button", { name: "Speichern" }));
    await waitFor(async () =>
      expect(await koerper(attrappe, "PUT", pfad)).toEqual([
        { ab_monat: UEBERSICHT.monat, monatsbetrag: "90" },
      ]),
    );
  });

  it("blättert zurück, aber nicht in die Zukunft", async () => {
    const attrappe = bildeApiNach({
      "/api/konten/monat": { ...UEBERSICHT, zeilen: [], verknuepft: [] },
    });
    render(<Monat />);
    expect(await screen.findByText(/^Keine Umsätze in diesem Monat/)).toBeTruthy();
    const spaeter = screen.getByRole<HTMLButtonElement>("button", { name: "Später" });
    expect(spaeter.disabled).toBe(true);
    fireEvent.click(screen.getByRole("button", { name: "Früher" }));
    await waitFor(() =>
      expect(
        anfragen(attrappe).some((a) => a.url.endsWith(`stichtag=${verschoben(heute(), -1)}`)),
      ).toBe(true),
    );
  });

  it("rechnet Monate über das Jahr hinweg", () => {
    expect(verschoben("2026-01-31", -1)).toBe("2025-12-01");
    expect(verschoben("2026-12-31", 1)).toBe("2027-01-01");
  });
});
