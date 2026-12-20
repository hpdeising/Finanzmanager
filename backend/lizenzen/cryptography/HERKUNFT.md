<!-- SPDX-License-Identifier: AGPL-3.0-or-later -->
# cryptography: Herkunft der ergänzten Lizenztexte

`cryptography` 51.0.1 (Apache-2.0 OR BSD-3-Clause) kommt als direkte Abhängigkeit ins Image. Das
Wheel enthält eine native Bibliothek (`hazmat/bindings/_rust.abi3.so`), in Rust geschrieben und mit
statisch eingebautem OpenSSL. Die eigenen Lizenztexte (`LICENSE`, `LICENSE.APACHE`, `LICENSE.BSD` in
den Metadaten) decken `cryptography` selbst ab, auch seine eigenen Crates `cryptography-*`, nicht
aber die fremden Rust-Crates, OpenSSL und die Rust-Standardbibliothek. Deren Lizenz- und
Hinweistexte stehen hier (CLAUDE.md, Abschnitt Lizenzen; Fachkonzept 11.3).

## Welche Crates eingebaut sind

Ermittelt mit `cargo metadata --locked --manifest-path src/rust/Cargo.toml` aus dem sdist von
`cryptography` 51.0.1 (SHA-256 `1f763c5b…`, derselbe Hash wie in `backend/uv.lock`), für `x86_64`
und `aarch64` Linux; beide Listen sind gleich. Gezählt sind die normalen Abhängigkeiten ohne
Proc-Macros und Build-Abhängigkeiten; nur sie landen in der Bibliothek. Gegenprobe: Jeder Crate,
dessen Pfad in der gebauten Bibliothek des Wheels steht, ist in der Liste; jeder Crate der Liste
steht auch in der SBOM des Wheels (`sboms/cryptography-rust.cyclonedx.json`).

| Crate | Version | Lizenz | gewählt | Datei | SHA-256 der Datei |
|---|---|---|---|---|---|
| asn1 | 0.25.1 | BSD-3-Clause | BSD-3-Clause | `LICENSE` | `c6deb2d156619439e147f8b62e1b3928598c8e3652ec8b56cc039490696b3985` |
| base64 | 0.23.1 | MIT OR Apache-2.0 | MIT | `LICENSE-MIT` | `ab499c75a0f0da8e0fe83bf9ba3a27e5c39705310f07107c6c66b69958d2401c` |
| bitflags | 2.13.2 | MIT OR Apache-2.0 | MIT | `LICENSE-MIT` | `6485b8ed310d3f0340bf1ad1f47645069ce4069dcc6bb46c7d5c6faf41de1fdb` |
| cfg-if | 1.0.5 | MIT OR Apache-2.0 | MIT | `LICENSE-MIT` | `378f5840b258e2779c39418f3f2d7b2ba96f1c7917dd6be0713f88305dbda397` |
| foreign-types | 0.3.2 | MIT/Apache-2.0 | MIT | `LICENSE-MIT` | `333ea3aaa3cadb819f4acd9f9153f9feee060a995ca8710f32bc5bd9a4b91734` |
| foreign-types-shared | 0.1.1 | MIT/Apache-2.0 | MIT | `LICENSE-MIT` | `333ea3aaa3cadb819f4acd9f9153f9feee060a995ca8710f32bc5bd9a4b91734` |
| itoa | 1.0.19 | MIT OR Apache-2.0 | MIT | `LICENSE-MIT` | `23f18e03dc49df91622fe2a76176497404e46ced8a715d9d2b67a7446571cca3` |
| libc | 0.2.191 | MIT OR Apache-2.0 | MIT | `LICENSE-MIT` | `123a331b5dbf04c30097fa43b8f858bc85df671fe776de498d01f3d6b7c1f69e` |
| once_cell | 1.21.4 | MIT OR Apache-2.0 | MIT | `LICENSE-MIT` | `23f18e03dc49df91622fe2a76176497404e46ced8a715d9d2b67a7446571cca3` |
| openssl | 0.10.82 | Apache-2.0 | Apache-2.0 | `LICENSE` | `f3d4287b4a21c5176fea2f9bd4ae800696004e2fb8e05cbc818be513f188a941` |
| openssl | 0.10.82 | Apache-2.0 | Apache-2.0 | `LICENSE-APACHE` | `c6596eb7be8581c18be736c846fb9173b69eccf6ef94c5135893ec56bd92ba08` |
| openssl-sys | 0.9.118 | MIT | MIT | `LICENSE-MIT` | `378f5840b258e2779c39418f3f2d7b2ba96f1c7917dd6be0713f88305dbda397` |
| pem | 4.0.0 | MIT | MIT | `LICENSE.md` | `b7c76ff4466a3aeb6a7d903e81b651335e97d64ecb857e2ee9812a36c6fd1acf` |
| pyo3 | 0.30.1 | MIT OR Apache-2.0 | MIT | `LICENSE-MIT` | `afcbe3b2e6b37172b5a9ca869ee4c0b8cdc09316e5d4384864154482c33e5af6` |
| pyo3-ffi | 0.30.1 | MIT OR Apache-2.0 | MIT | `LICENSE-MIT` | `afcbe3b2e6b37172b5a9ca869ee4c0b8cdc09316e5d4384864154482c33e5af6` |
| self_cell | 1.3.0 | Apache-2.0 OR GPL-2.0-only | Apache-2.0 | `LICENSE-APACHE` | `c71d239df91726fc519c6eb72d318ec65820627232b2f796219e87dcf35d0ab4` |

