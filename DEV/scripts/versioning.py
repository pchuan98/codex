"""Derive native and Siph versions from the same upstream Codex tag."""

from contextlib import contextmanager
import hashlib
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import tomllib

DEV = Path(__file__).resolve().parents[1]
RUST = DEV.parent / "codex-rs"
SIPH = DEV / "siph.toml"
RESTORE = DEV / ".codex-restore"
ALPHA_TAG = re.compile(r"rust-v(\d+\.\d+\.\d+-alpha\.\d+(?:\.\d+)*)")


def upstream_version():
    # An older release line can receive a newer hotfix. Compare numeric version
    # components across release branches, including suffixes such as alpha.5.1.
    tags = subprocess.check_output(
        ["git", "for-each-ref", "--sort=-version:refname", "--format=%(refname:strip=2)",
         "refs/tags/rust-v*-alpha.*"],
        cwd=DEV, text=True, encoding="utf-8",
    )
    for tag in tags.splitlines():
        if match := ALPHA_TAG.fullmatch(tag):
            return match[1]
    raise RuntimeError("No upstream alpha tag found. Run git fetch upstream --tags first.")


def package_version(native, source):
    package = tomllib.loads(source.decode("utf-8"))["package"]
    revision = package["version"]
    if package["name"] != "codex" or not re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+", revision):
        raise RuntimeError("Expected a stable codex package version in siph.toml")
    base = native.partition("-alpha.")[0]
    # A packaging-only patch applies to this upstream series, never the next one.
    series, patch = base.rsplit(".", 1)
    override_series, override_patch = revision.rsplit(".", 1)
    if override_series == series and int(override_patch) > int(patch):
        return revision
    return base


@contextmanager
def siph_version(source, version):
    # Siph reads the version from [package] and has no CLI override.
    updated, count = re.subn(
        rb"""(?ms)(^\[package\][^\n]*\n(?:(?!^\[).)*?^version[ \t]*=[ \t]*)["'][^"'\r\n]+["']""",
        lambda match: match[1] + f'"{version}"'.encode(),
        source, count=1,
    )
    if count != 1 or tomllib.loads(updated.decode("utf-8"))["package"]["version"] != version:
        raise RuntimeError("Could not set package.version in siph.toml")
    if SIPH.read_bytes() != source:
        raise RuntimeError("siph.toml changed during the build. Run just pack again.")
    if updated == source:
        yield
        return
    with temporary_version(SIPH, source, updated):
        yield


def replace_bytes(path, data):
    stream = tempfile.NamedTemporaryFile(dir=path.parent, delete=False)
    temp = Path(stream.name)
    try:
        with stream:
            stream.write(data)
        if path.exists():
            shutil.copymode(path, temp)
        temp.replace(path)
    finally:
        temp.unlink(missing_ok=True)


@contextmanager
def build_lock():
    # Cargo's target lock alone does not cover our temporary workspace edits.
    with (DEV / ".codex-build.lock").open("a+b") as lock:
        try:
            if os.name == "nt":
                import msvcrt
                lock.seek(0)
                msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as exc:
            raise RuntimeError("Another Codex build is running in this checkout.") from exc
        # A terminated console can skip finally blocks.
        for path in (SIPH, RUST / "Cargo.lock", RUST / "Cargo.toml"):
            restore_version(path)
        yield


def restore_version(path):
    backup = RESTORE / path.name
    if not backup.exists():
        return
    digest, _, original = backup.read_bytes().partition(b"\n")
    current = path.read_bytes()
    if current != original:
        if hashlib.sha256(current).hexdigest().encode() != digest:
            raise RuntimeError(f"{path} changed during a build. Compare with {backup} before continuing.")
        replace_bytes(path, original)
    backup.unlink()


@contextmanager
def temporary_version(path, original, updated):
    if path.read_bytes() != original:
        raise RuntimeError(f"Concurrent change to {path}; stopping the build.")
    RESTORE.mkdir(exist_ok=True)
    digest = hashlib.sha256(updated).hexdigest().encode()
    replace_bytes(RESTORE / path.name, digest + b"\n" + original)
    try:
        replace_bytes(path, updated)
        yield
    finally:
        restore_version(path)


@contextmanager
def workspace_version(version):
    manifest = RUST / "Cargo.toml"
    lock = RUST / "Cargo.lock"
    original = manifest.read_bytes()
    locked = lock.read_bytes()
    old = tomllib.loads(original.decode())["workspace"]["package"]["version"]
    if old == version:
        yield
        return
    line = rb'^version = "' + re.escape(old.encode()) + rb'"(?=\r?$)'
    replacement = f'version = "{version}"'.encode()
    updated, count = re.subn(
        rb'(?ms)(^\[workspace\.package\]\r?\n(?:(?!^\[).)*?)' + line,
        lambda match: match[1] + replacement, original, count=1,
    )
    if count != 1:
        raise RuntimeError("Could not locate workspace.package.version")

    # Only change path packages. Keep external versions, checksums and dependency
    # resolution locked, and restore the exact bytes (including CRLF) on exit.
    sections = locked.split(b"[[package]]")
    for index, section in enumerate(sections[1:], 1):
        if not re.search(rb"(?m)^source\s*=", section):
            sections[index] = re.sub(line, replacement, section, count=1, flags=re.MULTILINE)
    with (
        temporary_version(manifest, original, updated),
        temporary_version(lock, locked, b"[[package]]".join(sections)),
    ):
        yield
