<!-- SPDX-License-Identifier: AGPL-3.0-or-later -->
<!-- Copyright (C) 2026 Nathan Wilkes -->
# Architecture

How partitor is built and how a score becomes parts. The rules and algorithms are in
`docs/DESIGN.md`; this page is the map. It is checked against the code before every release.
Contributors: the diagrams follow the contract at the end of this page.

## The parts of a run

partitor runs in two ways: as a command-line program on Linux, or in a web
browser. Both run the same engine. Neither has a server program
that handles your scores.

**In the browser.** The host only sends the page files. The engine runs inside your browser, in the
browser's own sandbox. Your scores stay on your computer and nothing
is uploaded. The library of your pieces is kept in the browser's storage, and the browser can clear it:
**Save zip** keeps a copy of a piece. The browser cannot open a network share.

```mermaid
flowchart TB
  subgraph computer["Your computer"]
    subgraph browser["Web browser: its own sandbox"]
      page["Page: questions, proof and buttons"]
      engine["partitor engine, with text recognition (OCR)"]
      store["Browser storage: your pieces"]
    end
    files["Your files: score PDFs, parts, saved zips"]
  end
  host["Web host: sends the page files only"]
  host -->|"page files"| page
  page --> engine
  engine <--> store
  files <-->|"import PDFs and zips, download parts and zips"| page
```

**On Linux (terminal).** You start `bin/partitor` as root. This small wrapper checks the library
folder and never reads a PDF. It starts the engine as the system user `partitor`, in a sandbox
(`docs/SANDBOX.md`) with no network. The engine reads score PDFs from the `inbox` folder of
the library and writes proofs and parts into the `library` folder.

```mermaid
flowchart TB
  subgraph terminal["Your terminal (Linux)"]
    op["Terminal or SSH"]
  end
  subgraph host["Linux host"]
    wrapper["bin/partitor: root wrapper, never reads a PDF"]
    subgraph sandbox["Sandbox: no network, read-only"]
      engine["lib/partitor-engine: launcher"]
      pkg["lib/partitor: the engine package"]
    end
  end
  subgraph fm["Your file manager"]
    files["File manager, SFTP or NAS app"]
  end
  subgraph library["Library folder: local, or an SMB share"]
    inbox["inbox: score PDFs"]
    items["library: one folder per piece, with proof and parts"]
  end
  op --> wrapper
  op ~~~ files
  wrapper -->|"systemd-run"| engine
  engine --> pkg
  pkg -->|"reads"| inbox
  pkg -->|"writes"| items
  files <-->|"PDFs in, parts out"| library
```

The library layout is a stable contract (`docs/LIBRARY-LAYOUT.md`). Everything else in a piece
folder is internal.

## From score to parts

Five stages. You can go back from Review to Edit as often as you like. Nothing is built until
the last stage. On Linux you add a score by putting the PDF in the inbox. In the browser you click
**New score from a PDF**.

```mermaid
flowchart TB
  drop["1 Add: the score PDF"]
  analyse["2 Analyse: read every page"]
  edit["3 Edit: names, choices, layout"]
  review["4 Review: proof and settings"]
  build["5 Build: one PDF per part"]
  drop --> analyse
  analyse -->|"proof"| edit
  edit --> review
  review -->|"go back"| edit
  review --> build
```

- **Analyse.** Vector and scanned pages are read the same way: partitor draws each page, finds the
  staves and systems, and reads the staff names and bar numbers (`docs/DESIGN.md` §4). It keeps the
  result of each page, so a second analysis is faster.
- **Edit and Review.** Your answers are saved in the settings of the piece and nothing is built.
- **Build.** The saved systems are fitted onto pages. Page turns decide the page count
  (`docs/DESIGN.md` §5). Cues that you set are drawn above the long rests. Each part also gets a
  large-print copy.

## The modules

The engine is the package `lib/partitor/`. Each module has a level. A module imports only
from a strictly lower level, so there is no cycle. The block below comes from `tools/modules.txt`.
The list of what each module owns is in `docs/DESIGN.md` §12.1.

