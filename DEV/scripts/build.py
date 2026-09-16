"""Build, run, package and publish the paired Codex executables."""

import hashlib
import json
import os
import platform
import re
import shutil
import subprocess
import sys
import tempfile
import time
import tomllib
import urllib.request
from pathlib import Path

from versioning import (
    ALPHA_TAG, SIPH, build_lock, package_version, siph_version, upstream_version, workspace_version,
)

DEV = Path(__file__).resolve().parents[1]
ROOT = DEV.parent
RUST = ROOT / "codex-rs"
TARGET = Path(os.environ.get("CARGO_TARGET_DIR") or RUST / "target").resolve()
BINS = ("codex", "codex-code-mode-host")
STABLE_VERSION = re.compile(r"(?:0|[1-9][0-9]*)(?:\.(?:0|[1-9][0-9]*)){2}")
WINDOWS = sys.platform == "win32"
SUFFIX = ".exe" if WINDOWS else ""
ARCH = platform.machine().lower()
if ARCH == "amd64":
    ARCH = "x86_64"


def windows_env():
    host = "x86_64-pc-windows-msvc"
    compiler = subprocess.check_output(["rustc", "-vV"], cwd=RUST, text=True)
    if f"host: {host}" not in compiler.splitlines():
        raise RuntimeError(f"Expected a {host} Rust toolchain in {RUST}")
    with (RUST / "Cargo.toml").open("rb") as source:
        pin = tomllib.load(source)["workspace"]["dependencies"]["v8"]
    if not re.fullmatch(r"=\d+\.\d+\.\d+", pin):
        raise RuntimeError("Expected an exact workspace V8 version")
    version = pin[1:]
    base = f"https://github.com/openai/codex/releases/download/rusty-v8-v{version}"
    cache = TARGET / "v8" / version
    cache.mkdir(exist_ok=True, parents=True)
    binding = cache / f"src_binding_ptrcomp_sandbox_release_{host}.rs"
    archive = cache / f"rusty_v8_ptrcomp_sandbox_release_{host}.lib.gz"
    if not binding.exists():
        print(f"Downloading {binding.name}", flush=True)
        with tempfile.TemporaryDirectory(dir=cache) as tmp:
            tmp_binding = Path(tmp) / binding.name
            with urllib.request.urlopen(f"{base}/{binding.name}", timeout=90) as src:
                tmp_binding.write_bytes(src.read())
            tmp_binding.replace(binding)
    checksums = ROOT / "third_party/v8" / f"rusty_v8_{version.replace('.', '_')}.sha256"
    hashes = {name: sha for sha, name in (line.split() for line in checksums.read_text().splitlines() if line)}
    for path in (binding, archive):
        if path.is_file():
            with path.open("rb") as data:
                if hashlib.file_digest(data, "sha256").hexdigest() != hashes.get(path.name):
                    raise RuntimeError(f"V8 checksum mismatch: {path}")
    return {
        **os.environ,
        "CARGO_TARGET_DIR": str(TARGET),
        "RUSTY_V8_SRC_BINDING_PATH": str(binding),
        "RUSTY_V8_ARCHIVE": str(archive) if archive.is_file() else
            os.environ.get("RUSTY_V8_ARCHIVE") or f"{base}/{archive.name}",
    }


def normalize_migrations():
    # Keep SQLx checksums consistent with this fork's existing platform builds.
    eol = b"\r\n" if WINDOWS else b"\n"
    for directory in (RUST / "state").glob("*migrations"):
        for path in directory.glob("*.sql"):
            old = path.read_bytes()
            new = old.replace(b"\r\n", b"\n").replace(b"\r", b"\n").replace(b"\n", eol)
            if new != old:
                path.write_bytes(new)


def build():
    TARGET.mkdir(parents=True, exist_ok=True)
    print(f"Building {', '.join(BINS)} (debug) in {TARGET}", file=sys.stderr, flush=True)
    if WINDOWS and ARCH == "x86_64":
        env = windows_env()
        normalize_migrations()
        # Keep the Debug profile, but compile the hashing hot path used by hook trust checks.
        args = ["cargo", "build", "--locked", "--config", "profile.dev.package.sha2.opt-level=3"]
        for binary in BINS:
            args.extend(["--bin", binary])
        subprocess.run(args, cwd=RUST, env=env, check=True)
        output = TARGET / "debug"
    elif sys.platform == "linux" and ARCH in {"x86_64", "aarch64"}:
        normalize_migrations()
        subprocess.run(
            ["bash", DEV / "scripts/linux/build.sh", ROOT, TARGET, *BINS],
            cwd=ROOT, check=True,
        )
        output = TARGET / f"{ARCH}-unknown-linux-musl" / "debug"
    else:
        raise RuntimeError(f"Unsupported platform: {sys.platform} {ARCH}")
    for name in BINS:
        path = output / (name + SUFFIX)
        if not path.is_file() or not path.stat().st_size:
            raise RuntimeError(f"Missing build output: {path}")
    return output


