// SPDX-License-Identifier: AGPL-3.0-or-later
// Chronik und Schriftverkehr einer Akte (Fachkonzept Kap. 4.5; E-57, E-62). Alle Texte sind
// erfunden.
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { anfragen, barrieren, bildeApiNach } from "../../testhilfen";
import { Chronik } from "./Chronik";
import { zeitpunkt } from "./Schriftverkehr";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const ID = "0b6c1e9e-8a8f-4c55-9a55-1f0d6f3c2b11";
const BASIS = `/api/verbindlichkeiten/akten/${ID}`;
const AKTE = {
  id: ID,
  glaeubiger_name: "Muster Inkasso",
  aktenzeichen: [{ stelle: "glaeubiger", aktenzeichen: "AZ-7" }],
  stufe: "eigentuemer",
  irrtuemlich: { geschlossen: false },
};
const EINTRAG = {
  betrag: null,
  storniert: false,
  nicht_lesbar: false,
};
const BRIEF = {
  ...EINTRAG,
  id: "9a1b2c3d-4e5f-4a6b-8c7d-9e0f1a2b3c4d",
  typ: "schriftverkehr",
  datum: "2024-03-05",
  uhrzeit: "09:30",
  richtung: "eingehend",
  art: "Brief",
  text: "Mahnung mit Frist\nzweite Zeile",
};
const ZAHLUNG = {
  ...EINTRAG,
  id: "4f3e2d1c-0b9a-4876-9543-210fedcba987",
  typ: "zahlung",
  datum: "2024-03-06",
  uhrzeit: null,
  richtung: null,
  art: null,
  text: null,
  betrag: "50.00",
};
const UNLESBAR = {
  ...BRIEF,
  id: "7c6b5a49-3827-4615-a4b3-c2d1e0f9a8b7",
  datum: "2024-03-07",
  uhrzeit: null,
  richtung: "intern",
  art: null,
  text: null,
  nicht_lesbar: true,
};
const LEER = () => new Response(null, { status: 204 });

function zeilen(): string[][] {
  return [...document.querySelectorAll("tbody tr")].map((tr) =>
    [...tr.querySelectorAll("td")].slice(0, 2).map((td) => td.textContent ?? ""),
  );
}

async function koerper(attrappe: ReturnType<typeof bildeApiNach>, methode: string, pfad: string) {
  const treffer = anfragen(attrappe).filter(
    (a) => a.method === methode && new URL(a.url).pathname === pfad,
  );
  return Promise.all(treffer.map(async (a) => JSON.parse(await a.clone().text()) as unknown));
}

describe("zeitpunkt", () => {
  it("nennt die Uhrzeit nur, wenn es eine gibt", () => {
    expect(zeitpunkt("2024-03-05", "09:30")).toBe("05.03.2024, 09:30 Uhr");
    expect(zeitpunkt("2024-03-05", null)).toBe("05.03.2024");
  });
});

