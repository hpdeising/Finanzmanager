// SPDX-License-Identifier: AGPL-3.0-or-later
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { GRENZE_DER_TRENNUNG } from "../../kern/Haushalt";
import { anfragen, barrieren, bildeApiNach } from "../../testhilfen";
import { Freigaben, FremdeAkte } from "./Freigaben";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

// Erfundene Personen und Kennungen.
const AKTE = "0b6c1e9e-8a8f-4c55-9a55-1f0d6f3c2b11";
const BASIS = `/api/verbindlichkeiten/akten/${AKTE}`;
const ERIKA = {
  id: "6f1c2b3a-4d5e-4f60-8a7b-9c0d1e2f3a4b",
  anmeldename: "erika",
  verwalter: true,
  ich: true,
};
const JONAS = {
  id: "7a2d3c4b-5e6f-4a71-8b9c-0d1e2f3a4b5c",
  anmeldename: "jonas",
  verwalter: false,
  ich: false,
};
const MIRA = {
  id: "8b3e4d5c-6f70-4b82-9cad-1e2f3a4b5c6d",
  anmeldename: "mira",
  verwalter: false,
  ich: false,
};
const LEER = () => new Response(null, { status: 204 });

function nachbilden(betriebsart: string, freigaben: unknown[], weitere = {}) {
  return bildeApiNach({
    [`GET ${BASIS}/freigaben`]: freigaben,
    "/api/benutzer": [ERIKA, JONAS, MIRA],
    "/api/haushalt": { betriebsart, bundesland: "SH" },
    ...weitere,
  });
}

function mitMethode(attrappe: ReturnType<typeof bildeApiNach>, methode: string): Request[] {
  return anfragen(attrappe).filter((a) => a.method === methode);
}

