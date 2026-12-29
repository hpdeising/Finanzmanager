// SPDX-License-Identifier: AGPL-3.0-or-later
// Kategorien am Umsatz, Zuordnen und Umbuchen (Fachkonzept E-68, E-72). Alle Werte sind erfunden.
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { anfragen, barrieren, bildeApiNach } from "../../testhilfen";
import { EINKAUF, FREMD, GIRO, MIETE, STROM } from "./testkonten";
import { Umsaetze } from "./Umsaetze";
import { Zuordnungsvorschlaege } from "./Zuordnungsvorschlaege";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const PFAD = `/api/konten/umsaetze/${EINKAUF.id}`;
const LEER = () => new Response(null, { status: 204 });
const liste = (umsatz: unknown) => ({
  umsaetze: [umsatz],
  anzahl: 1,
  eintraege: 1,
  zinsmonate: [],
  je_seite: 50,
  eingaenge: "0.00",
  ausgaenge: "-12.50",
  waehrung: "EUR",
  umgerechnet: false,
  ohne_kurs: [],
});
const ZAHLUNG = {
  quelle: "verbindlichkeiten.akte",
  quelle_name: "Zahlung auf eine Akte",
  ziel: "akte-1",
  bezeichnung: "Muster Inkasso",
  gruende: ["Aktenzeichen im Zweck"],
  empfohlen: true,
  buchung_id: null,
};
const GEGEN = {
  umsatz_id: "88888888-8888-4888-8888-888888888888",
  bankkonto_id: FREMD.id,
  buchungstag: "2026-02-04",
  betrag: "12.50",
  waehrung: "EUR",
  empfohlen: true,
};

function api(umsatz: unknown, weitere: Parameters<typeof bildeApiNach>[0] = {}) {
  return bildeApiNach({
    "/api/konten/bankkonten": [GIRO, FREMD],
    "/api/konten/kategorien": [STROM, MIETE],
    "/api/konten/umsaetze/suche": liste(umsatz),
    ...weitere,
  });
}

async function koerper(attrappe: ReturnType<typeof bildeApiNach>, pfad: string) {
  const treffer = anfragen(attrappe).filter((a) => new URL(a.url).pathname === pfad);
  return Promise.all(treffer.map(async (a) => JSON.parse(await a.clone().text()) as unknown));
}

describe("Kategorie am Umsatz", () => {
  it("übernimmt den Vorschlag einer Regel mit einem Klick", async () => {
    const attrappe = api(
      { ...EINKAUF, vorschlag: { kategorie_id: STROM.id, name: "Strom" } },
      { [`${PFAD}/kategorien`]: LEER },
    );
    render(<Umsaetze />);
    fireEvent.click(await screen.findByRole("button", { name: /^Vorschlag „Strom“ übernehmen/ }));
    await waitFor(async () =>
      expect(await koerper(attrappe, `${PFAD}/kategorien`)).toEqual([
        { teile: [{ kategorie_id: STROM.id, betrag: "-12.50" }] },
      ]),
    );
  });

  it("teilt nur auf, wenn die Teile den Betrag ergeben, und nennt den Rest", async () => {
    const attrappe = api(EINKAUF, { [`${PFAD}/kategorien`]: LEER });
    render(<Umsaetze />);
    fireEvent.click(await screen.findByRole("button", { name: "Beispielmarkt" }));
    fireEvent.click(screen.getByRole("button", { name: "Auf Kategorien aufteilen" }));
    const formular = screen.getByRole("form", { name: "Kategorie" });
    fireEvent.click(within(formular).getByRole("button", { name: "Betrag aufteilen" }));
    const setze = (name: string, value: string) =>
      fireEvent.change(within(formular).getByLabelText(name), { target: { value } });
    setze("Kategorie 1", STROM.id);
    setze("Kategorie 2", MIETE.id);
    setze("Betrag 1 in Euro", "10");
    expect(within(formular).getByText(/^Noch nicht verteilt: 2,50/)).toBeTruthy();
    setze("Betrag 2 in Euro", "3");
    fireEvent.submit(formular);
    expect(await within(formular).findByText(/^Die Teile ergeben nicht/)).toBeTruthy();
    expect(await koerper(attrappe, `${PFAD}/kategorien`)).toEqual([]);
    setze("Betrag 2 in Euro", "2,50");
    fireEvent.submit(formular);
    await waitFor(async () =>
      expect(await koerper(attrappe, `${PFAD}/kategorien`)).toEqual([
        {
          teile: [
            { kategorie_id: STROM.id, betrag: "-10" },
            { kategorie_id: MIETE.id, betrag: "-2.50" },
          ],
        },
      ]),
    );
  });
});

