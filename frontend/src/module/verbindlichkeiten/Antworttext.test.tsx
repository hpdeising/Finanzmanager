// SPDX-License-Identifier: AGPL-3.0-or-later
import { cleanup, render } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";

import { barrieren } from "../../testhilfen";
import { Antworttext } from "./Antworttext";

afterEach(cleanup);

function zeige(text: string): HTMLElement {
  return render(<Antworttext text={text} />).container.firstElementChild as HTMLElement;
}

describe("Antworttext", () => {
  it("zeigt Absätze, Überschriften, Listen, Hervorhebungen, Tabellen und Code", async () => {
    const inhalt = zeige(
      [
        "## Stand",
        "Die Akte ist **offen**, siehe _Forderung_ und `akte_id`.",
        "Zweite Zeile.",
        "",
        "1. Zinsen",
        "2. Kosten",
        "   - Mahnung",
        "   - Gericht",
        "",
        "- *eins*",
        "",
        "- zwei",
        "",
        "| Teil | Betrag |",
        "|:-----|-------:|",
        "| Haupt | 10,00 € |",
        "| Zinsen |",
        "",
        "```",
        "a ** b <c>",
        "```",
      ].join("\n"),
    );
    expect(inhalt.querySelector("h4")?.textContent).toBe("Stand");
    expect(inhalt.querySelector("p")?.textContent).toBe(
      "Die Akte ist offen, siehe Forderung und akte_id.\nZweite Zeile.",
    );
    expect(inhalt.querySelector("strong")?.textContent).toBe("offen");
    expect([...inhalt.querySelectorAll("em")].map((e) => e.textContent)).toEqual([
      "Forderung",
      "eins",
    ]);
    expect(inhalt.querySelectorAll(":scope > ol > li")).toHaveLength(2);
    expect(
      [...inhalt.querySelectorAll("ol ul > li")].map((e) => e.textContent),
    ).toEqual(["Mahnung", "Gericht"]);
    expect(inhalt.querySelectorAll(":scope > ul > li")).toHaveLength(2);
    expect([...inhalt.querySelectorAll("th")].map((e) => e.textContent)).toEqual([
      "Teil",
      "Betrag",
    ]);
    expect([...inhalt.querySelectorAll("td")].map((e) => e.textContent)).toEqual([
      "Haupt",
      "10,00 €",
      "Zinsen",
      "",
    ]);
    expect(inhalt.querySelector("pre")?.textContent).toBe("a ** b <c>");
    expect(await barrieren(inhalt)).toEqual([]);
  });

  it("führt kein HTML aus, lädt keine Bilder und verlinkt nichts", () => {
    const text = [
      '<img src="https://boese.example/x.png" onerror="alert(1)"><script>alert(1)</script>',
      "![Bild](https://boese.example/y.png)",
      "[Hier klicken](https://boese.example) und https://boese.example/z",
      "<a href='javascript:alert(1)'>x</a>",
    ].join("\n");
    const inhalt = zeige(text);
    expect(inhalt.textContent).toBe(text);
    expect(inhalt.querySelectorAll("a, img, script, iframe, svg, style, link")).toHaveLength(0);
    expect(inhalt.querySelectorAll("[href], [src], [style]")).toHaveLength(0);
  });

  it("lässt Unfertiges und Fremdes als Text stehen, solange die Antwort einläuft", () => {
    expect(zeige("Das ist **halb").textContent).toBe("Das ist **halb");
    expect(zeige("2 * 3 * 4 und inhalte_dritter_hier").querySelector("em")).toBeNull();
    expect(zeige("```\noffen").querySelector("pre")?.textContent).toBe("offen");
    expect(zeige("a | b").querySelector("table")).toBeNull();
    expect(zeige("").textContent).toBe("");
  });

  it("bleibt bei bösartig langen Zeichenfolgen schnell", () => {
    const beginn = performance.now();
    for (const zeichen of ["*", "_", "`", "|", "- ", "#", "|-", "**a", "_a "]) {
      zeige(zeichen.repeat(20_000));
      cleanup();
    }
    expect(performance.now() - beginn).toBeLessThan(5_000);
  });
});
