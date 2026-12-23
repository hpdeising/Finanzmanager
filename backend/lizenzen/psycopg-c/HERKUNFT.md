<!-- SPDX-License-Identifier: AGPL-3.0-or-later -->
# psycopg-c: Hinweis auf den Quelltext und Text der GPL

`psycopg-c` 3.3.10 (LGPL-3.0-only) bringt den Text der LGPL selbst mit. Ergänzt sind (Fachkonzept 11.3):

- `1-quelltext.verweis`: der Hinweis, dass der Quelltext am Release liegt.
- `2-gpl.verweis`: der Text der GPL 3.0. Die LGPL 3.0 verlangt ihn in Abschnitt 4 b neben dem
  eigenen; das Paket enthält ihn nicht.

Das Image enthält das Paket übersetzt (E-48). Am Release liegen zwei Archive, beide mit Prüfsumme
in `.github/skripte/quellarchive.toml`:

- `psycopg_c-3.3.10.tar.gz` von PyPI: Daraus übersetzt der Bau des Images das Paket. Es enthält nur
  den aus Cython erzeugten C-Code (`_psycopg.c`, `pq.c`), nicht die Cython-Quellen (`.pyx`).
- `psycopg-3.3.10-github.tar.gz` aus <https://github.com/psycopg/psycopg>, Tag `3.3.10`: Es enthält
  die Cython-Quellen unter `psycopg_c/`. Die übrigen Quelldateien sind in beiden Archiven gleich.
