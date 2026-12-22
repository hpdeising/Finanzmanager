// SPDX-License-Identifier: AGPL-3.0-or-later
// Gekürzter Text mit „Ganzen Text anzeigen“, für lange Texte in Listen und Karten.
import { useId, useLayoutEffect, useRef, useState, type ReactNode } from "react";

/**
 * Ein Text, gekürzt auf zwei oder sechs Zeilen. Ob er länger ist, misst der Browser; nur dann
 * steht „Ganzen Text anzeigen“ darunter. Gekürzt wird nur die Anzeige: Screenreader lesen den
 * ganzen Text.
 */
export function Kurztext({
  children,
  zeilen = 2,
  klein = true,
  klasse = "",
}: {
  children: ReactNode;
  zeilen?: 2 | 6;
  /** Kleine Schrift wie im Verlauf; für Notizen in normaler Größe false. */
  klein?: boolean;
  klasse?: string;
}) {
  const [offen, setOffen] = useState(false);
  const [lang, setLang] = useState(false);
  const text = useRef<HTMLParagraphElement>(null);
  const id = useId();

  useLayoutEffect(() => {
    const element = text.current;
    if (element === null || offen) return;
    const miss = () => {
      // Zugeklappt hat der Text keine Breite; gemessen wird beim Aufklappen (ResizeObserver).
      if (element.closest("details:not([open])")) return;
      setLang(element.scrollHeight > element.clientHeight + 1);
    };
    miss();
    if (typeof ResizeObserver === "undefined") return;
    const beobachter = new ResizeObserver(miss);
    beobachter.observe(element);
    return () => beobachter.disconnect();
  }, [offen, children]);

  return (
    <>
      <p
        ref={text}
        id={id}
        className={`${klein ? "fm-klein " : ""}fm-mehrzeilig ${offen ? "" : `fm-kurz-${zeilen}`} ${klasse}`}
      >
        {children}
      </p>
      {(lang || offen) && (
        <button
          type="button"
          className="fm-textknopf"
          aria-expanded={offen}
          aria-controls={id}
          onClick={() => setOffen(!offen)}
        >
          {offen ? "Weniger anzeigen" : "Ganzen Text anzeigen"}
        </button>
      )}
    </>
  );
}
