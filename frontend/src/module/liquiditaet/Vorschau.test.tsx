// SPDX-License-Identifier: AGPL-3.0-or-later
// Vorschau, Posten und Grundlagen der Liquidität (Fachkonzept E-69). Alle Werte sind erfunden.
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { morgen } from "../../kern/datum";
import { anfragen, barrieren, bildeApiNach } from "../../testhilfen";
import { Postenliste } from "./Postenliste";
import { Vorschau } from "./Vorschau";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const L = "/api/liquiditaet";
const MONATE = [
  ["2027-01-21", "2027-01-31", false, "0.00", "80.00", "-80.00", "420.00"],
  ["2027-02-01", "2027-02-28", true, "2100.00", "650.00", "1450.00", "1870.00"],
].map(([von, bis, voll, einnahmen, ausgaben, ueberschuss, stand]) => ({
  von,
  bis,
  voll,
  einnahmen,
  ausgaben,
  ueberschuss,
  stand,
}));
const VORSCHAU = {
  leer: false,
  stichtag: "2027-01-20",
  startbestand: "500.00",
  ohne_startbestand: false,
  fehlende_bestaende: 0,
  bestaende_ohne_kurs: 0,
  startbestand_unklar: null as object | null,
  puffer: "100.00",
  frei_je_monat: "120.83",
  niedrigster: { betrag: "-230.00", tag: "2027-02-01" },
  niedrigster_ohne_puffer: "-330.00",
  monate: MONATE,
  schritte: [
    {
      von: "2027-01-25",
      bis: "2027-01-25",
      anzahl: 1,
      richtung: "ausgabe",
      betrag: "80.00",
      herkunft: "Muster Inkasso",
      quelle: "Raten und Vergleiche der Akten",
      stand: "420.00",
    },
    {
      von: "2027-02-01",
      bis: "2027-02-26",
      anzahl: 20,
      richtung: "ausgabe",
      betrag: "70.00",
      herkunft: "Sparplan Welt-Fonds",
      quelle: "Sparpläne",
      stand: "350.00",
    },
  ],
  hinweis: null,
  doppelungen: [],
};
const POSTEN = {
  id: "3e8a1c2b-5d4f-4a6e-9b7c-1d2e3f4a5b6c",
  bezeichnung: "Miete",
  nicht_lesbar: false,
  richtung: "ausgabe",
  betrag: "650.00",
  rhythmus: "monatlich",
  beginn: "2027-02-01",
  ende: "2027-12-31",
};
const bestand = (nummer: string, bezeichnung: string, betrag: string | null, werte = {}) => ({
  kennung: `konten.konto:${nummer}`,
  quelle_name: "Konten",
  bezeichnung,
  betrag,
  unklar: false,
  teil_von: null as string | null,
  gewaehlt: false,
  ...werte,
});
const EINSTELLUNG = {
  puffer: "0.00",
  startbestand: null,
  startbestand_am: null,
  geldbestaende: [
    bestand("1", "Alltagskonto", "500.00"),
    bestand("2", "Sparkonto, mit allen Töpfen", "100.00"),
    bestand("3", "Sparkonto: Topf A", "300.00", { unklar: true, teil_von: "konten.konto:2" }),
    bestand("4", "Sparkonto: Topf B", "200.00", { unklar: true, teil_von: "konten.konto:2" }),
  ],
  quellen: [
    { kennung: "a.raten", name: "Raten", richtung: "ausgabe", eingeschaltet: true },
    { kennung: "b.eingang", name: "Eingänge", richtung: "einnahme", eingeschaltet: false },
  ],
};
const LEER = () => new Response(null, { status: 204 });
const ANGELEGT = () =>
  new Response(JSON.stringify({ id: POSTEN.id }), {
    status: 201,
    headers: { "Content-Type": "application/json" },
  });

async function koerper(attrappe: ReturnType<typeof bildeApiNach>, methode: string, pfad: string) {
  const treffer = anfragen(attrappe).filter(
    (a) => a.method === methode && new URL(a.url).pathname === pfad,
  );
  return Promise.all(treffer.map(async (a) => JSON.parse(await a.clone().text()) as unknown));
}

