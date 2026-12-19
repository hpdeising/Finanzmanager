// SPDX-License-Identifier: AGPL-3.0-or-later
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { Schemas } from "../../kern/api/client";
import { anfragen, barrieren, bildeApiNach } from "../../testhilfen";
import { Aufteilung, FehlendeAngaben } from "./StandUebernommen";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const AKTE = "0b6c1e9e-8a8f-4c55-9a55-1f0d6f3c2b11";
const TITEL = "6a5b4c3d-2e1f-4a0b-9c8d-7e6f5a4b3c2d";
const NEBENFORDERUNG: Schemas["BestandteilAusgabe"] = {
  kennung: "nebenforderung",
  art: "nebenforderung_unaufgeteilt",
  betrag: "250.00",
  entstanden_am: null,
  faellig_am: null,
  kenntnis_am: null,
  zinsregeln: [],
  aufgeteilt_am: null,
};
const HAUPTFORDERUNG: Schemas["BestandteilAusgabe"] = {
  ...NEBENFORDERUNG,
  kennung: "hauptforderung",
  art: "hauptforderung",
  betrag: "1000.00",
};

function akte(
  fehlend: Schemas["FehlendeAngabeAusgabe"][],
  stufe = "eigentuemer",
): Schemas["AkteDetail"] {
  return {
    id: AKTE,
    stufe,
    bestandteile: [HAUPTFORDERUNG, NEBENFORDERUNG],
    titel: [{ id: TITEL, art: "vollstreckungsbescheid" }],
    ereignisse: [],
    fehlende_angaben: fehlend,
  } as unknown as Schemas["AkteDetail"];
}

const LEER = { bestandteil: null, titel_id: null, ereignis_id: null };

describe("FehlendeAngaben", () => {
  it("nennt, was fehlt, mit Bezug, und den Hinweis auf Zahlungen", async () => {
    const { container } = render(
      <FehlendeAngaben
        akte={akte([
          { ...LEER, angabe: "aufteilung", bestandteil: "nebenforderung" },
          { ...LEER, angabe: "zinsregel", bestandteil: "hauptforderung" },
          { ...LEER, angabe: "titel_stelle", titel_id: TITEL },
        ])}
        bearbeiten
        fertig={() => {}}
      />,
    );
    expect(screen.getByText("Aufteilung der Nebenforderung in Kosten und Zinsen")).toBeTruthy();
    expect(screen.getByText("Zinsregel der Hauptforderung (Hauptforderung)")).toBeTruthy();
    expect(screen.getByText("Stelle des Titels (Vollstreckungsbescheid)")).toBeTruthy();
    expect(screen.getByText(/Zahlungen aus dem Schriftverkehr nach/)).toBeTruthy();
    expect(await barrieren(container)).toEqual([]);
  });

  it("markiert die Akte als vollständig", async () => {
    const attrappe = bildeApiNach({
      [`POST /api/verbindlichkeiten/akten/${AKTE}/vollstaendig`]: { id: "e1" },
    });
    const fertig = vi.fn();
    render(<FehlendeAngaben akte={akte([])} bearbeiten fertig={fertig} />);
    expect(screen.getByText("Das Programm findet keine fehlende Angabe mehr.")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Als vollständig markieren" }));
    await waitFor(() => expect(fertig).toHaveBeenCalled());
    expect(anfragen(attrappe).map((a) => a.method)).toEqual(["POST"]);
  });

  it("mit Stufe lesen ohne Knopf", () => {
    render(<FehlendeAngaben akte={akte([])} bearbeiten={false} fertig={() => {}} />);
    expect(screen.queryByRole("button", { name: "Als vollständig markieren" })).toBeNull();
  });
});

describe("Aufteilung", () => {
  it("sendet die Teile mit Art, Kennung und Betrag", async () => {
    const attrappe = bildeApiNach({
      [`POST /api/verbindlichkeiten/akten/${AKTE}/nebenforderung-aufteilung`]: {
        id: "e2",
      },
    });
    const fertig = vi.fn();
    const { container } = render(
      <Aufteilung akteId={AKTE} nebenforderung={NEBENFORDERUNG} fertig={fertig} />,
    );
    fireEvent.click(screen.getByRole("button", { name: "Nebenforderung aufteilen" }));
    expect(screen.getByText(/zusammen 250,00 € ergeben/)).toBeTruthy();
    expect(await barrieren(container)).toEqual([]);
    fireEvent.change(screen.getAllByLabelText("Betrag in Euro")[0]!, {
      target: { value: "200" },
    });
    fireEvent.change(screen.getAllByLabelText("Betrag in Euro")[1]!, {
      target: { value: "50" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Aufteilen" }));
    await waitFor(() => expect(fertig).toHaveBeenCalled());
    const post = anfragen(attrappe).find((a) => a.method === "POST");
    expect(JSON.parse(await post!.text())).toEqual({
      kennung: "nebenforderung",
      teile: [
        {
          kennung: "kosten_vorgerichtlich",
          art: "kosten_vorgerichtlich",
          betrag: "200",
          entstanden_am: null,
          faellig_am: null,
          zinsregeln: [],
        },
        {
          kennung: "zinsen",
          art: "zinsen",
          betrag: "50",
          entstanden_am: null,
          faellig_am: null,
          zinsregeln: [],
        },
      ],
    });
  });

  it("zeigt die Ablehnung des Servers, etwa bei falscher Summe", async () => {
    bildeApiNach({
      [`POST /api/verbindlichkeiten/akten/${AKTE}/nebenforderung-aufteilung`]: new Response(
        JSON.stringify({
          detail: "Die Teile ergeben zusammen nicht den Betrag der Nebenforderung.",
        }),
        { status: 422, headers: { "Content-Type": "application/json" } },
      ),
    });
    const fertig = vi.fn();
    render(<Aufteilung akteId={AKTE} nebenforderung={NEBENFORDERUNG} fertig={fertig} />);
    fireEvent.click(screen.getByRole("button", { name: "Nebenforderung aufteilen" }));
    for (const feld of screen.getAllByLabelText("Betrag in Euro")) {
      fireEvent.change(feld, { target: { value: "1" } });
    }
    fireEvent.click(screen.getByRole("button", { name: "Aufteilen" }));
    expect(await screen.findByText(/nicht den Betrag der Nebenforderung/)).toBeTruthy();
    expect(fertig).not.toHaveBeenCalled();
  });
});
