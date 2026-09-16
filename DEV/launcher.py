"""Codex launcher shared by Just, codex.cmd and codex.sh."""

import json
import os
from pathlib import Path
import signal
import subprocess
import sys

from launcher_config import Config, config_path, configure


ROOT = Path(__file__).resolve().parent
PROVIDER = (
    "model_providers.OpenAI.name='OpenAI'",
    "model_providers.OpenAI.base_url='https://codex.pchuan.top/v1'",
    "model_providers.OpenAI.model_catalog_url='https://cpr.pchuan.top/v1/models'",
    "model_providers.OpenAI.env_key='CPA_API_KEY'",
    "model_providers.OpenAI.wire_api='responses'",
    "model_providers.OpenAI.supports_websockets=true",
    "model_providers.OpenAI.requires_openai_auth=false",
    "model_providers.OpenAI.capabilities.remote_compaction='v2'",
    "model_providers.OpenAI.http_headers.X-OpenAI-Actor-Authorization='proxy-managed'",
    "experimental_realtime_ws_base_url='https://cpr.pchuan.top/v1'",
    "features.async_compaction=true",
)


def package_version() -> str:
    project = ROOT / "siph.toml"
    if project.is_file():
        from scripts.versioning import package_version as resolve_version, upstream_version

        return resolve_version(upstream_version(), project.read_bytes())
    # Siph stores manifest.json alongside files/, which contains this module.
    return json.loads((ROOT.parent / "manifest.json").read_text(encoding="utf-8"))["version"]


def launch_options(config: Config, args: list[str]) -> list[str]:
    # The part after -- belongs to the invoked command, including any feature names.
    options = args[:args.index("--")] if "--" in args else args
    explicit = set()
    tokens = iter(options)
    for token in tokens:
        if token in ("--enable", "--disable"):
            explicit.add(next(tokens, ""))
        elif token.startswith(("--enable=", "--disable=")):
            explicit.add(token.split("=", 1)[1])

    prefix = []
    if config.provider_enabled:
        prefix.append("--cpa-provider")
        for setting in PROVIDER:
            prefix.extend(["-c", setting])
    if config.context_window:
        prefix.extend(["-c", f"model_context_window={config.context_window}"])
    for name in config.disabled_features:
        if name not in explicit:
            prefix.extend(["--disable", name])
    if config.yolo_enabled and not any(
        arg in ("--yolo", "--dangerously-bypass-approvals-and-sandbox") for arg in options
    ):
        prefix.append("--yolo")
    if not any(arg in ("--remote", "--no-daemon") or arg.startswith("--remote=") for arg in options):
        prefix.append("--no-daemon")
    return prefix


def main(args: list[str], native: Path) -> int:
    try:
        if args[:1] == ["set"]:
            if args[1:] in (["-V"], ["--version"]):
                print(package_version())
            else:
                configure(args[1:])
            return 0

        suffix = ".exe" if os.name == "nt" else ""
        codex = native / f"codex{suffix}"
        for binary in (codex, native / f"codex-code-mode-host{suffix}"):
            if not binary.is_file():
                raise FileNotFoundError(f"Missing Codex executable: {binary}")

        environment = os.environ.copy()
        command = [str(codex)]
        if args in (["-h"], ["--help"]):
            print("Launcher settings: codex set --help\n", flush=True)
        elif args not in (["-V"], ["--version"]):
            config = Config.load(config_path())
            if config.provider_enabled:
                key = environment.get("CPA_API_KEY", "").strip() or config.api_key.strip()
                if not key:
                    raise ValueError("CPA_API_KEY is not configured. Run: codex set api-key")
                environment["CPA_API_KEY"] = key
            command.extend(launch_options(config, args))
        command.extend(args)

        if os.name != "nt":
            os.execve(codex, command, environment)
        # The child has its own console handler. Don't interrupt Python's wait
        # when the user types Ctrl+C inside the interactive Codex session.
        with subprocess.Popen(command, env=environment) as child:
            previous = signal.signal(signal.SIGINT, signal.SIG_IGN)
            try:
                return child.wait()
            finally:
                signal.signal(signal.SIGINT, previous)
    except (OSError, ValueError, EOFError, KeyError, RuntimeError, subprocess.CalledProcessError) as exc:
        print(f"codex: {exc}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        return 130


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:], ROOT / "native"))
