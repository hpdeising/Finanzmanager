// SPDX-License-Identifier: AGPL-3.0-or-later
// Hauptkonto, Unterkonten und Töpfe in der Übersicht (Fachkonzept Kap. 5.10, E-78). Alle Werte sind
// erfunden.
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { anfragen, barrieren, bildeApiNach } from "../../testhilfen";
import { Konten } from "./Konten";
import { FREMD, GIRO, TOPF } from "./testkonten";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const LISTE = "/api/konten/bankkonten";
const HAUPT = {
  ...GIRO,
  stand: "60.00",
  stand_mit_toepfen: "100.00",
  summe: { betrag: "192.59", waehrung: "EUR", umgerechnet: true, unvollstaendig: false, ohne_stand: 0 },
};
const DOLLAR = {
  ...FREMD,
  eigen: true,
  sichtbar: false,
  name: "Reise",
  waehrung: "USD",
  stand: "100.00",
  hauptkonto_id: GIRO.id,
  umrechnung: { betrag: "92.59", kurs: "1.08", tag: "2026-12-23", eigener: false },
};
const LEER = () => new Response(null, { status: 204 });

async function koerper(attrappe: ReturnType<typeof bildeApiNach>, methode: string, pfad: string) {
  const treffer = anfragen(attrappe).filter(
    (a) => a.method === methode && new URL(a.url).pathname === pfad,
  );
  return Promise.all(treffer.map(async (a) => JSON.parse(await a.clone().text()) as unknown));
}

