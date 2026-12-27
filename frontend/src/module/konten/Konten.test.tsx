// SPDX-License-Identifier: AGPL-3.0-or-later
// Kontenliste und Kontoformular (Fachkonzept Kap. 4.5, 5.8, E-68, E-76). Alle Werte sind erfunden.
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { formatiereDatum, heute } from "../../kern/datum";
import { anfragen, barrieren, bildeApiNach } from "../../testhilfen";
import { Konten } from "./Konten";
import { FREMD, GIRO } from "./testkonten";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const LISTE = "/api/konten/bankkonten";
const KARTE = {
  ...GIRO,
  art: "kreditkarte",
  iban: null,
  bekannter_stand: "-250.00",
};
const gesendet = (attrappe: ReturnType<typeof bildeApiNach>, methode: string) =>
  anfragen(attrappe).filter((a) => a.method === methode);

describe("Konten", () => {
  it("sagt ohne Konto, was zuerst zu tun ist", async () => {
    bildeApiNach({ [LISTE]: [] });
    const { container } = render(<Konten />);
    expect(await screen.findByText(/^Noch kein Konto. Lies einen Kontoauszug ein/)).toBeTruthy();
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

  it("legt ein Konto mit dem Stand von heute an, nicht sichtbar für andere", async () => {
    const attrappe = bildeApiNach({ [LISTE]: [] });
    render(<Konten />);
    fireEvent.click(await screen.findByRole("button", { name: "Konto anlegen" }));
    fireEvent.change(screen.getByLabelText("Name"), {
      target: { value: "Karte" },
    });
    fireEvent.change(screen.getByLabelText("Kontostand in Euro"), {
      target: { value: "−1.080,5" },
    });
    expect(screen.getByLabelText<HTMLInputElement>("Stand vom").value).toBe(heute());
    fireEvent.click(screen.getByRole("button", { name: "Speichern" }));
    await waitFor(() => expect(gesendet(attrappe, "POST")).toHaveLength(1));
    const koerper = JSON.parse(await gesendet(attrappe, "POST")[0]!.clone().text()) as object;
    expect(koerper).toMatchObject({
      art: "giro",
      name: "Karte",
      bank: null,
      bekannter_stand: "-1080.5",
      bekannt_am: heute(),
      sichtbar: false,
      geschlossen_am: null,
    });
  });

  it("nimmt den offenen Betrag einer Kreditkarte ohne Minus", async () => {
    const pfad = `${LISTE}/${KARTE.id}`;
    const attrappe = bildeApiNach({
      [LISTE]: [KARTE],
      [pfad]: () => new Response(null, { status: 204 }),
    });
    render(<Konten />);
    fireEvent.click(await screen.findByRole("button", { name: "Konto ändern: Alltag" }));
    const feld = screen.getByLabelText<HTMLInputElement>("Offener Betrag in Euro");
    expect(feld.value).toBe("250,00");
    fireEvent.change(feld, { target: { value: "310,40" } });
    fireEvent.click(screen.getByRole("button", { name: "Speichern" }));
    await waitFor(() => expect(gesendet(attrappe, "PUT")).toHaveLength(1));
    expect(await gesendet(attrappe, "PUT")[0]!.json()).toMatchObject({
      bekannter_stand: "-310.40",
      bekannt_am: "2025-12-31",
    });
  });

  it("legt ein Konto ohne bekannten Stand an und sagt, was dann gilt", async () => {
    const attrappe = bildeApiNach({
      [LISTE]: [{ ...GIRO, bekannter_stand: null, bekannt_am: null }],
    });
    const { container } = render(<Konten />);
    expect(await screen.findByText("Kontostand nicht angegeben")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Konto anlegen" }));
    fireEvent.change(screen.getByLabelText("Name"), { target: { value: "Neu" } });
    fireEvent.click(screen.getByLabelText("Ich kenne den Stand nicht"));
    expect(screen.queryByLabelText("Kontostand in Euro")).toBeNull();
    expect(screen.getByText(/^Das Konto beginnt mit 0,00 € vor dem ersten Umsatz/)).toBeTruthy();
    expect(await barrieren(container)).toEqual([]);
    fireEvent.click(screen.getByRole("button", { name: "Speichern" }));
    await waitFor(() => expect(gesendet(attrappe, "POST")).toHaveLength(1));
    expect(await gesendet(attrappe, "POST")[0]!.json()).toMatchObject({
      bekannter_stand: null,
      bekannt_am: null,
    });
  });

  it("zeigt einen Tag in der Zukunft als Fehler am Feld und begrenzt den Kalender", async () => {
    bildeApiNach({ [LISTE]: [] });
    const { container } = render(<Konten />);
    fireEvent.click(await screen.findByRole("button", { name: "Konto anlegen" }));
    const feld = screen.getByLabelText<HTMLInputElement>("Stand vom");
    expect(feld.max).toBe(heute());
    expect(feld.getAttribute("aria-invalid")).toBeNull();
    fireEvent.change(feld, { target: { value: "2999-01-01" } });
    const text = `Der Tag darf nicht in der Zukunft liegen. Heute ist der ${formatiereDatum(heute())}.`;
    const fehler = screen.getByText(text).closest("p")!;
    expect(feld.parentElement!.contains(fehler)).toBe(true);
    expect(feld.getAttribute("aria-invalid")).toBe("true");
    expect(feld.getAttribute("aria-describedby")).toContain(fehler.id);
    expect(await barrieren(container)).toEqual([]);
  });
});
