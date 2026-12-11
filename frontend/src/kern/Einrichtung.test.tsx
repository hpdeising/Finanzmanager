// SPDX-License-Identifier: AGPL-3.0-or-later
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { anfragen, barrieren, bildeApiNach } from "../testhilfen";
import { Einrichtung } from "./Einrichtung";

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

function ausfuellen(wiederholung = "Kartoffelsalat-42") {
  fireEvent.change(screen.getByLabelText("Einmalcode"), { target: { value: "KXRT-4M9P-ZW7Q" } });
  fireEvent.change(screen.getByLabelText("Bundesland"), { target: { value: "SH" } });
  fireEvent.change(screen.getByLabelText("Anmeldename"), { target: { value: "erika" } });
  fireEvent.change(screen.getByLabelText("Passwort"), { target: { value: "Kartoffelsalat-42" } });
  fireEvent.change(screen.getByLabelText("Passwort wiederholen"), {
    target: { value: wiederholung },
  });
  fireEvent.click(screen.getByRole("button", { name: "Haushalt einrichten" }));
}

describe("Einrichtung", () => {
  it("legt Haushalt und ersten Benutzer an", async () => {
    const attrappe = bildeApiNach({ "POST /api/haushalt": SITZUNG });
    const fertig = vi.fn();
    render(<Einrichtung fertig={fertig} />);
    ausfuellen();
    await waitFor(() => expect(fertig).toHaveBeenCalledWith(SITZUNG));
    expect(JSON.parse(await anfragen(attrappe)[0]!.text())).toEqual({
      bundesland: "SH",
      anmeldename: "erika",
      passwort: "Kartoffelsalat-42",
      einmalcode: "KXRT-4M9P-ZW7Q",
    });
  });

  it("nennt die Stelle, an der der Einmalcode steht", () => {
    bildeApiNach({});
    render(<Einrichtung fertig={() => {}} />);
    const feld = screen.getByLabelText("Einmalcode");
    expect(feld.hasAttribute("required")).toBe(true);
    expect(feld.getAttribute("autocomplete")).toBe("off");
    expect(feld.getAttribute("spellcheck")).toBe("false");
    expect(screen.getByText(/zeigt install\.sh .* im Terminal an/)).toBeTruthy();
  });

  it("zeigt die Meldung bei falschem Einmalcode", async () => {
    bildeApiNach({
      "POST /api/haushalt": new Response(JSON.stringify({ detail: "Der Einmalcode stimmt nicht." }), {
        status: 403,
        headers: { "content-type": "application/json" },
      }),
    });
    const fertig = vi.fn();
    render(<Einrichtung fertig={fertig} />);
    ausfuellen();
    expect((await screen.findByRole("alert")).textContent).toContain("Der Einmalcode stimmt nicht.");
    expect(fertig).not.toHaveBeenCalled();
  });

  it("sendet nichts, wenn die Passwörter nicht übereinstimmen", async () => {
    const attrappe = bildeApiNach({ "POST /api/haushalt": SITZUNG });
    const fertig = vi.fn();
    render(<Einrichtung fertig={fertig} />);
    ausfuellen("Kartoffelsalat-43");
    expect((await screen.findByRole("alert")).textContent).toContain("stimmen nicht überein");
    expect(attrappe).not.toHaveBeenCalled();
    expect(fertig).not.toHaveBeenCalled();
  });

  it("verlangt mindestens 12 Zeichen und ein neues Passwort", () => {
    bildeApiNach({});
    render(<Einrichtung fertig={() => {}} />);
    const passwort = screen.getByLabelText("Passwort");
    expect(passwort.getAttribute("minlength")).toBe("12");
    expect(passwort.getAttribute("autocomplete")).toBe("new-password");
    expect(screen.getByText(/Mindestens 12 Zeichen/)).toBeTruthy();
  });

  it("hat keine automatisch erkennbaren Barrieren", async () => {
    bildeApiNach({});
    const { container } = render(<Einrichtung fertig={() => {}} />);
    expect(await barrieren(container)).toEqual([]);
  });
});
