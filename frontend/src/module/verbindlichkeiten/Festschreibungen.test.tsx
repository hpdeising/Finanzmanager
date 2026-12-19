// SPDX-License-Identifier: AGPL-3.0-or-later
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { Schemas } from "../../kern/api/client";
import { anfragen, barrieren, bildeApiNach } from "../../testhilfen";
import { festschreibungSperre } from "./Akte";
import { Festschreibungen, tagDanach, vortag, zeitraumText } from "./Festschreibungen";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  vi.useRealTimers();
});

const AKTE = "0b6c1e9e-8a8f-4c55-9a55-1f0d6f3c2b11";
const LISTE = `/api/verbindlichkeiten/akten/${AKTE}/festschreibungen`;

const ERSTE: Schemas["FestschreibungAusgabe"] = {
  id: "f1",
  stichtag: "2024-03-31",
  vorige: null,
  erfasst_am: "2024-04-01T08:00:00Z",
  buchungen: [
    {
      art: "zinslauf",
      korrigiert: null,
      text: "Festschreibung Zinsen bis 31.03.2024",
      posten: [
        { konto: "Zinsaufwand", betrag: "12.34" },
        { konto: "Zinsen Hauptforderung", betrag: "-12.34" },
      ],
    },
  ],
};
const ZWEITE: Schemas["FestschreibungAusgabe"] = {
  id: "f2",
  stichtag: "2024-06-30",
  vorige: "2024-03-31",
  erfasst_am: "2024-07-01T08:00:00Z",
  buchungen: [
    {
      art: "anrechnung",
      korrigiert: "2024-03-31",
      text: "Korrektur Anrechnung bis 31.03.2024",
      posten: [
        { konto: "Hauptforderung", betrag: "200.00" },
        { konto: "Zahlungen", betrag: "-200.00" },
      ],
    },
  ],
};

describe("Hilfen", () => {
  it("rechnet den Tag danach über Monats- und Jahresgrenzen", () => {
    expect(tagDanach("2024-02-28")).toBe("2024-02-29");
    expect(tagDanach("2024-12-31")).toBe("2025-01-01");
  });

  it("nennt den Zeitraum vom Tag nach der vorigen bis zum Stichtag", () => {
    expect(zeitraumText(ERSTE)).toBe("bis 31.03.2024");
    expect(zeitraumText(ZWEITE)).toBe("01.04.2024 bis 30.06.2024");
  });

  it("schlägt den Vortag als Stichtag vor", () => {
    vi.useFakeTimers({ toFake: ["Date"] });
    vi.setSystemTime(new Date(2026, 0, 1, 12));
    expect(vortag()).toBe("2025-12-31");
  });
});

