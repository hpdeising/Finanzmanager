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
const VERTRETER = "/api/verbindlichkeiten/vertreter";
const INKASSO = {
  id: "3e4f5a6b-7c8d-4e9f-a0b1-c2d3e4f5a6b7",
  name: "Beispiel Forderungsdienst",
  art: "inkasso",
};
const NEU = "9f8e7d6c-5b4a-4392-8170-6f5e4d3c2b1a";
const BESTANDTEILE = [
  {
    kennung: "hauptforderung",
    art: "hauptforderung" as const,
    betrag: "1000.00",
    entstanden_am: null,
    faellig_am: null,
    kenntnis_am: null,
    zinsregeln: [],
  },
  {
    kennung: "kosten_vorgerichtlich",
    art: "kosten_vorgerichtlich" as const,
    betrag: "80.00",
    entstanden_am: null,
    faellig_am: null,
    kenntnis_am: null,
    zinsregeln: [],
  },
];

function waehleWechsel(datum = "2025-04-01") {
  fireEvent.change(screen.getByRole("combobox", { name: "Ereignis" }), {
    target: { value: "vertreterwechsel" },
  });
  fireEvent.change(screen.getByLabelText("Datum"), { target: { value: datum } });
}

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

  it("bietet Zahlung, Schriftverkehr und das irrtümliche Schließen nicht an", () => {
    bildeApiNach({});
    render(<EreignisFormular akteId={AKTE} fertig={() => {}} />);
    const typen = [...document.querySelectorAll("#e-typ option")].map((o) => o.textContent);
    expect(typen).toContain("Anerkenntnis");
    expect(typen).not.toContain("Zahlung");
    expect(typen).not.toContain("Schriftverkehr");
    expect(typen).not.toContain("Als irrtümlich angelegt geschlossen");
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

  it("fragt beim Bestreiten den Umfang ab, den Betrag nur bei „teilweise“ (E-57)", async () => {
    const attrappe = bildeApiNach({ [`POST ${PFAD}`]: { id: "e1" } });
    const fertig = vi.fn();
    render(<EreignisFormular akteId={AKTE} fertig={fertig} />);
    expect(screen.queryByLabelText("Umfang")).toBeNull();
    fireEvent.change(screen.getByRole("combobox", { name: "Ereignis" }), {
      target: { value: "forderung_bestritten" },
    });
    // Ohne Datum und Umfang bliebe das Bestreiten ohne Wirkung; beides ist Pflicht.
    expect((screen.getByLabelText("Datum") as HTMLInputElement).required).toBe(true);
    const umfang = screen.getByLabelText("Umfang") as HTMLSelectElement;
    expect(umfang.required).toBe(true);
    expect(umfang.value).toBe("");
    fireEvent.change(umfang, { target: { value: "ganz" } });
    expect(screen.queryByLabelText(/Bestrittener Betrag/)).toBeNull();
    fireEvent.change(umfang, { target: { value: "teilweise" } });
    fireEvent.change(screen.getByLabelText("Datum"), { target: { value: "2025-03-01" } });
    fireEvent.change(screen.getByLabelText(/Bestrittener Betrag/), {
      target: { value: "250,50" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Ereignis erfassen" }));
    await waitFor(() => expect(fertig).toHaveBeenCalled());
    const post = anfragen(attrappe).find((a) => a.method === "POST");
    expect(JSON.parse(await post!.text())).toEqual({
      typ: "forderung_bestritten",
      datum: "2025-03-01",
      umfang: "teilweise",
      bestritten_betrag: "250.50",
    });
  });

  it("sendet beim Bestreiten im Ganzen keinen Betrag", async () => {
    const attrappe = bildeApiNach({ [`POST ${PFAD}`]: { id: "e1" } });
    const fertig = vi.fn();
    render(<EreignisFormular akteId={AKTE} fertig={fertig} />);
    fireEvent.change(screen.getByRole("combobox", { name: "Ereignis" }), {
      target: { value: "forderung_bestritten" },
    });
    fireEvent.change(screen.getByLabelText("Umfang"), { target: { value: "teilweise" } });
    fireEvent.change(screen.getByLabelText(/Bestrittener Betrag/), { target: { value: "10" } });
    fireEvent.change(screen.getByLabelText("Umfang"), { target: { value: "ganz" } });
    fireEvent.change(screen.getByLabelText("Datum"), { target: { value: "2025-03-01" } });
    fireEvent.click(screen.getByRole("button", { name: "Ereignis erfassen" }));
    await waitFor(() => expect(fertig).toHaveBeenCalled());
    const post = anfragen(attrappe).find((a) => a.method === "POST");
    expect(JSON.parse(await post!.text())).toEqual({
      typ: "forderung_bestritten",
      datum: "2025-03-01",
      umfang: "ganz",
    });
  });

  it("lehnt einen ungültigen bestrittenen Betrag ab, ohne zu senden", async () => {
    const attrappe = bildeApiNach({});
    render(<EreignisFormular akteId={AKTE} fertig={() => {}} />);
    fireEvent.change(screen.getByRole("combobox", { name: "Ereignis" }), {
      target: { value: "forderung_bestritten" },
    });
    fireEvent.change(screen.getByLabelText("Umfang"), { target: { value: "teilweise" } });
    fireEvent.change(screen.getByLabelText("Datum"), { target: { value: "2025-03-01" } });
    fireEvent.change(screen.getByLabelText(/Bestrittener Betrag/), { target: { value: "viel" } });
    fireEvent.click(screen.getByRole("button", { name: "Ereignis erfassen" }));
    expect(
      await screen.findByText("Der bestrittene Betrag ist ungültig, etwa 250,00."),
    ).toBeTruthy();
    expect(anfragen(attrappe).some((a) => a.method === "POST")).toBe(false);
  });

  it.each(["akte_ruht", "akte_wieder_aufgenommen"])(
    "verlangt bei „%s“ ein Datum und sendet nur Typ und Datum",
    async (typ) => {
      const attrappe = bildeApiNach({ [`POST ${PFAD}`]: { id: "e1" } });
      const fertig = vi.fn();
      render(<EreignisFormular akteId={AKTE} fertig={fertig} />);
      fireEvent.change(screen.getByRole("combobox", { name: "Ereignis" }), {
        target: { value: typ },
      });
      const datum = screen.getByLabelText("Datum") as HTMLInputElement;
      expect(datum.required).toBe(true);
      fireEvent.change(datum, { target: { value: "2025-03-01" } });
      fireEvent.click(screen.getByRole("button", { name: "Ereignis erfassen" }));
      await waitFor(() => expect(fertig).toHaveBeenCalled());
      const post = anfragen(attrappe).find((a) => a.method === "POST");
      expect(JSON.parse(await post!.text())).toEqual({ typ, datum: "2025-03-01" });
    },
  );

  it("fragt beim Vergleichsangebot Partei und Betrag ab, gültig bis nur optional (E-58)", async () => {
    const attrappe = bildeApiNach({ [`POST ${PFAD}`]: { id: "e1" } });
    const fertig = vi.fn();
    render(<EreignisFormular akteId={AKTE} fertig={fertig} />);
    expect(screen.queryByLabelText("Angeboten von")).toBeNull();
    fireEvent.change(screen.getByRole("combobox", { name: "Ereignis" }), {
      target: { value: "vergleich_angeboten" },
    });
    expect((screen.getByLabelText("Datum") as HTMLInputElement).required).toBe(true);
    const von = screen.getByLabelText("Angeboten von") as HTMLSelectElement;
    expect(von.required).toBe(true);
    const betrag = screen.getByLabelText("Betrag des Vergleichs in Euro") as HTMLInputElement;
    expect(betrag.required).toBe(true);
    expect((screen.getByLabelText(/Gültig bis/) as HTMLInputElement).required).toBe(false);
    expect(screen.queryByLabelText("Zahlbar bis")).toBeNull();
    expect(screen.queryByLabelText(/Rate in Euro/)).toBeNull();
    fireEvent.change(screen.getByLabelText("Datum"), { target: { value: "2025-03-01" } });
    fireEvent.change(von, { target: { value: "schuldner" } });
    fireEvent.change(betrag, { target: { value: "480,50" } });
    fireEvent.change(screen.getByLabelText(/Gültig bis/), { target: { value: "2025-03-31" } });
    fireEvent.click(screen.getByRole("button", { name: "Ereignis erfassen" }));
    await waitFor(() => expect(fertig).toHaveBeenCalled());
    const post = anfragen(attrappe).find((a) => a.method === "POST");
    expect(JSON.parse(await post!.text())).toEqual({
      typ: "vergleich_angeboten",
      datum: "2025-03-01",
      von: "schuldner",
      betrag: "480.50",
      gueltig_bis: "2025-03-31",
    });
  });

  it("fragt beim vereinbarten Vergleich Betrag, Frist und optional die Rate ab (E-58)", async () => {
    const attrappe = bildeApiNach({ [`POST ${PFAD}`]: { id: "e1" } });
    const fertig = vi.fn();
    render(<EreignisFormular akteId={AKTE} fertig={fertig} />);
    fireEvent.change(screen.getByRole("combobox", { name: "Ereignis" }), {
      target: { value: "vergleich_vereinbart" },
    });
    expect(screen.queryByLabelText("Angeboten von")).toBeNull();
    expect(screen.queryByLabelText(/Gültig bis/)).toBeNull();
    const zahlbarBis = screen.getByLabelText("Zahlbar bis") as HTMLInputElement;
    expect(zahlbarBis.required).toBe(true);
    fireEvent.change(screen.getByLabelText("Datum"), { target: { value: "2025-04-01" } });
    fireEvent.change(screen.getByLabelText("Betrag des Vergleichs in Euro"), {
      target: { value: "550" },
    });
    fireEvent.change(zahlbarBis, { target: { value: "2025-12-31" } });
    fireEvent.change(screen.getByLabelText(/Rate in Euro/), { target: { value: "50" } });
    fireEvent.click(screen.getByRole("button", { name: "Ereignis erfassen" }));
    await waitFor(() => expect(fertig).toHaveBeenCalled());
    const post = anfragen(attrappe).find((a) => a.method === "POST");
    expect(JSON.parse(await post!.text())).toEqual({
      typ: "vergleich_vereinbart",
      datum: "2025-04-01",
      rate: "50",
      betrag: "550",
      zahlbar_bis: "2025-12-31",
    });
  });

  it("lehnt einen ungültigen Betrag des Vergleichs ab, ohne zu senden", async () => {
    const attrappe = bildeApiNach({});
    render(<EreignisFormular akteId={AKTE} fertig={() => {}} />);
    fireEvent.change(screen.getByRole("combobox", { name: "Ereignis" }), {
      target: { value: "vergleich_vereinbart" },
    });
    fireEvent.change(screen.getByLabelText("Datum"), { target: { value: "2025-04-01" } });
    fireEvent.change(screen.getByLabelText("Betrag des Vergleichs in Euro"), {
      target: { value: "viel" },
    });
    fireEvent.change(screen.getByLabelText("Zahlbar bis"), { target: { value: "2025-12-31" } });
    fireEvent.click(screen.getByRole("button", { name: "Ereignis erfassen" }));
    expect(
      await screen.findByText("Der Betrag des Vergleichs ist ungültig, etwa 500,00."),
    ).toBeTruthy();
    expect(anfragen(attrappe).some((a) => a.method === "POST")).toBe(false);
  });

  it("sendet beim gescheiterten Vergleich nur Typ und Datum", async () => {
    const attrappe = bildeApiNach({ [`POST ${PFAD}`]: { id: "e1" } });
    const fertig = vi.fn();
    render(<EreignisFormular akteId={AKTE} fertig={fertig} />);
    fireEvent.change(screen.getByRole("combobox", { name: "Ereignis" }), {
      target: { value: "vergleich_gescheitert" },
    });
    expect(screen.queryByLabelText("Betrag des Vergleichs in Euro")).toBeNull();
    const datum = screen.getByLabelText("Datum") as HTMLInputElement;
    expect(datum.required).toBe(true);
    fireEvent.change(datum, { target: { value: "2025-05-01" } });
    fireEvent.click(screen.getByRole("button", { name: "Ereignis erfassen" }));
    await waitFor(() => expect(fertig).toHaveBeenCalled());
    const post = anfragen(attrappe).find((a) => a.method === "POST");
    expect(JSON.parse(await post!.text())).toEqual({
      typ: "vergleich_gescheitert",
      datum: "2025-05-01",
    });
  });

  it.each(["vergleich_angeboten", "vergleich_vereinbart"])(
    "hat bei „%s“ keine automatisch erkennbaren Barrieren",
    async (typ) => {
      bildeApiNach({});
      const { container } = render(<EreignisFormular akteId={AKTE} fertig={() => {}} />);
      fireEvent.change(screen.getByRole("combobox", { name: "Ereignis" }), {
        target: { value: typ },
      });
      expect(await barrieren(container)).toEqual([]);
    },
  );

  it("sendet beim Erlass des ganzen Rests nur Typ, Datum und Umfang (E-58)", async () => {
    const attrappe = bildeApiNach({ [`POST ${PFAD}`]: { id: "e1" } });
    const fertig = vi.fn();
    render(<EreignisFormular akteId={AKTE} bestandteile={BESTANDTEILE} fertig={fertig} />);
    fireEvent.change(screen.getByRole("combobox", { name: "Ereignis" }), {
      target: { value: "erlass" },
    });
    expect((screen.getByLabelText("Datum") as HTMLInputElement).required).toBe(true);
    const umfang = screen.getByLabelText("Erlassen wird") as HTMLSelectElement;
    expect(umfang.required).toBe(true);
    fireEvent.change(screen.getByLabelText("Datum"), { target: { value: "2025-05-20" } });
    fireEvent.change(umfang, { target: { value: "rest" } });
    expect(screen.queryByLabelText("Erlassener Betrag in Euro")).toBeNull();
    expect(screen.queryByRole("checkbox")).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Ereignis erfassen" }));
    await waitFor(() => expect(fertig).toHaveBeenCalled());
    const post = anfragen(attrappe).find((a) => a.method === "POST");
    expect(JSON.parse(await post!.text())).toEqual({
      typ: "erlass",
      datum: "2025-05-20",
      umfang: "rest",
    });
  });

  it("sendet beim Teilerlass Betrag und gewählte Bestandteile in der Reihenfolge der Akte", async () => {
    const attrappe = bildeApiNach({ [`POST ${PFAD}`]: { id: "e1" } });
    const fertig = vi.fn();
    render(<EreignisFormular akteId={AKTE} bestandteile={BESTANDTEILE} fertig={fertig} />);
    fireEvent.change(screen.getByRole("combobox", { name: "Ereignis" }), {
      target: { value: "erlass" },
    });
    fireEvent.change(screen.getByLabelText("Datum"), { target: { value: "2025-05-20" } });
    fireEvent.change(screen.getByLabelText("Erlassen wird"), { target: { value: "betrag" } });
    const betrag = screen.getByLabelText("Erlassener Betrag in Euro") as HTMLInputElement;
    expect(betrag.required).toBe(true);
    fireEvent.change(betrag, { target: { value: "50,00" } });
    fireEvent.click(screen.getByLabelText("Vorgerichtliche Kosten"));
    fireEvent.click(screen.getByLabelText("Hauptforderung"));
    fireEvent.click(screen.getByRole("button", { name: "Ereignis erfassen" }));
    await waitFor(() => expect(fertig).toHaveBeenCalled());
    const post = anfragen(attrappe).find((a) => a.method === "POST");
    expect(JSON.parse(await post!.text())).toEqual({
      typ: "erlass",
      datum: "2025-05-20",
      umfang: "betrag",
      betrag: "50.00",
      bestandteile: ["hauptforderung", "kosten_vorgerichtlich"],
    });
  });

  it("lehnt einen ungültigen erlassenen Betrag ab, ohne zu senden", async () => {
    const attrappe = bildeApiNach({});
    render(<EreignisFormular akteId={AKTE} fertig={() => {}} />);
    fireEvent.change(screen.getByRole("combobox", { name: "Ereignis" }), {
      target: { value: "erlass" },
    });
    fireEvent.change(screen.getByLabelText("Datum"), { target: { value: "2025-05-20" } });
    fireEvent.change(screen.getByLabelText("Erlassen wird"), { target: { value: "betrag" } });
    fireEvent.change(screen.getByLabelText("Erlassener Betrag in Euro"), {
      target: { value: "alles" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Ereignis erfassen" }));
    expect(await screen.findByText("Der erlassene Betrag ist ungültig, etwa 100,00.")).toBeTruthy();
    expect(anfragen(attrappe).some((a) => a.method === "POST")).toBe(false);
  });

  it("hat beim Teilerlass keine automatisch erkennbaren Barrieren", async () => {
    bildeApiNach({});
    const { container } = render(
      <EreignisFormular akteId={AKTE} bestandteile={BESTANDTEILE} fertig={() => {}} />,
    );
    fireEvent.change(screen.getByRole("combobox", { name: "Ereignis" }), {
      target: { value: "erlass" },
    });
    fireEvent.change(screen.getByLabelText("Erlassen wird"), { target: { value: "betrag" } });
    expect(await barrieren(container)).toEqual([]);
  });

  it("hat beim Bestreiten keine automatisch erkennbaren Barrieren", async () => {
    bildeApiNach({});
    const { container } = render(<EreignisFormular akteId={AKTE} fertig={() => {}} />);
    fireEvent.change(screen.getByRole("combobox", { name: "Ereignis" }), {
      target: { value: "forderung_bestritten" },
    });
    fireEvent.change(screen.getByLabelText("Umfang"), { target: { value: "teilweise" } });
    expect(await barrieren(container)).toEqual([]);
  });

  it("wählt beim Vertreterwechsel einen bestehenden Vertreter", async () => {
    const attrappe = bildeApiNach({ [VERTRETER]: [INKASSO], [`POST ${PFAD}`]: { id: "e1" } });
    const fertig = vi.fn();
    render(<EreignisFormular akteId={AKTE} fertig={fertig} />);
    expect(screen.queryByLabelText("Vertreter")).toBeNull();
    // Die Liste kommt erst mit der Auswahl, damit ein eben angelegter Vertreter darin steht.
    expect(anfragen(attrappe).some((a) => a.url.endsWith(VERTRETER))).toBe(false);
    waehleWechsel();
    expect((screen.getByLabelText("Datum") as HTMLInputElement).required).toBe(true);
    await screen.findByRole("option", { name: "Beispiel Forderungsdienst (Inkassounternehmen)" });
    fireEvent.change(screen.getByLabelText("Vertreter"), { target: { value: INKASSO.id } });
    fireEvent.click(screen.getByRole("button", { name: "Ereignis erfassen" }));
    await waitFor(() => expect(fertig).toHaveBeenCalled());
    const post = anfragen(attrappe).find((a) => a.method === "POST");
    expect(JSON.parse(await post!.text())).toEqual({
      typ: "vertreterwechsel",
      datum: "2025-04-01",
      vertreter_id: INKASSO.id,
    });
  });

  it("trägt ohne gewählten Vertreter das Ende der Vertretung ein", async () => {
    const attrappe = bildeApiNach({ [VERTRETER]: [INKASSO], [`POST ${PFAD}`]: { id: "e1" } });
    const fertig = vi.fn();
    render(<EreignisFormular akteId={AKTE} fertig={fertig} />);
    waehleWechsel();
    expect(
      screen.getByRole("option", { name: "kein Vertreter – der Gläubiger schreibt selbst" }),
    ).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Ereignis erfassen" }));
    await waitFor(() => expect(fertig).toHaveBeenCalled());
    const post = anfragen(attrappe).find((a) => a.method === "POST");
    expect(JSON.parse(await post!.text())).toEqual({
      typ: "vertreterwechsel",
      datum: "2025-04-01",
      vertreter_id: null,
    });
  });

  it("legt einen neuen Vertreter einmal an, auch wenn das Ereignis erst beim zweiten Mal geht", async () => {
    const attrappe = bildeApiNach({
      [VERTRETER]: [],
      [`POST ${VERTRETER}`]: { id: NEU },
      [`POST ${PFAD}`]: new Response(JSON.stringify({ detail: "Gerade nicht." }), {
        status: 409,
        headers: { "Content-Type": "application/json" },
      }),
    });
    const fertig = vi.fn();
    render(<EreignisFormular akteId={AKTE} fertig={fertig} />);
    waehleWechsel();
    fireEvent.change(screen.getByLabelText("Vertreter"), { target: { value: "neu" } });
    fireEvent.change(screen.getByLabelText("Name des Vertreters"), {
      target: { value: "Kanzlei Beispiel" },
    });
    fireEvent.change(screen.getByLabelText("Art des Vertreters"), {
      target: { value: "rechtsanwalt" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Ereignis erfassen" }));
    expect(await screen.findByText("Gerade nicht.")).toBeTruthy();
    const [neu] = anfragen(attrappe).filter(
      (a) => a.method === "POST" && a.url.endsWith(VERTRETER),
    );
    expect(JSON.parse(await neu!.text())).toEqual({
      name: "Kanzlei Beispiel",
      art: "rechtsanwalt",
    });
    const [ereignis] = anfragen(attrappe).filter(
      (a) => a.method === "POST" && a.url.endsWith(PFAD),
    );
    expect(JSON.parse(await ereignis!.text())).toMatchObject({ vertreter_id: NEU });
    // Der neue Vertreter steht danach als gewählt im Formular; nochmals Absenden legt keinen an.
    expect(screen.queryByLabelText("Name des Vertreters")).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Ereignis erfassen" }));
    await waitFor(() =>
      expect(
        anfragen(attrappe).filter((a) => a.method === "POST" && a.url.endsWith(PFAD)),
      ).toHaveLength(2),
    );
    expect(
      anfragen(attrappe).filter((a) => a.method === "POST" && a.url.endsWith(VERTRETER)),
    ).toHaveLength(1);
  });

  it("hat beim Vertreterwechsel mit neuem Vertreter keine automatisch erkennbaren Barrieren", async () => {
    bildeApiNach({ [VERTRETER]: [INKASSO] });
    const { container } = render(<EreignisFormular akteId={AKTE} fertig={() => {}} />);
    waehleWechsel();
    fireEvent.change(screen.getByLabelText("Vertreter"), { target: { value: "neu" } });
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
