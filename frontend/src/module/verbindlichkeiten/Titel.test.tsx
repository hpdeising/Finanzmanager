// SPDX-License-Identifier: AGPL-3.0-or-later
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { Schemas } from "../../kern/api/client";
import { anfragen, barrieren, bildeApiNach } from "../../testhilfen";
import { EreignisFormular } from "./formulare";
import { Titel } from "./Titel";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const AKTE = "0b6c1e9e-8a8f-4c55-9a55-1f0d6f3c2b11";
const PFAD = `/api/verbindlichkeiten/akten/${AKTE}/titel`;
const BESCHEID: Schemas["TitelAusgabe"] = {
  id: "6a5b4c3d-2e1f-4a0b-9c8d-7e6f5a4b3c2d",
  art: "vollstreckungsbescheid",
  stelle: "Amtsgericht Beispielstadt",
  land: "BY",
  aktenzeichen: "25-0000001-0-1",
  erlassen_am: "2025-02-03",
  nachweis: "liegt_vor",
};
const BEHAUPTET: Schemas["TitelAusgabe"] = {
  id: "1f2e3d4c-5b6a-4798-8a7b-6c5d4e3f2a1b",
  art: "urteil",
  stelle: "Landgericht Musterstadt",
  land: null,
  aktenzeichen: "3 O 99/24",
  erlassen_am: null,
  nachweis: "behauptet",
};

function akte(titel: Schemas["TitelAusgabe"][], stufe = "eigentuemer") {
  return { id: AKTE, titel, stufe } as unknown as Schemas["AkteDetail"];
}

describe("Titel", () => {
  it("zeigt die Titel mit Nachweis; ein behaupteter ist gekennzeichnet", () => {
    render(<Titel akte={akte([BESCHEID, BEHAUPTET])} fertig={() => {}} />);
    expect(
      screen.getByText("Vollstreckungsbescheid · Amtsgericht Beispielstadt · 25-0000001-0-1"),
    ).toBeTruthy();
    expect(screen.getByText(/erlassen am 03\.02\.2025 · Bayern/)).toBeTruthy();
    expect(screen.getByText("liegt vor")).toBeTruthy();
    expect(screen.getByText("nur behauptet")).toBeTruthy();
    expect(screen.getByText(/Einen behaupteten Titel hast du nicht gesehen/)).toBeTruthy();
  });

  it("ein Titel ohne Stelle und Aktenzeichen zeigt, was fehlt", () => {
    render(
      <Titel
        akte={akte([{ ...BESCHEID, stelle: null, aktenzeichen: null }])}
        fertig={() => {}}
      />,
    );
    expect(
      screen.getByText(
        "Vollstreckungsbescheid · Stelle fehlt · Aktenzeichen fehlt",
      ),
    ).toBeTruthy();
  });

  it("ohne Titel ein Hinweis, ohne behaupteten keiner", () => {
    render(<Titel akte={akte([])} fertig={() => {}} />);
    expect(screen.getByText("Noch kein Titel erfasst.")).toBeTruthy();
    expect(screen.queryByText(/Einen behaupteten Titel/)).toBeNull();
  });

  it("legt einen Titel an; leere optionale Angaben gehen als null hinaus", async () => {
    const attrappe = bildeApiNach({ [`POST ${PFAD}`]: { id: "t1" } });
    const fertig = vi.fn();
    render(<Titel akte={akte([])} fertig={fertig} />);
    fireEvent.change(screen.getByLabelText("Art"), {
      target: { value: "kostenfestsetzungsbeschluss" },
    });
    fireEvent.change(screen.getByLabelText(/^Gericht oder Behörde/), {
      target: { value: "Amtsgericht Beispielstadt" },
    });
    fireEvent.change(screen.getByLabelText(/^Aktenzeichen des Titels/), {
      target: { value: "5 C 1/25" },
    });
    fireEvent.change(screen.getByLabelText("Nachweis"), { target: { value: "behauptet" } });
    fireEvent.click(screen.getByRole("button", { name: "Titel hinzufügen" }));
    await waitFor(() => expect(fertig).toHaveBeenCalled());
    const post = anfragen(attrappe).find((a) => a.method === "POST");
    expect(JSON.parse(await post!.text())).toEqual({
      art: "kostenfestsetzungsbeschluss",
      stelle: "Amtsgericht Beispielstadt",
      land: null,
      aktenzeichen: "5 C 1/25",
      erlassen_am: null,
      nachweis: "behauptet",
    });
  });

  it("ändert einen Titel mit allen Angaben, etwa wenn er nun vorliegt", async () => {
    const attrappe = bildeApiNach({
      [`PUT ${PFAD}/${BEHAUPTET.id}`]: new Response(null, { status: 204 }),
    });
    const fertig = vi.fn();
    render(<Titel akte={akte([BEHAUPTET])} fertig={fertig} />);
    fireEvent.click(screen.getByRole("button", { name: "Titel 3 O 99/24 ändern" }));
    // Während des Änderns gibt es kein zweites Formular zum Anlegen.
    expect(screen.queryByRole("form", { name: "Titel hinzufügen" })).toBeNull();
    fireEvent.change(screen.getByLabelText("Nachweis"), { target: { value: "liegt_vor" } });
    fireEvent.change(screen.getByLabelText(/Land/), { target: { value: "NW" } });
    fireEvent.click(screen.getByRole("button", { name: "Titel speichern" }));
    await waitFor(() => expect(fertig).toHaveBeenCalled());
    const put = anfragen(attrappe).find((a) => a.method === "PUT");
    const { id: _id, ...angaben } = BEHAUPTET;
    expect(JSON.parse(await put!.text())).toEqual({
      ...angaben,
      land: "NW",
      nachweis: "liegt_vor",
    });
  });

  it("nennt den Grund, wenn ein Titel sich nicht löschen lässt", async () => {
    bildeApiNach({
      [`DELETE ${PFAD}/${BESCHEID.id}`]: new Response(
        JSON.stringify({
          detail: "Auf den Titel verweisen noch Ereignisse. Entferne zuerst den Verweis.",
        }),
        { status: 409, headers: { "Content-Type": "application/json" } },
      ),
    });
    render(<Titel akte={akte([BESCHEID])} fertig={() => {}} />);
    fireEvent.click(screen.getByRole("button", { name: "Titel 25-0000001-0-1 löschen" }));
    expect(await screen.findByText(/Auf den Titel verweisen noch Ereignisse/)).toBeTruthy();
  });

  it("mit der Stufe „lesen“ nur ansehen", () => {
    render(<Titel akte={akte([BESCHEID], "lesen")} fertig={() => {}} />);
    expect(screen.queryByRole("form", { name: "Titel hinzufügen" })).toBeNull();
    expect(screen.queryByRole("button", { name: /ändern|löschen/ })).toBeNull();
  });

  it("hat keine automatisch erkennbaren Barrieren", async () => {
    const { container } = render(<Titel akte={akte([BESCHEID, BEHAUPTET])} fertig={() => {}} />);
    expect(await barrieren(container)).toEqual([]);
  });
});

