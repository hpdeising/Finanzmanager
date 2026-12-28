// SPDX-License-Identifier: AGPL-3.0-or-later
// Beträge als Linie (Fachkonzept Kap. 10). Alle Werte sind erfunden.
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { achsenwerte, Verlaufslinie } from "./Verlaufslinie";

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

const STELLEN = ["Jan", "Feb", "Mär"].map((kurz) => ({ name: `Ende ${kurz} 2027`, kurz }));

describe("Verlaufslinie", () => {
  it("wählt runde Achsenwerte, immer mit der Null", () => {
    expect(achsenwerte([420, 1870])).toEqual([2000, 1500, 1000, 500, 0]);
    expect(achsenwerte([-230, 1870])).toEqual([2000, 1000, 0, -1000]);
    expect(achsenwerte([-900, -100])).toEqual([0, -500, -1000]);
    expect(achsenwerte([0, 0])).toEqual([1, 0]);
  });

  it("beginnt die Achse auf Wunsch über null", () => {
    expect(achsenwerte([1870, 1420], false)).toEqual([2000, 1800, 1600, 1400]);
    expect(achsenwerte([1870, 1420], true)).toEqual([2000, 1500, 1000, 500, 0]);
    expect(achsenwerte([700, 700], false)).toEqual([701, 700]);
    expect(achsenwerte([700.4, 700.6], false)).toEqual([701, 700]);
    expect(achsenwerte([], false)).toEqual([1, 0]);
  });

  it("nennt den letzten Wert und unter dem Zeiger den der Stelle", () => {
    vi.spyOn(HTMLElement.prototype, "getBoundingClientRect").mockReturnValue({
      left: 100,
      width: 200,
    } as DOMRect);
    const { container } = render(
      <Verlaufslinie
        stellen={STELLEN}
        reihen={[
          { name: "Bisher", werte: ["0.00", "100.00", "200.00"] },
          { name: "Mit der Zahlung", werte: ["0.00", "50.00", "-200.00"] },
        ]}
      />,
    );
    const legende = container.querySelector("figcaption")!;
    expect(legende.textContent).toMatch(/^Ende Mär 2027Bisher: 200,00\s€Mit der Zahlung: −?-?200/);
    const flaeche = container.querySelector(".fm-verlaufslinie__flaeche")!;
    fireEvent.pointerMove(flaeche, { clientX: 190 });
    expect(legende.textContent).toMatch(
      /^Ende Feb 2027Bisher: 100,00\s€Mit der Zahlung: 50,00\s€$/,
    );
    fireEvent.pointerLeave(flaeche);
    expect(screen.getByText("Ende Mär 2027")).toBeTruthy();
    // Achse von 200 bis -200: Null in der Mitte, beide Reihen beginnen dort.
    const punkte = [...container.querySelectorAll("polyline")].map((l) => l.getAttribute("points"));
    expect(punkte).toEqual(["0,50 50,25 100,0", "0,50 50,37.5 100,100"]);
  });

  it("zeichnet nichts, solange es nur eine Stelle gibt", () => {
    const { container } = render(
      <Verlaufslinie stellen={STELLEN.slice(0, 1)} reihen={[{ name: "Stand", werte: ["1.00"] }]} />,
    );
    expect(container.innerHTML).toBe("");
  });
});
