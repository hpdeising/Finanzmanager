<!-- SPDX-License-Identifier: AGPL-3.0-or-later -->
# pydantic-core: Herkunft der ergänzten Lizenztexte

`pydantic-core` 2.50.5 (MIT) kommt mit `pydantic` ins Image. Das Wheel enthält eine in Rust
geschriebene native Bibliothek (`_pydantic_core.*.so`). Sein eigener Lizenztext (`LICENSE` in den
Metadaten) deckt nur `pydantic-core` selbst ab, nicht die Rust-Crates und die
Rust-Standardbibliothek, die in die Bibliothek eingebaut sind. Deren Lizenz- und Hinweistexte stehen
hier (CLAUDE.md, Abschnitt Lizenzen; Fachkonzept 11.3).

## Welche Crates eingebaut sind

Ermittelt mit `cargo metadata --locked` aus dem sdist von `pydantic-core` 2.50.5 (SHA-256
`1e740886…`, derselbe Hash wie in `backend/uv.lock`), für `x86_64` und `aarch64` Linux; beide
Listen sind gleich. Gezählt sind die normalen Abhängigkeiten ohne Proc-Macros und
Build-Abhängigkeiten; nur sie landen in der Bibliothek. Gegenprobe: Jeder Crate, dessen Pfad in der
gebauten Bibliothek des Wheels steht, ist in der Liste, darunter `icu_normalizer`; jeder Crate der
Liste steht auch in der SBOM des Wheels (`sboms/pydantic-core.cyclonedx.json`).