<!-- BEGIN GENERATED: module-levels (tools/check-architecture.py --write) -->
```mermaid
flowchart TB
  subgraph L9["Level 9"]
    cli_main["cli_main"]
  end
  subgraph L8["Level 8"]
    cli_items["cli_items"]
  end
  subgraph L7["Level 7"]
    cli_bars["cli_bars"]
    cli_parts["cli_parts"]
    cli_review["cli_review"]
    cli_plantab["cli_plantab"]
    cli_cues["cli_cues"]
  end
  subgraph L6["Level 6"]
    checks["checks"]
    cli_common["cli_common"]
  end
  subgraph L5["Level 5"]
    build["build"]
    proof["proof"]
    cli_joins["cli_joins"]
  end
  subgraph L4["Level 4"]
    partplan["partplan"]
    library["library"]
  end
  subgraph L3["Level 3"]
    cueplace["cueplace"]
    tacet["tacet"]
    analysis["analysis"]
    render["render"]
    libsettings["libsettings"]
  end
  subgraph L2["Level 2"]
    markcopy["markcopy"]
    parallel["parallel"]
    runlog["runlog"]
    lines["lines"]
    ownership["ownership"]
    cues["cues"]
    stagecache["stagecache"]
  end
  subgraph L1["Level 1"]
    bars["bars"]
    console["console"]
    clef["clef"]
    prefixes["prefixes"]
    history["history"]
    strips["strips"]
    turnplan["turnplan"]
    vision["vision"]
  end
  subgraph L0["Level 0"]
    config["config"]
    mapping["mapping"]
    answers["answers"]
    model["model"]
    hooks["hooks"]
    accel["accel"]
    npkernels["npkernels"]
    kernelcalls["kernelcalls"]
    helptext["helptext"]
    record["record"]
    outfile["outfile"]
    typography["typography"]
    hbars["hbars"]
    journal["journal"]
    tempo["tempo"]
    headmarks["headmarks"]
    ledgerlines["ledgerlines"]
  end
  cli_main ~~~ cli_items
  cli_items ~~~ cli_bars
  cli_bars ~~~ checks
  checks ~~~ build
  build ~~~ partplan
  partplan ~~~ cueplace
  cueplace ~~~ markcopy
  markcopy ~~~ bars
  bars ~~~ config
```
<!-- END GENERATED -->

## Platforms

Linux is the primary system. The core in `lib/partitor/` has no operating-system checks. The few
things that differ (free memory, the console, the Tesseract path or another OCR engine, the
default library folder) are hooks in `lib/partitor/hooks.py` with Linux defaults. A platform pack
replaces them (`platforms/windows/`, `platforms/browser/`, and `platforms/linux/` for the Rust kernels). On Windows and macOS there is no
wrapper and no sandbox: the engine runs directly, so open only PDFs that you trust. The browser
pack runs the engine in WebAssembly, inside the browser's sandbox, with the WebAssembly Tesseract
as its OCR engine.

Eight hooks are for kernels: small Rust functions (`kernels/`) that run the heaviest pixel steps faster, with the same output.
The browser pack runs them in WebAssembly. On Linux they are optional: `partitor-install` builds them when `cargo` is installed, and the
pack in `platforms/linux/` calls them. Both packs use the same checked functions (`kernelcalls`). The core asks the light module `accel` for a kernel. When there is none, or
when the kernel cannot take the input, the core runs its own code, with the same methods in numpy where numpy has a fast form (`npkernels`).

```mermaid
flowchart TB
  core["lib/partitor: the core, no OS checks"]
  hooks["lib/partitor/hooks.py: Linux defaults"]
  windows["platforms/windows: replaces the hooks"]
  browser["platforms/browser: replaces the hooks, OCR and kernels in WebAssembly"]
  linux["platforms/linux: the Rust kernels, optional"]
  core --> hooks
  windows -.->|"installs its hooks"| hooks
  browser -.->|"installs its hooks"| hooks
  linux -.->|"installs its hooks"| hooks
```

## Contract for the diagrams

The website draws each `mermaid` block itself, in the site colours. It reads this subset only:

- the first line is `flowchart TB` or `flowchart LR`;
- `subgraph ID["Title"]` ... `end` (they can nest);
- a node is `ID["Label"]`;
- an edge is `A --> B`, `A <--> B` (two arrows), `A -->|"text"| B`, `A -.-> B` (dotted) or `A ~~~ B` (no line, only order);
- a line that starts with `%%` is a comment.

Any other syntax fails the check in partitor and the build of the website. A path in the text
(`bin/partitor`) or at the start of a label must exist in the repository.
