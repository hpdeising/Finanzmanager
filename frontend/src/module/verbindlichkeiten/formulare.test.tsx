// SPDX-License-Identifier: AGPL-3.0-or-later
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { anfragen, barrieren, bildeApiNach } from "../../testhilfen";
import { EreignisFormular } from "./formulare";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const AKTE = "0b6c1e9e-8a8f-4c55-9a55-1f0d6f3c2b11";
const PFAD = `/api/verbindlichkeiten/akten/${AKTE}/ereignisse`;

describe("EreignisFormular", () => {
  it("fragt die Rate nur beim vereinbarten Ratenplan ab und sendet sie als Text", async () => {
    const attrappe = bildeApiNach({ [`POST ${PFAD}`]: { id: "e1" } });
    const fertig = vi.fn();
    render(<EreignisFormular akteId={AKTE} fertig={fertig} />);
    expect(screen.queryByLabelText(/Rate in Euro/)).toBeNull();
    fireEvent.change(screen.getByRole("combobox", { name: "Ereignis" }), {
      target: { value: "ratenplan_vereinbart" },
    });
    fireEvent.change(screen.getByLabelText(/Datum/), { target: { value: "2025-01-02" } });
    fireEvent.change(screen.getByLabelText(/Rate in Euro/), { target: { value: "50,00" } });
    fireEvent.click(screen.getByRole("button", { name: "Ereignis erfassen" }));
    await waitFor(() => expect(fertig).toHaveBeenCalled());
    const post = anfragen(attrappe).find((a) => a.method === "POST");
    expect(JSON.parse(await post!.text())).toEqual({
      typ: "ratenplan_vereinbart",
      datum: "2025-01-02",
      rate: "50.00",
    });
  });

  it("lehnt eine ungültige Rate ab, ohne zu senden", async () => {
    const attrappe = bildeApiNach({ [`POST ${PFAD}`]: { id: "e1" } });
    render(<EreignisFormular akteId={AKTE} fertig={() => {}} />);
    fireEvent.change(screen.getByRole("combobox", { name: "Ereignis" }), {
      target: { value: "ratenplan_vereinbart" },
    });
    fireEvent.change(screen.getByLabelText(/Rate in Euro/), { target: { value: "fünfzig" } });
    fireEvent.click(screen.getByRole("button", { name: "Ereignis erfassen" }));
    expect(await screen.findByText(/Die Rate ist ungültig/)).toBeTruthy();
    expect(anfragen(attrappe).some((a) => a.method === "POST")).toBe(false);
  });

  it("sendet bei anderen Ereignissen keine Rate", async () => {
    const attrappe = bildeApiNach({ [`POST ${PFAD}`]: { id: "e1" } });
    const fertig = vi.fn();
    render(<EreignisFormular akteId={AKTE} fertig={fertig} />);
    fireEvent.click(screen.getByRole("button", { name: "Ereignis erfassen" }));
    await waitFor(() => expect(fertig).toHaveBeenCalled());
    const post = anfragen(attrappe).find((a) => a.method === "POST");
    expect(JSON.parse(await post!.text())).toEqual({ typ: "zustellung_mahnbescheid", datum: null });
  });

  it("fragt bei der Eintragungsanordnung Bekanntgabe, DR-Aktenzeichen und Gerichtsvollzieher ab", async () => {
    const attrappe = bildeApiNach({ [`POST ${PFAD}`]: { id: "e1" } });
    const fertig = vi.fn();
    render(<EreignisFormular akteId={AKTE} fertig={fertig} />);
    expect(screen.queryByLabelText(/DR-Aktenzeichen/)).toBeNull();
    fireEvent.change(screen.getByRole("combobox", { name: "Ereignis" }), {
      target: { value: "eintragungsanordnung" },
    });
    fireEvent.change(screen.getByLabelText(/Datum/), { target: { value: "2025-03-01" } });
    fireEvent.change(screen.getByLabelText(/Tag der Bekanntgabe/), {
      target: { value: "2025-03-04" },
    });
    fireEvent.change(screen.getByLabelText(/DR-Aktenzeichen/), {
      target: { value: " DR II 123/26 " },
    });
    fireEvent.click(screen.getByRole("button", { name: "Ereignis erfassen" }));
    await waitFor(() => expect(fertig).toHaveBeenCalled());
    const post = anfragen(attrappe).find((a) => a.method === "POST");
    expect(JSON.parse(await post!.text())).toEqual({
      typ: "eintragungsanordnung",
      datum: "2025-03-01",
      bekanntgabe_am: "2025-03-04",
      dr_aktenzeichen: "DR II 123/26",
    });
  });

  it("sendet die Angaben zur Eintragungsanordnung nicht bei einem anderen Ereignis", async () => {
    const attrappe = bildeApiNach({ [`POST ${PFAD}`]: { id: "e1" } });
    const fertig = vi.fn();
    render(<EreignisFormular akteId={AKTE} fertig={fertig} />);
    const auswahl = screen.getByRole("combobox", { name: "Ereignis" });
    fireEvent.change(auswahl, { target: { value: "eintragungsanordnung" } });
    fireEvent.change(screen.getByLabelText(/Gerichtsvollzieher/), {
      target: { value: "Gerichtsvollzieherin Beispiel" },
    });
    fireEvent.change(auswahl, { target: { value: "anerkenntnis" } });
    fireEvent.click(screen.getByRole("button", { name: "Ereignis erfassen" }));
    await waitFor(() => expect(fertig).toHaveBeenCalled());
    const post = anfragen(attrappe).find((a) => a.method === "POST");
    expect(JSON.parse(await post!.text())).toEqual({ typ: "anerkenntnis", datum: null });
  });

  it("hat bei der Eintragungsanordnung keine automatisch erkennbaren Barrieren", async () => {
    bildeApiNach({});
    const { container } = render(<EreignisFormular akteId={AKTE} fertig={() => {}} />);
    fireEvent.change(screen.getByRole("combobox", { name: "Ereignis" }), {
      target: { value: "eintragungsanordnung" },
    });
    expect(await barrieren(container)).toEqual([]);
  });

  it("hat keine automatisch erkennbaren Barrieren", async () => {
    bildeApiNach({});
    const { container } = render(<EreignisFormular akteId={AKTE} fertig={() => {}} />);
    fireEvent.change(screen.getByRole("combobox", { name: "Ereignis" }), {
      target: { value: "ratenplan_vereinbart" },
    });
    expect(await barrieren(container)).toEqual([]);
  });
});
