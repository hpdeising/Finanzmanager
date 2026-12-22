// SPDX-License-Identifier: AGPL-3.0-or-later
// Datierte Stände der Liquidität (Fachkonzept Kap. 1.2, 4.5, E-61). Alle Werte sind erfunden.
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { anfragen, barrieren, bildeApiNach } from "../../testhilfen";
import { Liquiditaet } from "./Liquiditaet";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const LISTE = "/api/liquiditaet/staende";
const EIGEN = {
  id: "3e8a1c2b-5d4f-4a6e-9b7c-1d2e3f4a5b6c",
  stichtag: "2026-11-30",
  pfaendbares_einkommen: "450.5",
  einmalsumme: "1500.00",
  quote_insolvenzplan: "12.5",
  notiz: "Weihnachtsgeld\nkommt im Dezember",
  notiz_nicht_lesbar: false,
  eigen: true,
  angelegt_am: "2026-12-01T10:00:00Z",
};
const FREMD = {
  ...EIGEN,
  id: "7b6a5c4d-3e2f-4a1b-8c9d-0e1f2a3b4c5d",
  stichtag: "2026-10-31",
  pfaendbares_einkommen: null,
  einmalsumme: null,
  quote_insolvenzplan: null,
  notiz: "Nur eine Notiz",
  eigen: false,
};
const UNLESBAR = {
  ...EIGEN,
  id: "1a2b3c4d-5e6f-4a7b-8c9d-0e1f2a3b4c5e",
  stichtag: "2026-09-30",
  quote_insolvenzplan: null,
  notiz: null,
  notiz_nicht_lesbar: true,
};
const LEER = () => new Response(null, { status: 204 });

async function koerper(attrappe: ReturnType<typeof bildeApiNach>, methode: string, pfad: string) {
  const treffer = anfragen(attrappe).filter(
    (a) => a.method === methode && new URL(a.url).pathname === pfad,
  );
  return Promise.all(treffer.map(async (a) => JSON.parse(await a.clone().text()) as unknown));
}

function zeilen(): string[][] {
  return [...screen.getByRole("table").querySelectorAll("tbody tr")].map((tr) =>
    [...tr.querySelectorAll("td")].slice(0, 5).map((td) => td.textContent ?? ""),
  );
}

function tippe(name: string, wert: string) {
  fireEvent.change(screen.getByLabelText(name, { exact: false }), { target: { value: wert } });
}

