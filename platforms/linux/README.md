<!-- SPDX-License-Identifier: AGPL-3.0-or-later -->
<!-- Copyright (C) 2026 Nathan Wilkes -->
# Linux: the Rust kernels

Linux is the system of the core (`lib/partitor/`). This folder holds one optional addition: the Rust kernels
of `kernels/`, which the browser version runs as WebAssembly, built for this computer. They do the heaviest pixel steps of the
page analysis. The output is the same with them and without them; without them the analysis of a scan is slower.

A 12-page scan on a small server (Intel i3-N300), partitor 1.8.1, median:

| | Without the kernels | With the kernels |
|---|---|---|
| 1 job | 43.9 s | 39.8 s |
| 4 jobs | 21.0 s | 15.8 s |

How it was measured: `docs/BROWSER-INTERNALS.md`.

## Install

`partitor-install` builds the kernels when it finds `cargo` 1.88 or later. Install cargo first, then run the installer:

```bash
sudo apt install cargo                       # Ubuntu 26.04
sudo apt install cargo-1.91                  # Ubuntu 24.04 (its package `cargo` is too old)
cd /opt/partitor && sudo bin/partitor-install
sudo partitor --sandbox-check                # must say: ok   kernels: Rust
```

- A toolchain of `rustup` works too (root's own, in `/root/.rustup`, because the installer runs as root). Then the build also needs `gcc` and `libc6-dev`.
- The build takes about 10 seconds. It needs no network: the crate uses no other crate.
- The packages of cargo need about 700 MB (Ubuntu 26.04) or 1.1 GB (Ubuntu 24.04). After the build partitor does not need them.
  A new version of partitor needs them again only when it changes `kernels/`.
- Without cargo, or when the build fails, the installer gives a `WARN` line and goes on. partitor then works as before.

To switch the kernels off, write `PARTITOR_KERNELS=0` in `/etc/default/partitor`. To remove them, delete `kernels/native/`.

## How it works

| File | Content |
|---|---|
| `build-kernels.py` | Builds the crate in a temporary folder, compares every kernel with OpenCV and numpy on made-up images, and installs `kernels/native/libkernels-<id>.so`. `--check` only reports. Exit codes: in its header |
| `partitor_linux/__init__.py` | `install()`: puts the pack into `partitor.hooks` when there is a library to use. `lib/partitor-engine` calls it |
| `partitor_linux/native.py` | Finds the library, and calls its functions through `ctypes` |
| `partitor_linux/pack.py` | The eight kernel hooks (hook API 10). The functions come from `lib/partitor/kernelcalls.py`, as in the browser pack |
| `tests/` | Tests: `venv/bin/python -m unittest platforms/linux/tests/test_linux_pack.py`. They need cargo |

- `<id>` is made from the sources of the crate. So a library of another version is never used: after an update without
  `partitor-install` the engine runs OpenCV and numpy.
- The engine loads the library when it calls the first kernel. A library that does not load, or a call that raises, gives
  one line in the output, and OpenCV and numpy do the rest.
- A fault inside a kernel would end the process, so `kernelcalls` checks the type, the shape, and the size of every input before a call.
- To try the kernels from a source tree without an installation: `venv/bin/python platforms/linux/build-kernels.py`.

The design is in `docs/DESIGN.md` §12.6, the crate in `kernels/README.md`.
