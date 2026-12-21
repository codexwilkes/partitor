<!-- SPDX-License-Identifier: AGPL-3.0-or-later -->
<!-- Copyright (C) 2026 Nathan Wilkes -->
# Releases and versions

partitor follows [Semantic Versioning 2.0.0](https://semver.org). This page says
what that means here.

## The public surface

A change to one of these is a change of the public surface:

- the commands, options and menu keys (`docs/COMMANDS.md`, `docs/cli.json`);
- the settings keys and their values;
- the folder and file-name contract (`docs/LIBRARY-LAYOUT.md`);
- the sources of the operator guide (`docs/operator/README.md`);
- the platform hook API (`lib/partitor/hooks.py`).

The text of a message, the look of a proof and the layout of a part are not
public surface. A change there is a fix or a feature by its size.

## Which number rises

| Change | Number | Example |
|---|---|---|
| Fix with no change to the public surface | PATCH | 0.10.1 |
| New command, option, key, setting or document; a visible change of a message | MINOR | 0.10.0 |
| A change that breaks the public surface (remove or rename; a changed meaning) | MAJOR; before 1.0.0, MINOR and marked `BREAKING` | 1.0.0 |

Before 1.0.0 the surface may change at a MINOR release. Mark every such change
`BREAKING` in `CHANGELOG.md`. The version 1.0.0 is for the day the surface is
stable; from then on a break needs a MAJOR number.

A PATCH release never adds to the surface. When a fix needs a new option, it is a MINOR release.

## Pre-releases (beta)

A version that is not ready for everyone is a pre-release:

```
0.10.0-beta.1   0.10.0-beta.2   0.10.0-rc.1   0.10.0
```

- The suffix is `-beta.N` or `-rc.N`. SemVer orders them below `0.10.0`.
- A pre-release is a GitHub Release with the pre-release flag set. A stable release has no suffix and no flag.
- `main` is the development line. It always carries the next version in `VERSION`.
- A pre-release has the same gates as a stable one. Only the promise differs: the surface may still change before the stable tag.
- A tag is never moved and never reused. A defect in a tag is fixed by a new tag.

## What a tag must contain

The gate `tools/check-repo.sh` fails when one of these is wrong:

- `VERSION`, `lib/partitor/__init__.py`, every tag example in `README.md` and `docs/INSTALL.md`, and the newest release in `CHANGELOG.md` carry the same version;
- `docs/COMMANDS.md` and `docs/cli.json` match the code;
- `docs/operator-flow.html` matches `docs/operator/`.

The tag has no `v`. It is annotated. The tag points to the commit that passed CI.

## A release that changes score.yaml

`<id>-score.yaml` is internal, but it must open in every partitor version
(`DESIGN.md` §12.10). A release that adds a key:

- adds the key to `docs/SCORE-YAML.md` (type, default when missing, version, kind);
- adds its line to `tests/data/score-yaml-contract.txt` (never remove or change a line there);
- adds a corpus file `tests/data/items/<version>.yaml` that holds the key (synthetic data);
- lists the key in `CHANGELOG.md` under "Item record", with its default when missing.

A change that cannot add keys only raises `record.FORMAT` and adds a migration (§12.10, rule 4).

## Commit, tag, release

These are three separate steps. **A tag means "ready to test". A release means "recommended to others".**

| Step | What happens | Who it affects | To undo it |
|---|---|---|---|
| Commit and push | The change goes to `main`; CI tests it | Readers of the repository | A new commit that reverts it |
| Tag | A fixed version on a commit that passed CI; GitHub makes a **draft** release | Anyone who checks out the tag. The tag is public; the draft is not | Treat it as permanent: fix with a new version |
| Release | The draft is published, with a Windows setup program; the website shows it | People who download partitor or visit the website | Do not plan to: people may have it. Fix forward |

Not every tag is released. One release can cover several tags.

Every tag example in `README.md` and `docs/INSTALL.md` must equal `VERSION` (see below), so on `main` it can name a
tag that is not released yet.

## Procedure

### Tag

1. Release edit: version, CHANGELOG heading, generated docs.
2. All gates on the final tree (see "Gates by kind of change").
3. One release commit, push, wait for green CI on that commit.
4. Push the annotated tag.
5. Install the tag, run the [live test](#live-test), and test it with a real score. Look at the proof and the parts; a command that runs is not enough.
6. A fault: fix it and make a new tag. The faulty one is not released.

### When to release

Release when all of these are true:

- That exact tag passed the test with a real score.
- No serious fault is known in it. Wrong bar numbers or missing music are serious.
- Other users gain from it: a useful feature or an important fix.

A serious fault in the released version: release the tested fix soon.

### Release

1. Confirm which tag was tested.
2. Wait for the draft release that the tag made (see "Release notes"). Do not build Windows before it exists: the
   Windows workflow would make its own draft, with other notes.
3. Start the workflow `windows-release` for the tag. Check that the setup file and its `.sha256` are on the draft.
4. When tags since the last release were not released, add a short "Since X.Y.Z" summary to the notes.
5. Read the notes, then publish.
6. Update the website at once (run the deploy workflow of the website; it also rebuilds daily). This changes the
   live site. Then check the version and the Windows download link there.

## Release notes

- The notes of a release are its section in `CHANGELOG.md` (`## X.Y.Z — date`), written for users. Commit messages are not used.
- After CI for a pushed tag, `.github/workflows/release.yml` makes a **draft** release with those notes (`tools/release-notes.py TAG`) when every required job of the run passed. A job with "best effort" in its name (the macOS tests) may fail or get no runner: it does not stop the draft. A required job that did not pass stops it, and the release run fails with its name. A tag with a suffix (`0.19.0-beta.1`) is flagged as a pre-release. A release that exists is not changed.
- The tool fails, and no release is made, when the CHANGELOG has no section for the tag, the section is empty, or `VERSION` differs from the tag. Read the draft, then publish it on GitHub.
- To see the notes before you tag: `tools/release-notes.py <version>`.

## Windows builds

- A Windows setup program is built for a stable release or a release candidate, never by a tag. The workflow `windows-release` is started by hand with an existing tag (`platforms/windows/README.md`). An automatic build would only use runner time on tags that are not released.
- The setup file is an asset of the release of the same tag. There is no separate Windows tag or release.
- A stable release keeps its Windows assets, so that the download links stay valid. The site links the newest stable release only. A release without a Windows asset shows no Windows download.
- A tag or a release is never deleted for this (R9). Only the Windows assets of a pre-release may be removed with `gh release delete-asset`.

## Browser build

The browser version is described in `platforms/browser/README.md`. It needs no release: a tag
on a commit that passed CI goes to both sites.

- The browser build compiles `kernels/` (Rust) to `kernels.wasm`. It needs `cargo` and the `wasm32-unknown-unknown` target of `kernels/rust-toolchain.toml` (`rustup` installs both on the first `cargo` call). CI has a `kernels` job (`cargo test`, clippy, the wasm build). `deploy-browser.sh` builds in a worktree, so the deploy host needs the toolchain too.
- Two Cloudflare Pages projects. `partitor-test` (test site, <https://test.partitor.ca/>, behind Cloudflare
  Access) takes any commit or tag. The public project (`partitor-app`, <https://app.partitor.ca/>, open to
  everyone) takes only a tag whose commit passed CI.
- `platforms/browser/deploy-browser.sh --ref TAG` builds the tag in a temporary git worktree and uploads it. For
  the public project the script refuses a deploy without `--ref`, and a tag without a CI run whose
  required jobs all passed (`gh run list`, `gh api` of the jobs). A job with "best effort" in its name (the
  macOS tests) is not required, as for the draft release: since 0.56.0 the deploy does not wait for it, and
  its failure does not stop the deploy. There is no separate browser tag.
- Order: tag, then deploy the tag to the test project and the public project at the same time (maintainer,
  2026-12-04: beta, one user).
- A massive change goes to the test project first. With more users, a change that moves score output is tested
  there first too.
- The page shows the version; `SOURCE.txt` names the commit (AGPL section 13).
- Roll back: Cloudflare Pages > the project > Deployments > an older deployment > Rollback. Then fix forward.

## Gates by kind of change

CI runs the full test suite on every push. The local gate depends on what the change touches.

| Change | Local gate | Tag |
|---|---|---|
| Only `README.md`, `CHANGELOG.md`, `VERSION`, `docs/`, the README of a platform pack (`platforms/<os>/README.md`) and the version line of `lib/partitor/__init__.py` | `tools/doc-gate.sh` (about 1 minute): the tests that read docs, and `tools/check-repo.sh` | After green CI on the commit |
| Only the files of the row above and the web page: `platforms/browser/web/` and `platforms/browser/tests/` (no file of `lib/`) | `tools/doc-gate.sh --page` (about 8 minutes): the doc tests, all tests of `platforms/browser/tests/` and `tools/check-repo.sh`. No engine suite and no G0: the engine output cannot move | After green CI on the commit |
| Anything under `lib/`, `tests/` or `tools/`, or a change to the help text (it changes `docs/cli.json` and `docs/COMMANDS.md`) | The full gate below | After green CI on the commit |

### Order of the full gate

Quick checks come first, so that a small fault does not cost a long run. Fix a failure and start the step again.
Change no file while a long step runs; after a change, run the gate on the final tree.

1. Seconds: `tools/check-repo.sh`; `bash -n` and `shellcheck -S warning` for Bash; the tests that read documents:
   the modules of `DOC_TESTS` and `PACK_DOC_TESTS` in `tools/doc-gate.sh` (one list, held by `tests/test_ci.py`),
   for example
   `bash -c 'source <(grep -E "^(PACK_)?DOC_TESTS=" tools/doc-gate.sh); venv/bin/python -m unittest "${DOC_TESTS[@]/#/tests.}" "${PACK_DOC_TESTS[@]}"'`.
2. About 2 minutes: the G0 check on real pages, when the change can move pixels, text or output.
3. The full suite with `tools/test-parallel.py` (same tests as CI, 4 processes; it fails when the number that ran
   differs from the number found).
4. The main G0 check.

CI runs the full suite on every push, split over 4 runners per Python version
(`tools/test-parallel.py --shard K/4`), and the tag waits for all of them.

`tools/doc-gate.sh` refuses a change outside the first row (`--page`: the first two rows). `tests/test_ci.py` checks that every test that reads `docs/` is on its list (`DOC_TESTS` for `tests/`, `PACK_DOC_TESTS` for `platforms/*/tests/`).

## Live test

`tools/test-live.sh` tests the installed program, not the tree: it runs every command in `docs/cli.json`,
every key of the item menu and the keys of the bar and cue menus on a synthetic score, and checks what is
saved. It fails when a command or an item-menu key has no test. The options of the commands and the keys of
the other sub-menus are not all tested. It does not replace the test with a real score.

1. Install the commit to test. The script stops when the installed version differs from `VERSION`
   (two commits with one version look the same to it).
2. Allow your user to run `/usr/local/sbin/partitor` with `sudo` without a password, with a file in
   `/etc/sudoers.d/` that you remove after the test. Allow nothing else. Never allow the script, `git` or
   `partitor-install`: you can change what they run, so the rule would give root.
3. Empty the inbox. Run `tools/test-live.sh` as your own user.
4. Remove the test item with the command that the script prints. The script changes no other item and
   checks this by their file hashes.

`pieces`, `detect` and `build` are skipped until `test-live.pdf` is in the work folder (the script prints the
commands). `analyse --all` runs only when the library holds no other item. `reid` is tested only as a
refusal: it needs an item with an old id.

## Websites and other readers

A reader that shows "the current version" uses the newest stable release. It may offer the newest pre-release as a separate
choice. It reads the documents at the tag, not at `main`.
