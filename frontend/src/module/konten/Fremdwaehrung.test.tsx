// SPDX-License-Identifier: AGPL-3.0-or-later
// Konten in fremder Währung, Wechselkurse und Umtausch (Fachkonzept Kap. 5.9, E-77). Alle Werte
// sind erfunden.
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { heute } from "../../kern/datum";
import { anfragen, barrieren, bildeApiNach } from "../../testhilfen";
import { Konten } from "./Konten";
import { Kontoauszug } from "./Kontoauszug";
import { Monat, verschoben } from "./Monat";
import { EINKAUF, GIRO, STROM } from "./testkonten";
import type { Konto } from "./texte";
import { Umsaetze } from "./Umsaetze";
import { Wechselkurse } from "./Wechselkurse";
import { Zuordnungsvorschlaege } from "./Zuordnungsvorschlaege";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  window.location.hash = "";
});

const LISTE = "/api/konten/bankkonten";
const KURSE = "/api/wechselkurse";
const ABRUF = "/api/konten/wechselkurse/abruf";
const UMRECHNUNG = { betrag: "100.00", kurs: "1.25", tag: "2026-02-03", eigener: false };
const DOLLAR: Konto = {
  ...GIRO,
  id: "22222222-2222-4222-8222-222222222223",
  name: "Reise",
  iban: null,
  stand: "125.00",
  moegliche_dubletten: 0,
  waehrung: "USD",
  umrechnung: UMRECHNUNG,
};
const DINAR: Konto = {
  ...DOLLAR,
  id: "22222222-2222-4222-8222-222222222224",
  name: "Kasse",
  stand: "5.5",
  waehrung: "KWD",
  umrechnung: null,
};
const STAND = {
  adresse: "https://ezb.example/kurse/",
  zugestimmt: true,
  bis: "2026-02-03",
  eigene: [],
};
const GEKAUFT = {
  ...EINKAUF,
  bankkonto_id: DOLLAR.id,
  waehrung: "USD",
  umrechnung: { ...UMRECHNUNG, betrag: "-10.00" },
};
const PFAD = `/api/konten/umsaetze/${EINKAUF.id}`;
const LEER = () => new Response(null, { status: 204 });
const liste = (umsatz: unknown, weitere: object = {}) => ({
  umsaetze: [umsatz],
  anzahl: 1,
  je_seite: 50,
  eingaenge: "0.00",
  ausgaenge: "-10.00",
  waehrung: "EUR",
  umgerechnet: true,
  ohne_kurs: [],
  ...weitere,
});

async function koerper(attrappe: ReturnType<typeof bildeApiNach>, pfad: string) {
  const treffer = anfragen(attrappe).filter(
    (a) => a.method !== "GET" && new URL(a.url).pathname === pfad,
  );
  return Promise.all(treffer.map(async (a) => JSON.parse(await a.clone().text()) as unknown));
}
const aufrufe = (attrappe: ReturnType<typeof bildeApiNach>) =>
  anfragen(attrappe).map((a) => `${a.method} ${new URL(a.url).pathname}`);
const klicke = async (name: string) => fireEvent.click(await screen.findByRole("button", { name }));
const setze = (name: string | RegExp, value: string) =>
  fireEvent.change(screen.getByLabelText(name), { target: { value } });

