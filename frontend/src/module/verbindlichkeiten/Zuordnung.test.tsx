// SPDX-License-Identifier: AGPL-3.0-or-later
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { Schemas } from "../../kern/api/client";
import { anfragen, barrieren, bildeApiNach } from "../../testhilfen";
import { Zuordnung } from "./Zuordnung";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const LAUF = "3c9d2b1a-0f4e-4d8c-9b7a-6e5f4d3c2b1a";
const AKTE_A = "0b6c1e9e-8a8f-4c55-9a55-1f0d6f3c2b11";
const AKTE_B = "9f8e7d6c-5b4a-4392-8170-6f5e4d3c2b1a";
const ZEILE: Schemas["ZeileAusgabe"] = {
  id: "1a2b3c4d-5e6f-4a7b-8c9d-0e1f2a3b4c5d",
  position: 1,
  datum: "2025-02-03",
  buchungstag: "2025-02-03",
  valuta: null,
  betrag: "150.00",
  gegen_name: "Muster Inkasso GmbH",
  gegen_iban: "DE02120300000000202051",
  verwendungszweck: "AZ 4711 Rate 2",
  status: "offen",
  duplikat: false,
};
const AKTEN = [
  {
    id: AKTE_A,
    glaeubiger_name: "Muster Inkasso",
    aktenzeichen_glaeubiger: "AZ 4711",
    angelegt_am: "2026-11-21T04:00:00Z",
    status: "tituliert",
    restschuld: "862.34",
  },
  {
    id: AKTE_B,
    glaeubiger_name: "Beispiel Forderungen",
    aktenzeichen_glaeubiger: null,
    angelegt_am: "2026-11-21T04:00:00Z",
    status: "offen",
    restschuld: "100.00",
  },
];
const BESTAETIGUNG = `/api/verbindlichkeiten/import/zeilen/${ZEILE.id}/bestaetigung`;

function nachbilden(vorschlag: unknown, zeile = ZEILE) {
  return {
    attrappe: bildeApiNach({
      [`/api/verbindlichkeiten/import/laeufe/${LAUF}/vorschlaege`]: [vorschlag],
      "/api/verbindlichkeiten/akten": AKTEN,
      [`POST ${BESTAETIGUNG}`]: { ereignisse: ["e1"] },
    }),
    zeile,
  };
}

const MIT_VORSCHLAG = {
  zeile_id: ZEILE.id,
  vorgeschlagene_akte_id: AKTE_A,
  treffer: [{ akte_id: AKTE_A, gruende: ["gegen_iban", "aktenzeichen"] }],
};

