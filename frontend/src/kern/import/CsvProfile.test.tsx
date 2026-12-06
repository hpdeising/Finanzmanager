// SPDX-License-Identifier: AGPL-3.0-or-later
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { anfragen, barrieren, bildeApiNach } from "../../testhilfen";
import { CsvProfile } from "./CsvProfile";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const PFAD = "/api/import/csv-profile";

function ausfuellen() {
  fireEvent.change(screen.getByLabelText("Name des Profils"), {
    target: { value: "Beispielbank" },
  });
}

describe("CsvProfile", () => {
  it("bietet Datum, Dezimal- und Tausenderzeichen als Auswahl, Voreinstellung wie bisher", () => {
    bildeApiNach({});
    render(<CsvProfile profile={[]} geaendert={() => {}} />);
    const datum = screen.getByLabelText("Datumsformat") as HTMLSelectElement;
    const dezimal = screen.getByLabelText("Dezimalzeichen") as HTMLSelectElement;
    const tausender = screen.getByLabelText("Tausenderzeichen") as HTMLSelectElement;
    expect([...datum.options].map((o) => o.text)).toEqual(["TT.MM.JJJJ", "TT.MM.JJ", "JJJJ-MM-TT"]);
    expect([...dezimal.options].map((o) => o.text)).toEqual(["Komma", "Punkt"]);
    expect([...tausender.options].map((o) => o.text)).toEqual([
      "keins",
      "Punkt",
      "Komma",
      "Leerzeichen",
    ]);
    expect([datum.value, dezimal.value, tausender.value]).toEqual(["%d.%m.%Y", ",", "."]);
  });

  it("sendet die Auswahl", async () => {
    const attrappe = bildeApiNach({ [`POST ${PFAD}`]: { id: "p1" } });
    const geaendert = vi.fn();
    render(<CsvProfile profile={[]} geaendert={geaendert} />);
    ausfuellen();
    fireEvent.change(screen.getByLabelText("Datumsformat"), { target: { value: "%Y-%m-%d" } });
    fireEvent.change(screen.getByLabelText("Dezimalzeichen"), { target: { value: "." } });
    fireEvent.change(screen.getByLabelText("Tausenderzeichen"), { target: { value: "" } });
    fireEvent.click(screen.getByRole("button", { name: "Profil speichern" }));
    await waitFor(() => expect(geaendert).toHaveBeenCalled());
    const post = anfragen(attrappe).find((a) => a.method === "POST");
    const koerper = JSON.parse(await post!.text());
    expect([koerper.datumsformat, koerper.dezimaltrennzeichen, koerper.tausendertrennzeichen]).toEqual(
      ["%Y-%m-%d", ".", null],
    );
  });

  it("lehnt gleiche Dezimal- und Tausenderzeichen ab, ohne zu senden", async () => {
    const attrappe = bildeApiNach({ [`POST ${PFAD}`]: { id: "p1" } });
    render(<CsvProfile profile={[]} geaendert={() => {}} />);
    ausfuellen();
    fireEvent.change(screen.getByLabelText("Tausenderzeichen"), { target: { value: "," } });
    fireEvent.click(screen.getByRole("button", { name: "Profil speichern" }));
    expect(await screen.findByText(/müssen sich unterscheiden/)).toBeTruthy();
    expect(anfragen(attrappe).some((a) => a.method === "POST")).toBe(false);
  });

  it("hat keine automatisch erkennbaren Barrieren", async () => {
    bildeApiNach({});
    const { container } = render(<CsvProfile profile={[]} geaendert={() => {}} />);
    expect(await barrieren(container)).toEqual([]);
  });
});