describe("Unterkonten", () => {
  it("zeigt das Hauptkonto mit Summe und darunter alles, was dazugehört", async () => {
    bildeApiNach({
      [LISTE]: [HAUPT, DOLLAR, TOPF],
      "/api/konten/wechselkurse": { zustimmung: null, waehrungen: [], eigene: [] },
    });
    const { container } = render(<Konten />);
    const zeile = (await screen.findByText("Alltag")).closest("li")!;
    expect(zeile.textContent).toContain("Zusammen 192,59\u00a0€");
    expect(within(zeile).getByText("Teils umgerechnet")).toBeTruthy();
    const unten = zeile.querySelector("details")!;
    expect(unten.open).toBe(true);
    expect(unten.querySelector("summary")!.textContent).toBe("1 Unterkonto, 1 Topf von Alltag");
    const zeilen = [...unten.querySelector("ul")!.children].map((z) => z.textContent!);
    expect(zeilen[0]).toBe("Dieses Konto allein100,00\u00a0€");
    expect(zeilen[1]).toContain("Notgroschen");
    expect(zeilen[1]).toContain("40,00\u00a0€");
    expect(zeilen[2]).toBe("Noch nicht zugeordnet60,00\u00a0€");
    expect(zeilen[3]).toContain("Reise100,00\u00a0USD");
    // Ein Topf hat keinen eigenen Stand bei der Bank, also fehlt auch keiner.
    expect(screen.queryByText("Kontostand nicht angegeben")).toBeNull();
    expect(await barrieren(container)).toEqual([]);
  });

  it("ordnet ein Konto einem Hauptkonto unter; wer es sieht, folgt daraus", async () => {
    const zweites = { ...GIRO, id: FREMD.id, name: "Zweites" };
    const pfad = `${LISTE}/${zweites.id}`;
    const attrappe = bildeApiNach({ [LISTE]: [GIRO, zweites], [pfad]: LEER });
    render(<Konten />);
    fireEvent.click(await screen.findByRole("button", { name: "Konto ändern: Zweites" }));
    const wahl = screen.getByLabelText<HTMLSelectElement>(/^Gehört zu/);
    expect([...wahl.options].map((o) => o.text)).toEqual(["Keinem anderen Konto", "Alltag"]);
    fireEvent.change(wahl, { target: { value: GIRO.id } });
    expect(screen.queryByLabelText(/^Für alle im Haushalt/)).toBeNull();
    expect(screen.getByText("Wer es sieht, richtet sich nach dem Hauptkonto.")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Speichern" }));
    await waitFor(async () =>
      expect(await koerper(attrappe, "PUT", pfad)).toMatchObject([
        { hauptkonto_id: GIRO.id, topf: false },
      ]),
    );
  });

  it("ändert an einem Topf nur Name und Schließen", async () => {
    const pfad = `${LISTE}/${TOPF.id}`;
    const attrappe = bildeApiNach({ [LISTE]: [HAUPT, TOPF], [pfad]: LEER });
    render(<Konten />);
    fireEvent.click(await screen.findByRole("button", { name: "Topf ändern: Notgroschen" }));
    expect(screen.queryByLabelText("Kontostand in Euro")).toBeNull();
    expect(screen.queryByLabelText(/^IBAN/)).toBeNull();
    fireEvent.change(screen.getByLabelText("Name"), { target: { value: "Reserve" } });
    fireEvent.click(screen.getByRole("button", { name: "Speichern" }));
    await waitFor(async () =>
      expect(await koerper(attrappe, "PUT", pfad)).toMatchObject([
        { name: "Reserve", hauptkonto_id: GIRO.id, topf: true, bekannter_stand: null },
      ]),
    );
  });
});

describe("Töpfe", () => {
  const AUFTEILUNG = `${LISTE}/${GIRO.id}/aufteilung`;
  const VERTEILUNG = `${LISTE}/${GIRO.id}/verteilung`;

  it("teilt ein Konto nach seinen Umsätzen auf", async () => {
    const attrappe = bildeApiNach({
      [LISTE]: [GIRO],
      [`GET ${AUFTEILUNG}`]: {
        toepfe: [
          { name: "Urlaub", topf_id: null, umsaetze: 3, betrag: "30.00" },
          { name: "Rad", topf_id: null, umsaetze: 1, betrag: "5.00" },
        ],
        offen: 2,
        betrag_offen: "-7.00",
      },
      [`POST ${AUFTEILUNG}`]: LEER,
      [VERTEILUNG]: { tag: null, toepfe: [] },
    });
    const { container } = render(<Konten />);
    fireEvent.click(await screen.findByRole("button", { name: "Töpfe: Alltag" }));
    const formular = await screen.findByRole("form", { name: "In Töpfe aufteilen" });
    expect(formular.textContent).toContain("2 Umsätze (−7,00\u00a0€) passen zu keinem Topf");
    expect(await barrieren(container)).toEqual([]);
    fireEvent.click(within(formular).getByLabelText(/^Rad: 1 Umsatz/));
    fireEvent.change(within(formular).getByLabelText("Name für „Urlaub“"), {
      target: { value: "Ferien" },
    });
    fireEvent.submit(formular);
    await waitFor(async () =>
      expect(await koerper(attrappe, "POST", AUFTEILUNG)).toEqual([
        {
          toepfe: [
            { vorschlag: "Urlaub", name: "Ferien" },
            { vorschlag: "Rad", name: null },
          ],
        },
      ]),
    );
  });

  it("verteilt den bekannten Stand auf Töpfe und legt einen von Hand an", async () => {
    const attrappe = bildeApiNach({
      [`GET ${LISTE}`]: [HAUPT, TOPF],
      [`POST ${LISTE}`]: { id: "neu" },
      [AUFTEILUNG]: { toepfe: [], offen: 0, betrag_offen: "0.00" },
      [`GET ${VERTEILUNG}`]: {
        tag: "2026-02-03",
        toepfe: [{ topf_id: TOPF.id, angegeben: true }],
      },
      [`PUT ${VERTEILUNG}`]: LEER,
    });
    render(<Konten />);
    fireEvent.click(await screen.findByRole("button", { name: "Töpfe: Alltag" }));
    const staende = await screen.findByRole("form", { name: "Stände angeben" });
    fireEvent.submit(staende);
    expect(await within(staende).findByText("Ändere mindestens einen Stand.")).toBeTruthy();
    const feld = within(staende).getByLabelText<HTMLInputElement>(/^Notgroschen in Euro/);
    expect(feld.value).toBe("40,00");
    fireEvent.change(feld, { target: { value: "55,5" } });
    fireEvent.submit(staende);
    await waitFor(async () =>
      expect(await koerper(attrappe, "PUT", VERTEILUNG)).toEqual([
        { toepfe: [{ topf_id: TOPF.id, stand: "55.5" }] },
      ]),
    );
    fireEvent.click(await screen.findByRole("button", { name: "Töpfe: Alltag" }));
    const anlegen = await screen.findByRole("form", { name: "Topf anlegen" });
    fireEvent.change(within(anlegen).getByLabelText("Name"), { target: { value: "Rad" } });
    fireEvent.submit(anlegen);
    await waitFor(async () =>
      expect(await koerper(attrappe, "POST", LISTE)).toMatchObject([
        { name: "Rad", hauptkonto_id: GIRO.id, topf: true, waehrung: "EUR" },
      ]),
    );
  });
});
