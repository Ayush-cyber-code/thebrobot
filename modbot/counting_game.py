def build_default_counting_state():
    return {
        "current": 0,
        "last_user_id": None,
        "high_score": 0,
    }


def ensure_counting_state(state):
    defaults = build_default_counting_state()
    if not isinstance(state, dict):
        return defaults

    current = state.get("current", 0)
    last_user_id = state.get("last_user_id")
    high_score = state.get("high_score", 0)

    defaults["current"] = current if isinstance(current, int) and current >= 0 else 0
    defaults["last_user_id"] = last_user_id if isinstance(last_user_id, int) else None
    defaults["high_score"] = high_score if isinstance(high_score, int) and high_score >= 0 else 0

    if defaults["high_score"] < defaults["current"]:
        defaults["high_score"] = defaults["current"]

    return defaults


def _reset_state(state):
    high_score = max(state.get("high_score", 0), state.get("current", 0))
    reset = build_default_counting_state()
    reset["high_score"] = high_score
    return reset


def evaluate_counting_attempt(state, author_id, content):
    current_state = ensure_counting_state(state)
    expected = current_state["current"] + 1
    text = (content or "").strip()

    try:
        value = int(text)
    except ValueError:
        return {
            "status": "invalid_format",
            "expected": expected,
            "received": text,
            "state": current_state,
        }

    if current_state["current"] > 0 and current_state["last_user_id"] == author_id:
        return {
            "status": "same_user",
            "expected": expected,
            "received": value,
            "broken_at": current_state["current"],
            "state": _reset_state(current_state),
        }

    if value != expected:
        return {
            "status": "wrong_number",
            "expected": expected,
            "received": value,
            "broken_at": current_state["current"],
            "state": _reset_state(current_state),
        }

    next_state = dict(current_state)
    next_state["current"] = value
    next_state["last_user_id"] = author_id
    next_state["high_score"] = max(next_state["high_score"], value)

    return {
        "status": "success",
        "expected": expected,
        "received": value,
        "state": next_state,
    }