describe("Liquiditaet", () => {
  it("zeigt die Stände mit Beträgen, Quote und Notiz", async () => {
    bildeApiNach({ [LISTE]: [EIGEN, FREMD, UNLESBAR] });
    const { container } = render(<Liquiditaet />);
    await screen.findByText("30.11.2026");
    expect(zeilen()).toEqual([
      ["30.11.2026", "450,50\u00a0€", "1.500,00\u00a0€", "12,5 %", EIGEN.notiz],
      ["31.10.2026", "–", "–", "–", "Nur eine Notiz"],
      ["30.09.2026", "450,50\u00a0€", "1.500,00\u00a0€", "–", "nicht lesbar"],
    ]);
    expect(await barrieren(container)).toEqual([]);
  });

  it("bietet Ändern und Löschen nur für eigene Stände an", async () => {
    bildeApiNach({ [LISTE]: [EIGEN, FREMD] });
    render(<Liquiditaet />);
    await screen.findByText("30.11.2026");
    const [eigen, fremd] = [...screen.getByRole("table").querySelectorAll("tbody tr")];
    expect(within(eigen as HTMLElement).getByRole("button", { name: "Ändern" })).toBeTruthy();
    expect(within(fremd as HTMLElement).queryByRole("button")).toBeNull();
    expect(within(fremd as HTMLElement).getByText("Von einer anderen Person angelegt")).toBeTruthy();
  });

  it("sagt, wenn noch kein Stand erfasst ist", async () => {
    bildeApiNach({ [LISTE]: [] });
    render(<Liquiditaet />);
    expect(await screen.findByText("Noch kein Stand erfasst.")).toBeTruthy();
  });

  it("legt einen Stand an und sendet Beträge als Text", async () => {
    const attrappe = bildeApiNach({
      [LISTE]: [],
      [`POST ${LISTE}`]: new Response(JSON.stringify({ id: EIGEN.id }), {
        status: 201,
        headers: { "Content-Type": "application/json" },
      }),
    });
    render(<Liquiditaet />);
    await screen.findByText("Noch kein Stand erfasst.");
    tippe("Stichtag", "2026-11-30");
    tippe("Pfändbares Einkommen je Monat", "1.450,5");
    tippe("Quote eines Insolvenzplans", "12,5");
    tippe("Notiz", "  ");
    fireEvent.click(screen.getByRole("button", { name: "Speichern" }));
    await screen.findByText("Gespeichert.");
    expect(await koerper(attrappe, "POST", LISTE)).toEqual([
      {
        stichtag: "2026-11-30",
        pfaendbares_einkommen: "1450.5",
        einmalsumme: null,
        quote_insolvenzplan: "12.5",
        notiz: null,
      },
    ]);
  });

  it("weist einen ungültigen Betrag zurück, ohne zu senden", async () => {
    const attrappe = bildeApiNach({ [LISTE]: [] });
    render(<Liquiditaet />);
    await screen.findByText("Noch kein Stand erfasst.");
    tippe("Stichtag", "2026-11-30");
    tippe("Verfügbare Einmalsumme", "-5");
    fireEvent.click(screen.getByRole("button", { name: "Speichern" }));
    expect(
      await screen.findByText("Die Einmalsumme ist ungültig, etwa 1.500,00."),
    ).toBeTruthy();
    expect(await koerper(attrappe, "POST", LISTE)).toEqual([]);
  });

  it("zeigt die Meldung des Servers, etwa zu einem belegten Stichtag", async () => {
    bildeApiNach({
      [LISTE]: [EIGEN],
      [`POST ${LISTE}`]: new Response(
        JSON.stringify({ detail: "Für diesen Stichtag gibt es schon einen Stand." }),
        { status: 409, headers: { "Content-Type": "application/json" } },
      ),
    });
    render(<Liquiditaet />);
    await screen.findByText("30.11.2026");
    tippe("Stichtag", "2026-11-30");
    tippe("Notiz", "zweiter Versuch");
    fireEvent.click(screen.getByRole("button", { name: "Speichern" }));
    expect(
      await screen.findByText("Für diesen Stichtag gibt es schon einen Stand."),
    ).toBeTruthy();
  });

  it("ändert einen eigenen Stand mit den bisherigen Werten im Formular", async () => {
    const pfad = `${LISTE}/${EIGEN.id}`;
    const attrappe = bildeApiNach({ [LISTE]: [EIGEN], [`PUT ${pfad}`]: LEER() });
    render(<Liquiditaet />);
    await screen.findByText("30.11.2026");
    fireEvent.click(screen.getByRole("button", { name: "Ändern" }));
    expect(screen.getByRole("heading", { name: "Stand ändern" })).toBeTruthy();
    expect(
      (screen.getByLabelText("Pfändbares Einkommen je Monat", { exact: false }) as HTMLInputElement)
        .value,
    ).toBe("450,5");
    tippe("Verfügbare Einmalsumme", "");
    fireEvent.click(screen.getByRole("button", { name: "Speichern" }));
    await screen.findByText("Gespeichert.");
    expect(await koerper(attrappe, "PUT", pfad)).toEqual([
      {
        stichtag: "2026-11-30",
        pfaendbares_einkommen: "450.5",
        einmalsumme: null,
        quote_insolvenzplan: "12.5",
        notiz: EIGEN.notiz,
      },
    ]);
  });

  it("warnt beim Ändern, wenn die Notiz nicht lesbar ist", async () => {
    bildeApiNach({ [LISTE]: [UNLESBAR] });
    render(<Liquiditaet />);
    await screen.findByText("30.09.2026");
    fireEvent.click(screen.getByRole("button", { name: "Ändern" }));
    expect(screen.getByText(/Die bisherige Notiz lässt sich nicht öffnen/)).toBeTruthy();
  });

  it("löscht erst nach der Rückfrage", async () => {
    const pfad = `${LISTE}/${EIGEN.id}`;
    const attrappe = bildeApiNach({ [LISTE]: [EIGEN], [`DELETE ${pfad}`]: LEER() });
    render(<Liquiditaet />);
    await screen.findByText("30.11.2026");
    fireEvent.click(screen.getByRole("button", { name: "Löschen" }));
    expect(anfragen(attrappe).filter((a) => a.method === "DELETE")).toEqual([]);
    fireEvent.click(screen.getByRole("button", { name: "Endgültig löschen" }));
    await waitFor(() =>
      expect(anfragen(attrappe).filter((a) => a.method === "DELETE")).toHaveLength(1),
    );
  });
});
