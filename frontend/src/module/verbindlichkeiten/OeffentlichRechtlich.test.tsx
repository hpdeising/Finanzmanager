// SPDX-License-Identifier: AGPL-3.0-or-later
// Kennzeichen „öffentlich-rechtlich“ (Fachkonzept Kap. 5.4, 9; E-59, P-26).
import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";

import { OeffentlichRechtlich } from "./OeffentlichRechtlich";

afterEach(cleanup);

describe("OeffentlichRechtlich", () => {
  it("beschreibt das Kennzeichen so, dass es zu beiden Einstellungen von P-26 passt", () => {
    render(<OeffentlichRechtlich akteId="a1" wert={false} bearbeiten fertig={() => {}} />);
    const satz = screen.getByText(/öffentlich-rechtliche Forderung/, { selector: "p" });
    // „nur_hinweis“: Hinweis statt Verjährung und Rechtsbehelfsfristen.
    expect(satz.textContent).toMatch(/einen Hinweis/);
    // „wie_jede_akte“: beides wie bei jeder Akte. Keine Aussage ohne Bedingung.
    expect(satz.textContent).toMatch(/oder berechnet beide wie bei jeder Akte/);
    expect(satz.textContent).not.toMatch(/berechnet das Programm weder/);
  });
});
