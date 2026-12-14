// SPDX-License-Identifier: AGPL-3.0-or-later
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { anfragen, barrieren, bildeApiNach } from "../../testhilfen";
import { AktenEntfernter } from "./AktenEntfernter";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

// Erfundene Personen und Kennungen.
const ERIKA = {
  id: "6f1c2b3a-4d5e-4f60-8a7b-9c0d1e2f3a4b",
  anmeldename: "erika",
  verwalter: true,
  ich: true,
};
const ENTFERNT = {
  benutzer_id: "9c4f5e6d-7a81-4c93-8dbe-2f3a4b5c6d7e",
  anmeldename: "jonas",
  anzahl: 3,
};
const LISTE = "/api/verbindlichkeiten/entfernte-akten";

describe("Akten entfernter Personen", () => {
  it("sagt bei einer einzelnen Akte „gehört“", async () => {
    bildeApiNach({
      [`GET ${LISTE}`]: [{ ...ENTFERNT, anzahl: 1 }],
      "/api/benutzer": [ERIKA],
      [`POST ${LISTE}/${ENTFERNT.benutzer_id}/uebertragung`]: { anzahl: 1 },
    });
    render(<AktenEntfernter />);
    fireEvent.change(await screen.findByLabelText("Akten von jonas (1) übertragen an"), {
      target: { value: ERIKA.id },
    });
    fireEvent.click(screen.getByRole("button", { name: "Übertragen" }));
    expect(
      screen.getByRole("group", { name: "1 Akte von jonas an erika übertragen?" }),
    ).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Endgültig übertragen" }));
    expect(await screen.findByText("1 Akte von jonas gehört jetzt erika.")).toBeTruthy();
  });

  it("zeigt nichts, wenn der Server ablehnt (kein Verwalter)", async () => {
    const attrappe = bildeApiNach({
      [LISTE]: new Response(JSON.stringify({ detail: "Nur ein Verwalter." }), {
        status: 403,
        headers: { "Content-Type": "application/json" },
      }),
      "/api/benutzer": [ERIKA],
    });
    const { container } = render(<AktenEntfernter />);
    await waitFor(() => expect(anfragen(attrappe)).toHaveLength(2));
    expect(container.innerHTML).toBe("");
  });

  it("zeigt nichts, solange keine Akten entfernter Personen da sind", async () => {
    const attrappe = bildeApiNach({ [LISTE]: [], "/api/benutzer": [ERIKA] });
    const { container } = render(<AktenEntfernter />);
    await waitFor(() => expect(anfragen(attrappe)).toHaveLength(2));
    expect(container.innerHTML).toBe("");
  });

  it("überträgt die Akten einer entfernten Person ausdrücklich", async () => {
    const attrappe = bildeApiNach({
      [`GET ${LISTE}`]: [ENTFERNT],
      "/api/benutzer": [ERIKA],
      [`POST ${LISTE}/${ENTFERNT.benutzer_id}/uebertragung`]: { anzahl: 3 },
    });
    const { container } = render(<AktenEntfernter />);
    const an = await screen.findByLabelText("Akten von jonas (3) übertragen an");
    expect(await barrieren(container)).toEqual([]);
    expect(anfragen(attrappe).filter((a) => a.method === "POST")).toEqual([]);
    fireEvent.change(an, { target: { value: ERIKA.id } });
    fireEvent.click(screen.getByRole("button", { name: "Übertragen" }));
    // Erst die Rückfrage; abbrechen sendet nichts.
    expect(
      screen.getByRole("group", { name: "3 Akten von jonas an erika übertragen?" }),
    ).toBeTruthy();
    expect(await barrieren(container)).toEqual([]);
    fireEvent.click(screen.getByRole("button", { name: "Abbrechen" }));
    expect(anfragen(attrappe).filter((a) => a.method === "POST")).toEqual([]);
    fireEvent.click(screen.getByRole("button", { name: "Übertragen" }));
    fireEvent.click(screen.getByRole("button", { name: "Endgültig übertragen" }));
    expect(await screen.findByText("3 Akten von jonas gehören jetzt erika.")).toBeTruthy();
    const post = anfragen(attrappe).find((a) => a.method === "POST")!;
    expect(JSON.parse(await post.text())).toEqual({ an: ERIKA.id });
  });
});
