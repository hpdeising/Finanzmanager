// SPDX-License-Identifier: AGPL-3.0-or-later
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { anfragen, barrieren, bildeApiNach } from "../testhilfen";
import { NACH_DEM_UPDATE, Wiederherstellung } from "./Wiederherstellung";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const SCHLUESSEL = "ABCD-EFGH-IJKL-MNOP-QRST-UVWX-YZ23-4567";
const FALSCH = "Der eingegebene Wiederherstellungsschlüssel stimmt nicht.";
const AUFTRAG = "0b5f3c2e-6a1d-4c8e-9f7a-2d4e6b8a0c1f";

function fehler(status: number, detail: string) {
  return new Response(JSON.stringify({ detail }), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

function bestaetigen(eingabe: string) {
  fireEvent.change(screen.getByLabelText("Schlüssel zur Bestätigung eingeben"), {
    target: { value: eingabe },
  });
  fireEvent.click(screen.getByRole("button", { name: "Sicherung bestätigen" }));
}

describe("Wiederherstellungsschlüssel", () => {
  it("zeigt den Schlüssel und bestätigt die Sicherung durch erneute Eingabe", async () => {
    const attrappe = bildeApiNach({
      "POST /api/zugang/wiederherstellungsschluessel/bestaetigung": { sicherungsauftrag: AUFTRAG },
    });
    const bestaetigt = vi.fn();
    render(<Wiederherstellung schluessel={SCHLUESSEL} bestaetigt={bestaetigt} neu={() => {}} />);
    expect(screen.getByText(SCHLUESSEL)).toBeTruthy();
    bestaetigen(SCHLUESSEL.toLowerCase());
    await waitFor(() => expect(bestaetigt).toHaveBeenCalledExactlyOnceWith(AUFTRAG));
    expect(JSON.parse(await anfragen(attrappe)[0]!.text())).toEqual({
      wiederherstellungsschluessel: SCHLUESSEL.toLowerCase(),
    });
  });

  it("sagt nach dem Update, dass der bisherige Schlüssel nur noch ältere Sicherungen öffnet", () => {
    bildeApiNach({});
    render(
      <Wiederherstellung schluessel={SCHLUESSEL} bestaetigt={() => {}} neu={() => {}} umgestellt />,
    );
    expect(screen.getByText(NACH_DEM_UPDATE)).toBeTruthy();
    expect(NACH_DEM_UPDATE).toContain("öffnet nur noch ältere Sicherungen");
  });

  it("schweigt ohne Update über den bisherigen Schlüssel", () => {
    bildeApiNach({});
    render(<Wiederherstellung schluessel={SCHLUESSEL} bestaetigt={() => {}} neu={() => {}} />);
    expect(screen.queryByText(NACH_DEM_UPDATE)).toBeNull();
  });

  it("meldet eine falsche Eingabe und bleibt auf der Seite", async () => {
    bildeApiNach({
      "POST /api/zugang/wiederherstellungsschluessel/bestaetigung": fehler(422, FALSCH),
    });
    const bestaetigt = vi.fn();
    render(<Wiederherstellung schluessel={SCHLUESSEL} bestaetigt={bestaetigt} neu={() => {}} />);
    bestaetigen("AAAA-AAAA-AAAA-AAAA-AAAA-AAAA-AAAA-AAAA");
    expect((await screen.findByRole("alert")).textContent).toContain(FALSCH);
    expect(bestaetigt).not.toHaveBeenCalled();
    expect(screen.getByText(SCHLUESSEL)).toBeTruthy();
  });

  it("erzeugt ohne Schlüssel im Speicher mit dem Passwort einen neuen", async () => {
    const attrappe = bildeApiNach({
      "POST /api/zugang/wiederherstellungsschluessel": { wiederherstellungsschluessel: SCHLUESSEL },
    });
    const neu = vi.fn();
    render(<Wiederherstellung schluessel={null} bestaetigt={() => {}} neu={neu} />);
    expect(screen.queryByText(SCHLUESSEL)).toBeNull();
    fireEvent.change(screen.getByLabelText("Dein Passwort"), {
      target: { value: "Kartoffelsalat-42" },
    });
    fireEvent.click(
      screen.getByRole("button", { name: "Neuen Wiederherstellungsschlüssel erzeugen" }),
    );
    await waitFor(() => expect(neu).toHaveBeenCalledWith(SCHLUESSEL));
    expect(JSON.parse(await anfragen(attrappe)[0]!.text())).toEqual({
      passwort: "Kartoffelsalat-42",
    });
  });

  it("meldet ein falsches Passwort und leert das Feld", async () => {
    bildeApiNach({
      "POST /api/zugang/wiederherstellungsschluessel": fehler(403, "Das Passwort stimmt nicht."),
    });
    const neu = vi.fn();
    render(<Wiederherstellung schluessel={null} bestaetigt={() => {}} neu={neu} />);
    fireEvent.change(screen.getByLabelText("Dein Passwort"), { target: { value: "falsch" } });
    fireEvent.click(
      screen.getByRole("button", { name: "Neuen Wiederherstellungsschlüssel erzeugen" }),
    );
    expect((await screen.findByRole("alert")).textContent).toContain("Das Passwort stimmt nicht.");
    expect((screen.getByLabelText("Dein Passwort") as HTMLInputElement).value).toBe("");
    expect(neu).not.toHaveBeenCalled();
  });

  it("hat keine automatisch erkennbaren Barrieren", async () => {
    bildeApiNach({});
    const mit = render(
      <Wiederherstellung schluessel={SCHLUESSEL} bestaetigt={() => {}} neu={() => {}} umgestellt />,
    );
    expect(await barrieren(mit.container)).toEqual([]);
    cleanup();
    const ohne = render(
      <Wiederherstellung schluessel={null} bestaetigt={() => {}} neu={() => {}} />,
    );
    expect(await barrieren(ohne.container)).toEqual([]);
  });
});