const tippe = (feld: HTMLElement, wert: string) =>
  fireEvent.change(feld, { target: { value: wert } });

describe("Vorschau", () => {
  it("zeigt Ergebnis, Monate und Rechenweg", async () => {
    bildeApiNach({ [`${L}/vorschau`]: VORSCHAU });
    const { container } = render(<Vorschau />);
    const ergebnis = await screen.findByRole("table", { name: "Ergebnis der Vorschau" });
    expect([...ergebnis.querySelectorAll("tr")].map((z) => z.textContent)).toEqual([
      "Frei je Monat im Durchschnitt120,83\u00a0€",
      "Niedrigster Stand−230,00\u00a0€",
      "Erreicht am01.02.2027",
      "Niedrigster Stand abzüglich Puffer (100,00\u00a0€)−330,00\u00a0€",
    ]);
    expect(screen.getByText(/Das Geld reicht nach dieser Rechnung nicht durchgehend/)).toBeTruthy();
    const monate = screen.getByRole("table", { name: /Stand am Ende jedes Monats/ });
    expect(within(monate).getByRole("rowheader", { name: "Rest Jan. 2027" })).toBeTruthy();
    expect(within(monate).getByRole("rowheader", { name: "Feb. 2027" })).toBeTruthy();
    expect(container.textContent).toContain("Muster Inkasso (Raten und Vergleiche der Akten)");
    const weg = within(container).getByRole("table", {
      name: "Zahlungen mit dem Stand danach",
      hidden: true,
    });
    expect([...weg.querySelectorAll("tbody tr")].map((z) => z.textContent)).toEqual([
      "20.01.2027Startbestand500,00\u00a0€",
      "25.01.2027Muster Inkasso (Raten und Vergleiche der Akten)−80,00\u00a0€420,00\u00a0€",
      "01.02.2027 bis 26.02.2027Sparplan Welt-Fonds, 20-mal (Sparpläne)−70,00\u00a0€350,00\u00a0€",
    ]);
    expect(await barrieren(container)).toEqual([]);
  });

  it("sagt ohne Angaben, was zuerst zu tun ist", async () => {
    bildeApiNach({ [`${L}/vorschau`]: { ...VORSCHAU, leer: true } });
    render(<Vorschau />);
    const link = await screen.findByRole("link", {
      name: /^Einnahmen und Ausgaben/,
      current: false,
    });
    expect(link.getAttribute("href")).toBe("#/liquiditaet/posten");
    expect(screen.queryByRole("heading", { name: "Was wäre, wenn" })).toBeNull();
  });

  it("nennt fehlenden Startbestand und mögliche Doppelungen", async () => {
    bildeApiNach({
      [`${L}/vorschau`]: {
        ...VORSCHAU,
        ohne_startbestand: true,
        doppelungen: [{ posten: "Rate", quelle: "Raten", herkunft: "Muster Inkasso" }],
      },
    });
    render(<Vorschau />);
    expect(await screen.findByText(/^Ohne Startbestand rechnet/)).toBeTruthy();
    expect(screen.getByText(/„Rate“ und „Muster Inkasso“ \(Raten\)/)).toBeTruthy();
  });

  it.each([
    [
      ["Sparkonto: Urlaub"],
      "Der Stand von „Sparkonto: Urlaub“ ist unklar. Die Vorschau rechnet mit 300,00\u00a0€," +
        " das stimmt wahrscheinlich nicht. Wähle das ganze Konto oder gib die Stände der Töpfe" +
        " an. Zu den Konten",
    ],
    [
      ["Sparkonto: Urlaub", "Sparkonto: Rad", "Sparkonto: Reserve"],
      "Die Stände von „Sparkonto: Urlaub“, „Sparkonto: Rad“ und „Sparkonto: Reserve“ sind" +
        " unklar. Die Vorschau rechnet dafür mit zusammen 300,00\u00a0€, das stimmt" +
        " wahrscheinlich nicht. Wähle das ganze Konto oder gib die Stände der Töpfe an. Zu den" +
        " Konten",
    ],
  ])("warnt vor gewählten Beständen mit unklarem Stand: %s", async (namen, text) => {
    const attrappe = bildeApiNach({
      [`${L}/vorschau`]: { ...VORSCHAU, startbestand_unklar: { namen, betrag: "300.00" } },
      [`POST ${L}/staende`]: ANGELEGT(),
    });
    const { container } = render(<Vorschau />);
    const link = await screen.findByRole("link", { name: "Zu den Konten" });
    expect(link.getAttribute("href")).toBe("#/konten");
    expect(link.closest("p")!.textContent).toBe(text);
    expect(await barrieren(container)).toEqual([]);
    // Auch der festgehaltene Stand nennt das Ergebnis nicht ohne den Vermerk.
    fireEvent.click(screen.getByRole("button", { name: "Als Stand festhalten" }));
    fireEvent.click(screen.getByRole("button", { name: "Speichern" }));
    await screen.findByText("Der Stand ist gespeichert.");
    const [body] = (await koerper(attrappe, "POST", `${L}/staende`)) as { notiz: string }[];
    expect(body?.notiz).toMatch(/\nStartbestand unklar$/);
  });

  /** Die Grundlagen mit diesen Beständen, Startbestand aus Konten. */
  async function grundlagen(geldbestaende: unknown[] = EINSTELLUNG.geldbestaende) {
    const attrappe = bildeApiNach({
      [`${L}/vorschau`]: VORSCHAU,
      [`${L}/einstellung`]: { ...EINSTELLUNG, geldbestaende },
      [`PUT ${L}/einstellung`]: LEER(),
    });
    const { container } = render(<Vorschau />);
    fireEvent.click(await screen.findByRole("button", { name: "Grundlagen" }));
    tippe(await screen.findByLabelText("Startbestand"), "konten");
    return { attrappe, container };
  }
  const KONTO = "Sparkonto, mit allen Töpfen, heute 100,00 €";
  const haken = (name: string) => screen.getByLabelText<HTMLInputElement>(name);
  const gespeichert = async (attrappe: ReturnType<typeof bildeApiNach>) => {
    fireEvent.click(screen.getByRole("button", { name: "Speichern" }));
    await waitFor(async () =>
      expect(await koerper(attrappe, "PUT", `${L}/einstellung`)).toHaveLength(1),
    );
    const [body] = await koerper(attrappe, "PUT", `${L}/einstellung`);
    return (body as { geldbestaende: string[] }).geldbestaende;
  };

  it("warnt in den Grundlagen am gewählten Topf und nur dort", async () => {
    await grundlagen();
    expect(screen.queryByText(/ist unklar/)).toBeNull();
    fireEvent.click(haken("Sparkonto: Topf A, Stand unklar"));
    expect(screen.getByText(/ist unklar/).textContent).toBe(
      "Der Stand von „Sparkonto: Topf A“ ist unklar. Die Vorschau rechnet mit 300,00\u00a0€," +
        " das stimmt wahrscheinlich nicht. Wähle das ganze Konto oder gib die Stände der Töpfe" +
        " an. Zu den Konten",
    );
    // Beide Töpfe sind mehr als das Konto: Gewarnt wird vor beiden.
    fireEvent.click(haken("Sparkonto: Topf B, Stand unklar"));
    expect(screen.getAllByText(/ist unklar/)).toHaveLength(2);
    fireEvent.click(haken(KONTO));
    expect(screen.queryByText(/ist unklar/)).toBeNull();
  });

  it("hakt mit dem Konto seine Teile an und sperrt sie", async () => {
    const { attrappe, container } = await grundlagen();
    const teile = screen.getByRole("group", { name: "Teile von Sparkonto, mit allen Töpfen" });
    fireEvent.click(haken("Sparkonto: Topf A, Stand unklar"));
    fireEvent.click(haken(KONTO));
    const felder = within(teile).getAllByRole<HTMLInputElement>("checkbox");
    expect(felder.map((f) => [f.labels![0]!.textContent, f.checked, f.disabled])).toEqual([
      ["Sparkonto: Topf A, Stand unklar, im Konto enthalten", true, true],
      ["Sparkonto: Topf B, Stand unklar, im Konto enthalten", true, true],
    ]);
    expect(await barrieren(container)).toEqual([]);
    // Ohne das Konto gilt wieder, was die Person einzeln gewählt hatte.
    fireEvent.click(haken(KONTO));
    expect(felder.map((f) => [f.checked, f.disabled])).toEqual([
      [true, false],
      [false, false],
    ]);
    fireEvent.click(haken(KONTO));
    expect(await gespeichert(attrappe)).toEqual(["konten.konto:2"]);
  });

  it("warnt nicht, wenn alle Teile zusammen das Konto ergeben", async () => {
    const teil = { unklar: true, teil_von: "konten.konto:2", gewaehlt: true };
    const { attrappe } = await grundlagen([
      bestand("2", "Sparkonto, mit allen Töpfen", "100.00"),
      bestand("3", "Sparkonto: Topf A", "300.00", teil),
      bestand("2:rest", "Sparkonto: Noch nicht zugeordnet", "-200.00", teil),
    ]);
    expect(screen.queryByText(/ist unklar/)).toBeNull();
    fireEvent.click(haken("Sparkonto: Noch nicht zugeordnet, Stand unklar"));
    expect(screen.getAllByText(/ist unklar/)).toHaveLength(1);
    expect(await gespeichert(attrappe)).toEqual(["konten.konto:3"]);
  });

  it("bietet ein Konto ohne Wechselkurs samt Teilen nicht an", async () => {
    await grundlagen([
      bestand("2", "Reserve (KWD), mit allen Töpfen", null),
      bestand("3", "Reserve: Rad (KWD)", null, { teil_von: "konten.konto:2" }),
    ]);
    expect(screen.getAllByText(/nicht wählbar, weil ein Wechselkurs fehlt/)).toHaveLength(2);
    expect(screen.queryByLabelText(/^Reserve/)).toBeNull();
  });

  it("stellt „Was wäre, wenn“ neben das Ergebnis und speichert nichts", async () => {
    const mit = {
      ...VORSCHAU,
      frei_je_monat: "90.83",
      hinweis: "Zahlungen bis heute stecken schon im Startbestand.",
      monate: MONATE.map((m) => ({ ...m, stand: "11.00" })),
    };
    const attrappe = bildeApiNach({
      [`${L}/vorschau`]: VORSCHAU,
      [`POST ${L}/vorschau/was-waere-wenn`]: mit,
    });
    render(<Vorschau />);
    const formular = await screen.findByRole("form", { name: "Was wäre, wenn" });
    tippe(within(formular).getByLabelText("Betrag in Euro"), "30");
    const beginn = within(formular).getByLabelText<HTMLInputElement>("Erstes Mal am");
    expect(beginn.value).toBe(morgen());
    tippe(beginn, "2027-02-01");
    fireEvent.click(within(formular).getByRole("button", { name: "Ausrechnen" }));
    const beide = await screen.findByRole("table", { name: "Ergebnis ohne und mit der Zahlung" });
    expect(beide.textContent).toContain("120,83\u00a0€90,83\u00a0€");
    expect(screen.getByText(mit.hinweis)).toBeTruthy();
    expect(screen.getByRole("columnheader", { name: "Stand mit der Zahlung" })).toBeTruthy();
    expect(await koerper(attrappe, "POST", `${L}/vorschau/was-waere-wenn`)).toEqual([
      {
        richtung: "ausgabe",
        betrag: "30",
        rhythmus: "monatlich",
        beginn: "2027-02-01",
        ende: null,
      },
    ]);
    fireEvent.click(screen.getByRole("button", { name: "Verwerfen" }));
    expect(screen.queryByRole("columnheader", { name: "Stand mit der Zahlung" })).toBeNull();
  });

  it("übernimmt die Zahlung auf Wunsch als Posten", async () => {
    const attrappe = bildeApiNach({
      [`${L}/vorschau`]: VORSCHAU,
      [`POST ${L}/vorschau/was-waere-wenn`]: VORSCHAU,
      [`POST ${L}/posten`]: ANGELEGT(),
    });
    render(<Vorschau />);
    const formular = await screen.findByRole("form", { name: "Was wäre, wenn" });
    tippe(within(formular).getByLabelText("Betrag in Euro"), "1.500,5");
    tippe(within(formular).getByLabelText("Wie oft"), "einmalig");
    tippe(within(formular).getByLabelText("Tag"), "2027-03-05");
    fireEvent.click(within(formular).getByRole("button", { name: "Ausrechnen" }));
    fireEvent.click(await screen.findByRole("button", { name: "Als Posten speichern" }));
    const dialog = screen.getByRole("form", { name: "Posten" });
    tippe(within(dialog).getByLabelText("Bezeichnung"), "Reparatur");
    fireEvent.click(within(dialog).getByRole("button", { name: "Speichern" }));
    await waitFor(async () =>
      expect(await koerper(attrappe, "POST", `${L}/posten`)).toEqual([
        {
          bezeichnung: "Reparatur",
          richtung: "ausgabe",
          betrag: "1500.50",
          rhythmus: "einmalig",
          beginn: "2027-03-05",
          ende: null,
        },
      ]),
    );
  });

  it("hält das Ergebnis als Stand fest", async () => {
    const attrappe = bildeApiNach({
      [`${L}/vorschau`]: VORSCHAU,
      [`POST ${L}/staende`]: ANGELEGT(),
    });
    render(<Vorschau />);
    fireEvent.click(await screen.findByRole("button", { name: "Als Stand festhalten" }));
    fireEvent.click(screen.getByRole("button", { name: "Speichern" }));
    expect(await screen.findByText("Der Stand ist gespeichert.")).toBeTruthy();
    const [body] = (await koerper(attrappe, "POST", `${L}/staende`)) as { notiz: string }[];
    expect(body).toMatchObject({ stichtag: "2027-01-20", einmalsumme: null });
    expect(body?.notiz).toContain("Frei je Monat im Durchschnitt: 120,83\u00a0€");
    expect(body?.notiz).not.toContain("Startbestand unklar");
  });

  it("speichert die Grundlagen mit gewählten Konten und Quellen", async () => {
    const attrappe = bildeApiNach({
      [`${L}/vorschau`]: VORSCHAU,
      [`${L}/einstellung`]: EINSTELLUNG,
      [`PUT ${L}/einstellung`]: LEER(),
    });
    render(<Vorschau />);
    fireEvent.click(await screen.findByRole("button", { name: "Grundlagen" }));
    tippe(await screen.findByLabelText("Startbestand"), "konten");
    fireEvent.click(screen.getByRole("button", { name: "Speichern" }));
    expect(await screen.findByText("Wähle mindestens ein Konto.")).toBeTruthy();
    expect(screen.getByLabelText("Sparkonto: Topf A, Stand unklar")).toBeTruthy();
    fireEvent.click(screen.getByLabelText(/^Alltagskonto, heute/));
    fireEvent.click(screen.getByLabelText("Eingänge"));
    fireEvent.click(screen.getByLabelText("Raten"));
    tippe(screen.getByLabelText("Puffer in Euro"), "200");
    fireEvent.click(screen.getByRole("button", { name: "Speichern" }));
    await waitFor(async () =>
      expect(await koerper(attrappe, "PUT", `${L}/einstellung`)).toEqual([
        {
          puffer: "200",
          startbestand: null,
          startbestand_am: null,
          geldbestaende: ["konten.konto:1"],
          quellen_ein: ["b.eingang"],
          quellen_aus: ["a.raten"],
        },
      ]),
    );
  });
});

