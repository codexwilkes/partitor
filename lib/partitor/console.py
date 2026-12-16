# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Nathan Wilkes
"""Output primitives, colours, counters, prompts and Abort.

Questions as data (DESIGN.md §12.6, the question protocol): every question of the engine goes
through ask (and yes). On Linux, ask reads the answer with input(). A platform pack can give a
handler (hooks.ask_handler, put into _UI by cli_main.apply_pack): ask then sends the handler a
Question (key, kind, choices, item, context, help) and takes its return value as the typed answer.
The answer path after that is the same on every system: q stops (Abort), Enter takes the default.
event() sends progress and state to the pack's event handler; on Linux it does nothing. help: the
ids of help.json for the question (helptext.screen_help) and for a warning (event "warning")."""
from __future__ import annotations

import contextlib
import io
import json
import os
import sys
import time
from dataclasses import asdict, dataclass

from . import helptext, journal


# ── Output primitives (CLI-STYLE-GUIDE §4, Python port) ─────────────────────
# PARTITOR_COLOR=1 forces colour and progress lines when stdout is no terminal:
# the wrapper runs the engine through a pipe (`systemd-run --pipe`) and sets it
# when its own stdout is a terminal (0.3.0-dev.39). Anything else: colour only
# on a terminal.
_TTY = sys.stdout.isatty() or os.environ.get("PARTITOR_COLOR") == "1"
RED, GRN, YLW, BLU, DIM, BOLD, RST = (
    ("\033[0;31m", "\033[0;32m", "\033[0;33m", "\033[0;34m", "\033[2m",
     "\033[1m", "\033[0m") if _TTY else ("",) * 7)
_counts = {"pass": 0, "fail": 0, "warn": 0}
_FAILURES: list[str] = []
_WARNINGS: list[str] = []
_ANSWER_LOG: list = []      # callbacks (prompt, answer) of the run log (runlog.py), changed in place
_UI = {"ask": None, "event": None}   # handlers of a platform pack (cli_main.apply_pack); Linux: None


def _ok(msg: str) -> None:
    _counts["pass"] += 1
    print(f"  {GRN}✔{RST}  {msg}")


def _fail(msg: str) -> None:
    _counts["fail"] += 1
    _FAILURES.append(msg)
    print(f"  {RED}✘{RST}  {msg}")


def _warn(msg: str, help: str | None = None) -> None:
    """_warn: count and print a warning; a page gets it as the event "warning" (text, help: the id
    of the help entry for it, or None)."""
    _counts["warn"] += 1
    _WARNINGS.append(msg)
    print(f"  {YLW}⚠{RST}  {msg}")
    event("warning", text=msg, help=help)


def _note(msg: str) -> None:
    print(f"     {DIM}{msg}{RST}")


def _skip(msg: str) -> None:
    print(f"  ⊘  {msg}")


def _head(msg: str) -> None:
    print(f"\n{BOLD}{BLU}══ {msg}{RST}")


def _progress(msg: str) -> None:
    """Self-overwriting single-line progress indicator (TTY only). It also sends the event
    progress (text) to a platform pack's page."""
    event("progress", text=msg)
    if _TTY:
        print(f"\r  {DIM}·{RST}  {msg}\033[K", end="", flush=True)


def _progress_end() -> None:
    if _TTY:
        print("\r\033[K", end="", flush=True)


def _error(msg: str, hint: str = "") -> None:
    """_error: the ERROR line of _die, without the exit (a form that asks again: P-590)."""
    print(f"\n{BOLD}{RED}ERROR:{RST} {msg}", file=sys.stderr)
    if hint:
        print(f"     {DIM}{hint}{RST}", file=sys.stderr)


def _die(msg: str, hint: str = "") -> None:
    _error(msg, hint)
    sys.exit(1)


def _reset_counts(keep_warnings: bool = False) -> None:
    """Zero the counters (the library CLI runs several steps in one process). keep_warnings: the
    warnings of the step stay (count and text), so the summary of the command after a build step
    says them again and does not end with ALL OK (0.8.45)."""
    for k in _counts:
        if not (keep_warnings and k == "warn"):
            _counts[k] = 0
    _FAILURES.clear()
    if not keep_warnings:
        _WARNINGS.clear()