| Crate | Version | Lizenz | gewählt | Datei | SHA-256 der Datei |
|---|---|---|---|---|---|
| ahash | 0.8.12 | MIT OR Apache-2.0 | MIT | `LICENSE-MIT` | `0444c6991eead6822f7b9102e654448d51624431119546492e8b231db42c48bb` |
| aho-corasick | 1.1.3 | Unlicense OR MIT | MIT | `LICENSE-MIT` | `0f96a83840e146e43c0ec96a22ec1f392e0680e6c1226e6f3ba87e0740af850f` |
| arrayvec | 0.7.8 | MIT OR Apache-2.0 | MIT | `LICENSE-MIT` | `4da95ec4ecb65b738d470b7d762894ad9c97da93e6cbfb18b570fc2c96f4b871` |
| base64 | 0.23.1 | MIT OR Apache-2.0 | MIT | `LICENSE-MIT` | `ab499c75a0f0da8e0fe83bf9ba3a27e5c39705310f07107c6c66b69958d2401c` |
| bitvec | 1.0.1 | MIT | MIT | `LICENSE.txt` | `411781fd38700f2357a14126d0ab048164ab881f1dcb335c1bb932e232c9a2f5` |
| cfg-if | 1.0.0 | MIT/Apache-2.0 | MIT | `LICENSE-MIT` | `378f5840b258e2779c39418f3f2d7b2ba96f1c7917dd6be0713f88305dbda397` |
| equivalent | 1.0.3 | Apache-2.0 OR MIT | MIT | `LICENSE-MIT` | `7365cc8878a1d7ce155a58c4ca09c3d7a6be413efa5334a80ea842912b669349` |
| foldhash | 0.2.0 | Zlib | Zlib | `LICENSE` | `b1181a40b2a7b25cf66fd01481713bc1005df082c53ef73e851e55071b102744` |
| form_urlencoded | 1.2.2 | MIT OR Apache-2.0 | MIT | `LICENSE-MIT` | `20c7855c364d57ea4c97889a5e8d98470a9952dade37bd9248b9a54431670e5e` |
| funty | 2.0.0 | MIT | MIT | `LICENSE.txt` | `f790cc576999f5998c766d3d26d7d64dc368e805a98461484f65e8d961ec6d9f` |
| getrandom | 0.3.3 | MIT OR Apache-2.0 | MIT | `LICENSE-MIT` | `29e9fe5074bd27e0e5d5d110394fbbcd841baee2651a3c4b4560a632702cede4` |
| hashbrown | 0.17.1 | MIT OR Apache-2.0 | MIT | `LICENSE-MIT` | `ff8f68cb076caf8cefe7a6430d4ac086ce6af2ca8ce2c4e5a2004d4552ef52a2` |
| hex | 0.4.3 | MIT OR Apache-2.0 | MIT | `LICENSE-MIT` | `f7bdb3426d045cd50efd4953026e3eb5a83d0199f458a075602611b9344da5b9` |
| icu_collections | 1.5.0 | Unicode-3.0 | Unicode-3.0 | `LICENSE` | `f367c1b8e1aa262435251e442901da4607b4650e0e63a026f5044473ecfb90f2` |
| icu_locid | 1.5.0 | Unicode-3.0 | Unicode-3.0 | `LICENSE` | `f367c1b8e1aa262435251e442901da4607b4650e0e63a026f5044473ecfb90f2` |
| icu_locid_transform | 1.5.0 | Unicode-3.0 | Unicode-3.0 | `LICENSE` | `f367c1b8e1aa262435251e442901da4607b4650e0e63a026f5044473ecfb90f2` |
| icu_locid_transform_data | 1.5.0 | Unicode-3.0 | Unicode-3.0 | `LICENSE` | `f367c1b8e1aa262435251e442901da4607b4650e0e63a026f5044473ecfb90f2` |
| icu_normalizer | 1.5.0 | Unicode-3.0 | Unicode-3.0 | `LICENSE` | `f367c1b8e1aa262435251e442901da4607b4650e0e63a026f5044473ecfb90f2` |
| icu_normalizer_data | 1.5.0 | Unicode-3.0 | Unicode-3.0 | `LICENSE` | `f367c1b8e1aa262435251e442901da4607b4650e0e63a026f5044473ecfb90f2` |
| icu_properties | 1.5.1 | Unicode-3.0 | Unicode-3.0 | `LICENSE` | `f367c1b8e1aa262435251e442901da4607b4650e0e63a026f5044473ecfb90f2` |
| icu_properties_data | 1.5.0 | Unicode-3.0 | Unicode-3.0 | `LICENSE` | `f367c1b8e1aa262435251e442901da4607b4650e0e63a026f5044473ecfb90f2` |
| icu_provider | 1.5.0 | Unicode-3.0 | Unicode-3.0 | `LICENSE` | `f367c1b8e1aa262435251e442901da4607b4650e0e63a026f5044473ecfb90f2` |
| idna | 1.1.0 | MIT OR Apache-2.0 | MIT | `LICENSE-MIT` | `b38f11f6096706e6de553dabe2a7ed142d59b6fa8c97e290c67496154745cdd5` |
| idna_adapter | 1.2.0 | Apache-2.0 OR MIT | MIT | `LICENSE-MIT` | `8b43ce8accd61e9d370b5ca9e9c4f953279b5c239926c62315b40e24df51b726` |
| indexmap | 2.14.0 | Apache-2.0 OR MIT | MIT | `LICENSE-MIT` | `ecc269ef87fd38a1d98e30bfac9ba964a9dbd9315c3770fed98d4d7cb5882055` |
| itoa | 1.0.11 | MIT OR Apache-2.0 | MIT | `LICENSE-MIT` | `23f18e03dc49df91622fe2a76176497404e46ced8a715d9d2b67a7446571cca3` |
| jiter | 0.19.0 | MIT | MIT | `LICENSE` | `7c7134b9f7b978c03fca875517cf398db91f19bbb8109b6685e742aa3f57468e` |
| lexical-parse-float | 1.0.6 | MIT/Apache-2.0 | MIT | `LICENSE-MIT` | `23f18e03dc49df91622fe2a76176497404e46ced8a715d9d2b67a7446571cca3` |
| lexical-parse-integer | 1.0.6 | MIT/Apache-2.0 | MIT | `LICENSE-MIT` | `23f18e03dc49df91622fe2a76176497404e46ced8a715d9d2b67a7446571cca3` |
| lexical-util | 1.0.7 | MIT/Apache-2.0 | MIT | `LICENSE-MIT` | `23f18e03dc49df91622fe2a76176497404e46ced8a715d9d2b67a7446571cca3` |
| libc | 0.2.185 | MIT OR Apache-2.0 | MIT | `LICENSE-MIT` | `123a331b5dbf04c30097fa43b8f858bc85df671fe776de498d01f3d6b7c1f69e` |
| litemap | 0.7.3 | Unicode-3.0 | Unicode-3.0 | `LICENSE` | `f367c1b8e1aa262435251e442901da4607b4650e0e63a026f5044473ecfb90f2` |
| lru | 0.18.5 | MIT | MIT | `LICENSE` | `061dc50af2cd9340703daf61978af3200cf681b12ea67a323c33ba109a23a45e` |
| memchr | 2.7.4 | Unlicense OR MIT | MIT | `LICENSE-MIT` | `0f96a83840e146e43c0ec96a22ec1f392e0680e6c1226e6f3ba87e0740af850f` |
| num-bigint | 0.4.6 | MIT OR Apache-2.0 | MIT | `LICENSE-MIT` | `6485b8ed310d3f0340bf1ad1f47645069ce4069dcc6bb46c7d5c6faf41de1fdb` |
| num-integer | 0.1.46 | MIT OR Apache-2.0 | MIT | `LICENSE-MIT` | `6485b8ed310d3f0340bf1ad1f47645069ce4069dcc6bb46c7d5c6faf41de1fdb` |
| num-traits | 0.2.19 | MIT OR Apache-2.0 | MIT | `LICENSE-MIT` | `6485b8ed310d3f0340bf1ad1f47645069ce4069dcc6bb46c7d5c6faf41de1fdb` |
| once_cell | 1.21.3 | MIT OR Apache-2.0 | MIT | `LICENSE-MIT` | `23f18e03dc49df91622fe2a76176497404e46ced8a715d9d2b67a7446571cca3` |
| percent-encoding | 2.3.2 | MIT OR Apache-2.0 | MIT | `LICENSE-MIT` | `b38f11f6096706e6de553dabe2a7ed142d59b6fa8c97e290c67496154745cdd5` |
| pyo3 | 0.30.1 | MIT OR Apache-2.0 | MIT | `LICENSE-MIT` | `afcbe3b2e6b37172b5a9ca869ee4c0b8cdc09316e5d4384864154482c33e5af6` |
| pyo3-ffi | 0.30.1 | MIT OR Apache-2.0 | MIT | `LICENSE-MIT` | `afcbe3b2e6b37172b5a9ca869ee4c0b8cdc09316e5d4384864154482c33e5af6` |
| radium | 0.7.0 | MIT | MIT | `LICENSE.txt` | `13f4cc9fbc8d4a447b28aa84019c10ad4abf4b5f6919db061bf6690ccc23bc02` |
| regex | 1.13.1 | MIT OR Apache-2.0 | MIT | `LICENSE-MIT` | `6485b8ed310d3f0340bf1ad1f47645069ce4069dcc6bb46c7d5c6faf41de1fdb` |
| regex-automata | 0.4.18 | MIT OR Apache-2.0 | MIT | `LICENSE-MIT` | `6485b8ed310d3f0340bf1ad1f47645069ce4069dcc6bb46c7d5c6faf41de1fdb` |
| regex-syntax | 0.8.11 | MIT OR Apache-2.0 | MIT | `LICENSE-MIT` | `6485b8ed310d3f0340bf1ad1f47645069ce4069dcc6bb46c7d5c6faf41de1fdb` |
| serde | 1.0.229 | MIT OR Apache-2.0 | MIT | `LICENSE-MIT` | `23f18e03dc49df91622fe2a76176497404e46ced8a715d9d2b67a7446571cca3` |
| serde_core | 1.0.229 | MIT OR Apache-2.0 | MIT | `LICENSE-MIT` | `23f18e03dc49df91622fe2a76176497404e46ced8a715d9d2b67a7446571cca3` |
| serde_json | 1.0.151 | MIT OR Apache-2.0 | MIT | `LICENSE-MIT` | `23f18e03dc49df91622fe2a76176497404e46ced8a715d9d2b67a7446571cca3` |
| smallvec | 1.16.2 | MIT OR Apache-2.0 | MIT | `LICENSE-MIT` | `0b28172679e0009b655da42797c03fd163a3379d5cfa67ba1f1655e974a2a1a9` |
| speedate | 0.18.0 | MIT | MIT | `LICENSE` | `2afdd30d54b4d62b6f488a6bcc1546e84ec5061f13f4209c03d012348783795a` |
| stable_deref_trait | 1.2.0 | MIT/Apache-2.0 | MIT | `LICENSE-MIT` | `5e05b024f653a5ce199e77cbbbd42fb5553562ec714b819421ed0c3e552a75d7` |
| strum | 0.28.0 | MIT | MIT | `LICENSE` | `8bce3b45e49ecd1461f223b46de133d8f62cd39f745cfdaf81bee554b908bd42` |
| tap | 1.0.1 | MIT | MIT | `LICENSE.txt` | `8b4e95f5cf0dc40269c99f7b787203ffe04ded245ca2427422c196efa2b2f42a` |
| tinystr | 0.7.6 | Unicode-3.0 | Unicode-3.0 | `LICENSE` | `f367c1b8e1aa262435251e442901da4607b4650e0e63a026f5044473ecfb90f2` |
| url | 2.5.8 | MIT OR Apache-2.0 | MIT | `LICENSE-MIT` | `b38f11f6096706e6de553dabe2a7ed142d59b6fa8c97e290c67496154745cdd5` |
| utf16_iter | 1.0.5 | Apache-2.0 OR MIT | MIT | `LICENSE-MIT` | `3fa4ca83dcc9237839b1bdeb2e6d16bdfb5ec0c5ce42b24694d8bbf0dcbef72c` |
| utf16_iter | 1.0.5 | Apache-2.0 OR MIT | MIT | `COPYRIGHT` | `b84efe109a420fa3ca98be33f4227327af7ffa426195812c270feb1268bc2426` |
| utf8_iter | 1.0.4 | Apache-2.0 OR MIT | MIT | `LICENSE-MIT` | `3fa4ca83dcc9237839b1bdeb2e6d16bdfb5ec0c5ce42b24694d8bbf0dcbef72c` |
| utf8_iter | 1.0.4 | Apache-2.0 OR MIT | MIT | `COPYRIGHT` | `c30152c94a6d75e021adbc52b3a52470366a46edb917e17deae3259251af244c` |
| uuid | 1.23.4 | Apache-2.0 OR MIT | MIT | `LICENSE-MIT` | `436bc5a105d8e57dcd8778730f3754f7bf39c14d2f530e4cde4bd2d17a83ec3d` |
| write16 | 1.0.0 | Apache-2.0 OR MIT | MIT | `LICENSE-MIT` | `3fa4ca83dcc9237839b1bdeb2e6d16bdfb5ec0c5ce42b24694d8bbf0dcbef72c` |
| write16 | 1.0.0 | Apache-2.0 OR MIT | MIT | `COPYRIGHT` | `3210be7332b5bdf48eb24a945258b9f38616a2cceb0dfc06e3c3c7e9740475a0` |
| writeable | 0.5.5 | Unicode-3.0 | Unicode-3.0 | `LICENSE` | `f367c1b8e1aa262435251e442901da4607b4650e0e63a026f5044473ecfb90f2` |
| wyz | 0.5.1 | MIT | MIT | `LICENSE.txt` | `411781fd38700f2357a14126d0ab048164ab881f1dcb335c1bb932e232c9a2f5` |
| yoke | 0.7.4 | Unicode-3.0 | Unicode-3.0 | `LICENSE` | `f367c1b8e1aa262435251e442901da4607b4650e0e63a026f5044473ecfb90f2` |
| zerocopy | 0.8.25 | BSD-2-Clause OR Apache-2.0 OR MIT | MIT | `LICENSE-MIT` | `1a2f5c12ddc934d58956aa5dbdd3255fe55fd957633ab7d0d39e4f0daa73f7df` |
| zerofrom | 0.1.4 | Unicode-3.0 | Unicode-3.0 | `LICENSE` | `f367c1b8e1aa262435251e442901da4607b4650e0e63a026f5044473ecfb90f2` |
| zerovec | 0.10.4 | Unicode-3.0 | Unicode-3.0 | `LICENSE` | `f367c1b8e1aa262435251e442901da4607b4650e0e63a026f5044473ecfb90f2` |
| zmij | 1.0.6 | MIT | MIT | `LICENSE-MIT` | `23f18e03dc49df91622fe2a76176497404e46ced8a715d9d2b67a7446571cca3` |

