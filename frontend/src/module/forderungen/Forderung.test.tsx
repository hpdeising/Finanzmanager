// SPDX-License-Identifier: AGPL-3.0-or-later
// Eine eigene Forderung mit ihren Reitern (Fachkonzept E-70). Alle Werte sind erfunden.
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { anfragen, barrieren, bildeApiNach } from "../../testhilfen";
import { Forderung } from "./Forderung";
import type { Reiter } from "./Kopf";
import { FORDERUNG, ID, SCHULDNER } from "./testforderung";

const F = `/api/forderungen/forderungen/${ID}`;
const [TEIL] = FORDERUNG.bestandteile;
const [ZAHLUNG, RATENPLAN] = FORDERUNG.ereignisse;

beforeEach(() => {
  vi.spyOn(URL, "createObjectURL").mockReturnValue("blob:beispiel");
});
afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

function zeige(reiter: Reiter, antworten: Record<string, unknown> = {}, daten = FORDERUNG) {
  const attrappe = bildeApiNach({
    [F]: daten,
    "/api/forderungen/schuldner": [SCHULDNER],
    "/api/absender": { absender: null },
    [`${F}/schreiben`]: {
      empfaenger: { name: "Max Muster", zeilen: ["Musterweg 4"], plz: "12345", ort: "Musterstadt" },
    },
    ...antworten,
  });
  return { attrappe, ...render(<Forderung id={ID} reiter={reiter} />) };
}

const gesendet = async (attrappe: ReturnType<typeof bildeApiNach>, methode: string) => {
  const anfrage = anfragen(attrappe)
    .filter((a) => a.method === methode)
    .at(-1)!;
  const text = await anfrage.clone().text();
  return { pfad: new URL(anfrage.url).pathname, koerper: text ? JSON.parse(text) : null };
};

const setze = (feld: RegExp | string, value: string) =>
  fireEvent.change(screen.getByLabelText(feld), { target: { value } });

describe("Überblick", () => {
  it("zeigt offenen Betrag, Teile und Verlauf", async () => {
    const { container } = zeige("ueberblick");
    expect(await screen.findByRole("heading", { name: "Offen am 30.06.2026" })).toBeTruthy();
    expect(screen.getByText("405,00 €")).toBeTruthy();
    expect(container.textContent).toContain("Vereinbart sind 50,00\u00a0€ im Monat.");
    expect(container.textContent).toContain("4,5\u00a0% im Jahr ab 01.03.2025");
    expect(screen.getByText("Zahlung erhalten").closest("li")!.textContent).toContain("01.05.2025");
    expect(await barrieren(container)).toEqual([]);
  });

  it("erfasst eine Zahlung und lädt neu", async () => {
    const { attrappe } = zeige("ueberblick", { [`POST ${F}/zahlungen`]: { id: ID } });
    fireEvent.click(await screen.findByRole("button", { name: "Zahlung erfassen" }));
    setze("Eingegangen am", "2026-06-01");
    setze("Betrag in Euro", "1.050,00");
    fireEvent.click(screen.getByRole("button", { name: "Speichern" }));
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    expect((await gesendet(attrappe, "POST")).koerper).toEqual({
      datum: "2026-06-01",
      betrag: "1050.00",
    });
  });

  it("storniert erst nach Rückfrage und löscht Ereignisse ohne Buchung", async () => {
    const { attrappe } = zeige("ueberblick", {
      [`POST ${F}/zahlungen/${ZAHLUNG!.id}/storno`]: {},
      [`DELETE ${F}/ereignisse/${RATENPLAN!.id}`]: {},
    });
    fireEvent.click(await screen.findByRole("button", { name: "Zahlung stornieren" }));
    expect(
      screen.getByText(/später zurückgegangen ist, kann das Programm noch nicht/),
    ).toBeTruthy();
    expect(anfragen(attrappe).some((a) => a.method === "POST")).toBe(false);
    fireEvent.click(screen.getByRole("button", { name: "Ja, stornieren" }));
    await waitFor(async () =>
      expect((await gesendet(attrappe, "POST")).pfad).toBe(`${F}/zahlungen/${ZAHLUNG!.id}/storno`),
    );
    fireEvent.click(screen.getByRole("button", { name: "Eintrag löschen" }));
    fireEvent.click(screen.getByRole("button", { name: "Ja, löschen" }));
    await waitFor(async () =>
      expect((await gesendet(attrappe, "DELETE")).pfad).toBe(`${F}/ereignisse/${RATENPLAN!.id}`),
    );
  });

  it("nennt die Art eines Teils nur, wenn sie nicht schon im Titel steht", async () => {
    zeige("ueberblick");
    const teile = await screen.findByRole("region", { name: "Woraus sie besteht" });
    const zeile = within(teile).getAllByRole("listitem")[0]!;
    expect(zeile.textContent!.match(/Hauptforderung/g)).toHaveLength(1);
  });

  it("zeigt bezahlte Teile ohne Datum der Verjährung", async () => {
    zeige("rechenweg");
    const zeile = (await screen.findByText("Bezahlt")).closest("li")!;
    expect(zeile.textContent).toBe("Vorgerichtliche KostenBezahlt");
  });

  it("erfasst einen Verzicht auf einen Betrag mit den genannten Teilen", async () => {
    const { attrappe, container } = zeige("ueberblick", { [`POST ${F}/ereignisse`]: { id: ID } });
    fireEvent.click(await screen.findByRole("button", { name: "Ereignis erfassen" }));
    setze("Was ist passiert?", "erlass");
    setze("Tag", "2026-06-01");
    setze("Betrag in Euro", "20");
    fireEvent.click(screen.getByLabelText("Hauptforderung"));
    expect(await barrieren(container)).toEqual([]);
    fireEvent.click(screen.getByRole("button", { name: "Speichern" }));
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    const { koerper } = await gesendet(attrappe, "POST");
    expect(koerper).toMatchObject({
      typ: "erlass",
      umfang: "betrag",
      betrag: "20",
      bestandteile: ["Hauptforderung"],
      zurueckgegeben: false,
    });
  });

  it("sendet eine zurückgegebene Zahlung als eigenes Ereignis ohne Betrag", async () => {
    const { attrappe } = zeige("ueberblick", { [`POST ${F}/ereignisse`]: { id: ID } });
    fireEvent.click(await screen.findByRole("button", { name: "Ereignis erfassen" }));
    setze("Was ist passiert?", "zahlung_zurueckgegeben");
    expect(screen.getByText(/mindert den offenen Betrag\s+nicht/)).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Speichern" }));
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    const { koerper } = await gesendet(attrappe, "POST");
    expect(koerper).toMatchObject({ typ: "zahlung", zurueckgegeben: true, betrag: null });
  });

  it("ändert an einem gebuchten Teil nur, was ohne Storno geht", async () => {
    const pfad = `${F}/bestandteile/${TEIL!.id}`;
    const { attrappe } = zeige("ueberblick", { [`PUT ${pfad}`]: {} });
    fireEvent.click(await screen.findByRole("button", { name: "Teil ändern" }));
    expect(screen.queryByLabelText("Betrag in Euro")).toBeNull();
    setze(/^Fällig am/, "2025-04-01");
    fireEvent.click(screen.getByRole("button", { name: "Speichern" }));
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    expect((await gesendet(attrappe, "PUT")).koerper).toEqual({
      bezeichnung: null,
      faellig_am: "2025-04-01",
      kenntnis_am: null,
      zinsregeln: [{ typ: "fest", ab: "2025-03-01", bis: null, satz: "4.5", aufschlag: null }],
    });
  });

  it("zeigt eine irrtümlich angelegte Forderung nur noch zum Lesen", async () => {
    zeige(
      "ueberblick",
      {},
      { ...FORDERUNG, irrtuemlich_am: "2026-06-02", zustand: "irrtuemlich", berechnung: null },
    );
    expect(await screen.findByText(/Am 02.06.2026 als irrtümlich angelegt/)).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Zahlung erfassen" })).toBeNull();
    expect(screen.queryByRole("button", { name: "Teil ändern" })).toBeNull();
  });
});

