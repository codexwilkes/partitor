<!-- SPDX-License-Identifier: AGPL-3.0-or-later -->
<!-- Copyright (C) 2026 Nathan Wilkes and partitor contributors -->
# Operator guide: sources

`guide.md`, `guide-web.md`, `advanced.md`, `advanced-web.md` and `help/problems.md` are the sources of the operator
guide. The tool `tools/build-operator-doc.py` builds `docs/operator-flow.html` from `guide.md`,
`help/problems.md`, `operator.css` and `VERSION`. Do not edit the HTML. The website reads these
files. This file is the contract. `guide.md` is the first-time flow in the terminal only.
`guide-web.md` is the same flow in the web app (`platforms/browser/`). `advanced.md` holds the
features a new user does not need, for the terminal; `advanced-web.md` holds them for the web app.
The tool does not put `guide-web.md`, `advanced.md` or `advanced-web.md` in the HTML file; the website shows the Web guide (`guide-web.md`, the default) and the Terminal guide
(`guide.md`) as two pages with a choice at the top, and `advanced-web.md` (the default) and
`advanced.md` in the same way.

`help/` is the one help source: the general questions, the common problems and
the problem kinds. `tools/help-export.py` builds `lib/partitor/help.json` from
it. The terminal (`partitor help`), the browser page and the website read that
file.

## Build and check

```
tools/build-operator-doc.py            # write docs/operator-flow.html
tools/build-operator-doc.py --check    # exit 1 if the committed file is old
```

Needs `python3` with `markdown-it-py` and `PyYAML` (Ubuntu: `apt install
python3-markdown-it python3-yaml`). Developer machines only. Commit the sources
and the generated file together. `tools/check-repo.sh` runs `--check`.

## guide.md

Front matter (YAML), all keys required:

| Key | Content |
|---|---|
| `page_title` | the `<title>` of the page |
| `title` | the `<h1>` |
| `lede` | the paragraph under the title (inline Markdown) |
| `stages` | list of five: `id`, `num`, `name`, `what`, `long` (`true` shows the dashed marker) |
| `legend` | the line under the stage strip (inline Markdown) |
| `footer` | the footer line; `{version}` becomes the content of `VERSION` |

Never type a version number in a source. The version comes from `VERSION`.

Body: one `##` section per id, in this order: `before`, `drop`, `analyse`,
`edit`, `review`, `build`. The heading line is:

```
## Heading text {#id eyebrow="Stage 2 · takes 1–5 minutes"}
```

`before` has no stage number. The stage ids in the front matter are the ids
`drop` to `build`. Use `###` for sub-headings. No other heading level.

| Need | Write |
|---|---|
| Code, a path, a prompt | a fenced code block or `` `code` `` |
| A key | `<kbd>r</kbd>` |
| A status | `<span class="pill wait">`, `act`, `go` or `done` |
| Bold, italic | `<b>`, `<i>` or Markdown |
| A note | one block `<p class="note">…</p>` or `<p class="note proof">…</p>` |
| A screen sample | one block `<div class="screen">…</div>` (`<b>` and `<i>` inside) |
| A table | a Markdown table |

No other raw HTML. A raw block holds no blank line. Links: `#anchors` and
links into this repo only. No link to an external host. No script.

## guide-web.md

The same front matter and the same `##` sections as `guide.md`: the same stage ids and section ids,
in the same order, so that an anchor such as `#analyse` holds on both pages. The stage names, the
headings and the text say what to choose on the page, not what to type.

- Name a button, a field or a step of the app in bold, with its exact text (`**Build parts**`).
  A test finds each bold text in `platforms/browser/web/` or in the step names of the engine.
  When a label of the app changes, change it here in the same commit.
- No `<kbd>`, no "press", no "item menu" and no `partitor` command: the app has none of them.
- A `###` heading that the website puts a screenshot under is the same as in `guide.md`, or the
  slot of the website names it (`web_heading` in `content/guide-media.yml` of the website repo).
- No link to the app: the address is not allowed here. The website links to it.

## advanced.md

Front matter (YAML), all keys required: `page_title`, `title`, `lede`.

Body: any number of `##` sections, each with a different id. The heading line
is the same as in `guide.md`: `## Heading text {#id eyebrow="Menu key g"}`.
Use `###` for sub-headings. The same rules for code, keys, tables, links and
raw HTML apply. Link to the first-time flow with `[guide](guide.md)`, and to
this file with `[Advanced](advanced.md)`. `guide-web.md` links to
`advanced-web.md`; a link in `advanced-web.md` to `advanced.md` means the terminal text.

