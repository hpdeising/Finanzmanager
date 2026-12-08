// SPDX-License-Identifier: AGPL-3.0-or-later
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { anfragen, barrieren, bildeApiNach } from "../testhilfen";
import { PasswortVergessen } from "./PasswortVergessen";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const SITZUNG = {
  eingerichtet: true,
  angemeldet: true,
  anmeldename: "erika",
  csrf_token: "c".repeat(64),
  wiederherstellung_bestaetigt: true,
};
const SCHLUESSEL = "ABCD-EFGH-IJKL-MNOP-QRST-UVWX-YZ23-4567";
const FEHLSCHLAG = "Zurücksetzen fehlgeschlagen.";

function ausfuellen(wiederholung = "Bratkartoffeln-mit-Ei") {
  fireEvent.change(screen.getByLabelText("Anmeldename"), { target: { value: "erika" } });
  fireEvent.change(screen.getByLabelText("Wiederherstellungsschlüssel"), {
    target: { value: SCHLUESSEL },
  });
  fireEvent.change(screen.getByLabelText("Neues Passwort"), {
    target: { value: "Bratkartoffeln-mit-Ei" },
  });
  fireEvent.change(screen.getByLabelText("Neues Passwort wiederholen"), {
    target: { value: wiederholung },
  });
  fireEvent.click(screen.getByRole("button", { name: "Passwort neu setzen" }));
}

describe("Passwort vergessen", () => {
  it("setzt das Passwort mit dem Schlüssel neu und meldet an", async () => {
    const attrappe = bildeApiNach({ "POST /api/passwort-vergessen": SITZUNG });
    const angemeldet = vi.fn();
    render(<PasswortVergessen angemeldet={angemeldet} />);
    ausfuellen();
    await waitFor(() => expect(angemeldet).toHaveBeenCalledWith(SITZUNG));
    expect(JSON.parse(await anfragen(attrappe)[0]!.text())).toEqual({
      anmeldename: "erika",
      wiederherstellungsschluessel: SCHLUESSEL,
      neues_passwort: "Bratkartoffeln-mit-Ei",
    });
  });

  it("prüft die Wiederholung, bevor es sendet", () => {
    const attrappe = bildeApiNach({});
    render(<PasswortVergessen angemeldet={() => {}} />);
    ausfuellen("Bratkartoffeln-ohne-Ei");
    expect(screen.getByRole("alert").textContent).toContain("stimmen nicht überein");
    expect(attrappe).not.toHaveBeenCalled();
  });

  it("zeigt die Meldung des Servers und leert den Schlüssel", async () => {
    bildeApiNach({
      "POST /api/passwort-vergessen": new Response(JSON.stringify({ detail: FEHLSCHLAG }), {
        status: 401,
        headers: { "Content-Type": "application/json" },
      }),
    });
    const angemeldet = vi.fn();
    render(<PasswortVergessen angemeldet={angemeldet} />);
    ausfuellen();
    expect((await screen.findByRole("alert")).textContent).toContain(FEHLSCHLAG);
    expect((screen.getByLabelText("Wiederherstellungsschlüssel") as HTMLInputElement).value).toBe(
      "",
    );
    expect(angemeldet).not.toHaveBeenCalled();
  });

  it("hat keine automatisch erkennbaren Barrieren", async () => {
    bildeApiNach({});
    const { container } = render(<PasswortVergessen angemeldet={() => {}} />);
    expect(await barrieren(container)).toEqual([]);
  });
});