describe("Rechenweg", () => {
  it("zeigt Zinsen, Anrechnung und das frühere Ende mit Grund", async () => {
    const { container } = zeige("rechenweg");
    expect(await screen.findByRole("heading", { name: "Zinsen bis 30.06.2026" })).toBeTruthy();
    expect(container.textContent).toContain("62 von 365");
    expect(container.textContent).toContain("Zinsen auf Hauptforderung");
    expect(container.textContent).toContain("Läuft ab am 01.05.2028");
    expect(screen.getByText("Endet bald")).toBeTruthy();
    expect(screen.getByText("Ob das so ist, ist ungeklärt.")).toBeTruthy();
    expect(screen.getByText("Berechnung ohne Gewähr.")).toBeTruthy();
    expect(await barrieren(container)).toEqual([]);
  });
});

describe("Titel und Dokumente", () => {
  it("hakt eine Wiedervorlage ab und trägt einen Titel ein", async () => {
    const w = FORDERUNG.wiedervorlagen[0]!;
    const { attrappe, container } = zeige("unterlagen", {
      [`PUT ${F}/wiedervorlagen/${w.id}`]: {},
      [`POST ${F}/titel`]: { id: ID },
    });
    expect(await screen.findByText("Überfällig")).toBeTruthy();
    expect(await barrieren(container)).toEqual([]);
    fireEvent.click(screen.getByRole("button", { name: "Erledigt" }));
    await waitFor(async () =>
      expect((await gesendet(attrappe, "PUT")).koerper.erledigt_am).toMatch(/^\d{4}-\d\d-\d\d$/),
    );
    fireEvent.click(screen.getByRole("button", { name: "Titel eintragen" }));
    setze(/^Aktenzeichen/, "11 B 1/25");
    fireEvent.click(screen.getByRole("button", { name: "Speichern" }));
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    expect((await gesendet(attrappe, "POST")).koerper).toMatchObject({
      art: "vollstreckungsbescheid",
      aktenzeichen: "11 B 1/25",
      stelle: null,
    });
  });
});

describe("Schreiben", () => {
  it("lädt die Zahlungserinnerung mit vorbelegtem Empfänger herunter", async () => {
    const { attrappe, container } = zeige("schreiben", {
      [`POST ${F}/schreiben/F-01`]: new Response(new Blob(["x"]), { status: 200 }),
    });
    await screen.findByDisplayValue("Max Muster");
    expect(await barrieren(container)).toEqual([]);
    const [name] = screen.getAllByLabelText("Name");
    fireEvent.change(name!, { target: { value: "Erika Beispiel" } });
    setze("PLZ", "12345");
    setze("Ort", "Teststadt");
    fireEvent.click(screen.getByRole("button", { name: "Entwurf herunterladen" }));
    expect(await screen.findByText(/^F-01.pdf ist heruntergeladen/)).toBeTruthy();
    const { koerper } = await gesendet(attrappe, "POST");
    expect(koerper.absender.ort).toBe("Teststadt");
    expect(koerper.zahlbar_bis).toBeNull();
  });
});