Die Dateien stammen aus den Crates auf crates.io, die `cargo` mit den Prüfsummen aus der
`Cargo.lock` des sdist geladen hat. Wo ein Crate mehrere Lizenzen zur Wahl stellt, wird MIT gewählt,
bei `self_cell` („Apache-2.0 OR GPL-2.0-only“) Apache-2.0. `openssl` bringt neben dem Text der
Apache-2.0 eine Datei `LICENSE` mit den Urhebern mit; beide kommen mit. `1-rust-crates.txt` enthält
die Dateien unverändert, je Crate mit einer Kopfzeile `=== Rust-Crate … ===`.

Nur beim Kompilieren laufen außerdem diese Crates; sie sind nicht in der Bibliothek enthalten:
- `asn1_derive 0.25.1` (BSD-3-Clause)
- `cc 1.12.0` (MIT OR Apache-2.0)
- `find-msvc-tools 0.1.16` (MIT OR Apache-2.0)
- `heck 0.5.0` (MIT OR Apache-2.0)
- `openssl-macros 0.1.1` (MIT/Apache-2.0)
- `pkg-config 0.3.34` (MIT OR Apache-2.0)
- `proc-macro2 1.0.107` (MIT OR Apache-2.0)
- `pyo3-build-config 0.30.1` (MIT OR Apache-2.0)
- `pyo3-macros 0.30.1` (MIT OR Apache-2.0)
- `pyo3-macros-backend 0.30.1` (MIT OR Apache-2.0)
- `quote 1.0.47` (MIT OR Apache-2.0)
- `shlex 2.0.1` (MIT OR Apache-2.0)
- `syn 3.0.10` (MIT OR Apache-2.0)
- `syn 2.0.119` (MIT OR Apache-2.0)
- `target-lexicon 0.13.6` (Apache-2.0 WITH LLVM-exception)
- `unicode-ident 1.0.27` ((MIT OR Apache-2.0) AND Unicode-3.0)
- `vcpkg 0.2.15` (MIT/Apache-2.0)

## OpenSSL

Die Bibliothek enthält OpenSSL 4.1.1 (Apache-2.0), statisch gelinkt. So steht es in der SBOM des
Wheels (`sboms/sbom.json`: Quelle `openssl-4.1.1.tar.gz`, SHA-256
`cb6a1080edd2f71fd0cf785d57df479fe67998aa166151f407cb50e50db8fc62`), und die Bibliothek meldet
„OpenSSL 4.1.1 1 Dec 2026“. `2-openssl.txt` enthält `LICENSE.txt` (SHA-256
`7d5450cb2d142651b8afa315b5f238efc805dad827d91ba367d8516bc9d49e7a`) und `AUTHORS.md` (SHA-256
`b9f638dfc06b59c2d3b808186c3b30f713805a5db390f5b77b1703ac58acb83e`) aus diesem Archiv, geladen
von den Releases des OpenSSL-Projekts auf GitHub und gegen den Hash aus der SBOM geprüft;
unverändert, je mit einer Kopfzeile.

## Rust-Standardbibliothek

Das Wheel ist mit Rust 1.100.1 gebaut (Commit von rustc in der Bibliothek: `20ddd017…`). Sein
Hinweis ist Byte für Byte derselbe wie der aus 1.100.0; `3-rust-standardbibliothek.verweis` zeigt
deshalb auf `../_gemeinsam/rust-standardbibliothek-1.100.0.txt`. Herkunft in
`../_gemeinsam/HERKUNFT.md`.

## Bei einer neuen Version

Crates mit `cargo metadata --locked` aus dem neuen sdist neu bestimmen, die Fassung von OpenSSL aus
der SBOM des Wheels lesen, Lizenzen gegen die Liste in CLAUDE.md prüfen, die Texte erneuern und
diese Datei anpassen. Die Fassung von Rust steht als Commit in der Bibliothek; passt der Hinweis
unter `_gemeinsam/` nicht, kommt der neue dazu. `tests/test_drittlizenzen.py` (`RUST_PAKETE`)
schlägt fehl, bis Version und Commit dort nachgetragen sind. Steht eine Lizenz nicht auf der Liste:
nicht aufnehmen, sondern den Maintainer fragen.
