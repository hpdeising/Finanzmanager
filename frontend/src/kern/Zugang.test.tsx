// SPDX-License-Identifier: AGPL-3.0-or-later
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { anfragen, barrieren, bildeApiNach } from "../testhilfen";
import { Zugang } from "./Zugang";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const SITZUNG = {
  eingerichtet: true,
  angemeldet: true,
  anmeldename: "erika",
  csrf_token: "d".repeat(64),
  wiederherstellung_bestaetigt: true,
};

function aendern(wiederholung = "Bratkartoffeln-mit-Ei") {
  fireEvent.change(screen.getByLabelText("Bisheriges Passwort"), {
    target: { value: "Kartoffelsalat-42" },
  });
  fireEvent.change(screen.getByLabelText("Neues Passwort"), {
    target: { value: "Bratkartoffeln-mit-Ei" },
  });
  fireEvent.change(screen.getByLabelText("Neues Passwort wiederholen"), {
    target: { value: wiederholung },
  });
  fireEvent.click(screen.getByRole("button", { name: "Passwort ändern" }));
}

describe("Zugang", () => {
  it("ändert das Passwort und übernimmt die neue Sitzung", async () => {
    const attrappe = bildeApiNach({ "POST /api/zugang/passwort": SITZUNG });
    const geaendert = vi.fn();
    render(<Zugang geaendert={geaendert} neuerSchluessel={() => {}} />);
    aendern();
    await waitFor(() => expect(geaendert).toHaveBeenCalledWith(SITZUNG));
    expect(JSON.parse(await anfragen(attrappe)[0]!.text())).toEqual({
      passwort: "Kartoffelsalat-42",
      neues_passwort: "Bratkartoffeln-mit-Ei",
    });
    expect(screen.getByRole("status").textContent).toContain("Das Passwort ist geändert.");
    expect((screen.getByLabelText("Bisheriges Passwort") as HTMLInputElement).value).toBe("");
  });

  it("prüft die Wiederholung, bevor es sendet", () => {
    const attrappe = bildeApiNach({});
    render(<Zugang geaendert={() => {}} neuerSchluessel={() => {}} />);
    aendern("Bratkartoffeln-ohne-Ei");
    expect(screen.getByRole("alert").textContent).toContain("stimmen nicht überein");
    expect(attrappe).not.toHaveBeenCalled();
  });

  it("meldet ein falsches bisheriges Passwort", async () => {
    bildeApiNach({
      "POST /api/zugang/passwort": new Response(
        JSON.stringify({ detail: "Das Passwort stimmt nicht." }),
        { status: 403, headers: { "Content-Type": "application/json" } },
      ),
    });
    const geaendert = vi.fn();
    render(<Zugang geaendert={geaendert} neuerSchluessel={() => {}} />);
    aendern();
    expect((await screen.findByRole("alert")).textContent).toContain("Das Passwort stimmt nicht.");
    expect(geaendert).not.toHaveBeenCalled();
  });

  it("erzeugt einen neuen Wiederherstellungsschlüssel", async () => {
    bildeApiNach({
      "POST /api/zugang/wiederherstellungsschluessel": {
        wiederherstellungsschluessel: "ABCD-EFGH-IJKL-MNOP-QRST-UVWX-YZ23-4567",
      },
    });
    const neuerSchluessel = vi.fn();
    render(<Zugang geaendert={() => {}} neuerSchluessel={neuerSchluessel} />);
    fireEvent.change(screen.getByLabelText("Dein Passwort"), {
      target: { value: "Kartoffelsalat-42" },
    });
    fireEvent.click(
      screen.getByRole("button", { name: "Neuen Wiederherstellungsschlüssel erzeugen" }),
    );
    await waitFor(() =>
      expect(neuerSchluessel).toHaveBeenCalledWith("ABCD-EFGH-IJKL-MNOP-QRST-UVWX-YZ23-4567"),
    );
  });

  it("hat keine automatisch erkennbaren Barrieren", async () => {
    bildeApiNach({});
    const { container } = render(<Zugang geaendert={() => {}} neuerSchluessel={() => {}} />);
    expect(await barrieren(container)).toEqual([]);
  });
});
