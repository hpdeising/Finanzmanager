// SPDX-License-Identifier: AGPL-3.0-or-later
// Angaben zu einem Vertreter (Fachkonzept Kap. 4.5, 11.1; E-59, E-62). Alle Angaben sind
// erfunden.
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { anfragen, barrieren, bildeApiNach } from "../../testhilfen";
import { Vertreter } from "./Vertreter";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const ID = "3e4f5a6b-7c8d-4e9f-a0b1-c2d3e4f5a6b7";
const PFAD = `/api/verbindlichkeiten/vertreter/${ID}`;
const DETAIL = {
  id: ID,
  name: "Beispiel Forderungsdienst",
  art: "inkasso",
  anschrift: "Hauptstraße 9\n11111 Musterhausen",
  ansprechpartner: null,
  telefon: "0123 99887",
  email: null,
  notiz: "Antwortet nur schriftlich.",
  notiz_nicht_lesbar: false,
  bearbeiten: true,
};

describe("Vertreter", () => {
  it("zeigt die Angaben ohne IBAN, eine leere als Strich", async () => {
    bildeApiNach({ [PFAD]: DETAIL });
    render(<Vertreter id={ID} />);
    expect(await screen.findByRole("heading", { name: "Beispiel Forderungsdienst" })).toBeTruthy();
    expect(screen.getByText("Vertreter · Inkassounternehmen")).toBeTruthy();
    expect([...document.querySelectorAll("dt")].map((d) => d.textContent)).toEqual([
      "Art",
      "Anschrift",
      "Ansprechpartner",
      "Telefon",
      "E-Mail",
      "Notiz",
    ]);
    expect([...document.querySelectorAll("dd")].map((d) => d.textContent)).toEqual([
      "Inkassounternehmen",
      "Hauptstraße 9\n11111 Musterhausen",
      "–",
      "0123 99887",
      "–",
      "Antwortet nur schriftlich.",
    ]);
    expect(await barrieren(document.body)).toEqual([]);
  });

  it("zeigt eine Notiz, die sich nicht öffnen lässt, als „nicht lesbar“", async () => {
    bildeApiNach({ [PFAD]: { ...DETAIL, notiz: null, notiz_nicht_lesbar: true } });
    render(<Vertreter id={ID} />);
    expect(await screen.findByText("nicht lesbar")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Bearbeiten" }));
    expect(screen.getByText(/Die bisherige Notiz lässt sich nicht öffnen/)).toBeTruthy();
  });

  it("bietet über eine Akte nur das Lesen an und sagt warum", async () => {
    bildeApiNach({ [PFAD]: { ...DETAIL, bearbeiten: false } });
    render(<Vertreter id={ID} />);
    expect(await screen.findByText(/Ändern kann ihn nur, wer ihn angelegt hat\./)).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Bearbeiten" })).toBeNull();
  });

  it("bearbeitet und speichert alle Angaben", async () => {
    const attrappe = bildeApiNach({
      [PFAD]: DETAIL,
      [`PUT ${PFAD}`]: new Response(null, { status: 204 }),
    });
    render(<Vertreter id={ID} />);
    fireEvent.click(await screen.findByRole("button", { name: "Bearbeiten" }));
    expect(screen.queryByRole("textbox", { name: /IBAN/ })).toBeNull();
    expect(await barrieren(document.body)).toEqual([]);
    fireEvent.change(screen.getByRole("combobox", { name: "Art" }), {
      target: { value: "rechtsanwalt" },
    });
    fireEvent.change(screen.getByRole("textbox", { name: /^Ansprechpartner/ }), {
      target: { value: "Herr Beispiel" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Speichern" }));
    await waitFor(() =>
      expect(anfragen(attrappe).filter((a) => a.method === "PUT")).toHaveLength(1),
    );
    const put = anfragen(attrappe).find((a) => a.method === "PUT");
    expect(await put?.json()).toEqual({
      name: "Beispiel Forderungsdienst",
      art: "rechtsanwalt",
      anschrift: "Hauptstraße 9\n11111 Musterhausen",
      ansprechpartner: "Herr Beispiel",
      telefon: "0123 99887",
      email: "",
      notiz: "Antwortet nur schriftlich.",
    });
  });

  it("zeigt den Fehler, wenn der Vertreter unbekannt ist", async () => {
    bildeApiNach({});
    render(<Vertreter id={ID} />);
    expect(await screen.findByText("Nicht gefunden.")).toBeTruthy();
  });
});
