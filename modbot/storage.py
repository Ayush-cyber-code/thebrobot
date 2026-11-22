import json
from pathlib import Path

from .settings import (
    AUTOMOD_STATE_FILE,
    COUNTING_STATE_FILE,
    INVITE_CACHE_FILE,
    INVITE_HISTORY_FILE,
    LOCKDOWN_DATA_FILE,
    ROLE_FILE,
    WARN_FILE,
)


def _read_json(path: Path, default):
    if not path.exists():
        return default

    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return default


def _write_json(path: Path, data) -> None:
    path.write_text(json.dumps(data, indent=4), encoding="utf-8")


def load_warns():
    return _read_json(WARN_FILE, {})


def save_warns(data) -> None:
    _write_json(WARN_FILE, data)


def load_roles():
    return _read_json(ROLE_FILE, {})


def save_roles(data) -> None:
    _write_json(ROLE_FILE, data)


def load_lockdown_data():
    return _read_json(LOCKDOWN_DATA_FILE, {})


def save_lockdown_data(data) -> None:
    _write_json(LOCKDOWN_DATA_FILE, data)


def load_automod_state():
    return _read_json(AUTOMOD_STATE_FILE, {"enabled": True})


def save_automod_state(data) -> None:
    _write_json(AUTOMOD_STATE_FILE, data)


def load_invite_cache():
    return _read_json(INVITE_CACHE_FILE, {})


def save_invite_cache(data) -> None:
    _write_json(INVITE_CACHE_FILE, data)


def load_invite_history():
    return _read_json(INVITE_HISTORY_FILE, {})


def save_invite_history(data) -> None:
    _write_json(INVITE_HISTORY_FILE, data)


def load_counting_state():
    return _read_json(COUNTING_STATE_FILE, {})


def save_counting_state(data) -> None:
    _write_json(COUNTING_STATE_FILE, data)