def install_directory(ready, destination):
    # Both directories are on the same volume. Restore the last good output if
    # the new directory cannot be installed (e.g. an open handle on Windows).
    if (
        destination.is_symlink() or destination.resolve() != destination
        or (destination.exists() and not destination.is_dir())
    ):
        raise RuntimeError(f"Expected a regular directory: {destination}")
    previous = ready.parent / "previous"
    if destination.exists():
        destination.rename(previous)
    try:
        ready.rename(destination)
    except OSError:
        if previous.exists():
            previous.rename(destination)
        raise


def stage(output):
    # Copy only the paired programs. Keep Cargo output and old packs untouched.
    native = DEV / "native"
    names = [name + SUFFIX for name in BINS]
    if native.exists() and (
        native.is_symlink() or native.resolve() != native
        or any(file.name not in names or not file.is_file() for file in native.iterdir())
    ):
        raise RuntimeError(f"Unexpected contents or link in {native}; move it before rebuilding")
    with tempfile.TemporaryDirectory(prefix=".codex-stage-", dir=DEV) as tmp:
        ready = Path(tmp) / "native"
        ready.mkdir()
        for name in names:
            shutil.copy2(output / name, ready / name)
        install_directory(ready, native)
    print(f"Ready: {native}", flush=True)


def build_debug(version):
    print(f"Codex {version}", file=sys.stderr, flush=True)
    with workspace_version(version):
        return build()


def build_and_stage(version):
    output = build_debug(version)
    reported = subprocess.check_output(
        [output / ("codex" + SUFFIX), "--version"], text=True
    ).strip()
    if reported.split()[-1:] != [version]:
        raise RuntimeError(f"Expected Codex {version}, got {reported!r}")
    stage(output)


