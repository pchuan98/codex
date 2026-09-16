"""Read and edit the per-user Codex launcher settings shared by development and Siph."""

from dataclasses import dataclass, field, fields
import getpass
import json
import os
from pathlib import Path
import re
import sys
import tempfile
import tomllib
import warnings


MAX_CONTEXT = 872_000
HELP = """Usage: codex set <command> [arguments]

  api-key [KEY]                Save an API key (hidden prompt if omitted)
  context [SIZE]               Set 1k to 872k, or omit SIZE to restore the default
  provider <true|false>        Toggle the CPA provider
  yolo <true|false>            Toggle automatic --yolo
  disable add <FEATURE...>     Disable one or more features
  disable remove <FEATURE...>  Remove features from the disable list
  disable list                 Print the disable list
  disable clear                Empty the disable list
  show                         Show settings with the stored key masked
  path                         Print the configuration file path
  -V, --version                Print the Codex package version
  -h, --help                   Show this help"""


def config_path() -> Path:
    home = os.environ.get("CODEX_HOME", "").strip()
    if not home:
        return Path.home() / ".codex" / "cpa.toml"
    directory = Path(home).resolve(strict=True)
    if not directory.is_dir():
        raise ValueError(f"CODEX_HOME is not a directory: {directory}")
    return directory / "cpa.toml"


def feature_names(names: list[str]) -> list[str]:
    if not isinstance(names, list) or any(
        not isinstance(name, str) or not re.fullmatch(r"[A-Za-z][A-Za-z0-9_-]*", name)
        for name in names
    ):
        raise ValueError("Expected feature names starting with a letter, e.g. content_item_kinds.")
    return list(dict.fromkeys(names))


@dataclass
class Config:
    api_key: str = field(default="", repr=False)
    provider_enabled: bool = True
    yolo_enabled: bool = True
    context_window: int | None = None
    disabled_features: list[str] = field(default_factory=list)

    @classmethod
    def load(cls, path: Path) -> "Config":
        try:
            data = tomllib.loads(path.read_text(encoding="utf-8-sig"))
        except FileNotFoundError:
            return cls()
        except tomllib.TOMLDecodeError as exc:
            raise ValueError(f"Invalid TOML in {path}: {exc}") from exc

        data.pop("context_mode", None)  # Retired by the previous launcher.
        if data.keys() - {item.name for item in fields(cls)}:
            raise ValueError(f"Unknown launcher setting in {path}.")
        config = cls(**data)
        if not isinstance(config.api_key, str):
            raise ValueError(f"api_key must be a string in {path}.")
        for name in ("provider_enabled", "yolo_enabled"):
            if not isinstance(getattr(config, name), bool):
                raise ValueError(f"{name} must be true or false in {path}.")
        size = config.context_window
        if size is not None and (type(size) is not int or not 0 < size <= MAX_CONTEXT):
            raise ValueError(f"context_window must be an integer from 1 to {MAX_CONTEXT} in {path}.")
        config.disabled_features = feature_names(config.disabled_features)
        return config

    def save(self, path: Path) -> None:
        if path.is_symlink():
            raise ValueError(f"Refusing to replace symbolic link at {path}.")
        path.parent.mkdir(parents=True, exist_ok=True)
        # The supported scalar types and string arrays share JSON and TOML syntax.
        output = tempfile.NamedTemporaryFile(
            mode="w", encoding="utf-8", dir=path.parent, prefix=".cpa.toml.", delete=False
        )
        temporary = Path(output.name)
        try:
            with output:
                for key, value in vars(self).items():
                    if value is not None and value != "":
                        encoded = json.dumps(value, ensure_ascii=False).replace("\x7f", r"\u007f")
                        print(f"{key} = {encoded}", file=output)
            temporary.replace(path)
        finally:
            temporary.unlink(missing_ok=True)

    def show(self, path: Path) -> None:
        masked = "********" if self.api_key else "not set"
        if len(self.api_key) > 8:
            masked = f"{self.api_key[:4]}...{self.api_key[-4:]}"
        size = f"{self.context_window / 1000:g}k" if self.context_window else "default"
        print(f"Config: {path}")
        print(f"API key: {masked}")
        print(f"Context: {size}")
        print(f"CPA provider: {'enabled' if self.provider_enabled else 'disabled'}")
        print(f"Automatic --yolo: {'enabled' if self.yolo_enabled else 'disabled'}")
        print(f"Disabled features: {', '.join(self.disabled_features) or 'none'}")


def read_secret() -> str:
    if not sys.stdin.isatty() or not sys.stdout.isatty():
        raise ValueError("Run 'codex set api-key' in a terminal for hidden input.")
    # Never accept getpass's fallback to visible input.
    with warnings.catch_warnings():
        warnings.simplefilter("error", getpass.GetPassWarning)
        try:
            return getpass.getpass("CPA_API_KEY: ").strip()
        except getpass.GetPassWarning as exc:
            raise ValueError("Hidden input is unavailable in this terminal.") from exc


def configure(args: list[str]) -> None:
    if args in ([], ["--help"], ["-h"]):
        print(HELP)
        return
    path = config_path()
    if args == ["path"]:
        print(path)
        return

    config = Config.load(path)
    match args:
        case ["show"]:
            config.show(path)
            return
        case ["api-key", *values] if len(values) <= 1:
            key = values[0].strip() if values else ""
            config.api_key = key or read_secret()
            if not config.api_key:
                raise ValueError("CPA_API_KEY cannot be empty.")
        case ["context"]:
            config.context_window = None
        case ["context", size]:
            tokens = int(size[:-1]) * 1000 if re.fullmatch(r"[0-9]+[kK]", size) else 0
            if not 0 < tokens <= MAX_CONTEXT:
                raise ValueError("Context must be a size from 1k to 872k, e.g. 256k.")
            config.context_window = tokens
        case ["provider" | "yolo" as setting, value] if value.lower() in ("true", "false"):
            setattr(config, f"{setting}_enabled", value.lower() == "true")
        case ["disable", "list"]:
            print("\n".join(config.disabled_features) or "No persistently disabled features.")
            return
        case ["disable", "clear"]:
            config.disabled_features = []
        case ["disable", "add", *names] if names:
            config.disabled_features = feature_names(config.disabled_features + names)
        case ["disable", "remove", *names] if names:
            remove = set(feature_names(names))
            config.disabled_features = [n for n in config.disabled_features if n not in remove]
        case _:
            raise ValueError("Invalid arguments. Run 'codex set --help' for usage.")
    config.save(path)
    print(f"Codex launcher settings saved to {path}")
