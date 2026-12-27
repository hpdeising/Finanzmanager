// SPDX-License-Identifier: AGPL-3.0-or-later
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { anfragen, barrieren, bildeApiNach } from "../../testhilfen";
import { Importe } from "./Importe";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  window.location.hash = "";
});

const LAUF = {
  id: "3c9d2b1a-0f4e-4d8c-9b7a-6e5f4d3c2b1a",
  format: "camt053",
  profil_name: null,
  wertstellung_aus: "buchungstag",
  umsaetze_gelesen: 12,
  angelegt_am: "2026-11-29T10:00:00Z",
  abgeschlossen_am: null,
};
const PROFIL = {
  id: "7a6b5c4d-3e2f-4a1b-9c8d-7e6f5a4b3c2d",
  name: "Beispielbank",
  spalte_buchungstag: "Buchungstag",
  spalte_betrag: "Betrag",
  spalten_verwendungszweck: ["Verwendungszweck"],
  spalte_valuta: null,
  spalte_gegen_name: null,
  spalte_gegen_iban: null,
  spalte_saldo: null,
  trennzeichen: ";",
  kodierung: "utf-8",
  datumsformat: "%d.%m.%Y",
  dezimaltrennzeichen: ",",
  tausendertrennzeichen: ".",
  kopfzeilen_ueberspringen: 0,
};

describe("Importe", () => {
  it("listet bisherige Importe mit Link", async () => {
    bildeApiNach({ "/api/import/laeufe": [LAUF], "/api/import/csv-profile": [] });
    render(<Importe />);
    const links = await screen.findAllByRole("link");
    expect(links.some((l) => l.getAttribute("href") === `#/importe/${LAUF.id}`)).toBe(true);
    expect(screen.getByText("Offen")).toBeTruthy();
    expect(screen.getByText("12")).toBeTruthy();
  });

  it("lädt die Datei roh hoch, Wertstellung aus dem Buchungstag als Voreinstellung", async () => {
    const attrappe = bildeApiNach({
      "GET /api/import/laeufe": [],
      "/api/import/csv-profile": [],
      "POST /api/import/laeufe": { ...LAUF, zeilen: [] },
    });
    render(<Importe />);
    await screen.findByText("Noch kein Import.");
    const datei = new File(["<Document/>"], "auszug.xml", { type: "text/xml" });
    fireEvent.change(screen.getByLabelText("Datei"), { target: { files: [datei] } });
    // happy-dom hält ein Pflichtfeld für Dateien auch mit Datei für ungültig; deshalb submit.
    fireEvent.submit(screen.getByRole("form", { name: "Datei hochladen" }));
    await waitFor(() => expect(window.location.hash).toBe(`#/importe/${LAUF.id}`));
    const hochgeladen = anfragen(attrappe).find((a) => a.method === "POST");
    expect(hochgeladen).toBeDefined();
    const url = new URL(hochgeladen!.url);
    expect(url.searchParams.get("dateiformat")).toBe("camt053");
    expect(url.searchParams.get("wertstellung_aus")).toBe("buchungstag");
    expect(url.searchParams.has("profil_id")).toBe(false);
    expect(hochgeladen!.headers.get("content-type")).toBe("application/octet-stream");
    expect(await hochgeladen!.text()).toBe("<Document/>");
  });

  it("verlangt bei CSV ein Profil", async () => {
    bildeApiNach({ "/api/import/laeufe": [], "/api/import/csv-profile": [PROFIL] });
    render(<Importe />);
    await screen.findByText("Noch kein Import.");
    expect(screen.queryByLabelText("CSV-Profil")).toBeNull();
    fireEvent.change(screen.getByLabelText("Format"), { target: { value: "csv" } });
    const auswahl = screen.getByLabelText("CSV-Profil");
    expect(auswahl.hasAttribute("required")).toBe(true);
    expect(screen.getAllByRole("option", { name: "Beispielbank" }).length).toBe(1);
  });

  it("hat keine automatisch erkennbaren Barrieren", async () => {
    bildeApiNach({ "/api/import/laeufe": [LAUF], "/api/import/csv-profile": [PROFIL] });
    const { container } = render(<Importe />);
    await screen.findByText("Offen");
    expect(await barrieren(container)).toEqual([]);
  });
});