describe("Kontenliste", () => {
  it("zeigt den Stand in der Währung des Kontos, dazu Euro mit Kurs und Tag", async () => {
    const attrappe = bildeApiNach({
      [LISTE]: [GIRO, DOLLAR, DINAR],
      [KURSE]: STAND,
      [ABRUF]: { neu: false, meldung: null },
    });
    const { container } = render(<Konten />);
    const dollar = (await screen.findByText("Reise")).closest("li")!;
    expect(dollar.textContent).toContain("125,00\u00a0USD");
    expect(dollar.textContent).toContain(
      "Umgerechnet 100,00\u00a0€ zum EZB-Kurs vom 03.02.2026 (1\u00a0€\u00a0=\u00a01,25\u00a0USD)",
    );
    const dinar = screen.getByText("Kasse").closest("li")!;
    expect(dinar.textContent).toContain("5,500\u00a0KWD");
    expect(within(dinar).getByText("Kein Wechselkurs, fehlt in Summen in Euro")).toBeTruthy();
    expect(await screen.findByText(/^Wechselkurse der EZB: geladen bis 03\.02\.2026/)).toBeTruthy();
    await waitFor(async () => expect(await koerper(attrappe, ABRUF)).toEqual([{ von_selbst: true }]));
    expect(await barrieren(container)).toEqual([]);
  });

  it("fragt ohne Konto in fremder Währung nichts zu Wechselkursen", async () => {
    const attrappe = bildeApiNach({ [LISTE]: [GIRO] });
    render(<Konten />);
    await screen.findByText("Alltag");
    expect(aufrufe(attrappe)).toEqual([`GET ${LISTE}`]);
  });

  it("lädt erst nach der Zustimmung und liest danach die Konten neu", async () => {
    const antworten: Record<string, unknown> = {
      [LISTE]: [DOLLAR],
      [KURSE]: { ...STAND, zugestimmt: false, bis: null },
      [`${KURSE}/zustimmung`]: STAND,
      [ABRUF]: { neu: true, meldung: null },
    };
    const attrappe = bildeApiNach(antworten);
    render(<Konten />);
    const hinweis = await screen.findByRole("note", { name: "Fremde Währungen in Euro umrechnen" });
    expect(hinweis.textContent).toContain("https://ezb.example/kurse/");
    expect(aufrufe(attrappe)).not.toContain(`POST ${ABRUF}`);
    antworten[KURSE] = STAND;
    await klicke("Einverstanden");
    await waitFor(() =>
      expect(aufrufe(attrappe).filter((a) => a === `GET ${LISTE}`)).toHaveLength(2),
    );
    expect(aufrufe(attrappe).slice(2, 5)).toEqual([
      `PUT ${KURSE}/zustimmung`,
      `GET ${KURSE}`,
      `POST ${ABRUF}`,
    ]);
    expect(await koerper(attrappe, ABRUF)).toEqual([{ von_selbst: false }]);
    expect(screen.queryByRole("note")).toBeNull();
  });

  it("legt ein Konto in Yen an und nennt überall dessen Währung", async () => {
    const attrappe = bildeApiNach({ [`GET ${LISTE}`]: [], [`POST ${LISTE}`]: { id: DOLLAR.id } });
    render(<Konten />);
    await klicke("Konto anlegen");
    setze("Währung", "JPY");
    setze("Name", "Yen");
    setze("Kontostand in JPY", "viel");
    await klicke("Speichern");
    expect(await screen.findByText(/Gib ihn so ein: 1250 oder −80\.$/)).toBeTruthy();
    setze("Kontostand in JPY", "1500");
    await klicke("Speichern");
    await waitFor(async () =>
      expect(await koerper(attrappe, LISTE)).toMatchObject([
        { waehrung: "JPY", bekannter_stand: "1500" },
      ]),
    );
  });

  it("lässt die Währung beim Ändern fest", async () => {
    const pfad = `${LISTE}/${DOLLAR.id}`;
    const attrappe = bildeApiNach({ [LISTE]: [DOLLAR], [pfad]: LEER });
    render(<Konten />);
    await klicke("Konto ändern");
    expect(screen.getByText(/^Währung: USD\. Sie steht seit dem Anlegen fest/)).toBeTruthy();
    expect(screen.queryByLabelText("Währung")).toBeNull();
    await klicke("Speichern");
    await waitFor(async () =>
      expect(await koerper(attrappe, pfad)).toMatchObject([{ waehrung: "USD" }]),
    );
  });
});