describe("Zuordnen", () => {
  it("bietet Vorschläge und eigene Wahl an und übernimmt erst auf Klick", async () => {
    const attrappe = api(EINKAUF, {
      [`${PFAD}/vorschlaege`]: {
        umbuchungen: [GEGEN],
        zahlungen: [ZAHLUNG],
        ziele: [
          {
            quelle: ZAHLUNG.quelle,
            quelle_name: ZAHLUNG.quelle_name,
            ziele: [{ kennung: "akte-1", bezeichnung: "Muster Inkasso" }],
          },
        ],
      },
      [`${PFAD}/umbuchung`]: LEER,
    });
    const { container } = render(<Umsaetze />);
    fireEvent.click(await screen.findByRole("button", { name: "Beispielmarkt" }));
    fireEvent.click(screen.getByRole("button", { name: "Zuordnen" }));
    expect(
      await screen.findByText("Die Zahlung wird dort erfasst · Aktenzeichen im Zweck"),
    ).toBeTruthy();
    expect(await barrieren(container)).toEqual([]);
    fireEvent.click(screen.getByRole("button", { name: "Als Umbuchung verbinden" }));
    await waitFor(async () =>
      expect(await koerper(attrappe, `${PFAD}/umbuchung`)).toEqual([
        { gegenumsatz_id: GEGEN.umsatz_id },
      ]),
    );
  });

  it("zeigt die Zuordnung und löst sie erst nach Rückfrage", async () => {
    const attrappe = api(
      {
        ...EINKAUF,
        zuordnung: {
          art: "umbuchung",
          verknuepft: [],
          gegenumsatz_id: GEGEN.umsatz_id,
          gegenkonto_id: FREMD.id,
          euro_betrag: null,
          ist_umtausch: false,
          umtausch: null,
        },
      },
      { [`${PFAD}/zuordnung`]: LEER },
    );
    render(<Umsaetze />);
    expect(await screen.findByText("Umbuchung: Urlaub")).toBeTruthy();
    expect(screen.queryByRole("combobox", { name: /^Kategorie: / })).toBeNull();
    expect(screen.queryByRole("checkbox")).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Beispielmarkt" }));
    fireEvent.click(screen.getByRole("button", { name: "Zuordnung lösen" }));
    expect(anfragen(attrappe).some((a) => a.method === "DELETE")).toBe(false);
    fireEvent.click(screen.getByRole("button", { name: "Ja, lösen" }));
    await waitFor(() => expect(anfragen(attrappe).some((a) => a.method === "DELETE")).toBe(true));
  });

  it("verknüpft auf der Vorschlagsseite eine schon erfasste Zahlung", async () => {
    const attrappe = api(EINKAUF, {
      "/api/konten/vorschlaege": [
        {
          umsatz: EINKAUF,
          umbuchungen: [],
          zahlungen: [{ ...ZAHLUNG, buchung_id: GEGEN.umsatz_id }],
        },
      ],
      [`${PFAD}/verknuepfung`]: LEER,
    });
    const { container } = render(<Zuordnungsvorschlaege />);
    expect(await screen.findByRole("heading", { name: "1 Vorschlag" })).toBeTruthy();
    expect(await barrieren(container)).toEqual([]);
    fireEvent.click(screen.getByRole("button", { name: "Verknüpfen" }));
    await waitFor(async () =>
      expect(await koerper(attrappe, `${PFAD}/verknuepfung`)).toEqual([
        {
          quelle: ZAHLUNG.quelle,
          teile: [{ ziel: "akte-1", betrag: "12.50", buchung_id: GEGEN.umsatz_id }],
        },
      ]),
    );
  });

  it("übernimmt mehrere ausgewählte Vorschläge, aber keinen mehrdeutigen", async () => {
    const zweiter = { ...EINKAUF, id: "33333333-3333-4333-8333-333333333334", betrag: "-7.00" };
    const dritter = { ...EINKAUF, id: "33333333-3333-4333-8333-333333333335" };
    const pfad2 = `/api/konten/umsaetze/${zweiter.id}`;
    const attrappe = api(EINKAUF, {
      "/api/konten/vorschlaege": [
        { umsatz: EINKAUF, umbuchungen: [], zahlungen: [ZAHLUNG] },
        { umsatz: zweiter, umbuchungen: [GEGEN], zahlungen: [] },
        { umsatz: dritter, umbuchungen: [GEGEN], zahlungen: [ZAHLUNG] },
      ],
      [`${PFAD}/verknuepfung`]: LEER,
      [`${pfad2}/umbuchung`]: LEER,
    });
    const { container } = render(<Zuordnungsvorschlaege />);
    await screen.findByRole("heading", { name: "3 Vorschläge" });
    expect(screen.getAllByRole("checkbox", { name: /^Auswählen/ })).toHaveLength(2);
    fireEvent.click(screen.getByLabelText("Alle mit genau einem Vorschlag auswählen"));
    expect(await barrieren(container)).toEqual([]);
    expect(anfragen(attrappe).every((a) => a.method === "GET")).toBe(true);
    fireEvent.click(screen.getByRole("button", { name: "2 Vorschläge übernehmen" }));
    await waitFor(async () =>
      expect(await koerper(attrappe, `${pfad2}/umbuchung`)).toEqual([
        { gegenumsatz_id: GEGEN.umsatz_id },
      ]),
    );
    expect(await koerper(attrappe, `${PFAD}/verknuepfung`)).toHaveLength(1);
  });
});
