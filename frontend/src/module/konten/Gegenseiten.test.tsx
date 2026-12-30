// SPDX-License-Identifier: AGPL-3.0-or-later
// Eigene Konten, die nur als Gegenseite vorkommen (Fachkonzept Kap. 5.10 und 8, E-80). Alle Werte
// sind erfunden.
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { anfragen, barrieren, bildeApiNach } from "../../testhilfen";
import { NICHTS_ENTSCHIEDEN, type Vorschau } from "./auszug";
import { Auszugsvorschau } from "./Auszugsvorschau";
import { mitAntwort, nochGefragt, type Vorschlag } from "./gegenseitenantwort";
import { Konten } from "./Konten";
import { EINKAUF, FREMD, GIRO, TOPF } from "./testkonten";
import { Umsatzdetails } from "./Umsatzdetails";
import { Zuordnungsvorschlaege } from "./Zuordnungsvorschlaege";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const LISTE = "/api/konten/bankkonten";
const PFAD = "/api/konten/gegenseiten";
const LEER = () => new Response(null, { status: 204 });
const FONDS: Vorschlag = {
  kennung: "k1",
  grund: "text",
  texte: ["Nach EUR Geldmarktinvest", "Von EUR Geldmarktinvest"],
  anzahl: 12,
  fluesse: [{ waehrung: "EUR", hinein: "500.00", heraus: "20.00" }],
  von: "2026-01-02",
  bis: "2026-02-03",
  art: "sparen",
  waehrung: "EUR",
  name: "Geldmarktinvest",
  hauptkonto_id: GIRO.id,
  hauptkonto_nummer: null,
  zugeordnet: 0,
  umgeschichtet: 0,
  passende_konten: [],
};
const TAUSCH: Vorschlag = {
  ...FONDS,
  kennung: "k2",
  texte: ["Umgetauscht in USD"],
  anzahl: 1,
  fluesse: [{ waehrung: "USD", hinein: "0.00", heraus: "20.00" }],
  bis: "2026-01-02",
  art: "giro",
  waehrung: null,
  name: "Weiteres Konto",
  hauptkonto_id: null,
  zugeordnet: 2,
};
const stand = (teile: object = {}) => ({ namen: [], vorschlaege: [], beantwortet: [], ...teile });
const ERGEBNIS = { id: "g1", bankkonto_id: "neu", eingeordnet: 12, umgebucht: 1 };

function api(teile: object, weitere: Parameters<typeof bildeApiNach>[0] = {}) {
  return bildeApiNach({
    [LISTE]: [GIRO, TOPF],
    [`GET ${PFAD}`]: stand(teile),
    [`POST ${PFAD}`]: ERGEBNIS,
    ...weitere,
  });
}

async function gesendet(attrappe: ReturnType<typeof bildeApiNach>, methode: string, pfad = PFAD) {
  const treffer = anfragen(attrappe).filter(
    (a) => a.method === methode && new URL(a.url).pathname === pfad,
  );
  return Promise.all(treffer.map(async (a) => JSON.parse(await a.clone().text()) as unknown));
}

const vorschlag = async (text: string) =>
  within((await screen.findByText(new RegExp(`„${text}“`), { selector: "p" })).closest("li")!);
const texteDer = (wahl: HTMLSelectElement) => [...wahl.options].map((o) => o.text);