describe("Wechselkurse", () => {
  const EIGENER = {
    id: "99999999-9999-4999-8999-999999999999",
    waehrung: "KWD",
    tag: "2026-01-05",
    kurs: "0.32",
  };

  it("trägt einen eigenen Kurs ein und löscht ihn erst nach Rückfrage", async () => {
    const pfad = `${KURSE}/eigene/${EIGENER.id}`;
    const attrappe = bildeApiNach({
      [LISTE]: [DOLLAR, DINAR],
      [KURSE]: STAND,
      [`${KURSE}/eigene`]: { ...STAND, eigene: [EIGENER] },
      [pfad]: STAND,
    });
    const { container } = render(<Wechselkurse />);
    await klicke("Kurs eintragen");
    // Vorbelegt ist die Währung, der ein Kurs fehlt.
    setze("So viel KWD bekommst du für 1 €", "0,32");
    expect(await barrieren(container)).toEqual([]);
    await klicke("Speichern");
    expect(await screen.findByText("1 € = 0,32 KWD")).toBeTruthy();
    expect(await koerper(attrappe, `${KURSE}/eigene`)).toEqual([
      { waehrung: "KWD", tag: heute(), kurs: "0.32" },
    ]);
    await klicke("Kurs KWD vom 05.01.2026 löschen");
    expect(aufrufe(attrappe)).not.toContain(`DELETE ${pfad}`);
    await klicke("Ja, löschen");
    expect(await screen.findByText("Noch kein eigener Kurs.")).toBeTruthy();
  });

  it("lädt auf Knopfdruck und nennt, warum es nicht ging", async () => {
    const attrappe = bildeApiNach({
      [LISTE]: [DOLLAR],
      [KURSE]: STAND,
      [ABRUF]: { neu: false, meldung: "Die Wechselkurse sind gerade nicht abrufbar." },
    });
    render(<Wechselkurse />);
    await klicke("Wechselkurse laden");
    expect(await screen.findByText("Die Wechselkurse sind gerade nicht abrufbar.")).toBeTruthy();
    expect(await koerper(attrappe, ABRUF)).toEqual([{ von_selbst: false }]);
  });

  it("nimmt die Zustimmung zurück", async () => {
    const attrappe = bildeApiNach({
      [LISTE]: [DOLLAR],
      [KURSE]: STAND,
      [`${KURSE}/zustimmung`]: { ...STAND, zugestimmt: false },
    });
    render(<Wechselkurse />);
    await klicke("Zustimmung zurücknehmen");
    await klicke("Ja, zurücknehmen");
    await waitFor(() => expect(aufrufe(attrappe)).toContain(`DELETE ${KURSE}/zustimmung`));
  });
});

describe("Umsätze und Monat", () => {
  it("nennt umgerechnete Summen und was ohne Kurs fehlt", async () => {
    bildeApiNach({
      [LISTE]: [DOLLAR, DINAR],
      "/api/konten/kategorien": [STROM],
      "/api/konten/umsaetze/suche": liste(GEKAUFT, {
        ohne_kurs: [{ waehrung: "KWD", eingaenge: "0.00", ausgaenge: "-3.00" }],
      }),
    });
    const { container } = render(<Umsaetze />);
    expect((await screen.findByText(/^1 Umsatz/)).textContent).toBe(
      "1 Umsatz · Eingänge 0,00\u00a0€ · Ausgänge −10,00\u00a0€ · teils umgerechnet",
    );
    expect(screen.getByText(/^In den Summen fehlen Beträge ohne Wechselkurs/).textContent).toContain(
      ": Ausgänge −3,000\u00a0KWD.",
    );
    expect(screen.getByText("−12,50 USD")).toBeTruthy();
    await klicke("Beispielmarkt");
    expect(
      screen.getByText("−10,00 € zum EZB-Kurs vom 03.02.2026 (1 € = 1,25 USD)"),
    ).toBeTruthy();
    expect(await barrieren(container)).toEqual([]);
  });

  it("nennt in der Monatsübersicht, was umgerechnet ist und was fehlt", async () => {
    bildeApiNach({
      "/api/konten/monat": {
        monat: verschoben(heute(), 0),
        zeilen: [
          {
            kategorie_id: STROM.id,
            name: "Strom",
            richtung: "ausgabe",
            betrag: "80.00",
            vormonat: "75.00",
            budget: null,
            umgerechnet: true,
            ohne_kurs: [{ waehrung: "KWD", betrag: "3.00" }],
            vormonat_unvollstaendig: false,
          },
        ],
        einnahmen: "0.00",
        ausgaben: "80.00",
        einnahmen_vormonat: "0.00",
        ausgaben_vormonat: "75.00",
        umgerechnet: true,
        unvollstaendig: true,
        vormonat_unvollstaendig: false,
        verknuepft: [],
      },
    });
    const { container } = render(<Monat />);
    expect(
      await screen.findByText("Teils umgerechnet; ohne Wechselkurs fehlen 3,000 KWD"),
    ).toBeTruthy();
    expect(screen.getByText(/gibt es keinen Wechselkurs\. Sie fehlen in den\s+Summen/)).toBeTruthy();
    expect(await barrieren(container)).toEqual([]);
  });
});

