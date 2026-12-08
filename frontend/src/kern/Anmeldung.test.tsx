// SPDX-License-Identifier: AGPL-3.0-or-later
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { anfragen, barrieren, bildeApiNach } from "../testhilfen";
import { Anmeldung } from "./Anmeldung";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const SITZUNG = {
  eingerichtet: true,
  angemeldet: true,
  anmeldename: "erika",
  csrf_token: "c".repeat(64),
};
const FEHLSCHLAG = "Anmeldung fehlgeschlagen. Anmeldename oder Passwort stimmen nicht.";

function ausfuellen(passwort = "Kartoffelsalat-42") {
  fireEvent.change(screen.getByLabelText("Anmeldename"), { target: { value: "erika" } });
  fireEvent.change(screen.getByLabelText("Passwort"), { target: { value: passwort } });
  fireEvent.click(screen.getByRole("button", { name: "Anmelden" }));
}

describe("Anmeldung", () => {
  it("sendet Name und Passwort und meldet die Sitzung", async () => {
    const attrappe = bildeApiNach({ "POST /api/anmeldung": SITZUNG });
    const angemeldet = vi.fn();
    render(<Anmeldung angemeldet={angemeldet} />);
    ausfuellen();
    await waitFor(() => expect(angemeldet).toHaveBeenCalledWith(SITZUNG));
    const post = anfragen(attrappe)[0]!;
    expect(JSON.parse(await post.text())).toEqual({
      anmeldename: "erika",
      passwort: "Kartoffelsalat-42",
    });
  });

  it("zeigt die Meldung des Servers und leert das Passwort", async () => {
    bildeApiNach({
      "POST /api/anmeldung": new Response(JSON.stringify({ detail: FEHLSCHLAG }), {
        status: 401,
        headers: { "Content-Type": "application/json" },
      }),
    });
    const angemeldet = vi.fn();
    render(<Anmeldung angemeldet={angemeldet} />);
    ausfuellen("falsch-falsch-falsch");
    expect((await screen.findByRole("alert")).textContent).toContain(FEHLSCHLAG);
    expect((screen.getByLabelText("Passwort") as HTMLInputElement).value).toBe("");
    expect(angemeldet).not.toHaveBeenCalled();
  });

  it("überlässt dem Passwortmanager die richtigen Felder", () => {
    bildeApiNach({});
    render(<Anmeldung angemeldet={() => {}} />);
    expect(screen.getByLabelText("Anmeldename").getAttribute("autocomplete")).toBe("username");
    const passwort = screen.getByLabelText("Passwort");
    expect([passwort.getAttribute("type"), passwort.getAttribute("autocomplete")]).toEqual([
      "password",
      "current-password",
    ]);
  });

  it("hat keine automatisch erkennbaren Barrieren", async () => {
    bildeApiNach({});
    const { container } = render(<Anmeldung angemeldet={() => {}} />);
    expect(await barrieren(container)).toEqual([]);
  });
});