describe("Vorschläge auf der Seite „Konten“", () => {
  it("nennt Text, Zahl, Summen, Zeitraum und Vermutung und wählt nichts vor", async () => {
    const attrappe = api({ vorschlaege: [FONDS, TAUSCH] });
    const { container } = render(<Konten />);
    const abschnitt = await screen.findByRole("region", {
      name: "Vielleicht gehören dir auch diese Konten",
    });
    const [erster, zweiter] = within(abschnitt).getAllByRole("listitem");
    expect(erster!.textContent).toContain("„Nach EUR Geldmarktinvest“, „Von EUR Geldmarktinvest“");
    expect(erster!.textContent).toContain("12 Umsätze vom 02.01.2026 bis 03.02.2026");
    expect(erster!.textContent).toContain("Hinein 500,00\u00a0€, heraus 20,00\u00a0€");
    expect(erster!.textContent).toContain("Vermutlich Tagesgeld oder Sparen in Euro");
    expect(zweiter!.textContent).toContain("1 Umsatz am 02.01.2026");
    expect(zweiter!.textContent).toContain("Woher das Geld kam, nennt der Text nicht.");
    expect(zweiter!.textContent).not.toContain("Vermutlich");
    const knoepfe = within(erster!).getAllByRole("button").map((k) => k.textContent);
    expect(knoepfe).toEqual([
      "Konto anlegen",
      "Vorhandenes Konto wählen",
      "Nur als Umschichtung zählen",
      "Gehört mir nicht",
      "Später",
    ]);
    expect(within(abschnitt).queryByRole("radio")).toBeNull();
    expect(await gesendet(attrappe, "POST")).toEqual([]);
    expect(await barrieren(container)).toEqual([]);
  });

  it.each([
    ["0.00", "20.00", "Woher das Geld kam, nennt der Text nicht."],
    ["20.00", "0.00", "Wohin das Geld ging, nennt der Text nicht."],
    ["20.00", "5.00", "Welches Konto es ist, nennt der Text nicht."],
  ])("sagt bei unbekannter Seite, was fehlt (hinein %s, heraus %s)", async (hinein, heraus, satz) => {
    api({ vorschlaege: [{ ...TAUSCH, fluesse: [{ waehrung: "EUR", hinein, heraus }] }] });
    render(<Konten />);
    const v = await vorschlag("Umgetauscht in USD");
    expect(v.getByText(satz)).toBeTruthy();
    fireEvent.click(v.getByRole("button", { name: /^Konto anlegen: / }));
    const dialog = within(screen.getByRole("dialog"));
    expect(dialog.getByLabelText<HTMLInputElement>("Name").value).toBe("Weiteres Konto");
    expect(dialog.getByLabelText<HTMLSelectElement>("Währung").value).toBe("");
  });

  it("legt ein Konto mit vorbelegten, änderbaren Angaben an", async () => {
    const attrappe = api({ vorschlaege: [FONDS] });
    const { container } = render(<Konten />);
    const v = await vorschlag("Nach EUR Geldmarktinvest");
    fireEvent.click(v.getByRole("button", { name: /^Konto anlegen: / }));
    const dialog = within(screen.getByRole("dialog"));
    expect(dialog.getByLabelText<HTMLInputElement>("Name").value).toBe("Geldmarktinvest");
    expect(dialog.getByLabelText<HTMLSelectElement>("Art").value).toBe("sparen");
    expect(dialog.getByLabelText<HTMLSelectElement>("Währung").value).toBe("EUR");
    const haupt = dialog.getByLabelText<HTMLSelectElement>(/^Gehört zu/);
    expect(haupt.value).toBe(GIRO.id);
    expect(texteDer(haupt)).toEqual(["Keinem anderen Konto", "Alltag"]);
    expect(dialog.queryByRole("checkbox")).toBeNull();
    expect(await barrieren(container)).toEqual([]);
    fireEvent.change(dialog.getByLabelText("Name"), { target: { value: " Fonds " } });
    fireEvent.change(haupt, { target: { value: "" } });
    fireEvent.click(dialog.getByRole("button", { name: "Konto anlegen" }));
    expect(
      await screen.findByText(/^12 Umsätze zählen jetzt als Umschichtung\. Eine davon ist gleich/),
    ).toBeTruthy();
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(await gesendet(attrappe, "POST")).toEqual([
      {
        kennung: "k1",
        antwort: "konto",
        mitnehmen: false,
        neu: { name: "Fonds", art: "sparen", waehrung: "EUR", hauptkonto_id: null },
      },
    ]);
    // Konten und Vorschläge werden neu gelesen, der Fokus bleibt im Abschnitt.
    await waitFor(() =>
      expect(document.activeElement?.textContent).toBe("Vielleicht gehören dir auch diese Konten"),
    );
  });

  it("nennt ein Konto, das schon passt, und wählt es nicht vor", async () => {
    api({
      vorschlaege: [
        { ...FONDS, passende_konten: [GIRO.id] },
        { ...TAUSCH, passende_konten: [GIRO.id, TOPF.id] },
      ],
    });
    render(<Konten />);
    const v = await vorschlag("Von EUR Geldmarktinvest");
    expect(v.getByText("Ein passendes Konto gibt es schon: Alltag.")).toBeTruthy();
    const zweiter = await vorschlag("Umgetauscht in USD");
    expect(zweiter.getByText(/^Passende Konten gibt es schon: Alltag, .+\.$/)).toBeTruthy();
    fireEvent.click(v.getByRole("button", { name: /^Vorhandenes Konto wählen: / }));
    const dialog = within(screen.getByRole("dialog"));
    expect(dialog.getByLabelText<HTMLSelectElement>("Konto").value).toBe("");
  });

  it("verlangt eine Währung, wenn der Text keine nennt, und nimmt Zugeordnetes nur auf Wunsch mit", async () => {
    const attrappe = api({ vorschlaege: [TAUSCH] });
    render(<Konten />);
    const v = await vorschlag("Umgetauscht in USD");
    fireEvent.click(v.getByRole("button", { name: /^Konto anlegen: / }));
    const dialog = within(screen.getByRole("dialog"));
    expect(dialog.getByText(/^2 Umsätze haben schon eine Kategorie/)).toBeTruthy();
    const mit = dialog.getByLabelText<HTMLInputElement>(/^Diese Umsätze mitnehmen/);
    expect(mit.checked).toBe(false);
    fireEvent.click(dialog.getByRole("button", { name: "Konto anlegen" }));
    expect(dialog.getByText("Wähle die Währung des Kontos.")).toBeTruthy();
    fireEvent.change(dialog.getByLabelText("Währung"), { target: { value: "USD" } });
    fireEvent.click(mit);
    fireEvent.click(dialog.getByRole("button", { name: "Konto anlegen" }));
    await waitFor(async () =>
      expect(await gesendet(attrappe, "POST")).toMatchObject([
        { kennung: "k2", mitnehmen: true, neu: { waehrung: "USD" } },
      ]),
    );
  });

  it("ordnet einem vorhandenen Konto zu, ohne eines vorzuwählen und ohne Töpfe", async () => {
    const attrappe = api({ vorschlaege: [FONDS] });
    render(<Konten />);
    const v = await vorschlag("Nach EUR Geldmarktinvest");
    fireEvent.click(v.getByRole("button", { name: /^Vorhandenes Konto wählen: / }));
    const dialog = within(screen.getByRole("dialog"));
    const wahl = dialog.getByLabelText<HTMLSelectElement>("Konto");
    expect(wahl.value).toBe("");
    expect(texteDer(wahl)).toEqual(["Bitte wählen", "Alltag"]);
    fireEvent.click(dialog.getByRole("button", { name: "Konto wählen" }));
    expect(dialog.getByText("Wähle ein Konto.")).toBeTruthy();
    fireEvent.change(wahl, { target: { value: GIRO.id } });
    fireEvent.click(dialog.getByRole("button", { name: "Konto wählen" }));
    await waitFor(async () =>
      expect(await gesendet(attrappe, "POST")).toEqual([
        { kennung: "k1", antwort: "konto", konto_id: GIRO.id, mitnehmen: false },
      ]),
    );
  });

  it("zählt nur als Umschichtung, fragt dabei nach Zugeordnetem", async () => {
    const attrappe = api({ vorschlaege: [FONDS, TAUSCH] });
    render(<Konten />);
    const erster = await vorschlag("Nach EUR Geldmarktinvest");
    fireEvent.click(erster.getByRole("button", { name: "Nur als Umschichtung zählen" }));
    await screen.findByText(/zählen jetzt als Umschichtung/);
    const zweiter = await vorschlag("Umgetauscht in USD");
    fireEvent.click(zweiter.getByRole("button", { name: /^Nur als Umschichtung zählen: / }));
    const dialog = within(screen.getByRole("dialog"));
    fireEvent.click(dialog.getByRole("button", { name: "Als Umschichtung zählen" }));
    await waitFor(async () =>
      expect(await gesendet(attrappe, "POST")).toEqual([
        { kennung: "k1", antwort: "umschichtung", mitnehmen: false },
        { kennung: "k2", antwort: "umschichtung", mitnehmen: false },
      ]),
    );
  });

  it("merkt sich „Gehört mir nicht“ und speichert „Später“ nicht", async () => {
    const attrappe = api({ vorschlaege: [FONDS] });
    render(<Konten />);
    const v = await vorschlag("Nach EUR Geldmarktinvest");
    fireEvent.click(v.getByRole("button", { name: "Später" }));
    expect(v.getByText("Später. Bis dahin ändert sich nichts.")).toBeTruthy();
    expect(await gesendet(attrappe, "POST")).toEqual([]);
    fireEvent.click(v.getByRole("button", { name: "Jetzt antworten" }));
    fireEvent.click(v.getByRole("button", { name: "Gehört mir nicht" }));
    expect(await screen.findByText(/^Danach wirst du nicht mehr gefragt/)).toBeTruthy();
    expect(await gesendet(attrappe, "POST")).toEqual([
      { kennung: "k1", antwort: "fremd", mitnehmen: false },
    ]);
  });

  it("nennt den Grund, wenn eine Antwort nicht geht", async () => {
    api(
      { vorschlaege: [FONDS] },
      {
        [`POST ${PFAD}`]: new Response(JSON.stringify({ detail: "Lade die Seite neu." }), {
          status: 422,
          headers: { "Content-Type": "application/json" },
        }),
      },
    );
    render(<Konten />);
    const v = await vorschlag("Nach EUR Geldmarktinvest");
    fireEvent.click(v.getByRole("button", { name: "Gehört mir nicht" }));
    expect(await v.findByText("Lade die Seite neu.")).toBeTruthy();
  });

  it("macht frühere Antworten rückgängig", async () => {
    const eintrag = { bankkonto_id: null, konto_neu: false, umsaetze: 0 };
    const attrappe = api(
      {
        beantwortet: [
          { ...eintrag, id: "a1", text: "Auf Anlagekonto", antwort: "konto", bankkonto_id: GIRO.id, konto_neu: true, umsaetze: 3 },
          { ...eintrag, id: "a2", text: null, antwort: "fremd" },
        ],
      },
      { [`${PFAD}/a1/rueckgaengig`]: { umsaetze: 3, konto_entfernt: true } },
    );
    const { container } = render(<Konten />);
    const kopf = await screen.findByText("Deine Antworten zu eigenen Konten (2)");
    const [erste, zweite] = within(kopf.closest("details")!).getAllByRole("listitem");
    expect(erste!.textContent).toContain("„Auf Anlagekonto“Konto: Alltag · 3 Umsätze");
    expect(zweite!.textContent).toContain("nicht lesbarGehört dir nicht");
    fireEvent.click(within(erste!).getByRole("button", { name: "Rückgängig machen" }));
    expect(within(erste!).getByText(/Das Konto verschwindet, wenn es weder Stand/)).toBeTruthy();
    expect(await barrieren(container)).toEqual([]);
    fireEvent.click(within(erste!).getByRole("button", { name: "Ja, rückgängig machen" }));
    await waitFor(() =>
      expect(
        anfragen(attrappe).filter((a) => a.url.endsWith("/a1/rueckgaengig")),
      ).toHaveLength(1),
    );
  });

  it("nimmt mehrere eigene Namen an und vergisst sie einzeln", async () => {
    const attrappe = api(
      {
        namen: [
          { id: "n1", name: "Erika Mustermann", herkunft: "hand" },
          { id: "n2", name: "Erika Muster-Mann", herkunft: "auszug" },
        ],
      },
      { [`${PFAD}/namen`]: { id: "n3" }, [`${PFAD}/namen/n1`]: LEER },
    );
    const { container } = render(<Konten />);
    const feld = await screen.findByLabelText<HTMLInputElement>(
      "Auf diesen Namen laufen meine Konten",
    );
    expect(feld.value).toBe("");
    expect(screen.getByText("Erika Mustermann").textContent).toBe("Erika Mustermann");
    expect(screen.getByText("Erika Muster-Mann").textContent).toBe(
      "Erika Muster-Mann aus einem Kontoauszug",
    );
    fireEvent.change(feld, { target: { value: "Erika Maria Mustermann" } });
    fireEvent.submit(screen.getByRole("form", { name: "Eigener Name" }));
    expect(await screen.findByText("Gespeichert.")).toBeTruthy();
    expect(feld.value).toBe("");
    expect(await gesendet(attrappe, "POST", `${PFAD}/namen`)).toEqual([
      { name: "Erika Maria Mustermann" },
    ]);
    fireEvent.click(screen.getByRole("button", { name: /^Namen vergessen.*Erika Mustermann/ }));
    await waitFor(() =>
      expect(anfragen(attrappe).filter((a) => a.method === "DELETE")).toHaveLength(1),
    );
    expect(await barrieren(container)).toEqual([]);
  });

  it("nimmt nach fünf Namen keinen weiteren an", async () => {
    const namen = ["Anna", "Ida", "Maria", "Paula", "Ute"].map((v) => ({
      id: v,
      name: `Erika ${v} Muster`,
      herkunft: "hand",
    }));
    api({ namen });
    render(<Konten />);
    expect(await screen.findByText(/^Mehr als fünf Namen gehen nicht/)).toBeTruthy();
    expect(screen.queryByRole("form", { name: "Eigener Name" })).toBeNull();
    expect(screen.getAllByRole("button", { name: /^Namen vergessen/ })).toHaveLength(5);
  });
});

