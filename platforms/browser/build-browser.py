#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Nathan Wilkes
"""Assemble the static browser version of partitor in platforms/browser/dist/ (README.md there).

    python3 platforms/browser/build-browser.py [--cache DIR] [--out DIR]

Steps: read manifest.json (URL, version, sha256 and licence of each download), fetch each file
into the cache (once), check its sha256 and stop on a mismatch, copy or unpack it into dist/,
build engine.zip from lib/ and share/ of the working tree and the pack package
partitor_browser, copy web/ (the page and its scripts, WEB_FILES,
and MiniSearch and the fonts of the page from web/vendor/), and write
_headers (the cross-origin isolation headers), _redirects (/dev opens dev.html), build.json,
SOURCE.txt and THIRD-PARTY.txt.
The .pyc files (engine.zip, site-pyc.zip) are compiled by Pyodide itself in Node (mkpyc.mjs), so the
build needs `node` (20 or later); --no-pyc builds without them. kernels.wasm is built from kernels/ (Rust,
simd128) with cargo and the toolchain of kernels/rust-toolchain.toml; --no-kernels builds without it (then
build.json says "kernels": false and the worker sets no kernels). Only the standard library is used in
this script. Exit codes: 0 ok; 1 a step failed."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tarfile
import textwrap
import urllib.request
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent             # platforms/browser
ROOT = HERE.parents[1]                             # repository root
SOURCE_URL = "https://github.com/codexwilkes/partitor"
MAX_FILE = 25 * 1024 * 1024                        # Cloudflare Pages: 25 MiB a file
# SharedArrayBuffer (the engine's questions, worker.js) needs cross-origin isolation.
HEADERS = {"Cross-Origin-Opener-Policy": "same-origin",
           "Cross-Origin-Embedder-Policy": "require-corp"}
WEB_FILES = ("worker.js", "ocr-bridge.js", "kernels.js", "ask.js", "journal.js", "pool.js", "help-search.js", "onetab.js", "forms.js", "index.html", "dev.html")
# MiniSearch, unchanged in web/vendor/ (NOTICE): the help search of the page (help-search.js).
VENDOR_FILES = ("minisearch.js", "LICENSE-minisearch.txt")
# The type of partitor.ca, unchanged in web/vendor/ (NOTICE): 5 woff2 files of @fontsource 5.3.0
# (SIL OFL 1.1) and their licence texts. The page loads them from its own origin (COEP). dist is flat.
FONT_FILES = ("eb-garamond-latin-600-normal.woff2", "atkinson-hyperlegible-latin-400-normal.woff2",
              "atkinson-hyperlegible-latin-400-italic.woff2", "atkinson-hyperlegible-latin-700-normal.woff2",
              "jetbrains-mono-latin-400-normal.woff2",
              "LICENSE-eb-garamond.txt", "LICENSE-atkinson-hyperlegible.txt", "LICENSE-jetbrains-mono.txt")
PAGES = ("index.html", "dev.html")    # the musician page (the site root) and the developer page
NO_CACHE = ("/", "/index.html", "/dev.html", "/dev")   # the pages: the browser asks for them each time
BUILD_MARK = "__BUILD__"              # in the pages: replaced by build_token (the worker's address)
ENGINE_TREES = ("lib", "share", "platforms/browser/partitor_browser")
ENGINE_FILES = ("VERSION", "LICENSE", "NOTICE")
SITE_PYC = "site-pyc.zip"             # the .pyc of the packages (B2), unpacked by the worker into site-packages
KERNELS_WASM = "kernels.wasm"         # the Rust kernels (kernels/), built with simd128
TOKEN_FILES = (*WEB_FILES, "engine.zip", SITE_PYC, KERNELS_WASM)
_SHA = re.compile(r"[0-9a-f]{64}")
_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*")
_ZIP_TIME = (1980, 1, 1, 0, 0, 0)                  # fixed: the same tree gives the same zip


class BuildError(RuntimeError):
    """A step of the build failed; the message says which and why."""


def load_manifest(path: Path) -> list[dict]:
    """load_manifest -> the downloads of manifest.json, checked: id, version, licence, project,
    an https url, a sha256 of 64 hex digits, and either file (one name) or extract (tar member ->
    name). Output names are plain file names and unique. A .zip file may have "deflate": true (deflate_zip)."""
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        raise BuildError(f"manifest {path}: {e}") from None
    items = data.get("downloads") if isinstance(data, dict) else None
    if not isinstance(items, list) or not items:
        raise BuildError(f"manifest {path}: no list 'downloads'")
    seen: set[str] = set()
    for n, it in enumerate(items, 1):
        where = f"manifest {path}: download {n}"
        if not isinstance(it, dict):
            raise BuildError(f"{where}: not an object")
        for key in ("id", "version", "licence", "project", "url", "sha256"):
            if not isinstance(it.get(key), str) or not it[key].strip():
                raise BuildError(f"{where}: no '{key}'")
        where = f"manifest {path}: {it['id']}"
        if not it["url"].startswith("https://"):
            raise BuildError(f"{where}: the url is not https")
        if not _SHA.fullmatch(it["sha256"]):
            raise BuildError(f"{where}: sha256 is not 64 lower-case hex digits")
        if ("file" in it) == ("extract" in it):
            raise BuildError(f"{where}: give either 'file' or 'extract'")
        if "deflate" in it and (it["deflate"] is not True or not str(it.get("file", "")).endswith(".zip")):
            raise BuildError(f"{where}: 'deflate' is only true, and only for a 'file' that is a .zip")
        names = [it["file"]] if "file" in it else list((it["extract"] or {}).values())
        if not names or ("extract" in it and not isinstance(it["extract"], dict)):
            raise BuildError(f"{where}: 'extract' names no file")
        for name in names:
            if not isinstance(name, str) or not _NAME.fullmatch(name):
                raise BuildError(f"{where}: '{name}' is not a plain file name")
            if name in seen:
                raise BuildError(f"{where}: '{name}' comes from two downloads")
            seen.add(name)
    return items


def sha256_of(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def check_sha256(path: Path, want: str, what: str) -> None:
    """check_sha256: raise BuildError when the file's sha256 is not `want`."""
    got = sha256_of(path)
    if got != want:
        raise BuildError(f"{what}: sha256 mismatch: {path} has {got}, the manifest says {want}")


