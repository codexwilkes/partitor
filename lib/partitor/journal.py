# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Nathan Wilkes
"""The answers of an unfinished `new` (DESIGN.md §12.11): <item>/journal.jsonl.

The first line holds the score record as it was before the first question ("start"). Each next
line is one answer, in order: {"q": key, "a": typed answer, "t": time, "f": question}, written
and flushed before the answer is applied. A resume puts the record back and replays the answers;
console.ask takes them from here. Level 0: data and files; no partitor import."""
from __future__ import annotations

import hashlib
import json
import time
from pathlib import Path

NAME = "journal.jsonl"
JOURNAL_FORMAT = 1
# the journal of this process: its file, the answers not replayed yet, the number replayed, and
# the question that was stopped (q, Ctrl-C) while the wizard went on
_J: dict = {"path": None, "queue": [], "done": 0, "skipped": None, "said": True}


def _entry(entry: dict) -> str:
    return json.dumps(entry, ensure_ascii=False, separators=(",", ":")) + "\n"


def _write(mode: str, text: str) -> None:
    """A journal that cannot be written loses the resume, not the answers."""
    try:
        with open(_J["path"], mode, encoding="utf-8", newline="\n") as fh:
            fh.write(text)
    except OSError:
        _J["path"] = None


def fingerprint(key: str | None, prompt: str, data: dict | None) -> str:
    """fingerprint -> a short id of one question: its key, its text and what it is about. A saved
    answer fits only the question with the same id."""
    about = [(data or {}).get(k) for k in ("system", "part", "side")]
    raw = json.dumps([key, prompt, about], ensure_ascii=False, default=str)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:12]


def begin(item: Path, head: dict) -> None:
    """begin: a new journal of item. head: what a resume needs ("start": the score record)."""
    _J.update(path=Path(item) / NAME, queue=[], done=0, skipped=None, said=True)
    _write("w", _entry({"format": JOURNAL_FORMAT, **head}))


def load(item: Path) -> dict | None:
    """load -> {"head": first line, "answers": the next lines} of the journal of item; None
    without one that can be used. A line cut short ends it."""
    try:
        lines = (Path(item) / NAME).read_text(encoding="utf-8").split("\n")[:-1]
    except (OSError, UnicodeDecodeError):
        return None
    got: list[dict] = []
    for ln in lines:
        try:
            e = json.loads(ln)
        except ValueError:
            break
        if not isinstance(e, dict) or (got and not {"q", "a", "f"} <= set(e)):
            break
        got.append(e)
    if not got or got[0].get("format") != JOURNAL_FORMAT or "start" not in got[0]:
        return None
    return {"head": got[0], "answers": got[1:]}


def resume(item: Path, j: dict) -> None:
    """resume: the answers of a loaded journal are given to the next questions."""
    _J.update(path=Path(item) / NAME, queue=list(j["answers"]), done=0, skipped=None,
              said=not j["answers"], head=j["head"], kept=[])
    _write("w", "".join(_entry(x) for x in [j["head"], *j["answers"]]))     # without a line that was cut


def replay(key: str | None, fp: str) -> tuple[str | None, str]:
    """replay -> (the saved answer for this question or None, a line to print or "")."""
    if _J["path"] is None:
        return None, ""
    if _J["queue"]:
        e = _J["queue"][0]
        if e["q"] == key and e["f"] == fp:
            _J["queue"].pop(0)
            _J["kept"].append(e)
            _J["done"] += 1
            return e["a"], ""
        _J["queue"] = []                       # the question changed: the rest does not fit
        _write("w", "".join(_entry(x) for x in [_J["head"], *_J["kept"]]))
        _J["said"] = True
        n = _J["done"]
        return None, (f"The saved answer to question {n + 1} does not fit now ({n} answer"
                      f"{'s' * (n != 1)} kept). The question is asked again.")
    if not _J["said"]:
        _J["said"] = True
        n = _J["done"]
        return None, f"Resumed at question {n + 1} ({n} answer{'s' * (n != 1)} kept)."
    return None, ""


def answer(key: str | None, typed: str, fp: str) -> None:
    """answer: keep one typed answer. A stopped question before it is kept as q."""
    if _J["path"] is None:
        return
    now = time.strftime("%Y-%m-%d %H:%M:%S")
    text = ""
    if _J["skipped"]:
        k, f = _J["skipped"]
        text = _entry({"q": k, "a": "q", "t": now, "f": f})
        _J["skipped"] = None
    _write("a", text + _entry({"q": key, "a": typed, "t": now, "f": fp}))


def stopped(key: str | None, fp: str) -> None:
    """stopped: q or Ctrl-C at a question. It is kept only if the wizard goes on and gets another
    answer; else the resume asks this question."""
    if _J["path"] is not None:
        _J["skipped"] = (key, fp)


def active() -> bool:
    """active: the wizard of a journal is open (the answers are being kept)."""
    return _J["path"] is not None


def can_back() -> bool:
    """can_back: at least one answer is kept, so `<` has something to take back."""
    if _J["path"] is None:
        return False
    try:
        return len(Path(_J["path"]).read_text(encoding="utf-8").splitlines()) > 1
    except (OSError, UnicodeDecodeError):
        return False


def back_one() -> str | None:
    """back_one -> the question id of the last answer, which is taken out of the journal; None when
    there is none. The resume then replays the rest on the record of before the first question."""
    j = load(Path(_J["path"]).parent) if _J["path"] is not None else None
    if j is None or not j["answers"]:
        return None
    last = j["answers"].pop()
    _write("w", "".join(_entry(x) for x in [j["head"], *j["answers"]]))
    _J["skipped"] = None
    return last["q"]


def moved(item: Path) -> None:
    """moved: the item folder was renamed."""
    if _J["path"] is not None:
        _J["path"] = Path(item) / NAME


def close(finished: bool = False) -> None:
    """close: the wizard ends here. finished: every question is answered; the journal goes."""
    if finished and _J["path"] is not None:
        _J["path"].unlink(missing_ok=True)
    _J.update(path=None, queue=[], skipped=None)


def saved_outside(item: Path) -> None:
    """saved_outside: a command that is not the wizard of this journal saves the record of item:
    a resume would undo that change, so the journal goes."""
    p = Path(item) / NAME
    if _J["path"] != p and p.is_file():
        p.unlink(missing_ok=True)