describe("Konto ohne bekannten Stand", () => {
  it("zeigt statt eines Betrags, was hinein- und herausging", async () => {
    const neu = {
      ...GIRO,
      id: FREMD.id,
      name: "Geldmarkt",
      iban: null,
      bekannter_stand: null,
      bekannt_am: null,
      stand: "0.00",
      hauptkonto_id: GIRO.id,
      moegliche_dubletten: 0,
      stand_fehlt: true,
      umschichtungen: [{ waehrung: "EUR", hinein: "500.00", heraus: "20.00" }],
    };
    const haupt = {
      ...GIRO,
      summe: { betrag: "-12.50", waehrung: "EUR", umgerechnet: false, unvollstaendig: false, ohne_stand: 1 },
    };
    api({}, { [LISTE]: [haupt, neu] });
    const { container } = render(<Konten />);
    const zeile = (await screen.findByText("Geldmarkt")).closest("li")!;
    expect(within(zeile).getByText("Stand noch nicht bekannt")).toBeTruthy();
    expect(zeile.textContent).toContain("Hinein 500,00\u00a0€, heraus 20,00\u00a0€. Trag unter");
    expect(zeile.textContent).not.toContain("0,00\u00a0€0,00");
    expect(within(zeile).queryByText("Kontostand nicht angegeben")).toBeNull();
    expect(screen.getByText("1 Konto ohne bekannten Stand fehlt in der Summe")).toBeTruthy();
    expect(await barrieren(container)).toEqual([]);
  });
});