def fetch(url: str, dest: Path) -> None:
    """fetch: download url to dest (no other site, no redirect check needed: https only)."""
    with urllib.request.urlopen(url, timeout=120) as r, open(dest, "wb") as f:   # noqa: S310
        shutil.copyfileobj(r, f)


def obtain(item: dict, cache: Path) -> Path:
    """obtain -> the cached file of a download, its sha256 checked. A file not yet in the cache is
    fetched to <name>.part and kept only when its sha256 matches. A cached file that does not
    match stops the build: remove it to fetch it again."""
    cache.mkdir(parents=True, exist_ok=True)
    dest = cache / item["url"].rsplit("/", 1)[-1]
    if not dest.is_file():
        part = dest.with_name(dest.name + ".part")
        print(f"fetch {item['url']}", flush=True)
        try:
            fetch(item["url"], part)
        except OSError as e:
            part.unlink(missing_ok=True)
            raise BuildError(f"{item['id']}: download failed: {e}") from None
        try:
            check_sha256(part, item["sha256"], item["id"])
        except BuildError:
            part.unlink(missing_ok=True)
            raise
        part.replace(dest)
    check_sha256(dest, item["sha256"], item["id"])
    return dest


def deflate_zip(src: Path, dest: Path, what: str) -> None:
    """deflate_zip: write the zip src again with deflate: the same members with the same bytes, the names sorted, fixed
    time stamps (two builds give the same file). For a download whose members are stored without compression: the
    host does not compress .zip files (the compiled standard library: 9.7 MB stored, 4.2 MB deflated)."""
    try:
        with zipfile.ZipFile(src) as a, zipfile.ZipFile(dest, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
            for old in sorted(a.infolist(), key=lambda i: i.filename):
                info = zipfile.ZipInfo(old.filename, _ZIP_TIME)
                info.compress_type = zipfile.ZIP_STORED if old.is_dir() else zipfile.ZIP_DEFLATED
                info.external_attr = old.external_attr
                z.writestr(info, a.read(old))
    except zipfile.BadZipFile as e:
        raise BuildError(f"{what}: {src.name} is not a zip file: {e}") from None


def place(item: dict, src: Path, out: Path) -> list[str]:
    """place: copy the file (with "deflate": true a zip is packed again, deflate_zip), or unpack the named members of
    the tar file, into out. Returns the names written."""
    if "file" in item:
        if item.get("deflate"):
            deflate_zip(src, out / item["file"], item["id"])
        else:
            shutil.copyfile(src, out / item["file"])
        return [item["file"]]
    with tarfile.open(src) as tar:
        for member, name in item["extract"].items():
            try:
                info = tar.getmember(member)
            except KeyError:
                raise BuildError(f"{item['id']}: {src.name} has no {member}") from None
            if not info.isfile():
                raise BuildError(f"{item['id']}: {member} is not a regular file")
            with tar.extractfile(info) as f, open(out / name, "wb") as g:
                shutil.copyfileobj(f, g)
    return list(item["extract"].values())


def engine_files(root: Path) -> list[tuple[str, Path]]:
    """engine_files -> sorted (name in the zip, file) of the engine: lib/, share/, the pack package
    and VERSION, LICENSE, NOTICE. No __pycache__, no .pyc, no hidden file."""
    found: list[tuple[str, Path]] = []
    for tree in ENGINE_TREES:
        for p in sorted((root / tree).rglob("*")):
            rel = p.relative_to(root)
            if not p.is_file() or "__pycache__" in rel.parts or p.suffix == ".pyc" \
                    or any(part.startswith(".") for part in rel.parts):
                continue
            found.append((rel.as_posix(), p))
    found += [(name, root / name) for name in ENGINE_FILES]
    return sorted(found)


def write_engine_zip(root: Path, dest: Path, pyc: Path | None = None) -> int:
    """write_engine_zip -> number of files in engine.zip. The zip holds the paths of the repository
    (lib/partitor/..., share/fonts/...), so the engine finds its fonts as in a checkout. pyc: a zip made
    by mkpyc.mjs (engine-pyc.zip); its files are added, so the names stay sorted (lib/partitor/__pycache__/...)."""
    files = [(name, p.read_bytes()) for name, p in engine_files(root)]
    if pyc is not None:
        with zipfile.ZipFile(pyc) as z:
            files += [(n, z.read(n)) for n in z.namelist()]
    files.sort()
    with zipfile.ZipFile(dest, "w", zipfile.ZIP_DEFLATED) as z:
        for name, data in files:
            info = zipfile.ZipInfo(name, _ZIP_TIME)
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o644 << 16
            z.writestr(info, data)
    return len(files)


def compile_pyc(out: Path, engine_zip: Path, pymupdf: str, work: Path) -> dict:
    """compile_pyc -> {python, cache_tag} of Pyodide; writes work/engine-pyc.zip and work/site-pyc.zip.
    Runs mkpyc.mjs in Node with the Pyodide of out (the build machine's Python is another version)."""
    node = shutil.which("node")
    if node is None:
        raise BuildError("node is not on PATH: the .pyc files are compiled by Pyodide in Node "
                         "(install Node 20 or later, or build with --no-pyc)")
    work.mkdir(parents=True, exist_ok=True)
    r = subprocess.run([node, str(HERE / "mkpyc.mjs"), str(out), str(engine_zip), str(work), pymupdf],
                       capture_output=True, text=True, timeout=900)
    if r.returncode != 0:
        raise BuildError(f"mkpyc.mjs failed: {(r.stderr or r.stdout)[-800:]}")
    print((r.stdout.strip().splitlines() or ["mkpyc: ok"])[-1])
    return json.loads((work / "pyc-info.json").read_text(encoding="utf-8"))


def cargo_path() -> str | None:
    """cargo_path -> the cargo program (PATH, else ~/.cargo/bin), or None."""
    found = shutil.which("cargo")
    if found:
        return found
    own = Path.home() / ".cargo" / "bin" / "cargo"
    return str(own) if own.is_file() else None


def build_kernels(root: Path, dest: Path, work: Path) -> None:
    """build_kernels: build kernels/ to WebAssembly with simd128 and copy kernels.wasm to dest. The build is
    reproducible: the paths of the source tree and of the toolchain are remapped, and Cargo.lock is locked."""
    cargo = cargo_path()
    if cargo is None:
        raise BuildError("cargo is not installed: kernels.wasm needs the Rust toolchain of kernels/rust-toolchain.toml "
                         "(rustup, minimal profile, target wasm32-unknown-unknown; https://rustup.rs), "
                         "or build with --no-kernels (then the browser runs without the kernels, slower)")
    crate = root / "kernels"
    home = Path.home()
    flags = (f"-C target-feature=+simd128 --remap-path-prefix={crate}=. --remap-path-prefix={home}/.cargo=/cargo "
             f"--remap-path-prefix={home}/.rustup=/rustup")
    env = {**os.environ, "RUSTFLAGS": flags, "CARGO_TARGET_DIR": str(work),
           "PATH": f"{Path(cargo).parent}{os.pathsep}{os.environ.get('PATH', '')}"}
    r = subprocess.run([cargo, "build", "--release", "--target", "wasm32-unknown-unknown", "--locked",
                        "--manifest-path", str(crate / "Cargo.toml")], capture_output=True, text=True, env=env, timeout=1200, cwd=crate)   # cwd: rustup reads rust-toolchain.toml here
    if r.returncode != 0:
        raise BuildError(f"cargo build of kernels/ failed (is the target wasm32-unknown-unknown installed?):\n{r.stderr[-1500:]}")
    shutil.copyfile(work / "wasm32-unknown-unknown" / "release" / "kernels.wasm", dest)


def headers_text() -> str:
    """headers_text -> the _headers file (Cloudflare Pages format; serve.py reads the /* rule).
    Every file: the cross-origin isolation headers. The page: no-cache, so that a new upload
    reaches the browser; the page then loads the worker, the bridge, build.json and engine.zip
    with ?v=<build token> in the address (build_token), so the browser cannot use old copies."""
    text = "/*\n" + "".join(f"  {k}: {v}\n" for k, v in HEADERS.items())
    return text + "".join(f"{path}\n  Cache-Control: no-cache\n" for path in NO_CACHE)


def build_token(out: Path) -> str:
    """build_token -> 12 hex digits of the sha256 of the files that change with partitor (the web
    files and engine.zip of out, before the token goes into the pages). The downloads of the
    manifest have their version in their name."""
    h = hashlib.sha256()
    for name in TOKEN_FILES:
        if (out / name).is_file():
            h.update(name.encode() + b"\0" + (out / name).read_bytes())
    return h.hexdigest()[:12]


def redirects_text() -> str:
    """redirects_text -> the _redirects file (Cloudflare Pages format). The site root serves
    index.html, the musician page; /dev opens the developer test page."""
    return "/dev  /dev.html  302\n"


def git_commit(root: Path) -> tuple[str, bool]:
    """git_commit -> (commit of the working tree, True when it has changes); ('unknown', False)
    without git."""
    try:
        head = subprocess.run(["git", "-C", str(root), "rev-parse", "HEAD"], capture_output=True,
                              text=True, check=True).stdout.strip()
        dirty = bool(subprocess.run(["git", "-C", str(root), "status", "--porcelain"],
                                    capture_output=True, text=True, check=True).stdout.strip())
    except (OSError, subprocess.CalledProcessError):
        return "unknown", False
    return head, dirty


def third_party_text(items: list[dict]) -> str:
    own = ", ".join(("engine.zip", KERNELS_WASM, "help.json", *WEB_FILES))
    lines = ["Files in this folder that partitor did not write (platforms/browser/manifest.json).",
             *textwrap.wrap(f"partitor itself ({own}): AGPL-3.0-or-later,", 118),
             "see LICENSE and NOTICE. The fonts in engine.zip (share/fonts): SIL Open Font License 1.1.",
             "minisearch.js: MiniSearch 7.2.0, MIT (LICENSE-minisearch.txt; https://github.com/lucaong/minisearch),",
             "  from the partitor repository (platforms/browser/web/vendor/), unchanged.",
             "The fonts of the page, via @fontsource 5.3.0, from the partitor repository (platforms/browser/web/vendor/),",
             "  unchanged:",
             "eb-garamond-latin-600-normal.woff2: EB Garamond, SIL OFL 1.1 (LICENSE-eb-garamond.txt;",
             "  Copyright 2017 The EB Garamond Project Authors)",
             "atkinson-hyperlegible-latin-400-normal.woff2, atkinson-hyperlegible-latin-400-italic.woff2,",
             "atkinson-hyperlegible-latin-700-normal.woff2: Atkinson Hyperlegible, SIL OFL 1.1",
             "  (LICENSE-atkinson-hyperlegible.txt; Copyright 2020 Braille Institute of America, Inc.)",
             "jetbrains-mono-latin-400-normal.woff2: JetBrains Mono, SIL OFL 1.1 (LICENSE-jetbrains-mono.txt;",
             "  Copyright 2020 The JetBrains Mono Project Authors)",
             f"{SITE_PYC}: the Python modules of numpy, OpenCV, PyYAML, and PyMuPDF (below), compiled by Pyodide; the",
             "  licence of each package applies.", ""]
    for it in items:
        names = [it["file"]] if "file" in it else list(it["extract"].values())
        lines += [f"{it['id']} {it['version']}: {it['licence']}", f"  project: {it['project']}",
                  f"  from:    {it['url']}", f"  sha256:  {it['sha256']}", f"  files:   {', '.join(names)}"
                  + ("  (packed again with deflate, the same members)" if it.get("deflate") else ""), ""]
    return "\n".join(lines)


def check_sizes(out: Path) -> None:
    """check_sizes: raise BuildError when a file is larger than the host allows."""
    big = [f"{p.name} ({p.stat().st_size / 1048576:.1f} MiB)" for p in sorted(out.iterdir())
           if p.is_file() and p.stat().st_size > MAX_FILE]
    if big:
        raise BuildError(f"files above {MAX_FILE >> 20} MiB: {', '.join(big)}")


def build(root: Path, cache: Path, out: Path, manifest: Path, pyc: bool = True, kernels: bool = True) -> list[str]:
    """build -> the names in out. out is made new. pyc False: no .pyc files (engine.zip holds sources only,
    no site-pyc.zip; build.json has no "python"). kernels False: no kernels.wasm (build.json: "kernels": false)."""
    items = load_manifest(manifest)
    cached = [(it, obtain(it, cache)) for it in items]          # every check before dist changes
    if out.exists():
        if not (out / "build.json").is_file() and any(out.iterdir()):
            raise BuildError(f"{out} exists and is not a dist folder of this script")
        shutil.rmtree(out)
    out.mkdir(parents=True)
    names: list[str] = []
    for it, src in cached:
        names += place(it, src, out)
    for name in WEB_FILES:
        shutil.copyfile(HERE / "web" / name, out / name)
    names += list(WEB_FILES)
    for name in (*VENDOR_FILES, *FONT_FILES):
        shutil.copyfile(HERE / "web" / "vendor" / name, out / name)
    names += [*VENDOR_FILES, *FONT_FILES]
    shutil.copyfile(root / "lib" / "partitor" / "help.json", out / "help.json")   # the page reads the help by id
    names.append("help.json")
    pymupdf = next(it["file"] for it in items if it["id"] == "pymupdf")
    pyc_info: dict = {}
    n = write_engine_zip(root, out / "engine.zip")
    if pyc:
        work = out.parent / (out.name + ".pyc-work")
        try:
            pyc_info = compile_pyc(out, out / "engine.zip", pymupdf, work)
            n = write_engine_zip(root, out / "engine.zip", work / "engine-pyc.zip")
            shutil.copyfile(work / "site-pyc.zip", out / SITE_PYC)
            names.append(SITE_PYC)
        finally:
            shutil.rmtree(work, ignore_errors=True)
    print(f"engine.zip: {n} files")
    if kernels:
        work = out.parent / (out.name + ".kernels-work")
        try:
            build_kernels(root, out / KERNELS_WASM, work)
        finally:
            shutil.rmtree(work, ignore_errors=True)
        names.append(KERNELS_WASM)
        print(f"{KERNELS_WASM}: {(out / KERNELS_WASM).stat().st_size} bytes")
    token = build_token(out)
    engine = hashlib.sha256((out / "engine.zip").read_bytes()).hexdigest()
    for name in (*PAGES, "worker.js"):
        page = out / name
        page.write_text(page.read_text(encoding="utf-8").replace(BUILD_MARK, token), encoding="utf-8",
                        newline="\n")
    (out / "_headers").write_text(headers_text(), encoding="utf-8", newline="\n")
    (out / "_redirects").write_text(redirects_text(), encoding="utf-8", newline="\n")
    commit, dirty = git_commit(root)
    version = (root / "VERSION").read_text(encoding="utf-8").strip()
    info = {"version": version, "commit": commit, "dirty": dirty, "pymupdf": pymupdf,
            "heavy": [it["file"] for it in items if it["id"] in ("numpy", "opencv-python", "pymupdf")],
            "kernels": kernels, "engine": engine}     # engine, token: the worker checks that all files are of one build
    if pyc_info:                  # the Python the .pyc files were compiled with: the worker unpacks site-pyc.zip only for it
        info.update({"python": pyc_info["python"], "pyc_tag": pyc_info["cache_tag"]})
    (out / "build.json").write_text(json.dumps({**info, "token": token}, indent=1) + "\n",
                                    encoding="utf-8", newline="\n")
    (out / "SOURCE.txt").write_text(
        f"partitor {version}, commit {commit}{' with local changes' if dirty else ''}.\n"
        f"Source code (AGPL-3.0-or-later): {SOURCE_URL}\n", encoding="utf-8", newline="\n")
    (out / "THIRD-PARTY.txt").write_text(third_party_text(items), encoding="utf-8", newline="\n")
    for name in ("LICENSE", "NOTICE"):
        shutil.copyfile(root / name, out / name)
    names += ["engine.zip", "_headers", "_redirects", "build.json", "SOURCE.txt", "THIRD-PARTY.txt",
              "LICENSE", "NOTICE"]
    check_sizes(out)
    return names


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Assemble the browser version of partitor in dist/")
    ap.add_argument("--cache", default=os.path.join(Path.home(), ".cache", "partitor-browser"),
                    help="folder for the downloads (default: ~/.cache/partitor-browser)")
    ap.add_argument("--out", default=str(HERE / "dist"), help="output folder (default: platforms/browser/dist)")
    ap.add_argument("--no-pyc", action="store_true",
                    help="no .pyc files in engine.zip and no site-pyc.zip (the build then does not need node)")
    ap.add_argument("--no-kernels", action="store_true",
                    help="no kernels.wasm (the build then does not need cargo; the browser runs without the kernels)")
    ap.add_argument("--manifest", default=str(HERE / "manifest.json"), help=argparse.SUPPRESS)
    a = ap.parse_args(argv)
    out = Path(a.out).resolve()
    try:
        names = build(ROOT, Path(a.cache).expanduser(), out, Path(a.manifest), pyc=not a.no_pyc, kernels=not a.no_kernels)
    except BuildError as e:
        print(f"build-browser: {e}", file=sys.stderr)
        return 1
    total = sum((out / n).stat().st_size for n in names)
    print(f"build-browser: {len(names)} files, {total / 1048576:.1f} MiB in {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