describe("Umtausch und Zahlungen", () => {
  const GEGEN = {
    umsatz_id: "88888888-8888-4888-8888-888888888888",
    bankkonto_id: GIRO.id,
    buchungstag: "2026-02-04",
    betrag: "9.80",
    waehrung: "EUR",
    empfohlen: true,
  };
  const ZAHLUNG = {
    quelle: "verbindlichkeiten.akte",
    quelle_name: "Zahlung auf eine Akte",
    ziel: "akte-1",
    bezeichnung: "Muster Inkasso",
    gruende: [],
    empfohlen: true,
    buchung_id: null,
  };
  const api = (umsatz: unknown, weitere: Record<string, unknown>) =>
    bildeApiNach({
      [LISTE]: [GIRO, DOLLAR],
      "/api/konten/kategorien": [STROM],
      "/api/konten/umsaetze/suche": liste(umsatz),
      ...weitere,
    });

  it("verbindet zwei Umsätze als Umtausch, auf Wunsch mit Gebühr", async () => {
    const attrappe = api(GEKAUFT, {
      "/api/konten/vorschlaege": [{ umsatz: GEKAUFT, umbuchungen: [GEGEN], zahlungen: [] }],
      [`${PFAD}/umbuchung`]: LEER,
    });
    const { container } = render(<Zuordnungsvorschlaege />);
    const zeile = (await screen.findByText(/^Umtausch auf/)).closest("li")!;
    await waitFor(() =>
      expect(zeile.querySelector("p")!.textContent).toBe(
        "Umtausch auf Alltag am 04.02.2026: 9,80\u00a0€",
      ),
    );
    expect(await barrieren(container)).toEqual([]);
    setze("Gebühr in USD", "0,25");
    await klicke("Mit Gebühr verbinden");
    expect(await screen.findByText("Wähle eine Kategorie für die Gebühr.")).toBeTruthy();
    setze("Kategorie der Gebühr", STROM.id);
    await klicke("Mit Gebühr verbinden");
    await waitFor(async () =>
      expect(await koerper(attrappe, `${PFAD}/umbuchung`)).toEqual([
        {
          gegenumsatz_id: GEGEN.umsatz_id,
          gebuehr: { betrag: "0.25", kategorie_id: STROM.id },
        },
      ]),
    );
    await klicke("Als Umtausch verbinden");
    await waitFor(async () =>
      expect(await koerper(attrappe, `${PFAD}/umbuchung`)).toContainEqual({
        gegenumsatz_id: GEGEN.umsatz_id,
      }),
    );
  });

  it("zeigt beide Seiten eines Umtauschs samt Gebühr", async () => {
    api(
      {
        ...GEKAUFT,
        zuordnung: {
          art: "umbuchung",
          verknuepft: [],
          gegenumsatz_id: GEGEN.umsatz_id,
          gegenkonto_id: GIRO.id,
          euro_betrag: null,
          ist_umtausch: true,
          umtausch: {
            abgang: "-12.50",
            abgang_waehrung: "USD",
            zugang: "9.80",
            zugang_waehrung: "EUR",
            gebuehr: "0.25",
            gebuehr_kategorie: "Bankgebühren",
          },
        },
      },
      {},
    );
    render(<Umsaetze />);
    expect(await screen.findByText("Umtausch: Alltag")).toBeTruthy();
    await klicke("Beispielmarkt");
    expect(
      screen.getByText(
        "12,50 USD in 9,80 €, darin 0,25 USD Gebühr (Bankgebühren)",
      ),
    ).toBeTruthy();
  });

  it("schlägt den Betrag in Euro vor und übernimmt den laut Abrechnung", async () => {
    const attrappe = api(GEKAUFT, {
      [`${PFAD}/vorschlaege`]: { umbuchungen: [], zahlungen: [ZAHLUNG], ziele: [] },
      [`${PFAD}/verknuepfung`]: LEER,
    });
    const { container } = render(<Umsaetze />);
    await klicke("Beispielmarkt");
    await klicke("Zuordnen");
    const feld = await screen.findByLabelText<HTMLInputElement>("Betrag in Euro laut Abrechnung");
    expect(feld.value).toBe("10,00");
    expect(await koerper(attrappe, `${PFAD}/vorschlaege`)).toEqual([{ euro_betrag: "10.00" }]);
    expect(await barrieren(container)).toEqual([]);
    setze("Betrag in Euro laut Abrechnung", "");
    await klicke("Zahlung übernehmen");
    expect(await screen.findByText(/^Gib den Betrag in Euro laut Abrechnung an/)).toBeTruthy();
    setze("Betrag in Euro laut Abrechnung", "10,15");
    await klicke("Zahlung übernehmen");
    await waitFor(async () =>
      expect(await koerper(attrappe, `${PFAD}/verknuepfung`)).toEqual([
        {
          quelle: ZAHLUNG.quelle,
          teile: [{ ziel: "akte-1", betrag: "10.15", buchung_id: null }],
          euro_betrag: "10.15",
        },
      ]),
    );
  });

  it("nimmt eine Zahlung in fremder Währung nicht in die Sammelauswahl", async () => {
    api(GEKAUFT, {
      "/api/konten/vorschlaege": [{ umsatz: GEKAUFT, umbuchungen: [], zahlungen: [ZAHLUNG] }],
    });
    render(<Zuordnungsvorschlaege />);
    expect(await screen.findByLabelText("Betrag in Euro laut Abrechnung")).toBeTruthy();
    expect(screen.queryByRole("checkbox")).toBeNull();
  });
});

