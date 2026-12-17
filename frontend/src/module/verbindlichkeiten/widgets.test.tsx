// SPDX-License-Identifier: AGPL-3.0-or-later
import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { widgetKomponente } from "../../kern/dashboard/register";
import { barrieren, bildeApiNach } from "../../testhilfen";
import "./widgets";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const D = "/api/verbindlichkeiten/dashboard";
const AKTE = {
  id: "0b6c1e9e-8a8f-4c55-9a55-1f0d6f3c2b11",
  glaeubiger_name: "Muster Inkasso",
  aktenzeichen: "AZ-7",
};
const ANTWORTEN = {
  [`${D}/restschuld`]: {
    hauptforderung: "1000.00",
    zinsen: "12.34",
    kosten: "50.00",
    gesamt: "1062.34",
    nicht_berechnet: 1,
  },
  [`${D}/fristen`]: [
    {
      akte: AKTE,
      frist: {
        name: "Einspruch gegen Vollstreckungsbescheid",
        norm: "§ 700 Abs. 1, § 339 Abs. 1 ZPO",
        ende: "2025-07-04",
        art: "notfrist",
        hinweis: null,
      },
      ampel: "rot",
      tage_bis: 2,
    },
  ],
  [`${D}/raten`]: [
    {
      akte: AKTE,
      gezahlt: "200.00",
      restschuld: "800.00",
      fortschritt: 20,
      laufende_rate: "10.00",
      vergleichsrate: null,
      deckt_zinszuwachs_nicht: true,
    },
  ],
  [`${D}/zinszuwachs`]: { gesamt: "4.11", je_akte: [{ akte: AKTE, betrag: "4.11" }] },
  [`${D}/status`]: { anzahl: [{ status: "tituliert", anzahl: 2 }], nicht_berechnet: 0 },
  [`${D}/nachwirkung`]: {
    aufgaben: [
      {
        akte: AKTE,
        typ: "quittung_anfordern",
        norm: "§ 368 BGB",
        faellig_ab: "2025-06-01",
        information: false,
      },
    ],
    loeschdaten: [{ akte: AKTE, tag: "2027-07-01", norm: "§ 882e Abs. 1 ZPO" }],
  },
  [`${D}/wiedervorlagen`]: [
    {
      id: "6e5d4c3b-2a19-4807-b6f5-e4d3c2b1a098",
      betreff: "Antwort zum Vergleichsangebot",
      kategorie: "frist_gegenseite",
      faellig_am: "2025-06-28",
      stand: "ueberfaellig",
      tage_bis: -3,
      akte: AKTE,
      glaeubiger: { id: "1f2e3d4c-5b6a-4978-8695-a4b3c2d1e0f9", name: "Muster Inkasso" },
    },
    {
      id: "7f6e5d4c-3b2a-4190-8f7e-6d5c4b3a2918",
      betreff: "Auskunft angefordert",
      kategorie: "wiedervorlage",
      faellig_am: "2025-07-05",
      stand: "bald",
      tage_bis: 4,
      akte: null,
      glaeubiger: { id: "2a3b4c5d-6e7f-4809-9a1b-2c3d4e5f6a7b", name: "Beispiel Bank" },
    },
  ],
};

function zeige(name: string) {
  const Komponente = widgetKomponente(`verbindlichkeiten.${name}`);
  if (Komponente === undefined) {
    throw new Error(`Widget ${name} ist nicht registriert.`);
  }
  bildeApiNach(ANTWORTEN);
  return render(<Komponente titel={name} pfad={`${D}/${name}`} />);
}