def _summary(start: float, quiet: bool = False) -> int:
    """The verdict. Nothing wrong: one line, `ALL OK (12 s)`, no counts. A warning or a failure:
    the counts and the text of each. quiet: print nothing when nothing failed (an inner step of a
    command that prints the verdict itself; its warnings are kept and said again there)."""
    secs = time.monotonic() - start
    took = f"{secs:.1f} s" if secs < 10 else f"{secs:.0f} s"
    if not _counts["fail"] and not _counts["warn"]:
        if not quiet:
            print(f"\n{GRN}{BOLD}ALL OK{RST}  {DIM}({took}){RST}\n")
        return 0
    if quiet and not _counts["fail"]:
        return 0
    print(f"\n{BOLD}══ Summary{RST}")
    print(f"  {GRN}PASS: {_counts['pass']}{RST}   {RED}FAIL: {_counts['fail']}{RST}"
          f"   {YLW}WARN: {_counts['warn']}{RST}   ({took})\n")
    if _FAILURES:
        print(f"{BOLD}{RED}Failed checks:{RST}")
        for f in _FAILURES:
            print(f"  {RED}✘{RST}  {f}")
        print()
    if _WARNINGS:
        print(f"{BOLD}{YLW}Warnings:{RST}")
        for w in _WARNINGS:
            print(f"  {YLW}⚠{RST}  {w}")
        print()
    if _counts["fail"]:
        print(f"{RED}{BOLD}NOT OK — {_counts['fail']} check(s) failed{RST}\n")
        return 1
    print(f"{YLW}{BOLD}OK with {_counts['warn']} warning(s){RST}\n")
    return 0


def columns(left: list[str], right: list[str], width: int = 40) -> str:
    """Two aligned columns, one entry per row, for a menu help (80 characters in all)."""
    rows = []
    for i in range(max(len(left), len(right))):
        l_ = left[i] if i < len(left) else ""
        r_ = right[i] if i < len(right) else ""
        rows.append(f"  {l_:<{width - 2}}{r_}".rstrip())
    return "\n".join(rows)


class Abort(Exception):
    """Operator stopped a wizard (q, Ctrl-C or end of input)."""


class Back(BaseException):
    """Operator typed `<` (or pressed Back): take the last answer of the wizard back. Not an Exception,
    so a handler of errors in the middle of a wizard does not swallow it; cli_items.cmd_new and
    resume_new catch it, remove the answer from the journal and ask the question again."""


KINDS = ("text", "yesno", "choice", "menu", "range", "part")


@dataclass(frozen=True)
class Question:
    """Question: one question of the engine, as data for a platform pack's page.

    prompt: the question as the console shows it, without the default; text: the whole line of the
    console. default: the answer that Enter gives ("y" or "n" for a yes/no question). key: a stable
    id of the question (for example new.pages), or None. kind: one of KINDS. choices: (value,
    label) pairs, when the engine knows them. item: the id of the item the question is about.
    context: the lines the question is about (the engine's own text), or None. data: what a page
    needs to draw its own form (JSON values; DESIGN.md §12.6), or None. help: the ids of the help
    entries for the question (help.json): those of its key (helptext.screen_help), then the ids
    that the caller gives for the situation (the kinds of the open problems, for example)."""
    prompt: str
    text: str
    default: str = ""
    key: str | None = None
    kind: str = "text"
    choices: tuple[tuple[str, str], ...] = ()
    item: str | None = None
    context: str | None = None
    data: dict | None = None
    help: tuple[str, ...] = ()
    back: bool = False           # an answer of the open wizard can be taken back: `<` (the page: Back)

    def to_json(self) -> str:
        return json.dumps(asdict(self), ensure_ascii=False)


class _BlockCopy:
    """_BlockCopy: write to the output and keep a copy."""

    def __init__(self, out, copy: io.StringIO) -> None:
        self.out, self.copy = out, copy

    def write(self, text: str) -> int:
        self.copy.write(text)
        return self.out.write(text)

    def __getattr__(self, name: str):
        return getattr(self.out, name)


@contextlib.contextmanager
def block():
    """block -> a StringIO with a copy of everything printed inside: the text that a question is
    about, whatever its length. Pass block.getvalue() as the question's context, after the block.
    The output itself does not change."""
    copy = io.StringIO()
    with contextlib.redirect_stdout(_BlockCopy(sys.stdout, copy)):
        yield copy


@contextlib.contextmanager
def said():
    """said -> a StringIO with what a menu command prints after its last answer, its errors
    (stderr: an ERROR line of _die) too. The item menu sends it to a page as data.said, so a
    command that only prints shows its result there. The output itself does not change."""
    copy = io.StringIO()

    def restart(_prompt: str, _answer: str) -> None:
        copy.seek(0)
        copy.truncate()
    _ANSWER_LOG.append(restart)
    try:
        with contextlib.redirect_stdout(_BlockCopy(sys.stdout, copy)), \
                contextlib.redirect_stderr(_BlockCopy(sys.stderr, copy)):
            yield copy
    finally:
        _ANSWER_LOG.remove(restart)


