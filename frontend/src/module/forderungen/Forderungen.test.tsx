// SPDX-License-Identifier: AGPL-3.0-or-later
// Liste und Anlegen eigener Forderungen, Schuldner (Fachkonzept E-70). Alle Werte sind erfunden.
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { anfragen, barrieren, bildeApiNach } from "../../testhilfen";
import { Forderungen, Schuldnerliste } from "./Forderungen";
import { ID, SCHULDNER } from "./testforderung";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  window.location.hash = "";
});

const F = "/api/forderungen/forderungen";
const S = "/api/forderungen/schuldner";
const KURZ = {
  id: ID,
  schuldner_id: SCHULDNER.id,
  schuldner_name: "Max Muster",
  bezeichnung: "Darlehen Fahrrad",
  nicht_lesbar: false,
  zustand: "offen",
  offen: "405.00",
  verjaehrt_ab: "2028-05-01",
  naechste_wiedervorlage: "2026-01-01",
};

const gesendet = async (attrappe: ReturnType<typeof bildeApiNach>, methode: string) => {
  const anfrage = anfragen(attrappe).find((a) => a.method === methode)!;
  return { pfad: new URL(anfrage.url).pathname, koerper: await anfrage.clone().json() };
};

describe("Forderungen", () => {
  it("sagt ohne Forderung, was zuerst zu tun ist", async () => {
    bildeApiNach({ [F]: [], [S]: [] });
    const { container } = render(<Forderungen />);
    expect(await screen.findByText(/^Noch keine Forderung. Lege zuerst an/)).toBeTruthy();
    expect(await barrieren(container)).toEqual([]);
  });

  it("trennt offene von erledigten Forderungen", async () => {
    const erledigt = {
      ...KURZ,
      id: ID.replaceAll("a", "9"),
      bezeichnung: "Alt",
      zustand: "ausgeglichen",
      offen: "0.00",
      verjaehrt_ab: null,
      naechste_wiedervorlage: null,
    };
    bildeApiNach({ [F]: [KURZ, erledigt], [S]: [SCHULDNER] });
    const { container } = render(<Forderungen />);
    const zeile = (await screen.findByText("Darlehen Fahrrad")).closest("li")!;
    expect(zeile.textContent).toContain("405,00\u00a0€");
    expect(zeile.textContent).toContain("Verjährung frühestens nach dem 01.05.2028");
    expect(zeile.textContent).toContain("Wiedervorlage am 01.01.2026");
    const zu = screen.getByRole("region", { name: "Erledigt" });
    expect(within(zu).getByText("Alt")).toBeTruthy();
    expect(await barrieren(container)).toEqual([]);
  });

  it("legt verliehenes Geld mit Name, Betrag und Tag an und erkennt den Schuldner", async () => {
    const attrappe = bildeApiNach({
      [F]: [],
      [S]: [{ ...SCHULDNER, name: "Max Muster" }],
      [`POST ${F}`]: { id: ID },
    });
    const { container } = render(<Forderungen />);
    fireEvent.click(await screen.findByRole("button", { name: "Geld verliehen" }));
    const setze = (feld: RegExp | string, value: string) =>
      fireEvent.change(screen.getByLabelText(feld), { target: { value } });
    setze("An wen?", "Lea Beispiel");
    expect(screen.queryByText(/steht schon unter/)).toBeNull();
    setze("An wen?", " max muster ");
    expect(screen.getByText(/^Max Muster steht schon unter „Schuldner“/)).toBeTruthy();
    setze("Betrag in Euro", "viel");
    setze("Verliehen am", "2026-02-01");
    expect(await barrieren(container)).toEqual([]);
    fireEvent.click(screen.getByRole("button", { name: "Speichern" }));
    expect(screen.getByText(/^Der Betrag ist ungültig/)).toBeTruthy();
    setze("Betrag in Euro", "80");
    fireEvent.click(screen.getByRole("button", { name: "Speichern" }));
    await waitFor(() => expect(window.location.hash).toBe(`#/forderungen/${ID}`));
    const { koerper } = await gesendet(attrappe, "POST");
    expect(koerper).toMatchObject({
      schuldner_id: SCHULDNER.id,
      bezeichnung: "Verliehen am 01.02.2026",
      bestandteile: [{ entstanden_am: "2026-02-01", faellig_am: null, zinsregeln: [] }],
    });
    expect(koerper.schuldner).toBeUndefined();
  });

  it("legt eine Forderung mit neuem Schuldner an, ohne einen Zinssatz vorzuschlagen", async () => {
    const attrappe = bildeApiNach({ [F]: [], [S]: [], [`POST ${F}`]: { id: ID } });
    const { container } = render(<Forderungen />);
    fireEvent.click(await screen.findByRole("button", { name: "Forderung anlegen" }));
    const setze = (feld: RegExp | string, value: string) =>
      fireEvent.change(screen.getByLabelText(feld), { target: { value } });
    setze("Wofür?", "Darlehen Fahrrad");
    setze("Name", "Max Muster");
    setze("Betrag in Euro", "500,00");
    setze(/^Fällig am/, "2025-03-01");
    expect(await barrieren(container)).toEqual([]);
    fireEvent.click(screen.getByRole("button", { name: "Speichern" }));
    await waitFor(() => expect(window.location.hash).toBe(`#/forderungen/${ID}`));
    const { koerper } = await gesendet(attrappe, "POST");
    expect(koerper.schuldner.name).toBe("Max Muster");
    expect(koerper.schuldner_id).toBeUndefined();
    expect(koerper.bestandteile).toEqual([
      {
        art: "hauptforderung",
        betrag: "500.00",
        bezeichnung: null,
        entstanden_am: null,
        faellig_am: "2025-03-01",
        kenntnis_am: null,
        zinsregeln: [],
      },
    ]);
    expect([koerper.vorgaben.p01, koerper.vorgaben.p02, koerper.vorgaben.p17]).toEqual([
      "frueheres_ende",
      "frueheres_ende",
      "frueheres_ende",
    ]);
  });

  it("sendet eine Zinsregel und eine vereinbarte Reihenfolge", async () => {
    const attrappe = bildeApiNach({ [F]: [], [S]: [SCHULDNER], [`POST ${F}`]: { id: ID } });
    render(<Forderungen />);
    fireEvent.click(await screen.findByRole("button", { name: "Forderung anlegen" }));
    const setze = (feld: RegExp | string, value: string) =>
      fireEvent.change(screen.getByLabelText(feld), { target: { value } });
    setze("Wofür?", "Miete");
    setze("Betrag in Euro", "500");
    fireEvent.click(screen.getByRole("button", { name: "Zinsregel hinzufügen" }));
    setze("Prozent im Jahr", "abc");
    setze("Zinsen ab", "2025-03-01");
    fireEvent.click(screen.getByRole("button", { name: "Speichern" }));
    expect(await screen.findByText(/^Der Zinssatz ist ungültig/)).toBeTruthy();
    setze("Prozent im Jahr", "4,5");
    setze("Worauf eine Zahlung zuerst angerechnet wird", "individuell");
    fireEvent.click(screen.getByRole("button", { name: "Speichern" }));
    await waitFor(() => expect(window.location.hash).not.toBe(""));
    const { koerper } = await gesendet(attrappe, "POST");
    expect(koerper.schuldner_id).toBe(SCHULDNER.id);
    expect(koerper.bestandteile[0].zinsregeln).toEqual([
      { typ: "fest", ab: "2025-03-01", bis: null, satz: "4.5", aufschlag: null },
    ]);
    expect(koerper.vorgaben.reihenfolge).toEqual(["hauptforderung", "zinsen", "kosten"]);
  });
});