describe("Widgets des Moduls Verbindlichkeiten", () => {
  it("Restschuld nach Gruppen, Beträge als Text", async () => {
    zeige("restschuld");
    expect(await screen.findByText("1.062,34 €")).toBeTruthy();
    expect(screen.getByText("12,34 €")).toBeTruthy();
    expect(screen.getByText(/1 Akte ohne Berechnung/)).toBeTruthy();
  });

  it("Fristen mit Ampel in Worten und Link zur Akte", async () => {
    zeige("fristen");
    expect(await screen.findByText("Rot")).toBeTruthy();
    expect(screen.getByText(/noch 2 Tage/)).toBeTruthy();
    expect(screen.getByRole("link", { name: /Muster Inkasso/ }).getAttribute("href")).toBe(
      `#/akten/${AKTE.id}`,
    );
  });

  it("Raten mit Fortschritt und Warnung", async () => {
    zeige("raten");
    expect(await screen.findByText("20 %")).toBeTruthy();
    expect(screen.getByText("Rate deckt Zinszuwachs nicht")).toBeTruthy();
  });

  it("Raten kompakt in vier Spalten; der Fortschritt steht unter dem Gezahlten", async () => {
    zeige("raten");
    await screen.findByText("20 %");
    const kopf = screen.getAllByRole("columnheader").map((z) => z.textContent);
    expect(kopf).toEqual(["Akte", "Gezahlt", "Restschuld", "Rate"]);
    const gezahlt = screen.getByText("20 %").closest("td");
    expect(gezahlt?.textContent).toContain("200,00 €");
    // Name und Aktenzeichen bilden einen Link; das Aktenzeichen trennt nicht am Bindestrich.
    const link = screen.getByRole("link", { name: "Muster Inkasso (AZ-7)" });
    expect(link.querySelector(".fm-ungetrennt")?.textContent).toBe("(AZ-7)");
  });

  it("Raten nennen die Rate eines vereinbarten Vergleichs (E-58)", async () => {
    const Raten = widgetKomponente("verbindlichkeiten.raten")!;
    bildeApiNach({
      [`${D}/raten`]: [
        {
          akte: AKTE,
          gezahlt: "0.00",
          restschuld: "800.00",
          fortschritt: 0,
          laufende_rate: null,
          vergleichsrate: "25.00",
          deckt_zinszuwachs_nicht: false,
        },
      ],
    });
    render(<Raten titel="raten" pfad={`${D}/raten`} />);
    const zelle = (await screen.findByText(/Vergleich: 25,00 €/)).closest("td")!;
    // Kein Strich, wenn die Rate des Vergleichs dasteht.
    expect(zelle.textContent).toBe("Vergleich: 25,00 €");
  });

  it("Zinszuwachs pro Monat", async () => {
    zeige("zinszuwachs");
    expect((await screen.findAllByText("4,11 €")).length).toBe(2);
  });

  it("Akten nach Status", async () => {
    zeige("status");
    expect(await screen.findByText("Tituliert")).toBeTruthy();
    expect(screen.getByText("2")).toBeTruthy();
  });

  it("Nachwirkung mit offenen Aufgaben und Löschdaten", async () => {
    zeige("nachwirkung");
    expect(await screen.findByText(/Quittung/)).toBeTruthy();
    expect(screen.getByText(/01\.07\.2027/)).toBeTruthy();
  });

  it("Wiedervorlagen: eingetragen, überfällige oben, an Akte oder Gläubiger", async () => {
    zeige("wiedervorlagen");
    expect(await screen.findByText("Überfällig")).toBeTruthy();
    const zeilen = [...document.querySelectorAll("tbody tr")].map((tr) =>
      [...tr.querySelectorAll("td")].map((td) => td.textContent),
    );
    expect(zeilen).toEqual([
      [
        "Überfällig",
        "Antwort zum VergleichsangebotEingetragene Frist der Gegenseite",
        "Muster Inkasso (AZ-7)",
        "28.06.2025, seit 3 Tagen",
      ],
      [
        "Bald fällig",
        "Auskunft angefordertWiedervorlage",
        "Beispiel Bank (am Gläubiger)",
        "05.07.2025, noch 4 Tage",
      ],
    ]);
    expect(screen.getByRole("link", { name: /Beispiel Bank/ }).getAttribute("href")).toBe(
      "#/glaeubiger/2a3b4c5d-6e7f-4809-9a1b-2c3d4e5f6a7b",
    );
    // Eine Wiedervorlage heißt nie „Frist“ ohne „eingetragen“ (E-57).
    expect(screen.getByText(/eingetragen, keine berechneten Fristen/)).toBeTruthy();
  });

  it.each([
    "restschuld",
    "fristen",
    "raten",
    "zinszuwachs",
    "status",
    "nachwirkung",
    "wiedervorlagen",
  ])("%s hat keine automatisch erkennbaren Barrieren", async (name) => {
    const { container } = zeige(name);
    await screen.findAllByText(/./);
    await new Promise((r) => setTimeout(r, 20));
    expect(await barrieren(container)).toEqual([]);
  });
});
