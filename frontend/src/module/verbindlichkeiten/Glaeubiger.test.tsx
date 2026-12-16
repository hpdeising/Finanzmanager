// SPDX-License-Identifier: AGPL-3.0-or-later
// Angaben zu einem Gläubiger (Fachkonzept Kap. 4.5, 11.1; E-57, E-62). Alle Angaben sind
// erfunden.
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { anfragen, barrieren, bildeApiNach } from "../../testhilfen";
import { Glaeubiger } from "./Glaeubiger";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const ID = "5d0f4a3e-1c2b-4a9d-8e7f-6a5b4c3d2e1f";
const PFAD = `/api/verbindlichkeiten/glaeubiger/${ID}`;
const DETAIL = {
  id: ID,
  name: "Muster Inkasso GmbH",
  art: "inkasso",
  anschrift: "Postfach 12 34\n12345 Beispielstadt",
  iban: null,
  ansprechpartner: "Frau Beispiel",
  telefon: "0123 4567890",
  email: null,
  notiz: "Schreibt nur per Brief.",
  notiz_nicht_lesbar: false,
  bearbeiten: true,
};

function werte(): (string | null)[] {
  return [...document.querySelectorAll("dd")].map((d) => d.textContent);
}

describe("Glaeubiger", () => {
  it("zeigt die Angaben, eine leere als Strich", async () => {
    bildeApiNach({ [PFAD]: DETAIL, [`POST ${PFAD}/chronik`]: [], [`${PFAD}/dokumente`]: [] });
    render(<Glaeubiger id={ID} />);
    expect(await screen.findByRole("heading", { name: "Muster Inkasso GmbH" })).toBeTruthy();
    expect(screen.getByText("Gläubiger · Inkassounternehmen")).toBeTruthy();
    expect([...document.querySelectorAll("dt")].map((d) => d.textContent)).toEqual([
      "Art",
      "Anschrift",
      "IBAN",
      "Ansprechpartner",
      "Telefon",
      "E-Mail",
      "Notiz",
    ]);
    expect(werte()).toEqual([
      "Inkassounternehmen",
      "Postfach 12 34\n12345 Beispielstadt",
      "–",
      "Frau Beispiel",
      "0123 4567890",
      "–",
      "Schreibt nur per Brief.",
    ]);
    expect(document.querySelectorAll("dd.fm-mehrzeilig")).toHaveLength(7);
    expect(await barrieren(document.body)).toEqual([]);
  });

  it("nennt eine fehlende Art „nicht angegeben“", async () => {
    bildeApiNach({ [PFAD]: { ...DETAIL, art: null } });
    render(<Glaeubiger id={ID} />);
    expect(await screen.findByText("nicht angegeben")).toBeTruthy();
    expect(screen.getByText("Gläubiger")).toBeTruthy();
  });

  it("zeigt eine Notiz, die sich nicht öffnen lässt, als „nicht lesbar“", async () => {
    bildeApiNach({ [PFAD]: { ...DETAIL, notiz: null, notiz_nicht_lesbar: true } });
    render(<Glaeubiger id={ID} />);
    expect(await screen.findByText("nicht lesbar")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Bearbeiten" }));
    expect(screen.getByText(/Die bisherige Notiz lässt sich nicht öffnen/)).toBeTruthy();
  });

  it("bietet ohne Recht zum Ändern kein Bearbeiten an und sagt warum", async () => {
    bildeApiNach({ [PFAD]: { ...DETAIL, bearbeiten: false } });
    render(<Glaeubiger id={ID} />);
    expect(await screen.findByText(/Ändern kann ihn nur, wer ihn angelegt hat\./)).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Bearbeiten" })).toBeNull();
  });

  it("bearbeitet und speichert alle Angaben", async () => {
    const attrappe = bildeApiNach({
      [PFAD]: DETAIL,
      [`PUT ${PFAD}`]: new Response(null, { status: 204 }),
    });
    render(<Glaeubiger id={ID} />);
    fireEvent.click(await screen.findByRole("button", { name: "Bearbeiten" }));
    const notiz = screen.getByRole("textbox", { name: /^Notiz/ }) as HTMLTextAreaElement;
    expect(notiz.value).toBe("Schreibt nur per Brief.");
    expect(notiz.maxLength).toBe(20000);
    const telefon = screen.getByRole("textbox", { name: /^Telefon/ }) as HTMLInputElement;
    expect(telefon.maxLength).toBe(300);
    expect(telefon.inputMode).toBe("tel");
    expect((screen.getByRole("combobox", { name: /^Art/ }) as HTMLSelectElement).value).toBe(
      "inkasso",
    );
    expect(await barrieren(document.body)).toEqual([]);

    fireEvent.change(screen.getByRole("combobox", { name: /^Art/ }), { target: { value: "" } });
    fireEvent.change(screen.getByRole("textbox", { name: /^E-Mail/ }), {
      target: { value: "post@inkasso.example" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Speichern" }));
    await waitFor(() =>
      expect(anfragen(attrappe).filter((a) => a.method === "PUT")).toHaveLength(1),
    );
    const put = anfragen(attrappe).find((a) => a.method === "PUT");
    expect(await put?.json()).toEqual({
      name: "Muster Inkasso GmbH",
      art: null,
      anschrift: "Postfach 12 34\n12345 Beispielstadt",
      iban: "",
      ansprechpartner: "Frau Beispiel",
      telefon: "0123 4567890",
      email: "post@inkasso.example",
      notiz: "Schreibt nur per Brief.",
    });
    // Nach dem Speichern ist das Formular der Angaben fort; „Speichern“ gibt es dann nur noch
    // für Wiedervorlagen und Schriftverkehr am Gläubiger.
    await waitFor(() => expect(screen.queryByRole("textbox", { name: /^E-Mail/ })).toBeNull());
  });

  it("Abbrechen verwirft den Entwurf", async () => {
    const attrappe = bildeApiNach({ [PFAD]: DETAIL });
    render(<Glaeubiger id={ID} />);
    fireEvent.click(await screen.findByRole("button", { name: "Bearbeiten" }));
    fireEvent.change(screen.getByRole("textbox", { name: /^Notiz/ }), {
      target: { value: "verworfen" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Abbrechen" }));
    expect(await screen.findByText("Schreibt nur per Brief.")).toBeTruthy();
    expect(anfragen(attrappe).filter((a) => a.method === "PUT")).toHaveLength(0);
  });

  it("meldet einen unbekannten Gläubiger", async () => {
    bildeApiNach({
      [PFAD]: new Response(JSON.stringify({ detail: "Nicht gefunden." }), {
        status: 404,
        headers: { "Content-Type": "application/json" },
      }),
    });
    render(<Glaeubiger id={ID} />);
    expect(await screen.findByText("Nicht gefunden.")).toBeTruthy();
  });
});