describe("Festschreibungen", () => {
  it("zeigt die Festschreibungen mit Buchungen, Soll und Haben und markiert Korrekturen", async () => {
    bildeApiNach({ [`GET ${LISTE}`]: [ERSTE, ZWEITE] });
    const { container } = render(
      <Festschreibungen akteId={AKTE} bearbeiten={false} sperre={null} fertig={() => {}} />,
    );
    expect(await screen.findByText("Zeitraum bis 31.03.2024")).toBeTruthy();
    expect(screen.getByText("Zeitraum 01.04.2024 bis 30.06.2024")).toBeTruthy();
    expect(screen.getByText("Festschreibung Zinsen bis 31.03.2024")).toBeTruthy();
    expect(screen.getByText("Korrektur zum 31.03.2024")).toBeTruthy();
    // Beträge ohne Vorzeichen, getrennt nach Soll und Haben.
    expect(screen.getAllByText("12,34 €")).toHaveLength(2);
    expect(screen.queryByText(/−/)).toBeNull();
    // Mit Stufe lesen kein Knopf.
    expect(screen.queryByRole("button", { name: "Festschreiben" })).toBeNull();
    expect(await barrieren(container)).toEqual([]);
  });

  it("ohne Festschreibung ein Satz", async () => {
    bildeApiNach({ [`GET ${LISTE}`]: [] });
    render(<Festschreibungen akteId={AKTE} bearbeiten sperre={null} fertig={() => {}} />);
    expect(await screen.findByText("Diese Akte ist noch nicht festgeschrieben.")).toBeTruthy();
  });

  it("schreibt zum gewählten Stichtag fest und lädt neu", async () => {
    const attrappe = bildeApiNach({
      [`GET ${LISTE}`]: [ERSTE],
      [`POST ${LISTE}`]: { id: "f2" },
    });
    const fertig = vi.fn();
    const { container } = render(
      <Festschreibungen akteId={AKTE} bearbeiten sperre={null} fertig={fertig} />,
    );
    await screen.findByText("Zeitraum bis 31.03.2024");
    fireEvent.click(screen.getByRole("button", { name: "Festschreiben" }));
    expect(screen.getByText(/lässt sich nicht rückgängig machen/)).toBeTruthy();
    const feld = screen.getByLabelText("Stichtag");
    expect(feld.getAttribute("min")).toBe("2024-04-01");
    expect(await barrieren(container)).toEqual([]);
    fireEvent.change(feld, { target: { value: "2024-06-30" } });
    fireEvent.click(screen.getByRole("button", { name: "Bis 30.06.2024 festschreiben" }));
    await waitFor(() => expect(fertig).toHaveBeenCalled());
    expect(screen.getByText("Festgeschrieben bis 30.06.2024.")).toBeTruthy();
    const post = anfragen(attrappe).find((a) => a.method === "POST");
    expect(JSON.parse(await post!.text())).toEqual({ stichtag: "2024-06-30" });
    expect(anfragen(attrappe).filter((a) => a.method === "GET")).toHaveLength(2);
  });

  it("zeigt die Ablehnung des Servers", async () => {
    bildeApiNach({
      [`GET ${LISTE}`]: [],
      [`POST ${LISTE}`]: new Response(
        JSON.stringify({ detail: "Der Stichtag liegt höchstens auf dem Vortag (18.12.2026)." }),
        { status: 422, headers: { "Content-Type": "application/json" } },
      ),
    });
    const fertig = vi.fn();
    render(<Festschreibungen akteId={AKTE} bearbeiten sperre={null} fertig={fertig} />);
    await screen.findByText("Diese Akte ist noch nicht festgeschrieben.");
    fireEvent.click(screen.getByRole("button", { name: "Festschreiben" }));
    fireEvent.submit(screen.getByRole("form", { name: "Festschreiben" }));
    expect(await screen.findByText(/höchstens auf dem Vortag/)).toBeTruthy();
    expect(fertig).not.toHaveBeenCalled();
  });

  it("nennt bei Sperre den Grund statt des Knopfs", async () => {
    bildeApiNach({ [`GET ${LISTE}`]: [] });
    render(
      <Festschreibungen
        akteId={AKTE}
        bearbeiten
        sperre="Teile zuerst die Nebenforderung auf."
        fertig={() => {}}
      />,
    );
    expect(await screen.findByText("Teile zuerst die Nebenforderung auf.")).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Festschreiben" })).toBeNull();
  });
});

describe("festschreibungSperre (E-65)", () => {
  const teil = (art: Schemas["Bestandteilart"]) =>
    ({ kennung: art, art }) as Schemas["BestandteilAusgabe"];
  const akte = (merkmale: string[]) =>
    ({ status: { merkmale } }) as unknown as Schemas["AkteDetail"];

  it("sperrt bei Stand übernommen", () => {
    expect(festschreibungSperre(akte(["stand_uebernommen"]), [])).toMatch(/vollständig markiert/);
  });

  it("sperrt bei nicht aufgeteilter Nebenforderung", () => {
    expect(festschreibungSperre(akte([]), [teil("nebenforderung_unaufgeteilt")])).toMatch(
      /Nebenforderung auf/,
    );
  });

  it("sonst keine Sperre", () => {
    expect(festschreibungSperre(akte([]), [teil("hauptforderung")])).toBeNull();
  });
});
