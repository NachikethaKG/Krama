"""Shared bits for the Phase 8 sketch-guide spike (#500): tasks, keys from the repo-root .env, result files.

Keys are read from the repo-root .env (a Windows user env var would otherwise win) and never printed.
"""

import json
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[4]
HERE = Path(__file__).resolve().parent
RESULTS = HERE / "results"

TASKS: dict[str, dict[str, str]] = {
    "tv": {
        "task": "Connect a Samsung smart TV to Wi-Fi",
        "device": "Samsung smart TV, 2022 model (for example QN90B, Tizen)",
        "official": "samsung.com",
    },
    "android": {
        "task": "Turn on the mobile hotspot",
        "device": "Android 14 on a Google Pixel phone",
        "official": "google.com",
    },
    "windows": {
        "task": "Change the default printer",
        "device": "Windows 11 PC",
        "official": "microsoft.com",
    },
    "trello": {
        "task": "Create a new board",
        "device": "Trello in a web browser, signed in",
        "official": "atlassian.com",
    },
}


def env(name: str) -> str:
    for line in (ROOT / ".env").read_text(encoding="utf-8").splitlines():
        key, sep, value = line.partition("=")
        if sep and key.strip() == name:
            return value.strip().strip('"').strip("'")
    raise SystemExit(f"{name} is not set in the repo-root .env")


def save(name: str, data: Any) -> Path:
    RESULTS.mkdir(exist_ok=True)
    path = RESULTS / name
    path.write_text(
        json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    return path


def load(name: str) -> Any:
    return json.loads((RESULTS / name).read_text(encoding="utf-8"))


def is_official(url: str, official: str) -> bool:
    from urllib.parse import urlsplit

    host = (urlsplit(url).hostname or "").lower()
    return host == official or host.endswith("." + official)
