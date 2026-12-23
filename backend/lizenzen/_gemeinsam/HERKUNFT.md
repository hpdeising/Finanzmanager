<!-- SPDX-License-Identifier: AGPL-3.0-or-later -->
# Gemeinsame Lizenztexte

Texte, die mehrere Pakete brauchen, liegen hier nur einmal. Eine Datei `*.verweis` im Ordner eines
Pakets nennt die Datei hier; auf der Seite „Lizenzen“ und in `THIRD-PARTY-LICENSES` steht der Text
trotzdem vollständig bei jedem Paket (`app/kern/web/lizenzen.py`). Ein Verweis darf nur auf eine
Datei in diesem Ordner zeigen.

## Hinweis auf den Quelltext

`quelltext-am-release.txt` ist kein Lizenztext, sondern ein eigener Hinweis für die Pakete unter
LGPL (`psycopg`, `psycopg-c`, `docxtpl`; Fachkonzept 11.3). Für `{{RELEASE}}` setzt
`app/kern/web/lizenzen.py` die Adresse des Releases ein.

## GPL 3.0

`gpl-3.0.txt` liegt bei `psycopg` und `psycopg-c`, weil die LGPL 3.0 auch den Text der GPL 3.0
verlangt (Entscheidung des Maintainers vom 23.12.2026). Nach der Einleitung folgt unverändert die
Datei `COPYING` aus `libiconv-1.18.tar.gz` von <https://ftp.gnu.org/gnu/libiconv/> (SHA-256 der
Datei `8ceb4b9ee5adedde47b31e975c1d90c73ad27b6b165a1dcd80c7c545eb65b903`; Prüfsumme des Archivs in
`.github/skripte/quellarchive.toml`).

## Hinweis der Rust-Standardbibliothek

Jede in Rust gebaute Bibliothek enthält Teile der Rust-Standardbibliothek. Das Rust-Projekt erklärt
sie als „Apache-2.0 OR MIT“, mit Ausnahmen für einzelne Dateien und mitgelieferte Crates, die sein
Hinweis vollständig aufzählt. Nach E-20 werden diese Ausnahmen nicht gegen die Liste in CLAUDE.md
geprüft; der Hinweis steht hier vollständig.

Quelle ist `share/doc/rust/COPYRIGHT-library.html` aus der Komponente `rustc` der jeweiligen Fassung
(`https://static.rust-lang.org/dist/rustc-<fassung>-x86_64-unknown-linux-gnu.tar.xz`, Archiv gegen die
`.sha256` daneben geprüft). Die Datei ist mit einer Kopfzeile versehen und von HTML in Text
umgewandelt; der Wortlaut ist unverändert. Welche Fassung ein Wheel gebaut hat, zeigt der Commit von
rustc in seiner Bibliothek (`/rustc/<commit>/…`), zugeordnet über die Tags von `rust-lang/rust`.

| Datei | Fassung | Commit von rustc | SHA-256 der HTML-Datei | genutzt von |
|---|---|---|---|---|
| `rust-standardbibliothek-1.99.0.txt` | 1.99.0 | `b940084d7eb6a299eb4bfeb8e34901bc051e7ac4` | `5647be074c8edf7339fd863055923a8fc80bc5610a8d4661ec3b767b9d392c27` | `rpds-py` |
| `rust-standardbibliothek-1.100.0.txt` | 1.100.0 | `0ef1bc386059596dada8fb65b50425aab2ea637a` | `626556344c12679d7cab2c1aa2ce80de01937b62c2c88c62f0650a469be18799` | `pydantic-core` |
| (dieselbe Datei) | 1.100.1 | `20ddd01716a87c0fcf06ae4752d85a4abc15bcdf` | `626556344c12679d7cab2c1aa2ce80de01937b62c2c88c62f0650a469be18799` | `cryptography` |

Der Hinweis aus 1.100.1 ist Byte für Byte derselbe wie aus 1.100.0; `cryptography` verweist deshalb
auf die Datei für 1.100.0.

Geprüft ist der Commit in den Wheels für `x86_64` Linux. Für `aarch64` bauen die Projekte mit
derselben Fassung; nachgeprüft ist das nicht.