describe("Vorschläge auf der Seite „Zuordnen“", () => {
  const UMSCHICHTUNG = {
    art: "umschichtung",
    verknuepft: [],
    euro_betrag: null,
    gegenumsatz_id: null,
    gegenkonto_id: GIRO.id,
    ist_umtausch: false,
    umtausch: null,
    wieder_umschichtung: false,
  };

  it("fragt auch dort und lässt mehrdeutige Umschichtungen nie gesammelt übernehmen", async () => {
    const gegen = {
      umsatz_id: "u2",
      bankkonto_id: GIRO.id,
      buchungstag: "2026-02-04",
      betrag: "12.50",
      waehrung: "EUR",
      empfohlen: true,
      passt: true,
      mit_ziel: false,
    };
    const offen = (id: string) => ({
      umsatz: { ...EINKAUF, id, zuordnung: UMSCHICHTUNG },
      zahlungen: [],
      umbuchungen: [gegen],
    });
    const attrappe = api(
      { vorschlaege: [FONDS] },
      {
        "/api/konten/kategorien": [],
        "/api/konten/vorschlaege": [offen("u1"), offen("u3")],
        "/api/konten/umsaetze/u1/umbuchung": LEER,
      },
    );
    const { container } = render(<Zuordnungsvorschlaege />);
    expect(
      await screen.findByRole("region", { name: "Vielleicht gehören dir auch diese Konten" }),
    ).toBeTruthy();
    const liste = await screen.findByRole("region", { name: "2 Vorschläge" });
    expect(within(liste).queryByRole("checkbox")).toBeNull();
    expect(within(liste).getAllByText(/ist nicht eindeutig/)).toHaveLength(2);
    expect(liste.textContent).toContain("Umschichtung: Alltag");
    expect(await barrieren(container)).toEqual([]);
    fireEvent.click(within(liste).getAllByRole("button", { name: "Als Umbuchung verbinden" })[0]!);
    await waitFor(async () =>
      expect(await gesendet(attrappe, "POST", "/api/konten/umsaetze/u1/umbuchung")).toEqual([
        { gegenumsatz_id: "u2" },
      ]),
    );
  });

  it("nennt am Umsatz das Zielkonto und was nach dem Lösen gilt", () => {
    const teile = { konten: [GIRO], kategorien: [], fertig: () => undefined };
    render(
      <Umsatzdetails umsatz={{ ...EINKAUF, zuordnung: UMSCHICHTUNG as never }} {...teile} />,
    );
    expect(screen.getByText("Umschichtung: Alltag")).toBeTruthy();
    cleanup();
    const verbunden = { ...UMSCHICHTUNG, art: "umbuchung", wieder_umschichtung: true };
    render(<Umsatzdetails umsatz={{ ...EINKAUF, zuordnung: verbunden as never }} {...teile} />);
    fireEvent.click(screen.getByRole("button", { name: "Zuordnung lösen" }));
    expect(screen.getByText(/^Die vorherige Umschichtung bleibt eine/)).toBeTruthy();
  });
});