Every command and option of `partitor` that a user needs is named in
`guide.md` or `advanced.md`.

## advanced-web.md

The same front matter keys and heading lines as `advanced.md`. A section that exists in both has
the same id, so that an anchor such as `#cues` holds on both pages. `commands` (the map of **Steps**
and **All commands**) is in the web text only; `keys` and `macos` are in the terminal text only.

- The rules for labels of `guide-web.md` apply: a button, a field or a step in bold with its exact
  text, no `<kbd>`, no "press", no "item menu" and no `partitor` command. One sentence names the
  fold for the terminal bar commands.
- Do not say that a web user can type the commands: they do not run on the page.
- A change to `advanced.md` that a web user sees also changes here.

## help/

One file per section, in this order: `general.md` (questions), `problems.md`
(what goes wrong), `kinds.md` (the problem kinds of `partitor check`). A new
file needs a name in `SECTIONS` of `tools/help-export.py`.

`synonyms.txt`: words that mean the same for the search, one group a line,
separated by ` = ` (`barline = bar line`). A word is in one group only. The
help text keeps one word for one thing; the synonyms catch the words users
type.

The search (`platforms/browser/web/help-search.js`, with MiniSearch) looks at
the title, `asked` and the text. `tests/help-queries.yaml` holds real
phrasings and the entry that answers each; the test wants it in the top 3.
A missed question: add its words to `asked` of the entry, then add the
phrasing to `help-queries.yaml`.

Front matter: `title`, `eyebrow`, `kind` (`faq`, `symptom` or `problem`);
`problems.md` also `columns` (two column names for the guide page). Only
`key: value` lines and `# ` comments; a list is `[a, b]`.

One entry:

```
## The text of the question or of what the user sees {#area.name}

asked: other words; for the same question; separated by semicolons
screens: bars.menu, bars.add

The answer (faq, symptom): one or more paragraphs.
```

- The id is lower case with one dot. It never changes: the engine, the
  pages and the links use it.
- `asked` (required): the words a user types in the search. `screens`
  (optional): the question keys where the entry applies; the engine sends
  the entry with each of those questions. Every question key has an entry,
  or is on the "no help" list of `tests/test_question_help.py`. `action`
  (optional): the command that starts the fix.
- `faq` and `symptom`: the paragraphs after the meta lines are the answer.
  A symptom is one paragraph: the guide page shows it in a table cell.
  A symptom whose answer names terminal keys may end with a `do.web:`
  paragraph: the steps on the browser page. The app panel shows it in
  place of the answer, partitor.ca shows both, and the terminal guide
  page leaves it out. A symptom without `do.web:` shows its answer in the
  app with the words "In the terminal:".
- `problem`: the heading is what the user sees (`see`). Then one paragraph
  each: `why:` (the cause), `check:` (what to look at), `do.cli:` (the
  steps in the terminal menus), `do.web:` (the steps on the browser page).
  Each ends with a full stop.
- Links: `#anchors`, a doc of this repo by its file name, and pages of `https://partitor.ca/`,
  `https://app.partitor.ca/` and the partitor repository on GitHub. The
  terminal shows the address; the website makes a partitor.ca link local.
- Raw HTML: `<kbd>`, `<b>` and `<i>` only. A `<!-- comment -->` is left out
  of the export.
- No help text names a key of `score.yaml`: every fix is made in a menu or
  on the page.

## Rules for all files

- No image, no image link, no screenshot of a score or part. Screenshots
  belong in the website repo, which keeps a rights ledger. A test fails on an
  image tag or image link in this folder.
- One place per fact. If another doc states a fact, link to it.
- Menu keys: every key in the item-menu tables of `guide.md` is a key of
  `item_menu` in `lib/partitor/cli_main.py`, and the other way round. A test
  checks it.
- Write in simplified technical English (ASD-STE100 rules for sentences; no
  fixed word list). One idea in a sentence.
- The readers are professional musicians. Do not explain a musical term.
  Do not explain how parts are made. Say what to type and what happens.
- One word for one thing: bar (not measure), system, staff (not stave),
  part, group. A test fails on the other words.
- A table for keys, options and commands. A paragraph is at most 120 words.