def ask(prompt: str, default: str = "", *, key: str | None = None, kind: str = "text",
        choices=(), item: str | None = None, context: str | None = None, data: dict | None = None,
        help=(), qhelp: bool = True, _shown: str | None = None) -> str:
    """ask -> the answer, or default on Enter. q stops (Abort).

    The keywords describe the question for a platform pack's handler (Question); the console
    line does not change with them. _shown: the default that the handler sees when it differs
    from the default that ask returns (yes: "y" or "n", while Enter gives ""; a suggestion
    that the caller applies to an empty answer). help: ids of help.json for this situation,
    after the ids of the key.

    `?` prints the help of the question (helptext.help_screen: the entries of help_pick) and
    asks again; `? words` searches the help. Neither reaches the caller or the run log. qhelp
    False: the question has its own `?` (bars.menu), which then prints the same entries.

    While the journal of a `new` is open (journal.py), each answer is kept there before it is
    returned, and a resume answers from it without input()."""
    if kind not in KINDS:
        raise ValueError(f"ask: unknown kind {kind!r}")
    shown = f" [{default}]" if default else ""
    line = f"  {prompt}{shown}: "
    ids = None
    fp = journal.fingerprint(key, prompt, data)
    saved, say = journal.replay(key, fp)
    if say:
        print(f"  {say}")
    try:
        while saved is None:
            handler = _UI["ask"]
            if handler is None:
                ans = input(line).strip()
            else:
                ids = ids or tuple(helptext.help_pick(key, help))
                q = Question(prompt, line, default if _shown is None else _shown, key, kind,
                             tuple((str(v), str(lbl)) for v, lbl in choices), item, context, data, ids,
                             back=journal.can_back())
                ans = str(handler(q)).strip()
            if ans == "<" and journal.active():                  # take the last answer back (P-406)
                if journal.can_back():
                    raise Back()
                print("  There is no earlier answer to take back.")
                continue
            if not (qhelp and (ans == "?" or ans.startswith("? "))):
                break
            show_help(key, help, ans[1:].strip())
    except (EOFError, KeyboardInterrupt):
        print()
        journal.stopped(key, fp)
        raise Abort()
    if saved is not None:
        ans = saved
        print(f"{line}{ans}")
    elif ans.lower() == "q":
        journal.stopped(key, fp)
    else:
        journal.answer(key, ans, fp)
    for log in _ANSWER_LOG:
        log(prompt, ans)
    if ans.lower() == "q":
        raise Abort()
    return ans or default


def show_help(key: str | None, ids=(), query: str = "") -> None:
    """show_help: print the help of a question (`?`) or the matches of a search (`? words`)."""
    for ln in helptext.help_screen(helptext.help_pick(key, ids, query), "cli", query):
        print(f"  {ln}")


def yes(prompt: str, default: bool | None = True, *, key: str | None = None, item: str | None = None,
        context: str | None = None, data: dict | None = None, help=(), why: str = "") -> bool:
    """yes -> True for an answer that starts with y, the default on Enter. q stops (Abort).

    default None: no default (0.45.0). The prompt ends [y/n], the handler sees the default "",
    and Enter or another answer than y or n prints why (the reason) and asks again."""
    if default is None:
        while True:
            ans = ask(f"{prompt} [y/n]", key=key, kind="yesno", choices=(("y", "yes"), ("n", "no")),
                      item=item, context=context, data=data, help=help, _shown="").lower()
            if ans.startswith(("y", "n")):
                return ans.startswith("y")
            _note(f"No default here: type y or n.{' ' + why[0].upper() + why[1:] + '.' if why else ''}")
    d = "Y/n" if default else "y/N"
    ans = ask(f"{prompt} [{d}]", key=key, kind="yesno", choices=(("y", "yes"), ("n", "no")),
              item=item, context=context, data=data, help=help, _shown="y" if default else "n").lower()
    return default if not ans else ans.startswith("y")


def listening() -> bool:
    """listening: a platform page takes the events (event). Linux: False."""
    return _UI["event"] is not None


def event(kind: str, **data) -> None:
    """event: progress or state for a platform pack's page (for example the page of the analysis,
    or the item that a menu opened). Linux: nothing. data must be JSON values."""
    handler = _UI["event"]
    if handler is not None:
        handler(kind, data)