describe("EreignisFormular mit Titeln", () => {
  const EREIGNISSE = `/api/verbindlichkeiten/akten/${AKTE}/ereignisse`;

  it("bietet den Titel nur bei Zustellung, Rechtskraft und Errichtung an", async () => {
    const attrappe = bildeApiNach({ [`POST ${EREIGNISSE}`]: { id: "e1" } });
    const fertig = vi.fn();
    render(<EreignisFormular akteId={AKTE} titel={[BESCHEID]} fertig={fertig} />);
    expect(screen.queryByLabelText(/Titel/)).toBeNull();
    fireEvent.change(screen.getByRole("combobox", { name: "Ereignis" }), {
      target: { value: "zustellung_vollstreckungsbescheid" },
    });
    fireEvent.change(screen.getByLabelText(/Titel/), { target: { value: BESCHEID.id } });
    fireEvent.click(screen.getByRole("button", { name: "Ereignis erfassen" }));
    await waitFor(() => expect(fertig).toHaveBeenCalled());
    const post = anfragen(attrappe).find((a) => a.method === "POST");
    expect(JSON.parse(await post!.text())).toEqual({
      typ: "zustellung_vollstreckungsbescheid",
      datum: null,
      titel_id: BESCHEID.id,
    });
  });

  it("ohne Wahl und bei anderen Ereignissen geht kein Titel hinaus", async () => {
    const attrappe = bildeApiNach({ [`POST ${EREIGNISSE}`]: { id: "e1" } });
    const fertig = vi.fn();
    render(<EreignisFormular akteId={AKTE} titel={[BESCHEID]} fertig={fertig} />);
    fireEvent.change(screen.getByRole("combobox", { name: "Ereignis" }), {
      target: { value: "rechtskraft" },
    });
    fireEvent.change(screen.getByLabelText(/Titel/), { target: { value: BESCHEID.id } });
    fireEvent.change(screen.getByRole("combobox", { name: "Ereignis" }), {
      target: { value: "anerkenntnis" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Ereignis erfassen" }));
    await waitFor(() => expect(fertig).toHaveBeenCalled());
    const post = anfragen(attrappe).find((a) => a.method === "POST");
    expect(JSON.parse(await post!.text())).toEqual({ typ: "anerkenntnis", datum: null });
  });

  it("ohne Titel an der Akte keine Auswahl", () => {
    render(<EreignisFormular akteId={AKTE} fertig={() => {}} />);
    fireEvent.change(screen.getByRole("combobox", { name: "Ereignis" }), {
      target: { value: "rechtskraft" },
    });
    expect(screen.queryByLabelText(/Titel/)).toBeNull();
  });
});
