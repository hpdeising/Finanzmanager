// SPDX-License-Identifier: AGPL-3.0-or-later
// Blatt einer Excel-Datei wählen (Fachkonzept Kap. 8, E-79). Alle Daten sind erfunden.
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { anfragen, barrieren, bildeApiNach } from "./testhilfen";
import { Einlesen } from "./module/depot/Einlesen";
import { Kontoauszug } from "./module/konten/Kontoauszug";
import { Importe } from "./kern/import/Importe";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  window.location.hash = "";
});

const BLAETTER = [
  { nummer: 1, name: "Notizen" },
  { nummer: 3, name: "Umsätze" },
];
const EXCEL = new File(["PK Mappe"], "auszug.csv", { type: "text/csv" });
const CSV = new File(["a;b"], "auszug.csv", { type: "text/csv" });
const BLATTPFAD = "/api/import/blaetter";

const waehle = (datei: File) =>
  fireEvent.change(screen.getByLabelText("Datei"), { target: { files: [datei] } });
const zu = (attrappe: ReturnType<typeof bildeApiNach>, ende: string) =>
  anfragen(attrappe).filter((a) => a.method === "POST" && new URL(a.url).pathname.endsWith(ende));
const blaetter = () =>
  [...screen.getByLabelText<HTMLSelectElement>("Blatt").options].map((o) => o.text);

describe("Blatt einer Excel-Datei", () => {
  it("bietet beim Import für Akten die Blätter an und schickt nur die Nummer mit", async () => {
    const attrappe = bildeApiNach({
      "/api/import/laeufe": [],
      "/api/import/csv-profile": [],
      [BLATTPFAD]: BLAETTER,
    });
    const { container } = render(<Importe />);
    await screen.findByText("Noch kein Import.");
    waehle(EXCEL);
    await screen.findByLabelText("Blatt");
    expect(blaetter()).toEqual(["Passendes Blatt suchen", "Notizen", "Umsätze"]);
    expect(await barrieren(container)).toEqual([]);
    fireEvent.change(screen.getByLabelText("Blatt"), { target: { value: "3" } });
    fireEvent.submit(screen.getByRole("form", { name: "Datei hochladen" }));
    await waitFor(() => expect(zu(attrappe, "/laeufe")).toHaveLength(1));
    expect(new URL(zu(attrappe, "/laeufe")[0]!.url).searchParams.get("blatt")).toBe("3");
    // Eine andere Datei beginnt ohne Auswahl.
    waehle(CSV);
    await waitFor(() => expect(screen.queryByLabelText("Blatt")).toBeNull());
    fireEvent.submit(screen.getByRole("form", { name: "Datei hochladen" }));
    await waitFor(() => expect(zu(attrappe, "/laeufe")).toHaveLength(2));
    expect(new URL(zu(attrappe, "/laeufe")[1]!.url).searchParams.has("blatt")).toBe(false);
  });

  it("fragt nicht bei CSV und nicht bei nur einem Blatt", async () => {
    const attrappe = bildeApiNach({
      "/api/import/laeufe": [],
      "/api/import/csv-profile": [],
      [BLATTPFAD]: BLAETTER.slice(0, 1),
    });
    render(<Importe />);
    waehle(CSV);
    await new Promise((fertig) => setTimeout(fertig, 20));
    expect(zu(attrappe, "/blaetter")).toHaveLength(0);
    waehle(EXCEL);
    await waitFor(() => expect(zu(attrappe, "/blaetter")).toHaveLength(1));
    await new Promise((fertig) => setTimeout(fertig, 20));
    expect(screen.queryByLabelText("Blatt")).toBeNull();
  });

  it("erkennt einen Kontoauszug auf dem gewählten Blatt neu", async () => {
    const attrappe = bildeApiNach({
      "/api/konten/bankkonten": [],
      "/api/import/csv-profile": [],
      "/api/konten/auszuege/erkennen": { format: "revolut" },
      [BLATTPFAD]: BLAETTER,
    });
    const { container } = render(<Kontoauszug />);
    await screen.findByLabelText("Datei");
    waehle(EXCEL);
    fireEvent.change(await screen.findByLabelText("Blatt"), { target: { value: "3" } });
    await waitFor(() => expect(zu(attrappe, "/erkennen")).toHaveLength(2));
    const [erst, dann] = await Promise.all(
      zu(attrappe, "/erkennen").map((a) => a.clone().json() as Promise<{ blatt?: number }>),
    );
    expect([erst!.blatt, dann!.blatt]).toEqual([undefined, 3]);
    expect(await screen.findByText(/^Das ist ein Kontoauszug von Revolut/)).toBeTruthy();
    expect(screen.getByLabelText<HTMLSelectElement>("Blatt").value).toBe("3");
    expect(await barrieren(container)).toEqual([]);
  });

  it("nimmt das Blatt im Depot in die Vorlage und in die freie Zuordnung mit", async () => {
    const id = "11111111-1111-4111-8111-111111111111";
    const attrappe = bildeApiNach({
      "/api/depot/auszuege/erkennen": { vorlage: "revolut" },
      "/api/depot/csv/spalten": { spalten: [{ name: "Datum", werte: null }], zeilen: 1 },
      "/api/depot/wertpapiere": [],
      "/api/depot/kursabruf": { kann_suchen: false },
      [`/api/depot/depots/${id}/auszug/vorschau`]: new Response("{}", { status: 422 }),
      [BLATTPFAD]: BLAETTER,
    });
    render(<Einlesen depotId={id} uebernommen={vi.fn()} />);
    waehle(EXCEL);
    fireEvent.change(await screen.findByLabelText("Blatt"), { target: { value: "3" } });
    fireEvent.click(screen.getByRole("button", { name: "Spalten lesen" }));
    await waitFor(() => expect(zu(attrappe, "/spalten")).toHaveLength(1));
    expect(await zu(attrappe, "/spalten")[0]!.clone().json()).toMatchObject({ blatt: 3 });
    fireEvent.click(await screen.findByRole("button", { name: /^Mit der Vorlage/ }));
    await waitFor(() => expect(zu(attrappe, "/auszug/vorschau")).toHaveLength(1));
    expect(await zu(attrappe, "/auszug/vorschau")[0]!.clone().json()).toMatchObject({ blatt: 3 });
    // Geht es damit nicht, lässt sich ein anderes Blatt wählen, ohne die Datei neu zu suchen.
    expect((await screen.findByLabelText<HTMLSelectElement>("Blatt")).value).toBe("3");
  });
});
