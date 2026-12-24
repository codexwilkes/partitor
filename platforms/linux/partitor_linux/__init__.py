# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Nathan Wilkes
"""The Linux pack: the Rust kernels of kernels/ for partitor on Linux (platforms/linux/README.md, DESIGN.md §12.6).

The core runs without it, with OpenCV and numpy, and gives the same output. lib/partitor-engine calls install()."""


def install() -> bool:
    """install -> True when the kernels of this computer are built (partitor-install) and not switched
    off (PARTITOR_KERNELS): the pack is then in partitor.hooks. False: nothing is changed."""
    from partitor_linux import native
    if native.find() is None:
        return False
    from partitor import hooks
    from partitor_linux import pack
    hooks.install(pack)
    return True
