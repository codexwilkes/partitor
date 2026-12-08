<!-- SPDX-License-Identifier: AGPL-3.0-or-later -->
<!-- Copyright (C) 2026 Nathan Wilkes and partitor contributors -->
# Vendored files

| File | What | Version | Licence | From |
|---|---|---|---|---|
| `minisearch.js` | MiniSearch, the help search (`../help-search.js`) | 7.2.0 | MIT (`LICENSE-minisearch.txt`) | `dist/umd/index.js` of the npm package `minisearch@7.2.0`, unchanged |
| `eb-garamond-latin-600-normal.woff2` | EB Garamond 600, the display face of the page (`../index.html`) | @fontsource 5.3.0 | SIL OFL 1.1 (`LICENSE-eb-garamond.txt`) | `files/` of the npm package `@fontsource/eb-garamond@5.3.0`, unchanged |
| `atkinson-hyperlegible-latin-400-normal.woff2`, `-400-italic.woff2`, `-700-normal.woff2` | Atkinson Hyperlegible, the text face of the page | @fontsource 5.3.0 | SIL OFL 1.1 (`LICENSE-atkinson-hyperlegible.txt`) | `files/` of `@fontsource/atkinson-hyperlegible@5.3.0`, unchanged |
| `jetbrains-mono-latin-400-normal.woff2` | JetBrains Mono 400, the machine text of the page (commands, Log) | @fontsource 5.3.0 | SIL OFL 1.1 (`LICENSE-jetbrains-mono.txt`) | `files/` of `@fontsource/jetbrains-mono@5.3.0`, unchanged |

`minisearch.js` is unchanged; `tests/test_help_search.py` checks its SHA-256. To update: take the same
file of a newer release, put its SHA-256 in the test, run the query test, and name the version
here, in `NOTICE` and in the third-party list of the website.

The fonts are the same files as on partitor.ca. `../../tests/test_build_browser.py` checks the SHA-256
of each in the built folder. `build-browser.py` (`FONT_FILES`) copies them flat into `dist/`, and
`THIRD-PARTY.txt` names them. The licence texts are the OFL files of the website
(`src/third-party/licenses/`). To update: take the files of a newer @fontsource release, put the
SHA-256 values in the test, and name the version here, in `NOTICE` and in `third_party_text()`.