describe("Postenliste", () => {
  it("erklärt die leere Seite in einem Satz", async () => {
    bildeApiNach({ [`${L}/posten`]: [], [`${L}/posten/vorschlaege`]: [] });
    const { container } = render(<Postenliste />);
    expect(await screen.findByText(/^Trage zuerst ein, was regelmäßig kommt/)).toBeTruthy();
    expect(await barrieren(container)).toEqual([]);
  });

  it("schlägt wiederkehrende Umsätze vor und übernimmt sie nach Prüfung", async () => {
    const vorschlag = {
      bezeichnung: "Stadtwerke Muster",
      richtung: "ausgabe",
      betrag: "84.20",
      schwankt: true,
      rhythmus: "monatlich",
      beginn: "2027-01-04",
      quelle: "Konten",
    };
    const attrappe = bildeApiNach({
      [`GET ${L}/posten`]: [],
      [`${L}/posten/vorschlaege`]: [vorschlag],
      [`POST ${L}/posten`]: ANGELEGT(),
    });
    const { container } = render(<Postenliste />);
    const abschnitt = await screen.findByRole("region", { name: "Aus deinen Umsätzen" });
    expect(abschnitt.textContent).toContain(
      "Ausgabe, monatlich, zuletzt am 04.01.2027. Der Betrag schwankt, hier steht der letzte.",
    );
    expect(await barrieren(container)).toEqual([]);
    fireEvent.click(within(abschnitt).getByRole("button", { name: "Übernehmen" }));
    tippe(screen.getByLabelText("Betrag in Euro"), "90");
    fireEvent.click(screen.getByRole("button", { name: "Speichern" }));
    await waitFor(async () =>
      expect(await koerper(attrappe, "POST", `${L}/posten`)).toMatchObject([
        { bezeichnung: "Stadtwerke Muster", rhythmus: "monatlich", beginn: "2027-01-04" },
      ]),
    );
  });

  it("bietet jeden Rhythmus an und erklärt die Tage danach", async () => {
    bildeApiNach({
      [`${L}/posten`]: [{ ...POSTEN, rhythmus: "taeglich", ende: null }],
      [`${L}/posten/vorschlaege`]: [],
    });
    render(<Postenliste />);
    expect(await screen.findByText("täglich (Montag bis Freitag) ab 01.02.2027")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Ändern" }));
    const auswahl = screen.getByLabelText<HTMLSelectElement>("Wie oft");
    expect([...auswahl.options].map((o) => o.textContent)).toEqual([
      "täglich (Montag bis Freitag)",
      "wöchentlich",
      "monatlich",
      "vierteljährlich",
      "halbjährlich",
      "jährlich",
      "einmalig",
    ]);
    expect(screen.getByText(/^Jeden Tag von Montag bis Freitag\./)).toBeTruthy();
    tippe(auswahl, "woechentlich");
    expect(screen.getByText("Danach immer am selben Wochentag.")).toBeTruthy();
    tippe(auswahl, "monatlich");
    expect(screen.getByText("Danach immer am selben Tag des Monats.")).toBeTruthy();
    tippe(auswahl, "einmalig");
    expect(screen.queryByText(/^Danach/)).toBeNull();
  });

  it("zeigt, ändert und löscht einen Posten", async () => {
    const pfad = `${L}/posten/${POSTEN.id}`;
    const attrappe = bildeApiNach({
      [`${L}/posten`]: [POSTEN],
      [`${L}/posten/vorschlaege`]: [],
      [`PUT ${pfad}`]: LEER(),
      [`DELETE ${pfad}`]: LEER(),
    });
    const { container } = render(<Postenliste />);
    expect(await screen.findByText("monatlich ab 01.02.2027 bis 31.12.2027")).toBeTruthy();
    expect(await barrieren(container)).toEqual([]);
    fireEvent.click(screen.getByRole("button", { name: "Ändern" }));
    tippe(screen.getByLabelText(/^Bis/), "");
    fireEvent.click(screen.getByRole("button", { name: "Speichern" }));
    await waitFor(async () =>
      expect(await koerper(attrappe, "PUT", pfad)).toEqual([
        {
          bezeichnung: "Miete",
          richtung: "ausgabe",
          betrag: "650.00",
          rhythmus: "monatlich",
          beginn: "2027-02-01",
          ende: null,
        },
      ]),
    );
    fireEvent.click(await screen.findByRole("button", { name: "Ändern" }));
    fireEvent.click(screen.getByRole("button", { name: "Löschen" }));
    expect(anfragen(attrappe).some((a) => a.method === "DELETE")).toBe(false);
    fireEvent.click(screen.getByRole("button", { name: "Ja, löschen" }));
    await waitFor(() => expect(anfragen(attrappe).some((a) => a.method === "DELETE")).toBe(true));
  });
});