describe("Zuordnung", () => {
  it("zeigt den Vorschlag mit Gründen und wählt die Akte vor", async () => {
    nachbilden(MIT_VORSCHLAG);
    render(<Zuordnung laufId={LAUF} zeilen={[ZEILE]} gebucht={() => {}} />);
    expect(
      await screen.findByText(
        /Vorschlag: Muster Inkasso \(AZ 4711\), erkannt an IBAN des Gläubigers und Aktenzeichen/,
      ),
    ).toBeTruthy();
    await waitFor(() =>
      expect((screen.getByLabelText("Akte") as HTMLSelectElement).value).toBe(AKTE_A),
    );
    expect((screen.getByLabelText("Betrag in Euro") as HTMLInputElement).value).toBe("150,00");
  });

  it("bucht erst nach Bestätigung, Beträge als Text", async () => {
    const { attrappe } = nachbilden(MIT_VORSCHLAG);
    const gebucht = vi.fn();
    render(<Zuordnung laufId={LAUF} zeilen={[ZEILE]} gebucht={gebucht} />);
    await screen.findByText(/Vorschlag:/);
    expect(anfragen(attrappe).some((a) => a.method === "POST")).toBe(false);
    fireEvent.click(screen.getByRole("button", { name: "Zahlung buchen" }));
    await waitFor(() => expect(gebucht).toHaveBeenCalled());
    const post = anfragen(attrappe).find((a) => a.method === "POST");
    expect(new URL(post!.url).pathname).toBe(BESTAETIGUNG);
    expect(JSON.parse(await post!.text())).toEqual({
      zuordnungen: [{ akte_id: AKTE_A, betrag: "150.00" }],
      duplikat_bestaetigt: false,
    });
  });

  it("teilt auf zwei Akten auf", async () => {
    const { attrappe } = nachbilden(MIT_VORSCHLAG);
    render(<Zuordnung laufId={LAUF} zeilen={[ZEILE]} gebucht={() => {}} />);
    await screen.findByText(/Vorschlag:/);
    fireEvent.click(screen.getByRole("button", { name: "Auf weitere Akte aufteilen" }));
    const [, zweiteAkte] = screen.getAllByLabelText("Akte");
    const [ersterBetrag, zweiterBetrag] = screen.getAllByLabelText("Betrag in Euro");
    fireEvent.change(ersterBetrag!, { target: { value: "100,00" } });
    fireEvent.change(zweiteAkte!, { target: { value: AKTE_B } });
    fireEvent.change(zweiterBetrag!, { target: { value: "50,00" } });
    fireEvent.click(screen.getByRole("button", { name: "Zahlung buchen" }));
    await waitFor(() => expect(anfragen(attrappe).some((a) => a.method === "POST")).toBe(true));
    const post = anfragen(attrappe).find((a) => a.method === "POST");
    expect(JSON.parse(await post!.text()).zuordnungen).toEqual([
      { akte_id: AKTE_A, betrag: "100.00" },
      { akte_id: AKTE_B, betrag: "50.00" },
    ]);
  });

  it("ohne eindeutigen Vorschlag nennt sie die Kandidaten", async () => {
    nachbilden({
      zeile_id: ZEILE.id,
      vorgeschlagene_akte_id: null,
      treffer: [
        { akte_id: AKTE_A, gruende: ["gegen_iban"] },
        { akte_id: AKTE_B, gruende: ["gegen_iban"] },
      ],
    });
    render(<Zuordnung laufId={LAUF} zeilen={[ZEILE]} gebucht={() => {}} />);
    expect(
      await screen.findByText(/in Frage kommen Muster Inkasso \(AZ 4711\), Beispiel Forderungen/),
    ).toBeTruthy();
    expect((screen.getByLabelText("Akte") as HTMLSelectElement).value).toBe("");
  });

  it("nennt die Rate als Grund", async () => {
    nachbilden({
      zeile_id: ZEILE.id,
      vorgeschlagene_akte_id: AKTE_A,
      treffer: [
        { akte_id: AKTE_A, gruende: ["gegen_iban", "rate"] },
        { akte_id: AKTE_B, gruende: ["gegen_iban"] },
      ],
    });
    render(<Zuordnung laufId={LAUF} zeilen={[ZEILE]} gebucht={() => {}} />);
    expect(
      await screen.findByText(/erkannt an IBAN des Gläubigers und Betrag der vereinbarten Rate/),
    ).toBeTruthy();
  });

  it("ein Duplikat bucht nur nach ausdrücklicher Bestätigung", async () => {
    const duplikat = { ...ZEILE, duplikat: true };
    const { attrappe } = nachbilden(MIT_VORSCHLAG, duplikat);
    render(<Zuordnung laufId={LAUF} zeilen={[duplikat]} gebucht={() => {}} />);
    expect(await screen.findByText(/Mögliches Duplikat/)).toBeTruthy();
    const knopf = screen.getByRole("button", { name: "Zahlung buchen" }) as HTMLButtonElement;
    expect(knopf.disabled).toBe(true);
    fireEvent.click(screen.getByLabelText("Ja, die Zahlung wurde zweimal geleistet"));
    expect(knopf.disabled).toBe(false);
    fireEvent.click(knopf);
    await waitFor(() => expect(anfragen(attrappe).some((a) => a.method === "POST")).toBe(true));
    const post = anfragen(attrappe).find((a) => a.method === "POST");
    expect(JSON.parse(await post!.text()).duplikat_bestaetigt).toBe(true);
  });

  it("hat keine automatisch erkennbaren Barrieren", async () => {
    nachbilden(MIT_VORSCHLAG, { ...ZEILE, duplikat: true });
    const { container } = render(
      <Zuordnung laufId={LAUF} zeilen={[{ ...ZEILE, duplikat: true }]} gebucht={() => {}} />,
    );
    await screen.findByText(/Vorschlag:/);
    expect(await barrieren(container)).toEqual([]);
  });
});
