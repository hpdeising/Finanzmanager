<!-- SPDX-License-Identifier: AGPL-3.0-or-later -->
# rpds-py: Herkunft der ergänzten Lizenztexte

`rpds-py` 2026.9.1 (MIT) kommt mit `mcp` ins Image, über `jsonschema` und `referencing`. Das Wheel
enthält eine in Rust geschriebene native Bibliothek. Sein eigener Lizenztext (`LICENSE` in den
Metadaten) deckt nur `rpds-py` selbst ab, nicht die Rust-Crates und die Rust-Standardbibliothek,
die in die Bibliothek eingebaut sind. Deren Lizenz- und Hinweistexte stehen hier (CLAUDE.md,
Abschnitt Lizenzen; Fachkonzept 11.3).

## Welche Crates eingebaut sind

Ermittelt mit `cargo metadata --locked` aus dem sdist von `rpds-py` 2026.9.1 (SHA-256
`4793ef7f…`, derselbe Hash wie in `backend/uv.lock`), für `x86_64` und `aarch64` Linux. Gezählt
sind die normalen Abhängigkeiten ohne Proc-Macros und Build-Abhängigkeiten; nur sie landen in der
Bibliothek.

| Crate | Version | Lizenz | Datei | SHA-256 der Datei |
|---|---|---|---|---|
| archery | 1.2.3 | MIT | `LICENSE.md` | `e326b5fef9084c437878cc2184ba6dfa15503f46e5359dd67246f51761ea709f` |
| rpds | 1.2.1 | MIT | `LICENSE.md` | `e326b5fef9084c437878cc2184ba6dfa15503f46e5359dd67246f51761ea709f` |
| libc | 0.2.177 | MIT OR Apache-2.0 | `LICENSE-MIT` | `a8d47ff51ca256f56a8932dba07660672dbfe3004257ca8de708aac1415937a1` |
| once_cell | 1.21.3 | MIT OR Apache-2.0 | `LICENSE-MIT` | `23f18e03dc49df91622fe2a76176497404e46ced8a715d9d2b67a7446571cca3` |
| pyo3 | 0.29.3 | MIT OR Apache-2.0 | `LICENSE-MIT` | `afcbe3b2e6b37172b5a9ca869ee4c0b8cdc09316e5d4384864154482c33e5af6` |
| pyo3-ffi | 0.29.3 | MIT OR Apache-2.0 | `LICENSE-MIT` | `afcbe3b2e6b37172b5a9ca869ee4c0b8cdc09316e5d4384864154482c33e5af6` |
| smallvec | 1.15.1 | MIT OR Apache-2.0 | `LICENSE-MIT` | `0b28172679e0009b655da42797c03fd163a3379d5cfa67ba1f1655e974a2a1a9` |
| triomphe | 0.1.16 | MIT OR Apache-2.0 | `LICENSE-MIT` | `15656cc11a8331f28c0986b8ab97220d3e76f98e60ed388b5ffad37dfac4710c` |

Die Dateien stammen aus den Crates auf crates.io, die `cargo` mit den Prüfsummen aus der
`Cargo.lock` des sdist geladen hat. Bei den Crates unter „MIT OR Apache-2.0“ wird MIT gewählt.
`1-rust-crates.txt` enthält die Dateien unverändert, je mit einer Kopfzeile `=== Rust-Crate … ===`.

Nur beim Kompilieren laufen außerdem `heck`, `proc-macro2`, `quote`, `syn`, `pyo3-macros`,
`pyo3-macros-backend`, `pyo3-build-config` (MIT OR Apache-2.0), `target-lexicon`
(Apache-2.0 WITH LLVM-exception) und `unicode-ident` ((MIT OR Apache-2.0) AND Unicode-3.0). Sie
sind nicht in der Bibliothek enthalten.

## Rust-Standardbibliothek

Die Bibliothek enthält Teile der Rust-Standardbibliothek. Das Wheel ist mit Rust 1.99.0 gebaut
(Commit von rustc in der Bibliothek: `b940084d…`). Der Hinweis dieser Fassung liegt unter
`../_gemeinsam/rust-standardbibliothek-1.99.0.txt`, auf den `2-rust-standardbibliothek.verweis`
zeigt; Herkunft in `../_gemeinsam/HERKUNFT.md`. Zuerst stand hier der Hinweis aus Rust 1.97.0;
die Fassung des Wheels war damals nicht nachgeprüft.

## Bei einer neuen Version

Crates mit `cargo metadata --locked` aus dem neuen sdist neu bestimmen, Lizenzen gegen die Liste
in CLAUDE.md prüfen, die Texte erneuern und diese Datei anpassen. Die Fassung von Rust steht als
Commit in der Bibliothek; passt der Hinweis unter `_gemeinsam/` nicht, kommt der neue dazu.
`tests/test_drittlizenzen.py` (`RUST_PAKETE`) schlägt fehl, bis Version und Commit dort
nachgetragen sind. Steht eine Lizenz nicht auf der Liste: nicht aufnehmen, sondern den Maintainer
fragen.