Die Dateien stammen aus den Crates auf crates.io, die `cargo` mit den Prüfsummen aus der
`Cargo.lock` des sdist geladen hat. Wo ein Crate mehrere Lizenzen zur Wahl stellt, wird MIT
gewählt. Eine Datei `COPYRIGHT` im Crate kommt mit. `1-rust-crates.txt` enthält die Dateien
unverändert, je Crate mit einer Kopfzeile `=== Rust-Crate … ===`.

**Unicode-3.0:** 15 der Crates (`icu_*`, `litemap`, `tinystr`, `writeable`, `yoke`, `zerofrom`,
`zerovec`, ICU4X des Unicode-Konsortiums) stehen allein unter der Lizenz Unicode-3.0. Sie kommen
über `url` → `idna` → `idna_adapter` in die Bibliothek. Unicode-3.0 steht nicht auf der Liste in
CLAUDE.md. Die Texte stehen trotzdem hier, weil die Bibliothek sie enthält; ob die Liste ergänzt
wird oder E-20 diese Crates als Teil der Bibliothek von `pydantic-core` (MIT) abdeckt, entscheidet
der Maintainer.

Nur beim Kompilieren laufen außerdem diese Crates; sie sind nicht in der Bibliothek enthalten:
- `autocfg 1.3.0` (Apache-2.0 OR MIT)
- `displaydoc 0.2.5` (MIT OR Apache-2.0)
- `enum_dispatch 0.3.13` (MIT OR Apache-2.0)
- `heck 0.5.0` (MIT OR Apache-2.0)
- `icu_provider_macros 1.5.0` (Unicode-3.0)
- `proc-macro2 1.0.107` (MIT OR Apache-2.0)
- `pyo3-build-config 0.30.1` (MIT OR Apache-2.0)
- `pyo3-macros 0.30.1` (MIT OR Apache-2.0)
- `pyo3-macros-backend 0.30.1` (MIT OR Apache-2.0)
- `quote 1.0.44` (MIT OR Apache-2.0)
- `serde_derive 1.0.229` (MIT OR Apache-2.0)
- `strum_macros 0.28.0` (MIT)
- `syn 2.0.82` (MIT OR Apache-2.0)
- `syn 3.0.6` (MIT OR Apache-2.0)
- `synstructure 0.13.1` (MIT)
- `target-lexicon 0.13.4` (Apache-2.0 WITH LLVM-exception)
- `unicode-ident 1.0.12` ((MIT OR Apache-2.0) AND Unicode-DFS-2016)
- `version_check 0.9.5` (MIT/Apache-2.0)
- `yoke-derive 0.7.4` (Unicode-3.0)
- `zerofrom-derive 0.1.4` (Unicode-3.0)
- `zerovec-derive 0.10.3` (Unicode-3.0)

## Rust-Standardbibliothek

Das Wheel ist mit Rust 1.100.0 gebaut (Commit von rustc in der Bibliothek: `0ef1bc38…`). Der
Hinweis dieser Fassung liegt unter `../_gemeinsam/rust-standardbibliothek-1.100.0.txt`, auf den
`2-rust-standardbibliothek.verweis` zeigt; Herkunft in `../_gemeinsam/HERKUNFT.md`.

## Bei einer neuen Version

Crates mit `cargo metadata --locked` aus dem neuen sdist neu bestimmen, Lizenzen gegen die Liste
in CLAUDE.md prüfen, die Texte erneuern und diese Datei anpassen. Die Fassung von Rust steht als
Commit in der Bibliothek; passt der Hinweis unter `_gemeinsam/` nicht, kommt der neue dazu.
`tests/test_drittlizenzen.py` (`RUST_PAKETE`) schlägt fehl, bis Version und Commit dort
nachgetragen sind. Steht eine Lizenz nicht auf der Liste: nicht aufnehmen, sondern den Maintainer
fragen.
