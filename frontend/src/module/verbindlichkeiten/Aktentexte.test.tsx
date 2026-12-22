// SPDX-License-Identifier: AGPL-3.0-or-later
// Rechtsgrund, Notiz und Einschätzung an der Akte (Fachkonzept Kap. 4.5, 11.1; E-57, E-62).
// Alle Texte sind erfunden.
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { anfragen, barrieren, bildeApiNach } from "../../testhilfen";
import { Aktentexte } from "./Aktentexte";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

const ID = "0b6c1e9e-8a8f-4c55-9a55-1f0d6f3c2b11";
const PFAD = `/api/verbindlichkeiten/akten/${ID}/texte`;
const TEXTE = {
  rechtsgrund: "Kaufvertrag vom 02.01.2023",
  notiz: "Erste Zeile\nZweite Zeile",
  einschaetzung: null,
  nicht_lesbar: [],
};

function werte(): (string | null)[] {
  return [...document.querySelectorAll("dd")].map((d) => d.textContent);
}

describe("Aktentexte", () => {
  it("zeigt die Texte, ein leerer als Strich", async () => {
    bildeApiNach({ [PFAD]: TEXTE });
    render(<Aktentexte akteId={ID} bearbeiten />);
    expect(await screen.findByText("Kaufvertrag vom 02.01.2023")).toBeTruthy();
    expect(werte()).toEqual(["Kaufvertrag vom 02.01.2023", "Erste Zeile\nZweite Zeile", "–"]);
    expect([...document.querySelectorAll("dt")].map((d) => d.textContent)).toEqual([
      "Rechtsgrund",
      "Notiz",
      "Einschätzung",
    ]);
    // Notiz und Einschätzung auf sechs Zeilen gekürzt, der Rechtsgrund auf zwei.
    expect(screen.getByText("Kaufvertrag vom 02.01.2023").className).toMatch(/fm-kurz-2/);
    expect(screen.getByText(/^Erste Zeile/).className).toMatch(/fm-mehrzeilig.*fm-kurz-6/);
    expect(await barrieren(document.body)).toEqual([]);
  });

  it("zeigt eine lange Notiz erst auf Wunsch ganz", async () => {
    // happy-dom misst nicht: Die gekürzte Notiz ist hier höher als ihr Rahmen.
    vi.spyOn(HTMLElement.prototype, "scrollHeight", "get").mockImplementation(function (
      this: HTMLElement,
    ) {
      return this.classList.contains("fm-kurz-6") && /Zweite/.test(this.textContent ?? "")
        ? 200
        : 40;
    });
    vi.spyOn(HTMLElement.prototype, "clientHeight", "get").mockReturnValue(40);
    bildeApiNach({ [PFAD]: TEXTE });
    render(<Aktentexte akteId={ID} bearbeiten />);
    const knopf = await screen.findByRole("button", { name: "Ganzen Text anzeigen" });
    const notiz = document.getElementById(knopf.getAttribute("aria-controls") ?? "")!;
    expect(notiz.textContent).toBe("Erste Zeile\nZweite Zeile");
    fireEvent.click(knopf);
    expect(notiz.className).not.toMatch(/fm-kurz-6/);
    expect(knopf.getAttribute("aria-expanded")).toBe("true");
    expect(screen.getAllByRole("button", { name: /Ganzen Text|Weniger/ })).toHaveLength(1);
  });

  it("zeigt einen Text, der sich nicht öffnen lässt, als „nicht lesbar“", async () => {
    bildeApiNach({ [PFAD]: { ...TEXTE, notiz: null, nicht_lesbar: ["notiz"] } });
    render(<Aktentexte akteId={ID} bearbeiten />);
    expect(await screen.findByText("nicht lesbar")).toBeTruthy();
    expect(werte()).toEqual(["Kaufvertrag vom 02.01.2023", "nicht lesbar", "–"]);
  });

  it("bietet mit der Stufe „lesen“ kein Bearbeiten an", async () => {
    bildeApiNach({ [PFAD]: TEXTE });
    render(<Aktentexte akteId={ID} bearbeiten={false} />);
    await screen.findByText("Kaufvertrag vom 02.01.2023");
    expect(screen.queryByRole("button", { name: "Bearbeiten" })).toBeNull();
  });

  it("bearbeitet und speichert alle drei Texte", async () => {
    const attrappe = bildeApiNach({
      [PFAD]: TEXTE,
      [`PUT ${PFAD}`]: new Response(null, { status: 204 }),
    });
    render(<Aktentexte akteId={ID} bearbeiten />);
    fireEvent.click(await screen.findByRole("button", { name: "Bearbeiten" }));
    const rechtsgrund = screen.getByRole("textbox", {
      name: /^Rechtsgrund/,
    }) as HTMLTextAreaElement;
    expect(rechtsgrund.value).toBe("Kaufvertrag vom 02.01.2023");
    expect(rechtsgrund.maxLength).toBe(1000);
    expect((screen.getByRole("textbox", { name: /^Notiz/ }) as HTMLTextAreaElement).maxLength).toBe(
      20000,
    );
    const einschaetzung = screen.getByRole("textbox", {
      name: /^Einschätzung/,
    }) as HTMLTextAreaElement;
    expect(einschaetzung.maxLength).toBe(20000);
    expect(einschaetzung.getAttribute("aria-describedby")).toBe("aktentext-einschaetzung-hinweis");
    expect(await barrieren(document.body)).toEqual([]);

    fireEvent.change(einschaetzung, { target: { value: "Wohl verjährt." } });
    fireEvent.click(screen.getByRole("button", { name: "Speichern" }));
    await waitFor(() =>
      expect(anfragen(attrappe).filter((a) => a.method === "PUT")).toHaveLength(1),
    );
    const put = anfragen(attrappe).find((a) => a.method === "PUT")!;
    expect(JSON.parse(await put.text())).toEqual({
      rechtsgrund: "Kaufvertrag vom 02.01.2023",
      notiz: "Erste Zeile\nZweite Zeile",
      einschaetzung: "Wohl verjährt.",
    });
    await waitFor(() => expect(screen.queryByRole("button", { name: "Speichern" })).toBeNull());
    expect(anfragen(attrappe).filter((a) => a.method === "GET")).toHaveLength(2);
  });

  it("verwirft beim Abbrechen", async () => {
    const attrappe = bildeApiNach({ [PFAD]: TEXTE });
    render(<Aktentexte akteId={ID} bearbeiten />);
    fireEvent.click(await screen.findByRole("button", { name: "Bearbeiten" }));
    fireEvent.change(screen.getByRole("textbox", { name: /^Notiz/ }), {
      target: { value: "weg damit" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Abbrechen" }));
    expect(werte()).toEqual(["Kaufvertrag vom 02.01.2023", "Erste Zeile\nZweite Zeile", "–"]);
    expect(anfragen(attrappe).filter((a) => a.method === "PUT")).toHaveLength(0);
  });

  it("warnt beim Bearbeiten, dass Speichern einen unlesbaren Text ersetzt", async () => {
    bildeApiNach({ [PFAD]: { ...TEXTE, notiz: null, nicht_lesbar: ["notiz"] } });
    render(<Aktentexte akteId={ID} bearbeiten />);
    fireEvent.click(await screen.findByRole("button", { name: "Bearbeiten" }));
    expect(screen.getByText(/lässt sich nicht öffnen/)).toBeTruthy();
    expect((screen.getByRole("textbox", { name: /^Notiz/ }) as HTMLTextAreaElement).value).toBe("");
  });

  it("zeigt die Meldung des Backends, wenn Speichern scheitert", async () => {
    bildeApiNach({
      [PFAD]: TEXTE,
      [`PUT ${PFAD}`]: new Response(
        JSON.stringify({ detail: "Diese Akte ist nur zum Lesen freigegeben." }),
        { status: 403, headers: { "Content-Type": "application/json" } },
      ),
    });
    render(<Aktentexte akteId={ID} bearbeiten />);
    fireEvent.click(await screen.findByRole("button", { name: "Bearbeiten" }));
    fireEvent.click(screen.getByRole("button", { name: "Speichern" }));
    expect(await screen.findByText("Diese Akte ist nur zum Lesen freigegeben.")).toBeTruthy();
    expect(screen.getByRole("button", { name: "Speichern" })).toBeTruthy();
  });
});