def distribution(recipe, requested_version=""):
    if requested_version and not STABLE_VERSION.fullmatch(requested_version):
        raise RuntimeError(f"Expected a stable Siph version, e.g. just {recipe} 0.180.1")
    target = f"{'windows' if WINDOWS else sys.platform}-{ARCH}"
    if target not in {"windows-x86_64", "linux-x86_64", "linux-aarch64"}:
        raise RuntimeError(f"Unsupported Siph target: {target}")
    directory = DEV / "dist" / "debug"
    if directory.resolve() != directory:
        raise RuntimeError(f"Expected a regular directory: {directory}")
    if not shutil.which("siph"):
        raise RuntimeError("Install Siph 1.1.2 or newer and add it to PATH.")
    # A failed rebuild must not leave an older snapshot selected for push.
    receipt = directory / f".{target}.sha256"
    if recipe == "pack":
        receipt.unlink(missing_ok=True)
        native = upstream_version()
        pack_version = requested_version
    else:
        # Publish exactly what was built, even if more tags were fetched since.
        if not receipt.is_file():
            raise RuntimeError("No matching Debug package. Run just pack first.")
        digest, _, record = receipt.read_text(encoding="ascii").strip().partition("  ")
        # Automatic packs and legacy receipts have no explicit package version.
        tag, _, pack_version = record.partition("  ")
        match = ALPHA_TAG.fullmatch(tag)
        if (not match or not re.fullmatch(r"[0-9a-f]{64}", digest)
                or (pack_version and not STABLE_VERSION.fullmatch(pack_version))):
            raise RuntimeError("Outdated or invalid package record. Run just pack first.")
        native = match[1]
    source = SIPH.read_bytes()
    version = pack_version or package_version(native, source)
    destination = directory / f"codex-{version}-{target}.siph"

    def check_package(path):
        manifest = path / "manifest.json"
        if not manifest.is_file() or manifest.resolve() != manifest:
            raise RuntimeError(f"No package at {path}. Run just pack first.")
        raw = manifest.read_bytes()
        data = json.loads(raw)
        expected = {"launcher.py", "launcher_config.py", "codex.cmd", "codex.sh"}
        expected.update(f"native/{name}{SUFFIX}" for name in BINS)
        runtime = "cmd" if WINDOWS else "sh"
        if (
            data["name"] != "codex" or data["version"] != version or data["target"] != target
            or len(data["files"]) != len(expected)
            or {file["path"] for file in data["files"]} != expected
            or data["commands"] != {"codex": {"entry": f"codex.{runtime}", "runtime": runtime}}
        ):
            raise RuntimeError(f"Unexpected Codex package: {manifest}. Check siph.toml and run just pack.")
        if any("blob" not in file for file in data["files"]):
            raise RuntimeError("Missing blob metadata. Run just pack with Siph 1.1.2 or newer.")
        return hashlib.sha256(raw).hexdigest(), data

    if recipe == "push":
        publish_version = requested_version
        actual, manifest = check_package(destination)
        if digest != actual:
            raise RuntimeError("No matching Debug package. Run just pack first.")
        if not publish_version or publish_version == version:
            subprocess.run(["siph", "publish", destination], cwd=DEV, check=True)
            return

        # Siph reads the version from the snapshot. Reuse its encoded files
        # without altering the original manifest or the last successful pack record.
        if manifest.get("signature") is not None:
            raise RuntimeError("Cannot change the version of a signed package.")
        print(f"Publishing {destination.name} as codex@{publish_version}", flush=True)
        with tempfile.TemporaryDirectory(prefix=".codex-stage-", dir=DEV) as tmp:
            snapshot = Path(tmp) / f"codex-{publish_version}-{target}.siph"
            for item in manifest["files"]:
                stored = destination / "files" / item["path"]
                if not stored.is_file() or stored.resolve() != stored:
                    raise RuntimeError(f"Missing or linked package file: {stored}")
                staged = snapshot / "files" / item["path"]
                staged.parent.mkdir(parents=True, exist_ok=True)
                try:
                    os.link(stored, staged)
                except OSError:
                    shutil.copyfile(stored, staged)
            manifest["version"] = publish_version
            (snapshot / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
            subprocess.run(["siph", "publish", snapshot], cwd=DEV, check=True)
        return

    print(f"Siph codex@{version} ({target}) from Codex {native}", flush=True)
    build_and_stage(native)
    started = time.monotonic()
    # Siph requires a new output path. Only replace our managed Debug package
    # once the new snapshot is complete, leaving manual packs in dist/ alone.
    with tempfile.TemporaryDirectory(prefix=".codex-stage-", dir=DEV) as tmp:
        ready = Path(tmp) / destination.name
        with siph_version(source, version):
            # Siph draws its live display on stderr. Hide only the temporary path on stdout.
            subprocess.run(["siph", "pack", ready], cwd=DEV, stdout=subprocess.DEVNULL, check=True)
        digest, manifest = check_package(ready)
        files = manifest["files"]
        original = sum(file["size"] for file in files)
        stored = sum(file["blob"]["size"] for file in files)
        directory.mkdir(parents=True, exist_ok=True)
        install_directory(ready, destination)
    suffix = f"  {pack_version}" if pack_version else ""
    receipt.write_text(f"{digest}  rust-v{native}{suffix}\n", encoding="ascii")
    print(f"Packed: {destination} ({time.monotonic() - started:.2f}s)")
    print(
        f"  {len(files)} files | {original / 2**20:.2f} MiB -> {stored / 2**20:.2f} MiB"
        f" | saved {(original - stored) / max(original, 1):.1%}"
    )
    print("Next: just push")


def main(recipe, *args):
    if recipe not in {"build", "run", "pack", "push"} or (
        recipe != "run" and len(args) > (0 if recipe == "build" else 1)
    ):
        raise RuntimeError("Use just build, run [arguments...], pack [version] or push [version] from DEV")
    if recipe != "run":
        with build_lock():
            if recipe == "build":
                build_and_stage(upstream_version())
            else:
                distribution(recipe, *args)
        return 0

    sys.path.insert(0, str(DEV))
    import launcher

    if args[:1] == ("set",):
        return launcher.main(list(args), DEV / "native")

    with build_lock():
        output = build_debug(upstream_version())
    return launcher.main(list(args), output)


if __name__ == "__main__":
    try:
        sys.exit(main(*sys.argv[1:]))
    except subprocess.CalledProcessError as error:
        sys.exit(error.returncode)
    except (OSError, RuntimeError, ValueError, KeyError, TypeError) as error:
        sys.exit(f"codex: {error}")
