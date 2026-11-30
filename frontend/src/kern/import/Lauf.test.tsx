// SPDX-License-Identifier: AGPL-3.0-or-later
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { Schemas } from "../api/client";
import { anfragen, barrieren, bildeApiNach } from "../../testhilfen";
import { Lauf } from "./Lauf";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const ID = "3c9d2b1a-0f4e-4d8c-9b7a-6e5f4d3c2b1a";
const ZEILE: Schemas["ZeileAusgabe"] = {
  id: "1a2b3c4d-5e6f-4a7b-8c9d-0e1f2a3b4c5d",
  position: 1,
  datum: "2025-02-03",
  buchungstag: "2025-02-03",
  valuta: "2025-02-04",
  betrag: "150.00",
  gegen_name: "Muster Inkasso GmbH",
  gegen_iban: "DE02120300000000202051",
  verwendungszweck: "AZ 4711 Rate 2",
  status: "offen",
  duplikat: false,
};
const LAUF = {
  id: ID,
  format: "camt053",
  profil_name: null,
  wertstellung_aus: "buchungstag",
  umsaetze_gelesen: 3,
  angelegt_am: "2026-11-29T10:00:00Z",
  abgeschlossen_am: null,
  zeilen: [ZEILE, { ...ZEILE, id: "2b3c4d5e-6f7a-4b8c-9d0e-1f2a3b4c5d6e", position: 2, duplikat: true }],
};

describe("Lauf", () => {
  it("zeigt die Belastungen mit Betrag als Text und markiert Duplikate", async () => {
    bildeApiNach({ [`/api/import/laeufe/${ID}`]: LAUF });
    render(<Lauf id={ID} />);
    expect((await screen.findAllByText("150,00 €")).length).toBe(2);
    expect(screen.getByText("Offen, mögliches Duplikat")).toBeTruthy();
    expect(screen.getByText(/3, davon 2 Belastungen/)).toBeTruthy();
  });

  it("gibt die offenen Zeilen an die Zuordnung", async () => {
    bildeApiNach({ [`/api/import/laeufe/${ID}`]: LAUF });
    const zuordnung = vi.fn(() => <p>Zuordnung des Moduls</p>);
    render(<Lauf id={ID} zuordnung={zuordnung} />);
    expect(await screen.findByText("Zuordnung des Moduls")).toBeTruthy();
    expect(zuordnung).toHaveBeenCalledWith(LAUF.zeilen, expect.any(Function));
  });

  it("schließt ab und zeigt danach weder Zuordnung noch Abschluss", async () => {
    const abgeschlossen = { ...LAUF, abgeschlossen_am: "2026-11-29T11:00:00Z", zeilen: [] };
    const attrappe = bildeApiNach({
      [`GET /api/import/laeufe/${ID}`]: LAUF,
      [`POST /api/import/laeufe/${ID}/abschluss`]: abgeschlossen,
    });
    render(<Lauf id={ID} zuordnung={() => <p>Zuordnung des Moduls</p>} />);
    fireEvent.click(await screen.findByRole("button", { name: "Import abschließen" }));
    await waitFor(() => expect(screen.queryByText("Zuordnung des Moduls")).toBeNull());
    expect(screen.queryByRole("button", { name: "Import abschließen" })).toBeNull();
    expect(screen.getByText(/Abgeschlossen am/)).toBeTruthy();
    expect(anfragen(attrappe).some((a) => a.method === "POST")).toBe(true);
  });

  it("hat keine automatisch erkennbaren Barrieren", async () => {
    bildeApiNach({ [`/api/import/laeufe/${ID}`]: LAUF });
    const { container } = render(<Lauf id={ID} />);
    await screen.findAllByText("150,00 €");
    expect(await barrieren(container)).toEqual([]);
  });
});
