// SPDX-License-Identifier: AGPL-3.0-or-later
// Nur für die Vorschauen: stellt das Thema nach der Adresse ein (?thema=hell oder ?thema=dunkel,
// ohne Angabe gilt die Einstellung des Systems) und setzt eine Leiste zum Umschalten an den
// Anfang der Seite. Nichts hiervon gehört ins Programm.
(function () {
  "use strict";

  var THEMEN = { hell: "light", dunkel: "dark" };
  var gewaehlt = new URLSearchParams(window.location.search).get("thema");
  var thema = Object.prototype.hasOwnProperty.call(THEMEN, gewaehlt) ? gewaehlt : "";

  if (thema) {
    document.documentElement.setAttribute("data-theme", THEMEN[thema]);
  }

  function mitThema(adresse, name) {
    return name ? adresse + "?thema=" + name : adresse;
  }

  function verweis(text, adresse, aktuell) {
    var a = document.createElement("a");
    a.textContent = text;
    a.href = adresse;
    if (aktuell) {
      a.setAttribute("aria-current", "true");
    }
    return a;
  }

  var seite = window.location.pathname.split("/").pop() || "index.html";
  var leiste = document.createElement("nav");
  leiste.className = "vorschau-leiste";
  leiste.setAttribute("aria-label", "Vorschau");

  if (seite !== "index.html") {
    leiste.appendChild(verweis("Alle Vorschauen", mitThema("index.html", thema), false));
  }
  var wort = document.createElement("span");
  wort.textContent = "Thema:";
  leiste.appendChild(wort);
  leiste.appendChild(verweis("System", seite, thema === ""));
  leiste.appendChild(verweis("Hell", mitThema(seite, "hell"), thema === "hell"));
  leiste.appendChild(verweis("Dunkel", mitThema(seite, "dunkel"), thema === "dunkel"));

  // Verweise zwischen den Vorschauen behalten das gewählte Thema.
  if (thema) {
    document.querySelectorAll('a[href$=".html"]').forEach(function (a) {
      a.setAttribute("href", mitThema(a.getAttribute("href"), thema));
    });
  }

  document.body.insertBefore(leiste, document.body.firstChild);
})();
