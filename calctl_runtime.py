"""Shared runtime for calctl: config, paths, bridge invocation, ID map.

calctl talks to Apple Calendar through calctl-bridge, a small Swift
binary built on top of EventKit (compiled by install.sh). The bridge
speaks JSON: one action per invocation, payload on stdin, result on
stdout as {"ok": true, "data": ...} or {"ok": false, "error": "..."}.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

CONFIG_DIR = Path(os.environ.get("CALCTL_CONFIG_DIR", "~/.config/calctl")).expanduser()
CONFIG_PATH = CONFIG_DIR / "config.json"
IDMAP_PATH = CONFIG_DIR / "idmap.json"

DEFAULT_CONFIG = {
    "default_calendar": None,        # calendar title used when -c is omitted
    "default_duration_minutes": 60,  # event length when only a start is given
    "week_start": "monday",          # or "sunday"
    "default_alarm_minutes": None,   # e.g. 10 to always add a 10-minute alert
}

BRIDGE_TIMEOUT = 30


class CalctlError(Exception):
    """User-facing error; main() prints str(exc) and exits 1."""


class BridgeError(CalctlError):
    pass


# ---------------------------------------------------------------------------
# Config

def load_config() -> dict:
    cfg = dict(DEFAULT_CONFIG)
    try:
        with open(CONFIG_PATH) as f:
            cfg.update(json.load(f))
    except FileNotFoundError:
        pass
    except (json.JSONDecodeError, OSError) as e:
        print(f"calctl: warning: ignoring bad config {CONFIG_PATH}: {e}", file=sys.stderr)
    return cfg


def save_config(cfg: dict) -> None:
    CONFIG_DIR.mkdir(parents=True, exist_ok=True)
    tmp = CONFIG_PATH.with_suffix(".tmp")
    with open(tmp, "w") as f:
        json.dump(cfg, f, indent=2)
        f.write("\n")
    tmp.replace(CONFIG_PATH)


# ---------------------------------------------------------------------------
# Bridge

def find_bridge() -> Path | None:
    """Locate the compiled calctl-bridge binary."""
    env = os.environ.get("CALCTL_BRIDGE")
    if env:
        p = Path(env).expanduser()
        return p if p.is_file() else None
    here = Path(__file__).resolve().parent
    candidates = [
        Path("~/.local/libexec/calctl/calctl-bridge").expanduser(),
        here / "build" / "calctl-bridge",
        here / "calctl-bridge",
    ]
    for p in candidates:
        if p.is_file() and os.access(p, os.X_OK):
            return p
    return None


def run_bridge(action: str, payload: dict | None = None):
    """Invoke the bridge and return the decoded `data` field."""
    bridge = find_bridge()
    if bridge is None:
        raise BridgeError(
            "calctl-bridge not found. Run `./install.sh --bootstrap` from the "
            "calctl checkout to compile it (requires macOS + Xcode command "
            "line tools), or set CALCTL_BRIDGE to its path."
        )
    try:
        proc = subprocess.run(
            [str(bridge), action],
            input=json.dumps(payload or {}),
            capture_output=True,
            text=True,
            timeout=BRIDGE_TIMEOUT,
        )
    except subprocess.TimeoutExpired:
        raise BridgeError(
            f"calctl-bridge timed out on '{action}'. If this is the first "
            "run, macOS may be showing a Calendar-access prompt: check for "
            "a permission dialog, or grant access in System Settings > "
            "Privacy & Security > Calendars."
        )
    except OSError as e:
        raise BridgeError(f"failed to run calctl-bridge: {e}")

    out = proc.stdout.strip()
    if not out:
        err = proc.stderr.strip() or f"bridge exited with status {proc.returncode}"
        raise BridgeError(f"calctl-bridge produced no output: {err}")
    try:
        result = json.loads(out)
    except json.JSONDecodeError:
        raise BridgeError(f"calctl-bridge returned invalid JSON: {out[:400]}")
    if not result.get("ok"):
        raise BridgeError(result.get("error") or "unknown bridge error")
    return result.get("data")


# ---------------------------------------------------------------------------
# Numeric ID map
#
# EventKit identifiers are long opaque strings. Like remctl, calctl
# assigns small stable integers to every identifier it prints, so you
# can chain commands: `calctl today` then `calctl show 3`.

def _load_idmap() -> dict:
    try:
        with open(IDMAP_PATH) as f:
            data = json.load(f)
        if isinstance(data.get("map"), dict) and isinstance(data.get("next"), int):
            return data
    except (FileNotFoundError, json.JSONDecodeError, OSError):
        pass
    return {"next": 1, "map": {}}


def _save_idmap(data: dict) -> None:
    CONFIG_DIR.mkdir(parents=True, exist_ok=True)
    tmp = IDMAP_PATH.with_suffix(".tmp")
    with open(tmp, "w") as f:
        json.dump(data, f)
    tmp.replace(IDMAP_PATH)


def assign_ids(identifiers: list[str]) -> dict[str, int]:
    """Return {identifier: numeric_id}, allocating new numbers as needed."""
    data = _load_idmap()
    mapping = data["map"]
    changed = False
    for ident in identifiers:
        if ident not in mapping:
            mapping[ident] = data["next"]
            data["next"] += 1
            changed = True
    if changed:
        # Keep the map from growing without bound: once it passes 5000
        # entries, drop the oldest half (their numbers are retired).
        if len(mapping) > 5000:
            keep = sorted(mapping.items(), key=lambda kv: kv[1])[len(mapping) // 2:]
            data["map"] = mapping = dict(keep)
        _save_idmap(data)
    return {ident: mapping[ident] for ident in identifiers}


def resolve_id(ref: str) -> str:
    """Turn a user-supplied event reference into an EventKit identifier.

    Accepts a numeric id from a previous listing, or a raw identifier.
    """
    ref = ref.strip()
    if ref.isdigit():
        n = int(ref)
        for ident, num in _load_idmap()["map"].items():
            if num == n:
                return ident
        raise CalctlError(
            f"unknown event id {n}. Numeric ids come from listing commands "
            "(today, upcoming, search, ...); run one first."
        )
    return ref
