<!-- SPDX-License-Identifier: AGPL-3.0-or-later -->
<!-- Copyright (C) 2026 Nathan Wilkes -->
# The browser page for musicians

Reference for developers and testers: what each part of the musician page (`web/index.html`) shows
and which engine question it answers. For the short guide, read `platforms/browser/README.md`. For
the internals (worker, hooks, limits, test page), read `docs/BROWSER-INTERNALS.md`.

The page at the site root (<https://app.partitor.ca/>). The type and the colours of partitor.ca: EB Garamond
for the questions, titles and small-caps headings, Atkinson Hyperlegible for the text and the
controls, JetBrains Mono only for machine text (commands, the Log). The fonts are files beside the
page (`web/vendor/`, SIL OFL 1.1, the same origin), not a font service. Three text sizes (14, 17 and
21 px; the browser zoom makes them larger or smaller), one box look, and one height for the
controls. The colours are the tokens of the website, with two more for the app (`--warn` for
"may make the parts wrong", `--field-line` for the edge of a field). The header holds the name only. **help** at the bottom opens the questions and
answers of the partitor website (`/faq/`, with the help search) in a new tab (the page keeps the
running engine); each question has its own "Help for this screen". The rows of a form (part
names, ambitus, the parts of a system) are one grid: the fields and check boxes start at the
same place, and on a narrow form the label stands above its field. The bottom line: the version, **source** (`SOURCE.txt`), **licences**
(`THIRD-PARTY.txt`) and **help**. The page does not link to the developer test page. The status
line names the piece of the question ("Title: partitor asks") and what finished ("Finished:
building the parts of …"; a new score that goes on to the build after **Yes** to "Build now?" ends
with "Finished: building the parts.", `labelAfter` of `ask.js`). On a narrow screen (one column) the proof comes after the questions,
and the bottom line comes last. **Stop**, **Later** and **Next problem** say in a tooltip what they do.
While the engine works, **Stop** stands at the end of the status line (a question has its own **Stop**).

- **Plain words:** the page names the menu keys in words (**Build the parts**, **Back to your
  pieces**; no letter before them, and no **o**: the problems show already), the clefs by name
  (French violin clef for G1), the places as "page 1, system 1" (not p1.s1), the first questions of
  a new score in full sentences, and the proof by the title of the piece. The engine's own text stays
  in the Log.
- **Your pieces:** one card a piece, newest first: title, composer, status (the id only as a tooltip) (as the item menu
  says it) and the number of part files (large-print copies counted apart); when a build must analyse pages first, a line says how
  many and how long on this computer (`page.item_info` `analyse`, from the times of the analyses
  before). Buttons: **Continue** (the item menu; the page answers
  the library menu with the piece's id, and `q` when the item menu ends), **Build parts**
  (`rebuild <id>`), **Download parts** (a zip of the part PDFs), **Save zip** (the whole piece,
  to keep) and **Show proof**. One main action on the screen (a filled button): on the first card
  (the newest piece) only, **Build parts** when it waits for a build, **Download parts** when it is
  built, else **Continue**. **More** on a card: **Draw the proof again** (`proof <id>`; the proof
  column shows the new proof), **Name the files after the title** (`rename <id>`) and **Delete this
  piece…**. With two pieces or more, **Find a piece** above the cards shows the pieces that have
  every word in their id, folder name, composer, short composer, title, subtitle or parts
  (`page.find_words`, the fields that `list WORDS` matches, `cli_items.item_matches`).
- **New score from a PDF** starts the wizard `new` (the main action only when the list is empty). **Open a saved zip** brings a piece back;
  **Open a folder…** opens an item folder (`webkitdirectory`), also one of a Linux library.
- **Logo on the parts** (a fold under the pieces): **Choose a PNG…** makes a PNG of 1 MiB at most the
  library logo, `/partitor/logo.png` beside `inbox/` and `library/`, where a build finds it
  (`library.library_logo`, as `logo.png` in the library folder on Linux). The page shows it and has
  **Remove the logo**. A file that is not a PNG that PyMuPDF reads is refused with the reason
  (`page.logo_error`). The setting `logo=off` of a piece still leaves it off. **Save zip** holds one
  piece, not the logo: a zip opened in another browser has no logo there. `PARTITOR_LOGO` does not
  exist in a browser.
- **Questions** come as forms from the engine's data: the lines the question is about, the
  question (a long explanation in brackets shows as a short list under it), a field with the default in grey italic (an empty field and **OK** takes it; the page
  says "blank" where the engine says "Enter"), a button for each
  known answer (Yes and No, without the engine's `[y/N]`; the keys of the item menu, the default one
  focused, and filled as the main action when the screen has no other; in the item menu of a piece that
  has no problem that blocks and waits for a build, **Build the parts** is that button in place of
  the default; a yes/no without a default (the two bar questions where the count proves
  nothing, 0.45.0) marks and focuses none, and a note says what the count shows; parts; the inbox PDFs), and **Stop** (the answer `q`), after those buttons.
- **An uncertain system** shows as a form: the system cut from the proof, a list of the parts for
  each staff with the suggestion chosen, **Accept the suggestion** (or **Use these parts**), **Back
  to the system before** (from the second one on), **Join
  with the system below**, **Leave the whole system out** (it asks first) and **Stop for now**.
  The rows are named Top staff, Second staff … Twelfth staff (not "Staff 4", which is the name
  that detect gives a part without a label). Each list has **New part…** (0.48.0): a box opens
  under the rows with the name field, **Add the part** (not the main action) and **Cancel**; the
  page answers `n`, then the name (`parts.new_name`), and the engine asks the same system again
  with the new part in the list, marked "(new part)"; the lists keep what was chosen. A name that
  the engine refuses (a part or a group has it) comes back as a question with the reason. A staff
  whose map names a part that is not in the part list says "was Bass Trombone, not a part now".
  Under the rows of a system with two staves or more: choose the same part for both to print two
  staves as one part.
- **Help for this screen** (a fold under each question): the help entries that the engine names
  for the question (`Question.help`, the same entries as `?` in the terminal; DESIGN.md §12.8), and
  a box that searches the help (`help-search.js` with MiniSearch, the search of partitor.ca;
  `build-browser.py` puts both and `help.json` beside the page). Nothing is sent anywhere. A
  common problem shows its steps for this page (`web`), or its terminal answer, marked so.
- **Problems** (the item menu): the open problems of the piece lead (`data.problems` of `item.menu`,
  DESIGN.md §12.7), one at a time: how bad it is, its text, **Why** and **Check** from `help.json` (by
  the problem's help id; `build-browser.py` puts the file beside the page), and its fixes as buttons,
  **Later** and **Next problem**. Problems of one kind whose fixes all open the same form (for
  example "Staff 2 has no name" for each staff) are one card with a list: one form answers them all,
  and **Later** puts the whole card aside. The problem is framed on the proof. A fix answers the engine's own
  questions: the menu key (for example **b**), then the typed answer (`d 31:3`), then Enter, so the
  terminal and the page give the same parts; a fix without an answer opens that menu. After a fix
  that saved a change (the item menu's `change`, the number of the last saved change, rose),
  **Changed** and **Undo** show: **Undo** answers menu key **z** (the history) and Yes. A fix that
  saved nothing says "No change was saved." The keys of the item menu wait under
  **All commands**; **r** (build) and **back** stay in view.
- **Steps** above the problems: Score, Parts, Systems, Bars, Layout, Build, Check the parts, each
  with its state: ✓, "Bars: 2 open", or "Build: not yet" (`steps` of `item.menu`,
  `checks.job_steps`; the table `checks.STEP_OF` gives each problem kind its step). A step with
  open problems shows the first one in the card below, also one put aside with **Later**; another
  step opens its form (its menu key); **Check the parts** opens the part viewer.
- **partitor wrote:** above the problems, what the last menu command printed after its last
  answer (`said` of `item.menu`): the result of a key that only prints, such as **v** or **f**, or
  the `ERROR:` line of a command that stopped. After a build it waits under **What partitor wrote**.
- **After a build** from the item menu (**r**): "Parts built: N" and **Download parts**, the main
  action (the first fix of a problem is then not filled). That button
  leaves the item menu (Enter, then `q` for the library menu) and makes the zip of the parts.
- **New score:** "Build now?" shows the open problems first (`problems` of `new.build`), with the
  review as partitor prints it in a fold; when a problem must be fixed, **No** is the default. **No**
  opens the item menu of the new piece when the wizard ends, for the edits before the build.
- **Your parts** (after a build, under the problems; open after a build): each part file with its pages and page turns;
  a part that turns while it plays has **Fix page turns** (menu key **f** with the number of the
  part). The form **Page turns of** the part shows the options of the planner (paper, staff size,
  pages, turns while the part plays; the one as built marked): first the default view of `plan`
  (as built, and the best of each paper), and **Show every option** adds the others, as
  `plan --all`; **Use this option** sets it
  (`plan.option`), an option that is not possible shows its note. The fix of the problem "A page
  turn of a part comes while the part plays" opens the same form.
- **See the parts** (in **Your parts**, and the step **Check the parts** when it has no open
  problem): the part viewer, a dialog with one page of one built part at a time, drawn from the
  part PDF with PyMuPDF at the width of the screen. **Part** chooses the part; **Previous page**,
  **Next page** and the arrow keys turn; Escape closes. Marks on the page: the page turn after it
  (red: while the part plays), the rests of several bars, and the cues. A mark says what it is;
  the red one has **Show in the problems**, and **Problems of this part** links each problem of
  the part to its card. The marks come from the build: the engine's event `part_marks`
  (`render.render_part`; sent only when a platform page listens), kept by the pack in `view/` of
  the item folder with the hash of the PDF. A part with no such file (built on Linux, or before the
  marks were kept) is drawn again from its saved systems (`lines/`) when the viewer opens it: `page.rebuild_marks` runs
  the same `render_part` into a scratch folder and keeps the marks for the file. If the item has no saved
  systems, or they give another page count, the page shows no marks and says so. The marks of a part with
  fold-outs are those of its own pages (the sheets and flaps add none). A test checks that the marks of
  a rebuild equal those of the build, also with fold-outs; a real run (La Finetta, built in Chromium, then opened with
  `view/` removed) gave the same marks.
  The item menu waits while the viewer is open: the page asks the worker for a picture through
  the answer buffer, with a NUL first (`worker.js`, `waitAnswer`).
- **All commands** also has **Build some parts…** and **Page turns where the part rests, some
  parts…**: a list of the parts to tick (`r 2 5`, `x 2 5`). **History of changes** lists the
  saved changes, newest first: the newest 20, then **Show all changes**; each has **Take back**
  (`z N`; partitor asks first).
- **Notes before the menu** (`item.menu` data `notes`): above the problems, the page shows what the
  CLI prints before the item menu: that a newer partitor saved the piece (a warning), or that a new
  analysis finds more on it (**Analyse the score again**).
- **Settings** (menu **s**): for all parts or one part, a row a setting (a list for a choice, a
  number field with its range, a text field); **Save settings** sends the changed pairs as `set`
  reads them (`'Chor I:gap=12'`).
- **Delete this piece…** (under **More** on each card, never the main action): the dialog names
  the piece, offers **Save zip first**, and **Delete**. The worker removes the folder and syncs:
  the piece is gone from the browser, also after a reload.
- **Part names, groups and ambitus** show as forms: a name field and **extract** for each part
  (**Save names** answers `1=Canto;3=-`; **Same part as…** joins two parts on two staves, `2+1`,
  and **Keep only staff…** keeps one staff of a part on two or more, `4/last`; the fold **Systems**
  lists every system with **Give the parts of this system again**, `s p7.s1`), the groups with **Delete** and a new group from the part
  boxes (`Low=2,3`), the ambitus of each part with **Set** and the suggested range. **Done** saves
  what is typed and not saved yet (names, a new group, changed ranges), then closes the form; an
  answer the engine refuses keeps the form open with its error. **Save names** and **Make the
  group** say "Names saved." or "Group saved." when the form comes back. A new group with only a name, or
  only ticks, says what is missing. A field of a part in focus frames the first staff of that part
  on the proof (so does the problem "Staff N has no name"). **Stop for now** under **Part names** and under the two ambitus
  questions of a new score stops (`q`; `STOP_FORMS`); in the other forms **Done**, **Cancel**, or **Keep it as it is** leaves the step. The typed commands stay under **For
  experts: type a partitor command**.
- Forms in place of typed answers (0.50.0):
  - **Lowest note** or **highest note** of a part (`ambitus.check`, 0.63.0): one doubtful side at a
    time. Each note in doubt shows in a picture of its bar, with a ring and the number of its green
    ring on the proof (at most 2 pictures; side by side when the form is 34rem wide or more). **✕ Not a note** strikes a
    sign that is not a note, and the next note takes its place; **Undo** takes a strike back.
    **Use LOW–HIGH** takes the range, **Type a range…** opens a field, **No ambitus** sets `off`.
    The buttons of this form are 44 px or higher (an operator decision of 2026-12-12).
  - **Notes on ledger lines** (`ambitus.unread`, 0.63.0): the notes on ledger lines of the piece are
    not read, so the lowest and highest notes may be wrong. **Type the ranges** opens the ambitus
    form, **Use the ranges as read**, **No ambitus**, or **Later**. In the ambitus form (menu **k**) a list beside each range: by hand, from the notes
    (`auto`), from the notes also for a continuo part (`on`), no ambitus (`off`). A new piece prints
    them; one made by 0.61.0 to 1.0.0-rc.2 does not until **Settings** has `ambitus` = `auto`.
  - The bar form adds **First bar of a movement** (**Pickup**, **Incipit**: `p N`, `i N`), **Number of a
    system** (`f N=B`), **Rehearsal letters** (`m B B`) and **A bar that completes the bar before it**
    (`s N:I`).
  - **Cues of** a part (`cues.cue`): its long rests (**Cue in these bars** fills the bars), its cues with
    **Remove** (`d N`), and a cue to add: the part (or a word), the bars, **fit to the bars**, **no
    clef**, **no name**, another name, the note over the part's first note (`sync`); **More options**:
    the size (`size=`, 0.3 to 1), the bar whose left barline meets the part's (`anchor=`), and, without
    fit, the note over the part's first note when the cue moves as it is (`align=`). The page refuses
    what the parser refuses (`cues.parse_cue_line`), in its words. **Also for these
    parts** gives the same cue to each part ticked, then the form of the first part comes back.
  - Groups: **Change** puts the name and the parts of a group in the fields; a group of the same
    name replaces it. **Try as a group** (0.60.0) leaves the form without a save and sends
    `f --group NAME=PARTS`: the item menu then shows a box **Trial** with the page-turn options of
    that group, read only (as `plan --group`), **Show every option**, **Keep this group** (makes
    the group: menu `g`, then `NAME=PARTS`) and **Close**.
  - The questions about one place frame it on the proof: a barline to add (`at`), a bar that
    completes the bar before it (`at`), a short first bar (`at`, 0.51.1: in plain words, with the
    buttons **Pickup**, **Incipit**, **Neither**), the system whose printed numbers may be kept (`view`), the
    systems above a title (`views`).
  - **Pages of** a part (menu **m**, `pages.move`): a line for each page with its turn; **Move the last
    systems to the next page** (a page and a number), **Bring the first systems of the next page up**
    (`PAGE=-N`: a page that has a next page, at most the systems of that page less one; the engine
    says when there is no room), **Clear the manual page breaks** (`clear`).
  - Plain words for the title and composer questions of menu **t**, the rename of the files, and
    the short name; a question whose choices are its only answers (paper, pickup) shows no text box.
    **Short names** (menu **h**): a field a part with **Set**, and **By the rule** for a name set by hand.
  - Part names: the fold **Systems** lists the joined systems with **Take back the join** (`unjoin
    p5:4`; partitor asks, then analyses again).
  - The pages of a new score: **Find the pieces of this PDF** (`pieces`), then a button a piece
    ("Pages 1-9: Magnificat").
- **Bar numbers** (item menu, **b**) shows forms (**Validate the barlines** while a barline is doubtful,
  else **Bar numbers**), not letter commands: a button for
  each barline that may be false (the orange "?" on the proof). It frames the barline and asks (**No, remove it**,
  **Yes, it is real**, **Later**), then goes to the next. **Confirmed barlines** has **Ask again**. Then lists to combine two bars or split one, a button
  to keep the printed numbers, the changes not saved with **Undo** (the latest of each system),
  **Save changes**, **Show changes on the proof** and **Discard changes** (it asks first). Bars keep the numbers of the proof on the
  screen until it is drawn again. The letter commands are under **For experts: the bar commands as text**.
- **On the proof**, in the bar menu: tap a barline to remove it (an orange one asks as above), or tap inside a bar to split it at
  that place. The page names the bars and asks before it answers. On a wide screen this question
  (and the question about a doubtful barline) stands over the proof column; the offer to continue
  after a reload stays in the middle. The question about a doubtful
  barline frames it on the proof, and the question about a system frames the system. The proof
  column keeps the framed place in view while the pages of a proof drawn just before still load,
  and scrolls to it again after a resize (a phone that turns; 0.51.1).
- **Progress:** a spinner with the seconds, and during the analysis "Analysing page n of N" with a
  bar that shows half of the page that runs ("Page n of N: from the saved analysis" when the page comes from the page cache), then "Writing the
  parts" during a build. The proof column shows the score, then the proof of the piece the engine works on.
- **An error or a stop** (a browser too old, a page without the isolation headers, "Something went
  wrong", "Stopped") has a red rule beside the status line; the next work removes it.
- **Log** (closed; it opens when a command fails) holds what partitor writes, as a terminal shows
  it. **Save the Log** downloads it as a text file, to send with a problem report; nothing is
  uploaded. The browser keeps no run logs (`partitor log` of Linux).
- **Leaving the page** during a command asks first (Safari on an iPhone or iPad does not show this
  question).
- **Resume after a reload.** IndexedDB gets the library only when a command ends: during a question the
  worker waits, and IndexedDB writes are asynchronous. So the worker keeps a journal of the command
  (`web/journal.js`) in the origin private file system, whose sync access handle writes at once: before each
  question and each analysed page, the files that changed and a list of all paths. After a reload the worker
  puts back the last complete point and the page asks **Continue where you stopped?** (**Continue**,
  **Not now**). **Continue** runs a command again with the answers given to it (stored in `localStorage`);
  they stop at the first question that differs. For a new score it opens the piece: its analysed pages are
  in the page cache, and the engine gives the answers of the unfinished new score again
  from `journal.jsonl` of the item (DESIGN.md §12.11): the next question is asked. A browser without sync access handles keeps
  no journal; it still offers to run the command again.

## What the page shows for each question

This table is the view by question. The view by function, each command, option, menu key, answer,
setting and environment variable of the CLI with its path on the page or the reason why there is
none, is `docs/CLI-WEB-PARITY.md`; `platforms/browser/tests/test_cli_web_parity.py` keeps it complete.

Every question of the engine, what the page shows for it and the answers that the page can send
(the Forms of `lib/partitor/answers.py` with web `form` or `button`; the other Forms are sent by the
typed text of the expert folds, or the page does not need them, and the list says why). *The page
shows*: `form` (page controls in plain words), `buttons`, `yes/no`, `text` (a text box), `auto` (the
page answers it itself). *Exercised in a browser run*: the score and the run that reached it, or
`not yet`. A form that no run has reached is not marked good (lesson of the 0.48.0 spec: the system
form was rated good on a score where no system had more staves than the reference).
`platforms/browser/tests/test_browser_parity.py` checks the table against the engine and the page.

| Question key | What it asks | The page shows | Answers the page can send | Exercised in a browser run |
|---|---|---|---|---|
| `new.pdf` | which PDF of the inbox | auto (the file picker gives the PDF) | — | Magnificat, 0.48.0 (the file picker) |
| `new.pages` | the pages of the score | text (plain words: `QWORDS`; buttons: `piecesButtons`) | `all`, `pieces`, `range`, `pages` | Magnificat, 0.48.0 (Enter); 0.50.0 (Find the pieces of this PDF, then the piece button) |
| `new.title` | the title | text (plain words) | `text` | Magnificat, 0.48.0 (Enter) |
| `new.composer` | the composer, full name | text (plain words) | `text` | Magnificat, 0.48.0 (Enter) |
| `new.composer_short` | the composer, short form | text (plain words) | `text` | Magnificat, 0.48.0 (Enter) |
| `parts.names` | the names of the parts | form (`namesForm`: names, Same part as, Keep only staff, Systems, Joined systems, Split systems) | `no-extract`, `extract`, `rename`, `join`, `keep-staff`, `unjoin`, `split`, `unsplit`, `ask-system` | Magnificat, 0.48.0 (rename, the fold `5+4`, Done); 0.49.0 (`s p7.s2`); 0.50.0 (Take back the join); 1.1.0 (Split this system…, Take back the split; not yet in a browser run) |
| `parts.redetect` | another number of names: analyse again? | yes/no | `yes`, `no` | Riccio, Canzon La Finetta, 0.51.0 (two names typed for 4 parts: the question, then No) |
| `parts.drop_above` | leave out the systems above a title? | yes/no (the systems framed: `views`) | `yes`, `no` | Riccio, Canzon La Finetta, 0.51.0 (the two systems framed; Yes) |
| `parts.staff_numbers` | the part of each staff of a system | form (`systemForm`) | `numbers`, `new-part`, `back`, `join-below`, `drop-system` | Magnificat, 0.48.0 (numbers, new part, suggestion) |
| `parts.new_name` | the name of a new part | form (`systemForm`: the box under the rows; a refused name comes back as text) | `name` | Magnificat, 0.48.0 (Add the part) |
| `ambitus.check` | one doubtful side (lowest or highest note) of a part | form (`ambitusCheckForm`: a picture of the bar of each note in doubt, numbered as the green rings of the proof) | `strike`, `unstrike`, `off`, `range` | Magnificat, 0.48.0 (Enter); 0.50.0 (the form for Orgel); 0.63.0 (the pictures: ✕ Not a note, Undo, Use, Type a range…, No ambitus): not yet |
| `ambitus.unread` | the notes on ledger lines of the piece are not read | form (`ambitusUnreadForm`: Type the ranges, Use the ranges as read, No ambitus, Later) | `keep`, `off`, `type` | not yet |
| `bars.pickup` | a short first bar: pickup, incipit or neither | buttons (no text box: the choices are the answers; the bar framed: `at`) | `incipit`, `neither`, `pickup` | Riccio, Canzon La Rubina, 0.51.0 (i: incipit) |
| `bars.split` | a bar after a repeat completes the bar before it? (bar 1 of a system: completes the last bar of the system before, 0.61.1) | yes/no (the bar framed: `at`) | `yes`, `no` | Schein, Maria, gegrüßet seist du, 0.51.0 (the bar framed; Yes) |
| `bars.remove_barline` | remove a doubtful barline? | yes/no | `yes`, `no` | Schein, Maria, gegrüßet seist du, 0.51.0 (the barline framed; No once, then Yes 4 times) |
| `bars.add_barline` | add a barline that the printed numbers ask for? | yes/no (the place framed: `at`) | `yes`, `no` | not yet |
| `bars.keep_printed` | keep the printed numbers? | yes/no (the system framed: `view`) | `yes`, `no` | Schein, Maria, gegrüßet seist du, 0.51.0 (after a No to the remove: the system framed; Yes) |
| `new.build` | build the parts now? | yes/no | `yes`, `no` | Magnificat, 0.49.0 (Yes) |
| `library.menu` | the library: which piece | auto (the cards of Your pieces) | `open` | Magnificat, 0.48.0 (Continue: open) |
| `item.menu` | the item menu | buttons (the problems, the steps, All commands, History of changes, Build some parts) | `key-t`, `key-p`, `key-b`, `key-g`, `key-k`, `key-h`, `key-s`, `key-a`, `key-v`, `take-back-n`, `key-z`, `with-parts`, `plan-group`, `plan-table`, `key-l`, `key-e`, `key-c`, `key-u`, `key-m`, `key-r`, `key-x`, `key-f` | Magnificat, 0.48.0 (fix, step, Build, `a`); 0.49.0 (`f Orgel`, `with-parts`, `z 21`, `s`) |
| `meta.` | title, subtitle, composer (menu t) | text (plain words: `QWORDS`) | `text` | Magnificat, 0.50.0 (menu t: plain words for title, subtitle, composer) |
| `meta.composer_short` | the short composer (menu t) | text (plain words: `QWORDS`) | `text` | Magnificat, 0.50.0 (menu t: plain words) |
| `item.rename` | rename the folder after the title? | yes/no (plain words: `QWORDS`) | `yes`, `no` | Riccio, Canzon La Finetta, 0.51.0 (menu t, a new title; Yes) |
| `bars.menu` | the bar menu | form (`barForms`, `barNumberForms`) | `delete-barline`, `add-barline`, `undo`, `real`, `keep-printed`, `pickup`, `incipit`, `completes`, `first-bar`, `letters`, `tempo`, `draw`, `leave` | Magnificat, 0.48.0 (a tap on a doubtful barline: real; Done); 0.50.0 (Pickup on and off, Set the number, Set the letters, Discard changes; the section of the bars after a repeat sign does not show, as the score has none); `tempo`: not yet |
| `groups.change` | make, change or delete a group | form (`groupsForm`: Change fills the fields) | `delete`, `make` | Magnificat, 0.50.0 (Change, then Delete) |
| `ambitus.part` | the ambitus menu: which part | form (`ambitusForm`: a range field and a list by hand / from the notes / none) | `part` | Magnificat, 0.50.0 (menu k, the list beside each range) |
| `ambitus.value` | the ambitus of one part | auto (the ambitus form and the clef fix answer it) | `clef`, `auto`, `off`, `on`, `range` | Magnificat, 0.50.0 (Canto: off, then auto gives D4-B5) |
| `short.part` | short names: which part | form (`shortForm`: a field a part) | `part` | Magnificat, 0.50.0 (Canto: own short name, then By the rule) |
| `short.value` | the short name of a part | auto (the short-name form answers it; plain words: `QWORDS`) | `text` | Magnificat, 0.50.0 (Cto.) |
| `part.pick` | which part | buttons | `part` | Magnificat, 0.50.0 (menu l) |
| `plan.option` | a page-turn option of one part (menu `f PART`) | form (`planForm`) | `number` | Magnificat, 0.49.0 (Orgel, option 12) |
| `layout.paper` | the paper | buttons (no text box: the choices are the answers) | `paper` | Magnificat, 0.50.0 (buttons only, no text box) |
| `layout.pages` | the number of pages | text | `auto`, `pages` | Magnificat, 0.50.0 (menu l) |
| `item.set` | a setting as key=value | form (`settingsForm`) | `part-pairs`, `pairs` | Magnificat, 0.49.0 (Save settings) |
| `pages.move` | move the last systems of a page | form (`pagesForm`) | `clear`, `move` | Magnificat, 0.50.0 (Pages of Orgel: move, then Clear the manual page breaks) |
| `cues.part` | cues: which part | buttons (and the cue form: Also for these parts) | `part` | Magnificat, 0.50.0 (Chor I, Chor II) |
| `cues.cue` | a cue, or remove one | form (`cuesForm`) | `remove`, `word-cue`, `cue` | Magnificat, 0.50.0 (Add the cue with Also for these parts, Remove) |
| `analyse.again` | analyse again? | yes/no | `yes`, `no` | Magnificat, 0.48.0 (Yes); 0.50.0 (after Take back the join) |
| `history.back` | take the change back? | yes/no (also the Undo after a fix) | `yes`, `no` | Magnificat, 0.49.0 (`yes`, change 21) |
