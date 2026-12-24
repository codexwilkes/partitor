# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Nathan Wilkes
"""The hooks of the Linux pack (partitor.hooks, DESIGN.md §12.6): the kernel hooks, and nothing else.

The functions come from partitor.kernelcalls, as in the browser pack. The library is loaded when the first kernel is
called: a light command (list, show) does not load it. A library that does not load, or a call that raises, gives one
line and turns the kernels off for the process; the core then runs OpenCV and numpy, with the same output.

API must equal partitor.hooks.API; HOOKS names the hooks this pack replaces."""
from __future__ import annotations

from partitor import kernelcalls
from partitor_linux import native

API = 10
HOOKS = kernelcalls.NAMES
_STATE: dict = {"lib": None, "failed": False}


def _kernels():
    """_kernels -> the kernels of this computer (native.Native), loaded once; None when there are none, or after a fault."""
    if _STATE["lib"] is None and not _STATE["failed"]:
        path = native.find()
        if path is None:
            return None
        try:
            _STATE["lib"] = native.Native(path)
        except (OSError, AttributeError) as e:
            _failed("library", e)
    return None if _STATE["failed"] else _STATE["lib"]


def _failed(name: str, e: Exception) -> None:
    """_failed: one line, and the kernels stay off."""
    if not _STATE["failed"]:
        _STATE["failed"] = True
        print(f"(kernel {name} failed: {type(e).__name__}: {str(e)[:120]}; using OpenCV and numpy)")


def _hook(name: str):
    """_hook -> the hook function `name`: it gives the function that calls the kernel, None without kernels."""
    def hook():
        if _STATE["failed"] or (_STATE["lib"] is None and native.find() is None):
            return None
        return getattr(kernelcalls, name)(_kernels, _failed)
    hook.__name__ = hook.__qualname__ = name
    hook.__doc__ = f"{name} -> partitor.kernelcalls.{name} on the kernels of this computer; None without them."
    return hook


morph, rotate, warp_y, dewarp, components, binarize, divide, clef_screen = (_hook(n) for n in HOOKS)