describe("Chronik", () => {
  it("zeigt alle Ereignisse mit Uhrzeit, Richtung, Art und Text", async () => {
    bildeApiNach({ [BASIS]: AKTE, [`POST ${BASIS}/chronik`]: [BRIEF, ZAHLUNG, UNLESBAR] });
    render(<Chronik akteId={ID} />);
    expect(await screen.findByText("Muster Inkasso · Aktenzeichen AZ-7")).toBeTruthy();
    await screen.findByText("05.03.2024, 09:30 Uhr");
    expect(zeilen()).toEqual([
      ["05.03.2024, 09:30 Uhr", `Schriftverkehr, Eingehend · Brief${BRIEF.text}`],
      ["06.03.2024", "Zahlung · 50,00 €"],
      ["07.03.2024", "Schriftverkehr, Intern (eigener Vermerk)nicht lesbar"],
    ]);
    // Der Text steht als eigene Zeile unter der Beschreibung; Umbrüche bleiben.
    expect(document.querySelector("td .fm-zeile.fm-mehrzeilig")?.textContent).toBe(BRIEF.text);
    expect(screen.getByRole("link", { name: "Zurück zur Akte" }).getAttribute("href")).toBe(
      `#/akten/${ID}`,
    );
    expect(await barrieren(document.body)).toEqual([]);
  });

  it("bietet Ändern und Löschen nur beim Schriftverkehr an", async () => {
    bildeApiNach({ [BASIS]: AKTE, [`POST ${BASIS}/chronik`]: [BRIEF, ZAHLUNG] });
    render(<Chronik akteId={ID} />);
    await screen.findByText("05.03.2024, 09:30 Uhr");
    const [brief, zahlung] = [...document.querySelectorAll("tbody tr")] as HTMLElement[];
    expect(within(brief!).getByRole("button", { name: "Ändern" })).toBeTruthy();
    expect(within(zahlung!).queryByRole("button")).toBeNull();
  });

  it.each([
    ["mit der Stufe „lesen“", { ...AKTE, stufe: "lesen" }],
    ["an einer irrtümlich angelegten Akte", { ...AKTE, irrtuemlich: { geschlossen: true } }],
  ])("bietet %s nichts zum Bearbeiten an", async (_fall, akte) => {
    bildeApiNach({ [BASIS]: akte, [`POST ${BASIS}/chronik`]: [BRIEF] });
    render(<Chronik akteId={ID} />);
    await screen.findByText("Muster Inkasso · Aktenzeichen AZ-7");
    await screen.findByText("05.03.2024, 09:30 Uhr");
    expect(screen.queryByRole("button", { name: "Ändern" })).toBeNull();
    expect(screen.queryByRole("heading", { name: "Schriftverkehr erfassen" })).toBeNull();
  });

  it("sendet Filter und Suche im Rumpf, nie in der Adresse", async () => {
    const attrappe = bildeApiNach({ [BASIS]: AKTE, [`POST ${BASIS}/chronik`]: [] });
    render(<Chronik akteId={ID} />);
    expect(await screen.findByText("Noch keine Einträge.")).toBeTruthy();
    fireEvent.click(screen.getByRole("checkbox", { name: "Intern (eigener Vermerk)" }));
    fireEvent.click(screen.getByRole("checkbox", { name: "Eingehend" }));
    fireEvent.change(screen.getByRole("searchbox", { name: /^Suche im Schriftverkehr/ }), {
      target: { value: "  Mahnung Frist " },
    });
    fireEvent.click(screen.getByRole("button", { name: "Anzeigen" }));
    expect(await screen.findByText("Keine Einträge zu dieser Auswahl.")).toBeTruthy();
    expect(await koerper(attrappe, "POST", `${BASIS}/chronik`)).toEqual([
      { richtungen: [], suche: "" },
      { richtungen: ["eingehend", "intern"], suche: "Mahnung Frist" },
    ]);
    for (const anfrage of anfragen(attrappe)) {
      expect(new URL(anfrage.url).search).toBe("");
    }
    fireEvent.click(screen.getByRole("button", { name: "Alle zeigen" }));
    await waitFor(() =>
      expect(
        anfragen(attrappe).filter((a) => new URL(a.url).pathname === `${BASIS}/chronik`),
      ).toHaveLength(3),
    );
    expect(await screen.findByText("Noch keine Einträge.")).toBeTruthy();
    expect((screen.getByRole("checkbox", { name: "Eingehend" }) as HTMLInputElement).checked).toBe(
      false,
    );
  });

  it("erfasst Schriftverkehr und bietet Anerkenntnis und Verfahrenshandlung an", async () => {
    const attrappe = bildeApiNach({
      [BASIS]: AKTE,
      [`POST ${BASIS}/chronik`]: [],
      [`POST ${BASIS}/schriftverkehr`]: { id: BRIEF.id },
      [`POST ${BASIS}/ereignisse`]: { id: ZAHLUNG.id },
    });
    render(<Chronik akteId={ID} />);
    await screen.findByRole("heading", { name: "Schriftverkehr erfassen" });
    const text = screen.getByRole("textbox", { name: /^Text/ }) as HTMLTextAreaElement;
    expect(text.maxLength).toBe(10000);
    expect(text.required).toBe(true);
    const art = screen.getByRole("textbox", { name: /^Art/ }) as HTMLInputElement;
    expect(art.maxLength).toBe(300);
    // Wortlaut entschieden am 18.12.2026: Die Art ist lesbar gespeichert (E-62).
    expect(document.getElementById(art.getAttribute("aria-describedby") ?? "")?.textContent).toBe(
      "Etwa Brief, E-Mail, Telefonat oder Gespräch. Wird unverschlüsselt gespeichert, nichts " +
        "Vertrauliches eintragen.",
    );
    expect(await barrieren(document.body)).toEqual([]);
    fireEvent.change(screen.getByLabelText("Datum"), { target: { value: "2024-03-05" } });
    fireEvent.change(screen.getByLabelText(/^Uhrzeit/), { target: { value: "09:30" } });
    fireEvent.change(screen.getByRole("combobox", { name: "Richtung" }), {
      target: { value: "ausgehend" },
    });
    fireEvent.change(screen.getByRole("textbox", { name: /^Art/ }), {
      target: { value: "  " },
    });
    fireEvent.change(text, { target: { value: "Ich erkenne 100 Euro an." } });
    fireEvent.click(screen.getByRole("button", { name: "Speichern" }));

    const anerkenntnis = await screen.findByRole("button", { name: "Als Anerkenntnis erfassen" });
    expect(screen.getByText(/wirkt auf keine Berechnung, keine Frist/)).toBeTruthy();
    expect(screen.getByRole("button", { name: "Als letzte Verfahrenshandlung erfassen" }));
    expect(await koerper(attrappe, "POST", `${BASIS}/schriftverkehr`)).toEqual([
      {
        datum: "2024-03-05",
        uhrzeit: "09:30",
        richtung: "ausgehend",
        art: null,
        text: "Ich erkenne 100 Euro an.",
      },
    ]);
    expect(text.value).toBe("");

    fireEvent.click(anerkenntnis);
    expect(await screen.findByText("Anerkenntnis vom 05.03.2024 erfasst.")).toBeTruthy();
    expect(await koerper(attrappe, "POST", `${BASIS}/ereignisse`)).toEqual([
      { typ: "anerkenntnis", datum: "2024-03-05", uhrzeit: "09:30" },
    ]);
    expect(screen.queryByRole("button", { name: "Als Anerkenntnis erfassen" })).toBeNull();
  });

  it("ändert einen Schriftverkehr mit allen Angaben", async () => {
    const attrappe = bildeApiNach({
      [BASIS]: AKTE,
      [`POST ${BASIS}/chronik`]: [BRIEF],
      [`PUT ${BASIS}/schriftverkehr/${BRIEF.id}`]: LEER(),
    });
    render(<Chronik akteId={ID} />);
    fireEvent.click(await screen.findByRole("button", { name: "Ändern" }));
    expect(screen.getByRole("heading", { name: "Schriftverkehr ändern" })).toBeTruthy();
    expect(document.activeElement).toBe(screen.getByLabelText("Datum"));
    const text = screen.getByRole("textbox", { name: /^Text/ }) as HTMLTextAreaElement;
    expect(text.value).toBe(BRIEF.text);
    expect((screen.getByLabelText(/^Uhrzeit/) as HTMLInputElement).value).toBe("09:30");
    fireEvent.change(screen.getByLabelText(/^Uhrzeit/), { target: { value: "" } });
    fireEvent.change(text, { target: { value: "Mahnung, Frist bis 31.03." } });
    fireEvent.click(screen.getByRole("button", { name: "Speichern" }));
    await waitFor(() =>
      expect(screen.getByRole("heading", { name: "Schriftverkehr erfassen" })).toBeTruthy(),
    );
    expect(await koerper(attrappe, "PUT", `${BASIS}/schriftverkehr/${BRIEF.id}`)).toEqual([
      {
        datum: "2024-03-05",
        uhrzeit: null,
        richtung: "eingehend",
        art: "Brief",
        text: "Mahnung, Frist bis 31.03.",
      },
    ]);
    expect(screen.queryByRole("button", { name: "Als Anerkenntnis erfassen" })).toBeNull();
  });

  it("warnt beim Ändern, dass Speichern einen unlesbaren Text ersetzt", async () => {
    bildeApiNach({ [BASIS]: AKTE, [`POST ${BASIS}/chronik`]: [UNLESBAR] });
    render(<Chronik akteId={ID} />);
    fireEvent.click(await screen.findByRole("button", { name: "Ändern" }));
    expect(screen.getByText(/lässt sich nicht öffnen/)).toBeTruthy();
    expect((screen.getByRole("textbox", { name: /^Text/ }) as HTMLTextAreaElement).value).toBe("");
  });

  it("fragt vor dem Löschen nach", async () => {
    const attrappe = bildeApiNach({
      [BASIS]: AKTE,
      [`POST ${BASIS}/chronik`]: [BRIEF],
      [`DELETE ${BASIS}/ereignisse/${BRIEF.id}`]: LEER(),
    });
    render(<Chronik akteId={ID} />);
    fireEvent.click(await screen.findByRole("button", { name: "Löschen" }));
    fireEvent.click(screen.getByRole("button", { name: "Behalten" }));
    expect(anfragen(attrappe).filter((a) => a.method === "DELETE")).toHaveLength(0);
    fireEvent.click(screen.getByRole("button", { name: "Löschen" }));
    fireEvent.click(screen.getByRole("button", { name: "Endgültig löschen" }));
    await waitFor(() =>
      expect(anfragen(attrappe).filter((a) => a.method === "DELETE")).toHaveLength(1),
    );
  });

  it("zeigt die Meldung des Backends, wenn Speichern scheitert", async () => {
    bildeApiNach({
      [BASIS]: AKTE,
      [`POST ${BASIS}/chronik`]: [],
      [`POST ${BASIS}/schriftverkehr`]: new Response(
        JSON.stringify({ detail: "Der Text des Schriftverkehrs ist leer." }),
        { status: 422, headers: { "Content-Type": "application/json" } },
      ),
    });
    render(<Chronik akteId={ID} />);
    await screen.findByRole("heading", { name: "Schriftverkehr erfassen" });
    fireEvent.change(screen.getByRole("textbox", { name: /^Text/ }), { target: { value: " " } });
    fireEvent.click(screen.getByRole("button", { name: "Speichern" }));
    expect(await screen.findByText("Der Text des Schriftverkehrs ist leer.")).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Als Anerkenntnis erfassen" })).toBeNull();
  });
});