describe("Kontoauszug in anderer Währung", () => {
  const IMPORTE = `${LISTE}/${GIRO.id}/importe`;
  const falsch = (waehrungen: string[]) =>
    new Response(
      JSON.stringify({ detail: "Die Datei passt nicht zum Konto in Euro.", waehrungen }),
      { status: 409, headers: { "Content-Type": "application/json" } },
    );
  async function pruefe() {
    const datei = new File(["<Document/>"], "auszug.xml", { type: "text/xml" });
    fireEvent.change(await screen.findByLabelText("Datei"), { target: { files: [datei] } });
    fireEvent.submit(screen.getByRole("form", { name: "Datei wählen" }));
    await screen.findByText("Die Datei passt nicht zum Konto in Euro.");
  }

  it("führt zum passenden Konto oder legt eines an", async () => {
    bildeApiNach({
      [`GET ${LISTE}`]: [GIRO, DOLLAR],
      [`POST ${LISTE}`]: { id: DINAR.id },
      [IMPORTE]: [],
      [`${IMPORTE}/vorschau`]: falsch(["USD"]),
      "/api/import/csv-profile": [],
    });
    const { container } = render(<Kontoauszug kontoId={GIRO.id} />);
    await pruefe();
    const verweis = await screen.findByRole("link", { name: "In „Reise“ einlesen" });
    expect(verweis.getAttribute("href")).toBe(`#/konten/auszug/${DOLLAR.id}`);
    expect(await barrieren(container)).toEqual([]);
    await klicke("Konto in USD anlegen");
    expect(screen.getByLabelText<HTMLSelectElement>("Währung").value).toBe("USD");
    setze("Name", "Neu");
    fireEvent.click(screen.getByLabelText("Ich kenne den Stand nicht"));
    await klicke("Speichern");
    await waitFor(() => expect(window.location.hash).toBe(`#/konten/auszug/${DINAR.id}`));
  });

  it("bietet bei mehreren Währungen in der Datei kein Konto an", async () => {
    bildeApiNach({
      [LISTE]: [GIRO, DOLLAR],
      [IMPORTE]: [],
      [`${IMPORTE}/vorschau`]: falsch(["GBP", "USD"]),
      "/api/import/csv-profile": [],
    });
    render(<Kontoauszug kontoId={GIRO.id} />);
    await pruefe();
    expect(screen.queryByRole("button", { name: /^Konto in/ })).toBeNull();
  });
});
