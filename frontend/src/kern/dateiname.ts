// SPDX-License-Identifier: AGPL-3.0-or-later
// Dateiname beim Hochladen im Header, nie in der URL: Die URL steht in den Zugriffsprotokollen,
// und ein Dateiname kann Namen oder Aktenzeichen nennen (CLAUDE.md, Protokolle).

export const DATEINAME_KOPF = "X-Dateiname";

/** Dateiname als ext-value nach RFC 8187 in UTF-8, etwa "UTF-8''%C3%9Cberweisung.pdf". */
export function kodiereDateiname(name: string): string {
  // encodeURIComponent lässt ! ' ( ) * stehen; ' ( ) * sind in RFC 8187 kein attr-char.
  const kodiert = encodeURIComponent(name).replace(
    /[!'()*]/g,
    (zeichen) => `%${zeichen.charCodeAt(0).toString(16).toUpperCase()}`,
  );
  return `UTF-8''${kodiert}`;
}