describe("Freigaben", () => {
  it("sagt im getrennten Haushalt, wer die Akte sieht, mit der Grenze der Trennung (P-21)", async () => {
    nachbilden("haushalt_getrennt", [
      { benutzer_id: JONAS.id, anmeldename: "jonas", stufe: "bearbeiten" },
    ]);
    render(<Freigaben akteId={AKTE} uebertragen={() => {}} />);
    expect(
      await screen.findByText(
        "Diese Akte sehen nur du und die Personen, denen du sie freigegeben hast.",
      ),
    ).toBeTruthy();
    expect(screen.getByText(GRENZE_DER_TRENNUNG)).toBeTruthy();
    expect(await screen.findByRole("rowheader", { name: "jonas" })).toBeTruthy();
    expect((screen.getByLabelText("Stufe für jonas") as HTMLSelectElement).value).toBe(
      "bearbeiten",
    );
    // Wer schon eine Freigabe hat, steht nicht mehr zur Wahl.
    const person = screen.getByLabelText("Person") as HTMLSelectElement;
    expect(Array.from(person.options).map((o) => o.text)).toEqual(["Bitte wählen", "mira"]);
  });

  it("sagt im gemeinsamen Haushalt, dass Freigaben erst nach dem Umstellen gelten", async () => {
    nachbilden("haushalt_gemeinsam", []);
    render(<Freigaben akteId={AKTE} uebertragen={() => {}} />);
    expect(await screen.findByText(/sehen und bearbeiten alle Personen diese Akte/)).toBeTruthy();
    expect(screen.queryByText(GRENZE_DER_TRENNUNG)).toBeNull();
    expect(screen.queryByRole("table")).toBeNull();
  });

  it("gibt frei, ändert die Stufe und entzieht die Freigabe", async () => {
    const attrappe = nachbilden(
      "haushalt_getrennt",
      [{ benutzer_id: JONAS.id, anmeldename: "jonas", stufe: "lesen" }],
      {
        [`PUT ${BASIS}/freigaben/${MIRA.id}`]: LEER(),
        [`PUT ${BASIS}/freigaben/${JONAS.id}`]: LEER(),
        [`DELETE ${BASIS}/freigaben/${JONAS.id}`]: LEER(),
      },
    );
    render(<Freigaben akteId={AKTE} uebertragen={() => {}} />);
    fireEvent.change(await screen.findByLabelText("Person"), { target: { value: MIRA.id } });
    fireEvent.change(screen.getByLabelText("Stufe"), { target: { value: "bearbeiten" } });
    fireEvent.click(screen.getByRole("button", { name: "Freigeben" }));
    await waitFor(() => expect(mitMethode(attrappe, "PUT")).toHaveLength(1));
    let put = mitMethode(attrappe, "PUT")[0]!;
    expect(new URL(put.url).pathname).toBe(`${BASIS}/freigaben/${MIRA.id}`);
    expect(JSON.parse(await put.text())).toEqual({ stufe: "bearbeiten" });

    fireEvent.change(screen.getByLabelText("Stufe für jonas"), { target: { value: "bearbeiten" } });
    await waitFor(() => expect(mitMethode(attrappe, "PUT")).toHaveLength(2));
    put = mitMethode(attrappe, "PUT")[1]!;
    expect(new URL(put.url).pathname).toBe(`${BASIS}/freigaben/${JONAS.id}`);
    expect(JSON.parse(await put.text())).toEqual({ stufe: "bearbeiten" });

    fireEvent.click(screen.getByRole("button", { name: "Freigabe für jonas entziehen" }));
    await waitFor(() => expect(mitMethode(attrappe, "DELETE")).toHaveLength(1));
    expect(new URL(mitMethode(attrappe, "DELETE")[0]!.url).pathname).toBe(
      `${BASIS}/freigaben/${JONAS.id}`,
    );
  });

  it("überträgt die Akte; ohne Wahl gibt der Eigentümer sie ganz ab", async () => {
    const attrappe = nachbilden("haushalt_getrennt", [], {
      [`POST ${BASIS}/uebertragung`]: LEER(),
    });
    const uebertragen = vi.fn();
    render(<Freigaben akteId={AKTE} uebertragen={uebertragen} />);
    const an = (await screen.findByLabelText(
      "Neue Eigentümerin oder neuer Eigentümer",
    )) as HTMLSelectElement;
    expect(Array.from(an.options).map((o) => o.text)).toEqual(["Bitte wählen", "jonas", "mira"]);
    expect(
      (screen.getByLabelText("Keine: Du siehst die Akte danach nicht mehr.") as HTMLInputElement)
        .checked,
    ).toBe(true);
    fireEvent.change(an, { target: { value: JONAS.id } });
    fireEvent.click(screen.getByRole("button", { name: "Übertragen" }));
    const frage = screen.getByRole("group", { name: "Akte an jonas übertragen?" });
    expect(frage.textContent).toContain("Du siehst die Akte danach nicht mehr.");
    fireEvent.click(screen.getByRole("button", { name: "Abbrechen" }));
    expect(mitMethode(attrappe, "POST")).toEqual([]);
    fireEvent.click(screen.getByRole("button", { name: "Übertragen" }));
    fireEvent.click(screen.getByRole("button", { name: "Endgültig übertragen" }));
    await waitFor(() => expect(uebertragen).toHaveBeenCalledWith("keine"));
    const post = mitMethode(attrappe, "POST")[0]!;
    expect(JSON.parse(await post.text())).toEqual({ an: JONAS.id, eigene_stufe: "keine" });
  });

  it("behält beim Übertragen auf Wunsch eine eigene Stufe", async () => {
    const attrappe = nachbilden("haushalt_getrennt", [], {
      [`POST ${BASIS}/uebertragung`]: LEER(),
    });
    const uebertragen = vi.fn();
    render(<Freigaben akteId={AKTE} uebertragen={uebertragen} />);
    fireEvent.change(await screen.findByLabelText("Neue Eigentümerin oder neuer Eigentümer"), {
      target: { value: MIRA.id },
    });
    fireEvent.click(screen.getByLabelText("Lesen"));
    fireEvent.click(screen.getByRole("button", { name: "Übertragen" }));
    expect(screen.getByRole("group", { name: "Akte an mira übertragen?" }).textContent).toContain(
      "Du behältst die Stufe „Lesen“.",
    );
    fireEvent.click(screen.getByRole("button", { name: "Endgültig übertragen" }));
    await waitFor(() => expect(uebertragen).toHaveBeenCalledWith("lesen"));
    const post = mitMethode(attrappe, "POST")[0]!;
    expect(JSON.parse(await post.text())).toEqual({ an: MIRA.id, eigene_stufe: "lesen" });
  });

  it("zeigt die Ablehnung des Servers beim Übertragen", async () => {
    nachbilden("haushalt_getrennt", [], {
      [`POST ${BASIS}/uebertragung`]: new Response(
        JSON.stringify({ detail: "Das darf nur, wem die Akte gehört." }),
        { status: 403, headers: { "Content-Type": "application/json" } },
      ),
    });
    const uebertragen = vi.fn();
    render(<Freigaben akteId={AKTE} uebertragen={uebertragen} />);
    fireEvent.change(await screen.findByLabelText("Neue Eigentümerin oder neuer Eigentümer"), {
      target: { value: MIRA.id },
    });
    fireEvent.click(screen.getByRole("button", { name: "Übertragen" }));
    fireEvent.click(screen.getByRole("button", { name: "Endgültig übertragen" }));
    expect((await screen.findByRole("alert")).textContent).toContain(
      "Das darf nur, wem die Akte gehört.",
    );
    expect(uebertragen).not.toHaveBeenCalled();
  });

  it("nennt Personen ohne Eigentum ihre Stufe", () => {
    render(<FremdeAkte stufe="lesen" />);
    expect(
      screen.getByText(/Du darfst sie nur lesen; freigeben, übertragen und löschen/),
    ).toBeTruthy();
  });

  it("hat keine automatisch erkennbaren Barrieren", async () => {
    nachbilden("haushalt_getrennt", [
      { benutzer_id: JONAS.id, anmeldename: "jonas", stufe: "lesen" },
    ]);
    const { container } = render(<Freigaben akteId={AKTE} uebertragen={() => {}} />);
    await screen.findByRole("rowheader", { name: "jonas" });
    expect(await barrieren(container)).toEqual([]);
  });
});
