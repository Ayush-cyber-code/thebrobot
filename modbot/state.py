from collections import defaultdict, deque

from .counting_game import build_default_counting_state, ensure_counting_state
from .storage import (
    load_automod_state,
    load_counting_state,
    load_invite_cache,
    save_automod_state,
    save_counting_state,
    save_invite_cache,
)

user_message_records = defaultdict(deque)
user_media_times = defaultdict(deque)
sticky_messages = {}
automod_state = load_automod_state()
invite_cache = load_invite_cache()
counting_state = ensure_counting_state(load_counting_state())


def is_automod_enabled() -> bool:
    return bool(automod_state.get("enabled", True))


def set_automod_enabled(enabled: bool) -> None:
    automod_state["enabled"] = bool(enabled)
    save_automod_state(automod_state)


def get_invite_snapshot(guild_id: int) -> dict:
    return invite_cache.get(str(guild_id), {})


def set_invite_snapshot(guild_id: int, snapshot: dict) -> None:
    invite_cache[str(guild_id)] = snapshot
    save_invite_cache(invite_cache)


def get_counting_state() -> dict:
    return ensure_counting_state(counting_state)


def set_counting_state(state: dict) -> None:
    counting_state.clear()
    counting_state.update(ensure_counting_state(state))
    save_counting_state(counting_state)


def reset_counting_state() -> None:
    set_counting_state(build_default_counting_state())