describe("Schuldner", () => {
  it("zeigt und ändert einen Schuldner", async () => {
    const attrappe = bildeApiNach({ [S]: [SCHULDNER], [`PUT ${S}/${SCHULDNER.id}`]: {} });
    const { container } = render(<Schuldnerliste />);
    expect((await screen.findByText("Max Muster")).closest("li")!.textContent).toContain(
      "Musterweg 4, 12345 Musterstadt",
    );
    expect(await barrieren(container)).toEqual([]);
    fireEvent.click(screen.getByRole("button", { name: "Schuldner ändern" }));
    fireEvent.change(screen.getByLabelText(/^Telefon oder E-Mail/), {
      target: { value: "0000 1234" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Speichern" }));
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    expect((await gesendet(attrappe, "PUT")).koerper).toEqual({
      name: "Max Muster",
      anschrift: "Musterweg 4\n12345 Musterstadt",
      kontakt: "0000 1234",
      notiz: null,
    });
  });

  it("löscht einen Schuldner nach Rückfrage und zeigt, wenn das nicht geht", async () => {
    const meldung = "Zu diesem Schuldner gibt es eine Forderung.";
    const nein = new Response(JSON.stringify({ detail: meldung }), {
      status: 409,
      headers: { "Content-Type": "application/json" },
    });
    const attrappe = bildeApiNach({ [S]: [SCHULDNER], [`DELETE ${S}/${SCHULDNER.id}`]: nein });
    render(<Schuldnerliste />);
    fireEvent.click(await screen.findByRole("button", { name: "Schuldner löschen" }));
    expect(anfragen(attrappe).some((a) => a.method === "DELETE")).toBe(false);
    fireEvent.click(screen.getByRole("button", { name: "Ja, löschen" }));
    expect(await screen.findByText(meldung)).toBeTruthy();
  });
});
