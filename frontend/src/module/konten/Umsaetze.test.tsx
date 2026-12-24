// SPDX-License-Identifier: AGPL-3.0-or-later
// Umsätze mit Suche, Filter, Korrektur, Storno und Dubletten (Fachkonzept Kap. 4.3, E-68).
import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
  within,
} from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { anfragen, barrieren, bildeApiNach } from "../../testhilfen";
import { DOPPELT, EINKAUF, GIRO } from "./testkonten";
import { Umsaetze } from "./Umsaetze";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const SUCHE = "/api/konten/umsaetze/suche";
const liste = (umsaetze: unknown[], anzahl = umsaetze.length) => ({
  umsaetze,
  anzahl,
  je_seite: 50,
  eingaenge: "0.00",
  ausgaenge: "-12.50",
});
const LEER = () => new Response(null, { status: 204 });

async function koerper(
  attrappe: ReturnType<typeof bildeApiNach>,
  pfad: string,
) {
  const treffer = anfragen(attrappe).filter(
    (a) => new URL(a.url).pathname === pfad,
  );
  return Promise.all(
    treffer.map(
      async (a) =>
        JSON.parse(await a.clone().text()) as Record<string, unknown>,
    ),
  );
}

describe("Umsaetze", () => {
  it("verweist ohne Konto auf die Konten", async () => {
    bildeApiNach({ "/api/konten/bankkonten": [], [SUCHE]: liste([]) });
    render(<Umsaetze />);
    const link = await screen.findByRole("link", {
      name: "Lege zuerst ein Konto an.",
    });
    expect(link.getAttribute("href")).toBe("#/konten");
  });

  it("zeigt Umsätze und schickt die Suche im Körper, nie in der Adresse", async () => {
    const attrappe = bildeApiNach({
      "/api/konten/bankkonten": [GIRO],
      [SUCHE]: liste([EINKAUF], 51),
    });
    const { container } = render(<Umsaetze kontoId={GIRO.id} />);
    expect(await screen.findByText("Beispielmarkt")).toBeTruthy();
    expect(screen.getByText(/^51 Umsätze/).textContent).toContain(
      "Ausgänge −12,50\u00a0€",
    );
    expect(await barrieren(container)).toEqual([]);
    fireEvent.click(screen.getByRole("button", { name: "Ältere" }));
    await waitFor(async () =>
      expect((await koerper(attrappe, SUCHE)).at(-1)?.seite).toBe(2),
    );
    fireEvent.change(screen.getByLabelText("Suchen"), {
      target: { value: " Markt " },
    });
    await waitFor(async () =>
      expect((await koerper(attrappe, SUCHE)).at(-1)).toMatchObject({
        suche: "Markt",
        seite: 1,
        konto_id: GIRO.id,
      }),
    );
    expect(anfragen(attrappe).some((a) => a.url.includes("Markt"))).toBe(false);
  });

  it("erfasst eine Ausgabe mit Minus", async () => {
    const pfad = `/api/konten/bankkonten/${GIRO.id}/umsaetze`;
    const attrappe = bildeApiNach({
      "/api/konten/bankkonten": [GIRO],
      [SUCHE]: liste([]),
      [pfad]: { id: EINKAUF.id },
    });
    render(<Umsaetze />);
    fireEvent.click(
      await screen.findByRole("button", { name: "Umsatz erfassen" }),
    );
    const formular = screen.getByRole("form", { name: "Umsatz erfassen" });
    fireEvent.change(within(formular).getByLabelText("Betrag in Euro"), {
      target: { value: "-5" },
    });
    fireEvent.submit(formular);
    expect(
      await within(formular).findByText(/^Der Betrag ist ungültig/),
    ).toBeTruthy();
    fireEvent.change(within(formular).getByLabelText("Betrag in Euro"), {
      target: { value: "7,9" },
    });
    fireEvent.submit(formular);
    await waitFor(async () =>
      expect(await koerper(attrappe, pfad)).toMatchObject([
        { betrag: "-7.9", notiz: null },
      ]),
    );
  });

  it("korrigiert über einen neuen Umsatz und storniert erst nach Rückfrage", async () => {
    const pfad = `/api/konten/umsaetze/${EINKAUF.id}`;
    const attrappe = bildeApiNach({
      "/api/konten/bankkonten": [GIRO],
      [SUCHE]: liste([EINKAUF]),
      [`${pfad}/korrektur`]: { id: DOPPELT.id },
      [`${pfad}/storno`]: LEER,
    });
    render(<Umsaetze />);
    fireEvent.click(await screen.findByRole("button", { name: /Ansehen/ }));
    fireEvent.click(screen.getByRole("button", { name: "Stornieren" }));
    expect(screen.getByText(/bleibt als storniert erhalten/)).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Nein, zurück" }));
    expect(anfragen(attrappe).some((a) => a.url.endsWith("/storno"))).toBe(
      false,
    );
    fireEvent.click(screen.getByRole("button", { name: "Korrigieren" }));
    const formular = screen.getByRole("form", { name: "Umsatz korrigieren" });
    expect(
      within(formular).getByLabelText<HTMLInputElement>("Betrag in Euro").value,
    ).toBe("12,50");
    fireEvent.submit(formular);
    await waitFor(async () =>
      expect(await koerper(attrappe, `${pfad}/korrektur`)).toMatchObject([
        { betrag: "-12.50", gegenueber: "Beispielmarkt" },
      ]),
    );
  });

  it("lässt über eine mögliche Dublette entscheiden", async () => {
    const pfad = `/api/konten/umsaetze/${DOPPELT.id}/dublette`;
    const attrappe = bildeApiNach({
      "/api/konten/bankkonten": [GIRO],
      [SUCHE]: liste([DOPPELT]),
      [pfad]: LEER,
    });
    render(<Umsaetze />);
    fireEvent.click(
      await screen.findByRole("button", { name: "Doppelt, zählt nicht" }),
    );
    await waitFor(async () =>
      expect(await koerper(attrappe, pfad)).toEqual([{ ist_dublette: true }]),
    );
  });
});
