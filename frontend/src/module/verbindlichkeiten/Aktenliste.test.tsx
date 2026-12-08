// SPDX-License-Identifier: AGPL-3.0-or-later
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { anfragen, barrieren, bildeApiNach } from "../../testhilfen";
import { Aktenliste } from "./Aktenliste";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const AKTE = {
  id: "0b6c1e9e-8a8f-4c55-9a55-1f0d6f3c2b11",
  glaeubiger_name: "Muster Inkasso",
  aktenzeichen_glaeubiger: "AZ-7",
  angelegt_am: "2026-11-21T04:00:00Z",
  status: "tituliert",
  restschuld: "1234.5",
  irrtuemlich: false,
};
const IRRTUM = {
  ...AKTE,
  id: "7f1e2d3c-4b5a-4968-8776-655443322110",
  glaeubiger_name: "Beispiel Bank",
  status: "geschlossen",
  restschuld: null,
  irrtuemlich: true,
};

describe("Aktenliste", () => {
  it("zeigt Gläubiger, Status und Restschuld als Text", async () => {
    bildeApiNach({ "/api/verbindlichkeiten/akten": [AKTE], "/api/verbindlichkeiten/glaeubiger": [] });
    render(<Aktenliste />);
    const link = await screen.findByRole("link", { name: "Muster Inkasso" });
    expect(link.getAttribute("href")).toBe(`#/akten/${AKTE.id}`);
    expect(screen.getByText("Tituliert")).toBeTruthy();
    expect(screen.getByText("1.234,50 €")).toBeTruthy();
  });

  it("zeigt irrtümlich angelegte Akten nur auf Wunsch und kennzeichnet sie", async () => {
    const attrappe = bildeApiNach({
      "/api/verbindlichkeiten/akten": [AKTE],
      "/api/verbindlichkeiten/glaeubiger": [],
    });
    render(<Aktenliste />);
    await screen.findByRole("link", { name: "Muster Inkasso" });
    const filter = screen.getByRole("checkbox", { name: "auch irrtümlich angelegte" });
    expect((filter as HTMLInputElement).checked).toBe(false);
    const erste = anfragen(attrappe).find((a) => a.url.includes("/akten"));
    expect(new URL(erste!.url).searchParams.get("auch_irrtuemliche")).toBeNull();

    bildeApiNach({
      "/api/verbindlichkeiten/akten": [AKTE, IRRTUM],
      "/api/verbindlichkeiten/glaeubiger": [],
    });
    fireEvent.click(filter);
    const zeile = (await screen.findByRole("link", { name: "Beispiel Bank" })).closest("tr");
    expect(zeile?.textContent).toContain("irrtümlich angelegt");
    expect(zeile?.textContent).toContain("Geschlossen");
    await waitFor(() => expect((filter as HTMLInputElement).checked).toBe(true));
  });

  it("fragt mit dem Filter auch irrtümlich angelegte Akten ab", async () => {
    const attrappe = bildeApiNach({
      "/api/verbindlichkeiten/akten": [AKTE],
      "/api/verbindlichkeiten/glaeubiger": [],
    });
    render(<Aktenliste />);
    await screen.findByRole("link", { name: "Muster Inkasso" });
    fireEvent.click(screen.getByRole("checkbox", { name: "auch irrtümlich angelegte" }));
    await waitFor(() => {
      const letzte = anfragen(attrappe)
        .filter((a) => a.url.includes("/akten"))
        .at(-1);
      expect(new URL(letzte!.url).searchParams.get("auch_irrtuemliche")).toBe("true");
    });
  });

  it("ohne Akten einen Hinweis und das Formular", async () => {
    bildeApiNach({ "/api/verbindlichkeiten/akten": [], "/api/verbindlichkeiten/glaeubiger": [] });
    render(<Aktenliste />);
    expect(await screen.findByText(/Noch keine Akte/)).toBeTruthy();
    expect(screen.getByRole("button", { name: "Akte anlegen" })).toBeTruthy();
  });

  it("hat keine automatisch erkennbaren Barrieren", async () => {
    bildeApiNach({ "/api/verbindlichkeiten/akten": [AKTE], "/api/verbindlichkeiten/glaeubiger": [] });
    const { container } = render(<Aktenliste />);
    await screen.findByRole("link", { name: "Muster Inkasso" });
    expect(await barrieren(container)).toEqual([]);
  });
});