describe("Vorschläge beim Einlesen", () => {
  const NEU = {
    nummer: 1,
    in_datei: "Giro",
    waehrung: "EUR",
    waehrung_waehlbar: false,
    gleiche_bank: [],
    weg: "neu",
    wahl: "neu",
    konto_id: null,
    name: "Revolut Giro",
    art: "giro",
    unter_nummer: null,
    unter_id: null,
    zeilen: 3,
    plan: null,
  };
  const VORSCHAU = {
    format: "revolut",
    konten: [NEU],
    umbuchungen: 0,
    umtausche: 0,
    gegenseiten: [{ ...FONDS, hauptkonto_id: null, hauptkonto_nummer: 1 }, TAUSCH],
    eingeordnet: 2,
    uebergangen: [],
    fehler: [],
    luecken: [],
  } as unknown as Vorschau;

  function zeige(gegenseiten = NICHTS_ENTSCHIEDEN.gegenseiten, teile: object = {}) {
    const entscheide = vi.fn();
    const einlesen = vi.fn();
    const attrappe = bildeApiNach({
      [`GET ${PFAD}/namen`]: [{ id: "n1", name: "Erika Mustermann", herkunft: "hand" }],
      [`POST ${PFAD}/namen`]: { id: "n2" },
      [`${PFAD}/namen/n1`]: LEER,
    });
    const ergebnis = render(
      <Auszugsvorschau
        vorschau={{ ...VORSCHAU, ...teile }}
        konten={[GIRO]}
        entschieden={{ ...NICHTS_ENTSCHIEDEN, gegenseiten }}
        entscheide={entscheide}
        arbeit={null}
        abbrechen={() => undefined}
        einlesen={einlesen}
        melde={() => undefined}
      />,
    );
    return { entscheide, einlesen, attrappe, ...ergebnis };
  }

  it("steht nach den Konten der Datei und braucht keine Antwort", async () => {
    const { container, einlesen } = zeige();
    const abschnitt = screen.getByRole("region", {
      name: "Vielleicht gehören dir auch diese Konten",
    });
    const konto = screen.getByRole("region", { name: "Revolut Giro" });
    expect(konto.compareDocumentPosition(abschnitt) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    expect(screen.getByText(/^2 Umsätze gehören zu einem Konto, nach dem du schon/)).toBeTruthy();
    expect(await barrieren(container)).toEqual([]);
    fireEvent.submit(screen.getByRole("form", { name: "Vorschau" }));
    expect(einlesen).toHaveBeenCalledOnce();
  });

  it.each([
    ["ohne Vorschlag und ohne Antwort", new Map(), { gegenseiten: [] }],
    ["mit einer gegebenen Antwort", new Map([["k1", { antwort: "umschichtung" }]]), {}],
  ] as const)("fragt nach dem eigenen Namen %s", async (_fall, antworten, teile) => {
    const { container, entscheide, attrappe } = zeige(antworten as never, teile);
    const kopf = await screen.findByText("Eigenen Namen angeben");
    const formular = screen.getByRole("form", { name: "Vorschau" });
    const bereich = kopf.closest("details")!;
    expect(bereich.open).toBe(false);
    expect(
      bereich.compareDocumentPosition(formular) & Node.DOCUMENT_POSITION_FOLLOWING,
    ).toBeTruthy();
    if (antworten.size > 0) {
      const vorschlaege = screen.getByRole("region", {
        name: "Vielleicht gehören dir auch diese Konten",
      });
      expect(
        vorschlaege.compareDocumentPosition(bereich) & Node.DOCUMENT_POSITION_FOLLOWING,
      ).toBeTruthy();
    }
    expect(await barrieren(container)).toEqual([]);
    fireEvent.change(screen.getByLabelText("Auf diesen Namen laufen meine Konten"), {
      target: { value: "Erika Maria Mustermann" },
    });
    fireEvent.submit(screen.getByRole("form", { name: "Eigener Name" }));
    // Solange gespeichert wird, ändert sich an den Entscheidungen nichts.
    const einlesen = screen.getByRole<HTMLButtonElement>("button", { name: "Einlesen" });
    expect(einlesen.disabled).toBe(true);
    await waitFor(() => expect(entscheide).toHaveBeenCalledOnce());
    expect(einlesen.disabled).toBe(false);
    expect(entscheide).toHaveBeenCalledWith({ ...NICHTS_ENTSCHIEDEN, gegenseiten: antworten });
    expect(await gesendet(attrappe, "POST", `${PFAD}/namen`)).toEqual([
      { name: "Erika Maria Mustermann" },
    ]);
    fireEvent.click(screen.getByRole("button", { name: /^Namen vergessen.*Erika Mustermann/ }));
    await waitFor(() => expect(entscheide).toHaveBeenCalledTimes(2));
    expect(anfragen(attrappe).filter((a) => a.method === "GET")).not.toHaveLength(1);
  });

  it("stellt neue Konten der Datei und aus anderen Vorschlägen zur Wahl", async () => {
    const anlegen = {
      antwort: "konto",
      neu: { name: "Fonds", art: "sparen", waehrung: "EUR" },
    } as const;
    const { entscheide } = zeige(new Map([["k1", anlegen]]));
    const erster = await vorschlag("Nach EUR Geldmarktinvest");
    expect(erster.getByText("Das Konto „Fonds“ wird angelegt.")).toBeTruthy();
    expect(screen.getByText("Dabei entstehen 2 Konten.")).toBeTruthy();
    const zweiter = await vorschlag("Umgetauscht in USD");
    fireEvent.click(zweiter.getByRole("button", { name: /^Vorhandenes Konto wählen: / }));
    const dialog = within(screen.getByRole("dialog"));
    const wahl = dialog.getByLabelText<HTMLSelectElement>("Konto");
    expect(texteDer(wahl)).toEqual([
      "Bitte wählen",
      "Alltag",
      "Revolut Giro (neu aus dieser Datei)",
      "Fonds (neu aus einem anderen Vorschlag)",
    ]);
    fireEvent.change(wahl, { target: { value: "wie-k1" } });
    fireEvent.click(dialog.getByRole("button", { name: "Konto wählen" }));
    await waitFor(() => expect(entscheide).toHaveBeenCalledOnce());
    const { gegenseiten } = entscheide.mock.calls[0]![0] as typeof NICHTS_ENTSCHIEDEN;
    expect([...gegenseiten]).toEqual([
      ["k1", anlegen],
      ["k2", { antwort: "konto", wie: "k1", mitnehmen: false }],
    ]);
    // Wird die erste Antwort zurückgenommen, fehlt der zweiten ihr Konto.
    expect([...mitAntwort(gegenseiten, "k1", null)]).toEqual([]);
    expect([...nochGefragt(gegenseiten, [FONDS])]).toEqual([["k1", anlegen]]);
  });

  it("schlägt das neue Konto der Datei als Hauptkonto vor", async () => {
    const { entscheide } = zeige();
    const v = await vorschlag("Nach EUR Geldmarktinvest");
    fireEvent.click(v.getByRole("button", { name: /^Konto anlegen: / }));
    const dialog = within(screen.getByRole("dialog"));
    expect(dialog.getByLabelText<HTMLSelectElement>(/^Gehört zu/).selectedOptions[0]!.text).toBe(
      "Revolut Giro (neu aus dieser Datei)",
    );
    fireEvent.click(dialog.getByRole("button", { name: "Konto anlegen" }));
    await waitFor(() => expect(entscheide).toHaveBeenCalledOnce());
    const { gegenseiten } = entscheide.mock.calls[0]![0] as typeof NICHTS_ENTSCHIEDEN;
    expect(gegenseiten.get("k1")?.neu).toMatchObject({
      hauptkonto_id: null,
      hauptkonto_nummer: 1,
    });
  });
});
