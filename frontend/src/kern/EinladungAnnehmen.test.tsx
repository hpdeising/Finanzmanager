// SPDX-License-Identifier: AGPL-3.0-or-later
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { anfragen, barrieren, bildeApiNach } from "../testhilfen";
import { EinladungAnnehmen } from "./EinladungAnnehmen";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

// Erfundene Person und erfundener Code.
const CODE = "QW7R-T2ZK-9PXM";
const SITZUNG = {
  eingerichtet: true,
  angemeldet: true,
  anmeldename: "jonas",
  csrf_token: "d".repeat(64),
  wiederherstellung_bestaetigt: false,
  wiederherstellungsschluessel: "ABCD-EFGH-IJKL-MNOP-QRST-UVWX-YZ23-4567",
};
const CODE_FALSCH = "Der Einladungscode stimmt nicht oder ist abgelaufen.";

function ausfuellen(wiederholung = "Bratkartoffeln-mit-Ei") {
  fireEvent.change(screen.getByLabelText("Einladungscode"), {
    target: { value: CODE },
  });
  fireEvent.change(screen.getByLabelText("Anmeldename"), {
    target: { value: "jonas" },
  });
  fireEvent.change(screen.getByLabelText("Passwort"), {
    target: { value: "Bratkartoffeln-mit-Ei" },
  });
  fireEvent.change(screen.getByLabelText("Passwort wiederholen"), {
    target: { value: wiederholung },
  });
  fireEvent.click(screen.getByRole("button", { name: "Zugang anlegen" }));
}

describe("Einladung annehmen", () => {
  it("sendet Code, Anmeldename und Passwort und meldet die Sitzung", async () => {
    const attrappe = bildeApiNach({ "POST /api/einladung/annahme": SITZUNG });
    const angemeldet = vi.fn();
    render(<EinladungAnnehmen angemeldet={angemeldet} />);
    ausfuellen();
    await waitFor(() => expect(angemeldet).toHaveBeenCalledWith(SITZUNG));
    expect(JSON.parse(await anfragen(attrappe)[0]!.text())).toEqual({
      einladungscode: CODE,
      anmeldename: "jonas",
      passwort: "Bratkartoffeln-mit-Ei",
    });
  });

  it("prüft die Wiederholung des Passworts vor dem Senden", async () => {
    const attrappe = bildeApiNach({});
    const angemeldet = vi.fn();
    render(<EinladungAnnehmen angemeldet={angemeldet} />);
    ausfuellen("Bratkartoffeln-ohne-Ei");
    expect((await screen.findByRole("alert")).textContent).toContain(
      "Die beiden Passwörter stimmen nicht überein.",
    );
    expect(anfragen(attrappe)).toEqual([]);
    expect(angemeldet).not.toHaveBeenCalled();
  });

  it("zeigt die Meldung des Servers bei falschem oder abgelaufenem Code", async () => {
    bildeApiNach({
      "POST /api/einladung/annahme": new Response(JSON.stringify({ detail: CODE_FALSCH }), {
        status: 403,
        headers: { "Content-Type": "application/json" },
      }),
    });
    const angemeldet = vi.fn();
    render(<EinladungAnnehmen angemeldet={angemeldet} />);
    ausfuellen();
    expect((await screen.findByRole("alert")).textContent).toContain(CODE_FALSCH);
    expect(angemeldet).not.toHaveBeenCalled();
  });

  it("überlässt dem Passwortmanager die richtigen Felder", () => {
    bildeApiNach({});
    render(<EinladungAnnehmen angemeldet={() => {}} />);
    expect(screen.getByLabelText("Einladungscode").getAttribute("autocomplete")).toBe("off");
    expect(screen.getByLabelText("Anmeldename").getAttribute("autocomplete")).toBe("username");
    for (const feld of ["Passwort", "Passwort wiederholen"]) {
      expect(screen.getByLabelText(feld).getAttribute("autocomplete")).toBe("new-password");
    }
  });

  it("hat keine automatisch erkennbaren Barrieren", async () => {
    bildeApiNach({});
    const { container } = render(<EinladungAnnehmen angemeldet={() => {}} />);
    expect(await barrieren(container)).toEqual([]);
  });
});
