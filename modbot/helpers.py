import asyncio
import io
import math
import re
import shutil
import subprocess
import tempfile
import time
import unicodedata
from datetime import datetime, timedelta
from difflib import SequenceMatcher
from pathlib import Path
from urllib.parse import urlparse

import aiohttp
import discord
from PIL import Image, ImageEnhance, ImageFilter, ImageOps, ImageSequence, UnidentifiedImageError

from .settings import (
    ALLOWED_BASE,
    ALLOWED_DOMAINS,
    AUTOMOD_BYPASS_ROLES,
    CYRILLIC_MAP,
    LEET_MAP,
    MAX_WARNINGS,
    MAX_WARNS,
    MEDIA_BLOCK_ROLE,
    MEDIA_TEXT_SCAN_COMMAND_TIMEOUT,
    MEDIA_TEXT_SCAN_DOWNLOAD_TIMEOUT,
    MEDIA_TEXT_SCAN_FRAME_INTERVAL_SECONDS,
    MEDIA_TEXT_SCAN_MAX_BYTES,
    MEDIA_TEXT_SCAN_MAX_FRAMES,
    MEDIA_TEXT_SCAN_MAX_SOURCES,
    MEDIA_TEXT_SCAN_MIN_DIMENSION,
    MEDIA_SPAM_LIMIT,
    MEDIA_SPAM_WINDOW,
    MUTE_DURATION,
    PROFANITY_EXACT_ONLY_TERMS,
    SAFE_WORDS,
    SEVERE_BASE,
    SPAM_BURST_LIMIT,
    SPAM_BURST_WINDOW,
    SPAM_DELETE_HISTORY_LIMIT,
    SPAM_DELETE_LOOKBACK,
    SPAM_DUPLICATE_LIMIT,
    SPAM_DUPLICATE_WINDOW,
    SPAM_FAST_MESSAGE_INTERVAL,
    SPAM_FAST_MESSAGE_LIMIT,
    SPAM_FAST_MESSAGE_WINDOW,
    SPAM_HISTORY_WINDOW,
    SPAM_LOW_VALUE_BURST_LIMIT,
    SPAM_MENTION_SINGLE_LIMIT,
    SPAM_MENTION_WINDOW,
    SPAM_MENTION_WINDOW_LIMIT,
    SPAM_PATTERN_LIMIT,
    SPAM_PATTERN_WINDOW,
    SPAM_SIMILAR_LIMIT,
    SPAM_SUSTAINED_LIMIT,
    SPAM_SUSTAINED_WINDOW,
    WARN_RESET_TIME,
    ZERO_WIDTH_PATTERN,
    MOD_LOG_CHANNEL_ID,
)
from .state import is_automod_enabled, user_media_times
from .storage import load_warns, save_warns
from .ui import build_embed, build_notice_embed


def role_ids(member) -> set[int]:
    return {role.id for role in getattr(member, "roles", [])}


def normalize_ultra(text: str) -> str:
    if not text:
        return ""

    text = ZERO_WIDTH_PATTERN.sub("", text)
    text = unicodedata.normalize("NFKC", text)
    text = unicodedata.normalize("NFKD", text)
    text = text.casefold()
    normalized_chars = []

    for char in text:
        category = unicodedata.category(char)
        if category.startswith("M") or category == "Cf":
            continue

        replacement = None
        if not char.isalpha():
            replacement = LEET_MAP.get(char)
        if replacement is None:
            replacement = CYRILLIC_MAP.get(char)
        if replacement is None:
            replacement = fold_letterlike_char(char)
        normalized_chars.append(replacement if replacement is not None else char)

    return "".join(normalized_chars)


URL_PATTERN = re.compile(r"(?:https?://|www\.)\S+", re.IGNORECASE)
DISCORD_ENTITY_PATTERN = re.compile(r"<a?:\w+:\d+>|<[@#]!?&?\d+>")
TOKEN_PATTERN = re.compile(r"[a-z0-9]+")
REPEATED_CHAR_PATTERN = re.compile(r"(.)\1{2,}")
PUNCTUATION_GAP_PATTERN = re.compile(r"[_`~*|><()[\]{}.,!?;:'\"\\/-]+")
SPACE_PATTERN = re.compile(r"\s+")
EDGE_DIGIT_PATTERN = re.compile(r"^\d+|\d+$")
NON_ALPHA_PATTERN = re.compile(r"[^a-z]+")
SOCIAL_PREFIX_PATTERN = re.compile(r"(^|[^a-z0-9])([@#])\s*(?=[a-z0-9_])", re.IGNORECASE)
LATIN_LETTER_NAME_PATTERN = re.compile(r"LATIN (?:SMALL|CAPITAL) LETTER ([A-Z])\b")
REGIONAL_INDICATOR_NAME_PATTERN = re.compile(r"REGIONAL INDICATOR SYMBOL LETTER ([A-Z])$")
# Obfuscation gaps may contain punctuation, digits, symbols, or emoji after
# normalization, but must not span spaces between ordinary words. Individual
# letter-separated spellings are handled by build_token_candidates().
PROFANITY_GAP_PATTERN = r"[^a-z\s]{0,6}"
SAFE_PHRASE_GAP_PATTERN = r"[^a-z0-9]+"

GREEK_CONFUSABLE_NAME_MAP = (
    ("ALPHA", "a"),
    ("BETA", "b"),
    ("CHI", "x"),
    ("DELTA", "d"),
    ("EPSILON", "e"),
    ("ETA", "h"),
    ("IOTA", "i"),
    ("KAPPA", "k"),
    ("LAMDA", "l"),
    ("LAMBDA", "l"),
    ("MU", "m"),
    ("OMICRON", "o"),
    ("PHI", "f"),
    ("PI", "p"),
    ("RHO", "p"),
    ("SIGMA", "s"),
    ("TAU", "t"),
    ("THETA", "o"),
    ("UPSILON", "u"),
    ("XI", "x"),
    ("ZETA", "z"),
)

CYRILLIC_CONFUSABLE_NAME_MAP = (
    ("A", "a"),
    ("BE", "b"),
    ("CHE", "x"),
    ("DE", "d"),
    ("EL", "l"),
    ("EM", "m"),
    ("EN", "h"),
    ("ER", "p"),
    ("ES", "c"),
    ("HA", "x"),
    ("I", "i"),
    ("IE", "e"),
    ("IO", "e"),
    ("KA", "k"),
    ("O", "o"),
    ("SHORT I", "i"),
    ("TE", "t"),
    ("U", "y"),
    ("VE", "b"),
)


def fold_letterlike_char(char: str) -> str | None:
    name = unicodedata.name(char, "")
    if not name:
        return None

    regional_indicator_match = REGIONAL_INDICATOR_NAME_PATTERN.fullmatch(name)
    if regional_indicator_match:
        return regional_indicator_match.group(1).lower()

    latin_letter_match = LATIN_LETTER_NAME_PATTERN.search(name)
    if latin_letter_match:
        return latin_letter_match.group(1).lower()

    if "GREEK" in name and "LETTER" in name:
        for source, target in GREEK_CONFUSABLE_NAME_MAP:
            if source in name:
                return target

    if "CYRILLIC" in name and "LETTER" in name:
        for source, target in CYRILLIC_CONFUSABLE_NAME_MAP:
            if source in name:
                return target

    return None

SAFE_RAW_PROFANITY_PATTERNS = (
    re.compile(r"\bDick(?:\s+[A-Z][a-z]+){1,3}\b"),
    re.compile(r"\bDick's Sporting Goods\b"),
)

SAFE_NORMALIZED_PROFANITY_PATTERNS = (
    re.compile(rf"\b(?:biological|assigned|same|opposite|male|female){SAFE_PHRASE_GAP_PATTERN}sex\b"),
    re.compile(
        rf"\bsex{SAFE_PHRASE_GAP_PATTERN}(?:education|ed|ratio|determination|selection|linked|specific|offender(?:s)?|worker(?:s)?|discrimination|chromosome(?:s)?|characteristic(?:s)?|marker(?:s)?)\b"
    ),
)


def build_safe_word_patterns(words: list[str]) -> tuple[re.Pattern[str], ...]:
    patterns: list[re.Pattern[str]] = []
    seen = set()

    for word in words:
        normalized = normalize_ultra(word)
        tokens = TOKEN_PATTERN.findall(normalized)
        if not tokens:
            continue

        key = tuple(tokens)
        if key in seen:
            continue
        seen.add(key)

        core = r"[^a-z]{1,6}".join(re.escape(token) for token in tokens)
        patterns.append(re.compile(rf"(?<![a-z]){core}(?![a-z])", re.IGNORECASE))

    return tuple(patterns)


SAFE_WORD_PATTERNS = build_safe_word_patterns(SAFE_WORDS)
PREFIXED_PROFANITY_MAX_LEADING_CHARS = 3
SHORT_CHAT_SAFE_WORDS = {
    "aight",
    "alr",
    "bet",
    "bro",
    "bye",
    "fr",
    "gg",
    "gl",
    "gn",
    "hello",
    "hey",
    "hi",
    "hmm",
    "idk",
    "k",
    "kk",
    "lmao",
    "lol",
    "nah",
    "no",
    "nope",
    "np",
    "nvm",
    "ok",
    "okay",
    "real",
    "same",
    "sure",
    "thx",
    "true",
    "ty",
    "u",
    "w",
    "what",
    "why",
    "wsp",
    "xd",
    "ye",
    "yeah",
    "yes",
    "yo",
    "yup",
}


def sanitize_text_for_profanity(text: str) -> str:
    for pattern in SAFE_RAW_PROFANITY_PATTERNS:
        text = pattern.sub(" ", text)

    text = SOCIAL_PREFIX_PATTERN.sub(lambda match: f"{match.group(1)} ", text)
    normalized = normalize_ultra(text)
    normalized = URL_PATTERN.sub(" ", normalized)
    normalized = DISCORD_ENTITY_PATTERN.sub(" ", normalized)

    for pattern in SAFE_NORMALIZED_PROFANITY_PATTERNS:
        normalized = pattern.sub(" ", normalized)

    for pattern in SAFE_WORD_PATTERNS:
        normalized = pattern.sub(" ", normalized)

    return normalized


def collapse_character_runs(text: str) -> str:
    return REPEATED_CHAR_PATTERN.sub(r"\1", text)


def trim_edge_digits(text: str) -> str:
    return EDGE_DIGIT_PATTERN.sub("", text)


def build_ai_pattern(word: str, *, allow_suffixes: bool) -> str:
    normalized = "".join(TOKEN_PATTERN.findall(normalize_ultra(word)))
    if not normalized:
        return r"$^"

    pieces = [rf"{re.escape(char)}{{1,6}}" for char in normalized]
    core = PROFANITY_GAP_PATTERN.join(pieces)
    suffix = r"(?:s|es|ed|er|ers|ing|y|ies)?" if allow_suffixes else ""
    return rf"(?<![a-z]){core}{suffix}(?![a-z])"


def build_rules(words: list[str]):
    return [
        {
            "term": word,
            "pattern": re.compile(
                build_ai_pattern(word, allow_suffixes=word not in PROFANITY_EXACT_ONLY_TERMS),
                re.IGNORECASE,
            ),
        }
        for word in words
    ]


ALLOWED_RULES = build_rules(ALLOWED_BASE)
SEVERE_RULES = build_rules(SEVERE_BASE)


def build_token_candidates(text: str) -> set[str]:
    tokens = TOKEN_PATTERN.findall(text)
    candidates = set(tokens)
    for token in tokens:
        if not token:
            continue

        collapsed = collapse_character_runs(token)
        letters_only = NON_ALPHA_PATTERN.sub("", token)
        letters_only_collapsed = collapse_character_runs(letters_only) if letters_only else ""
        trimmed = trim_edge_digits(token)
        trimmed_collapsed = collapse_character_runs(trimmed) if trimmed else ""

        if token:
            candidates.add(token)
        if collapsed:
            candidates.add(collapsed)
        if letters_only:
            candidates.add(letters_only)
        if letters_only_collapsed:
            candidates.add(letters_only_collapsed)
        if trimmed:
            candidates.add(trimmed)
        if trimmed_collapsed:
            candidates.add(trimmed_collapsed)

    split_run = []
    for token in tokens + [""]:
        if len(token) == 1:
            split_run.append(token)
            continue

        if len(split_run) >= 3:
            for start in range(len(split_run)):
                for end in range(start + 3, len(split_run) + 1):
                    candidates.add("".join(split_run[start:end]))
        split_run = []

    for start in range(len(tokens)):
        joined = ""
        has_short_fragment = False
        for end in range(start, min(len(tokens), start + 4)):
            token = tokens[end]
            joined += token
            # Only treat single-letter tokens as intentional word splitting.
            # Joining arbitrary two-letter words (e.g. "it" + "so") creates
            # false profanity matches across normal sentences.
            has_short_fragment = has_short_fragment or len(token) == 1

            if len(joined) > 16:
                break

            if end == start or not has_short_fragment or len(joined) < 3:
                continue

            candidates.add(joined)
            candidates.add(collapse_character_runs(joined))
            letters_only_joined = NON_ALPHA_PATTERN.sub("", joined)
            if letters_only_joined:
                candidates.add(letters_only_joined)
                candidates.add(collapse_character_runs(letters_only_joined))

    return candidates


def matches_prefixed_profanity(candidate: str, term: str) -> bool:
    if len(term) < 4 or len(candidate) <= len(term):
        return False

    leading_length = len(candidate) - len(term)
    if leading_length > PREFIXED_PROFANITY_MAX_LEADING_CHARS:
        return False

    return candidate.endswith(term)


def normalize_for_spam(text: str) -> str:
    if not text:
        return ""

    normalized = normalize_ultra(text)
    normalized = URL_PATTERN.sub(" url ", normalized)
    normalized = DISCORD_ENTITY_PATTERN.sub(" ", normalized)
    normalized = PUNCTUATION_GAP_PATTERN.sub(" ", normalized)
    normalized = SPACE_PATTERN.sub(" ", normalized).strip()
    return normalized


def token_overlap_score(left_tokens: list[str], right_tokens: list[str]) -> float:
    if not left_tokens or not right_tokens:
        return 0.0

    left = set(left_tokens)
    right = set(right_tokens)
    if not left or not right:
        return 0.0

    return len(left & right) / len(left | right)


def spam_similarity(left: dict, right: dict) -> float:
    if left["normalized"] and left["normalized"] == right["normalized"]:
        return 1.0

    normalized_ratio = 0.0
    if left["normalized"] and right["normalized"]:
        normalized_ratio = SequenceMatcher(None, left["normalized"], right["normalized"]).ratio()

    compact_ratio = 0.0
    if left["compact"] and right["compact"]:
        compact_ratio = SequenceMatcher(None, left["compact"], right["compact"]).ratio()

    # Word overlap alone is too broad for ordinary conversation: two replies
    # that share common words can have a perfect token score despite differing
    # substantially in meaning and order. Keep similarity tied to the actual
    # character sequence; exact repeats are handled separately above.
    return max(normalized_ratio, compact_ratio)


def average_interval(records: list[dict]) -> float:
    if len(records) < 2:
        return 0.0

    ordered = sorted(records, key=lambda item: item["timestamp"])
    intervals = [
        ordered[index]["timestamp"] - ordered[index - 1]["timestamp"]
        for index in range(1, len(ordered))
    ]
    return sum(intervals) / len(intervals)


def build_token_shape(token: str) -> str:
    mapping: dict[str, str] = {}
    shape = []

    for char in token[:12]:
        if char not in mapping:
            mapping[char] = str(len(mapping))
        shape.append(mapping[char])

    return "".join(shape)


def token_length_bucket(length: int) -> str:
    if length <= 1:
        return "1"
    if length <= 3:
        return "3"
    if length <= 6:
        return "6"
    if length <= 10:
        return "10"
    return "11"


def token_kind(token: str) -> str:
    if token.isalpha():
        return "a"
    if token.isdigit():
        return "d"
    return "m"


def build_spam_pattern_signature(tokens: list[str]) -> str:
    if not tokens:
        return ""

    return "|".join(
        f"{token_kind(token)}{token_length_bucket(len(token))}:{build_token_shape(token)}"
        for token in tokens[:4]
        if token
    )


def is_safe_short_chat(tokens: list[str]) -> bool:
    return bool(tokens) and len(tokens) <= 3 and all(token in SHORT_CHAT_SAFE_WORDS for token in tokens)


def is_low_value_message(record: dict) -> bool:
    if record["mention_count"] or record["has_link"]:
        return False

    if record["char_count"] <= 6:
        return True

    if record["token_count"] <= 2 and record["char_count"] <= 16:
        return True

    compact = record["compact"]
    if compact and len(compact) >= 6 and len(set(compact)) <= max(2, len(compact) // 5):
        return True

    return False


def is_fragment_message(record: dict) -> bool:
    if record["mention_count"] or record["has_link"]:
        return False

    if not record["compact"]:
        return False

    return record["token_count"] <= 3 and record["char_count"] <= 18


def is_pattern_candidate(record: dict) -> bool:
    if record["mention_count"] or record["has_link"] or record["safe_short_chat"]:
        return False

    if not record["pattern_signature"]:
        return False

    return record["token_count"] <= 3 and record["char_count"] <= 18


def build_spam_violation(reason: str, records: list[dict], now: float) -> dict:
    deduped_records = []
    seen_ids = set()
    for item in sorted(records, key=lambda entry: entry["timestamp"]):
        message_id = item.get("message_id")
        if message_id in seen_ids:
            continue
        seen_ids.add(message_id)
        deduped_records.append(item)

    earliest_timestamp = min((item["timestamp"] for item in deduped_records), default=now)
    lookback = max(4, int(now - earliest_timestamp) + 2)
    return {
        "reason": reason,
        "lookback": lookback,
        "message_ids": [item["message_id"] for item in deduped_records if item.get("message_id")],
    }


def build_spam_record(message: discord.Message, timestamp: float | None = None) -> dict:
    if timestamp is None:
        timestamp = time.time()

    normalized = normalize_for_spam(message.content)
    tokens = TOKEN_PATTERN.findall(normalized)
    compact = "".join(tokens)
    return {
        "timestamp": timestamp,
        "channel_id": message.channel.id,
        "message_id": message.id,
        "normalized": normalized,
        "compact": compact,
        "tokens": tokens,
        "token_count": len(tokens),
        "char_count": len(normalized),
        "pattern_signature": build_spam_pattern_signature(tokens),
        "safe_short_chat": is_safe_short_chat(tokens),
        "mention_count": len(message.mentions) + len(message.role_mentions),
        "has_link": bool(URL_PATTERN.search(message.content or "")),
    }


def trim_spam_records(records, now: float) -> None:
    while records and now - records[0]["timestamp"] > SPAM_HISTORY_WINDOW:
        records.popleft()


def find_spam_violation(records, message: discord.Message):
    now = time.time()
    record = build_spam_record(message, timestamp=now)
    records.append(record)
    trim_spam_records(records, now)

    channel_records = [item for item in records if item["channel_id"] == record["channel_id"]]
    burst_records = [
        item for item in channel_records if now - item["timestamp"] <= SPAM_BURST_WINDOW
    ]
    sustained_records = [
        item for item in channel_records if now - item["timestamp"] <= SPAM_SUSTAINED_WINDOW
    ]

    if record["mention_count"] >= SPAM_MENTION_SINGLE_LIMIT:
        return build_spam_violation("Mention spam", [record], now)

    mention_records = [
        item
        for item in channel_records
        if item["mention_count"] > 0 and now - item["timestamp"] <= SPAM_MENTION_WINDOW
    ]
    total_mentions = sum(item["mention_count"] for item in mention_records)
    if len(mention_records) >= 3 and total_mentions >= SPAM_MENTION_WINDOW_LIMIT:
        return build_spam_violation("Mention spam", mention_records, now)

    normalized = record["normalized"]
    compact = record["compact"]

    duplicate_records = [
        item
        for item in channel_records
        if now - item["timestamp"] <= SPAM_DUPLICATE_WINDOW
        and item["normalized"]
        and item["normalized"] == normalized
    ]
    if normalized and len(duplicate_records) >= SPAM_DUPLICATE_LIMIT:
        return build_spam_violation("Repeated message spam", duplicate_records, now)

    similar_records = []
    if len(compact) >= 4:
        for item in channel_records:
            if now - item["timestamp"] > SPAM_DUPLICATE_WINDOW:
                continue

            previous_compact = item["compact"]
            if len(previous_compact) < 4:
                continue

            if abs(len(previous_compact) - len(compact)) > max(8, len(compact) // 2):
                continue

            if spam_similarity(item, record) >= 0.93:
                similar_records.append(item)

    if len(similar_records) >= SPAM_SIMILAR_LIMIT:
        return build_spam_violation("Repeated message spam", similar_records, now)

    pattern_records = []
    if is_pattern_candidate(record):
        pattern_records = [
            item
            for item in channel_records
            if now - item["timestamp"] <= SPAM_PATTERN_WINDOW
            and item["pattern_signature"] == record["pattern_signature"]
            and is_pattern_candidate(item)
        ]
        if (
            len(pattern_records) >= SPAM_PATTERN_LIMIT
            and average_interval(pattern_records) <= 1.1
        ):
            return build_spam_violation("Pattern spam", pattern_records, now)

    low_value_burst = [item for item in burst_records if is_low_value_message(item)]
    non_conversational_low_value = [
        item for item in low_value_burst if not item["safe_short_chat"]
    ]
    fragment_records = [item for item in burst_records if is_fragment_message(item)]
    fragment_length = sum(item["char_count"] for item in fragment_records)
    fragment_speed = average_interval(fragment_records)
    fragment_chain_detected = (
        len(fragment_records) >= 6 and fragment_length >= 24 and fragment_speed <= 1.2
    )
    fast_records = [
        item for item in channel_records if now - item["timestamp"] <= SPAM_FAST_MESSAGE_WINDOW
    ]
    fast_interval = average_interval(fast_records)

    if (
        len(non_conversational_low_value) >= SPAM_LOW_VALUE_BURST_LIMIT
        and average_interval(non_conversational_low_value) <= 1.0
    ):
        return build_spam_violation("Low-value message flood", non_conversational_low_value, now)

    if (
        len(fast_records) >= SPAM_FAST_MESSAGE_LIMIT
        and fast_interval > 0
        and fast_interval <= SPAM_FAST_MESSAGE_INTERVAL
    ):
        return build_spam_violation("Rapid message spam", fast_records, now)

    if len(burst_records) >= SPAM_BURST_LIMIT + 2:
        return build_spam_violation("Message burst spam", burst_records, now)

    score = 0
    matched_records = []

    if len(burst_records) >= SPAM_BURST_LIMIT:
        score += 2
        matched_records.extend(burst_records)

    if len(sustained_records) >= SPAM_SUSTAINED_LIMIT:
        score += 1
        matched_records.extend(sustained_records)

    if len(low_value_burst) >= 4 and len(burst_records) >= max(5, SPAM_BURST_LIMIT - 1):
        score += 2
        matched_records.extend(low_value_burst)

    if fragment_chain_detected:
        score += 2
        matched_records.extend(fragment_records)

    if 3 <= len(pattern_records) < SPAM_PATTERN_LIMIT:
        score += 1
        matched_records.extend(pattern_records)

    if 2 <= len(similar_records) < SPAM_SIMILAR_LIMIT:
        score += 1
        matched_records.extend(similar_records)

    if score >= 4:
        if fragment_chain_detected:
            reason = "Fragmented message spam"
        elif len(non_conversational_low_value) >= 4:
            reason = "Low-value message flood"
        elif len(pattern_records) >= 3:
            reason = "Pattern spam"
        elif len(sustained_records) >= SPAM_SUSTAINED_LIMIT:
            reason = "Rapid message spam"
        else:
            reason = "Message burst spam"
        return build_spam_violation(reason, matched_records, now)

    return None


async def delete_recent_user_messages(
    channel,
    user_id: int,
    *,
    lookback_seconds: int,
    message_ids: list[int] | None = None,
    history_limit: int = SPAM_DELETE_HISTORY_LIMIT,
) -> int:
    cutoff = discord.utils.utcnow() - timedelta(seconds=lookback_seconds)
    deleted = 0
    target_ids = set(message_ids or [])

    async for recent_message in channel.history(limit=history_limit):
        if recent_message.author.id != user_id:
            continue
        if target_ids and recent_message.id not in target_ids:
            continue
        if not target_ids and recent_message.created_at < cutoff:
            continue

        try:
            await recent_message.delete()
            deleted += 1
        except Exception:
            pass

    return deleted


def detect_profanity_ultra(text: str):
    normalized = sanitize_text_for_profanity(text)
    token_candidates = build_token_candidates(normalized)
    # Prefix matching is intended for a single obfuscated token (for example,
    # "abcnigger"). Never apply it to tokens joined across ordinary words.
    prefixed_candidates = set()
    for token in TOKEN_PATTERN.findall(normalized):
        prefixed_candidates.add(token)
        prefixed_candidates.add(collapse_character_runs(token))
        letters_only = NON_ALPHA_PATTERN.sub("", token)
        if letters_only:
            prefixed_candidates.add(letters_only)
            prefixed_candidates.add(collapse_character_runs(letters_only))

    for rule in SEVERE_RULES:
        if (
            rule["pattern"].search(normalized)
            or rule["term"] in token_candidates
            or any(matches_prefixed_profanity(candidate, rule["term"]) for candidate in prefixed_candidates)
        ):
            return "severe"

    for rule in ALLOWED_RULES:
        if (
            rule["pattern"].search(normalized)
            or rule["term"] in token_candidates
            or any(matches_prefixed_profanity(candidate, rule["term"]) for candidate in prefixed_candidates)
        ):
            return "mild"

    return None


MEDIA_IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg", ".webp", ".bmp"}
MEDIA_ANIMATED_EXTENSIONS = {".gif"}
MEDIA_VIDEO_EXTENSIONS = {".mp4", ".mov", ".avi", ".webm", ".mkv", ".m4v", ".mpeg", ".mpg"}
MEDIA_AUDIO_EXTENSIONS = {".mp3", ".wav", ".ogg", ".oga", ".flac", ".aac", ".m4a", ".opus", ".wma"}
MEDIA_TRAILING_PUNCTUATION = ".,!?;:)]}>\"'"


def is_command_available(command: str) -> bool:
    return shutil.which(command) is not None


def clean_media_url(url: str) -> str:
    cleaned = (url or "").strip().rstrip(MEDIA_TRAILING_PUNCTUATION)
    if cleaned.startswith("www."):
        return f"https://{cleaned}"
    return cleaned


def infer_media_kind(*, url: str = "", filename: str = "", content_type: str = "") -> str | None:
    lowered_type = (content_type or "").split(";", 1)[0].strip().lower()
    parsed_path = urlparse(url or filename).path
    suffix = Path(parsed_path).suffix.lower()

    if lowered_type.startswith("audio/"):
        return "audio"

    if lowered_type.startswith("video/"):
        return "video"

    if lowered_type == "image/gif" or suffix in MEDIA_ANIMATED_EXTENSIONS:
        return "animated"

    if lowered_type.startswith("image/") or suffix in MEDIA_IMAGE_EXTENSIONS:
        return "image"

    if suffix in MEDIA_VIDEO_EXTENSIONS:
        return "video"

    if suffix in MEDIA_AUDIO_EXTENSIONS:
        return "audio"

    return None


def build_message_media_context_text(message: discord.Message) -> str:
    parts = [message.content or ""]
    for embed in message.embeds:
        if embed.title:
            parts.append(embed.title)
        if embed.description:
            parts.append(embed.description)
        if embed.url:
            parts.append(embed.url)
    return " ".join(part for part in parts if part)


def collect_message_media_sources(message: discord.Message) -> list[dict]:
    sources = []
    seen = set()

    def add_source(
        *,
        kind: str | None,
        url: str = "",
        name: str = "",
        attachment=None,
        size: int | None = None,
        content_type: str = "",
        origin: str = "",
    ) -> None:
        cleaned_url = clean_media_url(url)
        if not kind or not cleaned_url:
            return

        key = (kind, cleaned_url)
        if key in seen:
            return

        seen.add(key)
        sources.append(
            {
                "kind": kind,
                "url": cleaned_url,
                "name": name or Path(urlparse(cleaned_url).path).name or origin or "media",
                "attachment": attachment,
                "size": size,
                "content_type": content_type,
                "origin": origin,
            }
        )

    for attachment in message.attachments:
        kind = infer_media_kind(
            url=attachment.url,
            filename=attachment.filename,
            content_type=attachment.content_type or "",
        )
        add_source(
            kind=kind,
            url=attachment.url,
            name=attachment.filename,
            attachment=attachment,
            size=getattr(attachment, "size", None),
            content_type=attachment.content_type or "",
            origin="attachment",
        )

    for embed_index, embed in enumerate(message.embeds, start=1):
        candidates = []
        if embed.video and embed.video.url:
            candidates.append(("video", embed.video.url, "embed-video"))
        if embed.image and embed.image.url:
            candidates.append((None, embed.image.url, "embed-image"))
        if embed.thumbnail and embed.thumbnail.url:
            candidates.append((None, embed.thumbnail.url, "embed-thumbnail"))
        embed_audio = getattr(embed, "audio", None)
        if embed_audio and getattr(embed_audio, "url", None):
            candidates.append(("audio", embed_audio.url, "embed-audio"))
        if embed.url:
            candidates.append((None, embed.url, "embed-url"))

        for forced_kind, candidate_url, origin in candidates:
            cleaned_url = clean_media_url(candidate_url)
            kind = forced_kind or infer_media_kind(url=cleaned_url)
            add_source(
                kind=kind,
                url=cleaned_url,
                name=f"embed-{embed_index}",
                origin=origin,
            )

    for match in URL_PATTERN.finditer(message.content or ""):
        candidate_url = clean_media_url(match.group(0))
        kind = infer_media_kind(url=candidate_url)
        add_source(kind=kind, url=candidate_url, name="content-link", origin="content")

    return sources


async def read_media_source_bytes(source: dict, session: aiohttp.ClientSession) -> bytes | None:
    attachment = source.get("attachment")
    max_bytes = MEDIA_TEXT_SCAN_MAX_BYTES

    if attachment is not None:
        attachment_size = source.get("size") or getattr(attachment, "size", None) or 0
        if attachment_size and attachment_size > max_bytes:
            return None

        try:
            data = await attachment.read()
        except Exception:
            return None

        return data if len(data) <= max_bytes else None

    url = source.get("url")
    if not url:
        return None

    try:
        async with session.get(url) as response:
            if response.status != 200:
                return None

            content_length = response.headers.get("Content-Length")
            if content_length:
                try:
                    if int(content_length) > max_bytes:
                        return None
                except ValueError:
                    pass

            payload = bytearray()
            async for chunk in response.content.iter_chunked(64 * 1024):
                payload.extend(chunk)
                if len(payload) > max_bytes:
                    return None

            return bytes(payload)
    except Exception:
        return None


def normalize_extracted_media_text(text: str) -> str:
    return SPACE_PATTERN.sub(" ", text or "").strip()


def preprocess_image_for_ocr(image: Image.Image) -> Image.Image:
    image = ImageOps.exif_transpose(image)
    if image.mode not in ("RGB", "L"):
        image = image.convert("RGB")

    width, height = image.size
    longest_side = max(width, height, 1)
    if longest_side < MEDIA_TEXT_SCAN_MIN_DIMENSION:
        scale = MEDIA_TEXT_SCAN_MIN_DIMENSION / longest_side
        image = image.resize(
            (max(1, int(width * scale)), max(1, int(height * scale))),
            Image.Resampling.LANCZOS,
        )

    grayscale = ImageOps.grayscale(image)
    grayscale = ImageOps.autocontrast(grayscale)
    grayscale = ImageEnhance.Contrast(grayscale).enhance(2.0)
    grayscale = grayscale.filter(ImageFilter.MedianFilter(size=3))
    return grayscale.point(lambda pixel: 255 if pixel > 160 else 0).convert("L")


def sample_image_frames(image: Image.Image) -> list[Image.Image]:
    total_frames = max(1, getattr(image, "n_frames", 1))
    step = max(1, math.ceil(total_frames / MEDIA_TEXT_SCAN_MAX_FRAMES))
    frames = []

    for index, frame in enumerate(ImageSequence.Iterator(image)):
        if index % step != 0:
            continue

        frames.append(frame.copy())
        if len(frames) >= MEDIA_TEXT_SCAN_MAX_FRAMES:
            break

    return frames or [image.copy()]


def run_tesseract(image: Image.Image, temp_dir: Path, stem: str) -> str:
    if not is_command_available("tesseract"):
        return ""

    image_path = temp_dir / f"{stem}.png"
    image.save(image_path, format="PNG")

    try:
        completed = subprocess.run(
            ["tesseract", str(image_path), "stdout", "-l", "eng", "--psm", "6"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="ignore",
            timeout=MEDIA_TEXT_SCAN_COMMAND_TIMEOUT,
            check=False,
        )
    except Exception:
        return ""

    if completed.returncode != 0:
        return ""

    return normalize_extracted_media_text(completed.stdout)


def extract_text_from_image_bytes(media_bytes: bytes, *, stem: str) -> str:
    try:
        with Image.open(io.BytesIO(media_bytes)) as image:
            frames = sample_image_frames(image)
    except (UnidentifiedImageError, OSError, ValueError):
        return ""

    snippets = []
    seen = set()

    with tempfile.TemporaryDirectory(prefix="media-ocr-") as temp_dir_name:
        temp_dir = Path(temp_dir_name)
        for index, frame in enumerate(frames):
            text = run_tesseract(preprocess_image_for_ocr(frame), temp_dir, f"{stem}-{index}")
            if not text or text in seen:
                continue
            seen.add(text)
            snippets.append(text)

    return " ".join(snippets)


def extract_text_from_video_bytes(media_bytes: bytes, *, stem: str, suffix: str) -> str:
    if not is_command_available("ffmpeg"):
        return ""

    with tempfile.TemporaryDirectory(prefix="media-video-") as temp_dir_name:
        temp_dir = Path(temp_dir_name)
        input_path = temp_dir / f"input{suffix or '.mp4'}"
        input_path.write_bytes(media_bytes)
        output_pattern = temp_dir / "frame-%03d.png"

        try:
            completed = subprocess.run(
                [
                    "ffmpeg",
                    "-hide_banner",
                    "-loglevel",
                    "error",
                    "-i",
                    str(input_path),
                    "-vf",
                    rf"fps=1/{MEDIA_TEXT_SCAN_FRAME_INTERVAL_SECONDS},scale=min({MEDIA_TEXT_SCAN_MIN_DIMENSION}\,iw):-2",
                    "-frames:v",
                    str(MEDIA_TEXT_SCAN_MAX_FRAMES),
                    str(output_pattern),
                ],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="ignore",
                timeout=MEDIA_TEXT_SCAN_COMMAND_TIMEOUT,
                check=False,
            )
        except Exception:
            return ""

        if completed.returncode != 0:
            return ""

        snippets = []
        seen = set()
        for index, frame_path in enumerate(sorted(temp_dir.glob("frame-*.png"))):
            try:
                with Image.open(frame_path) as frame:
                    text = run_tesseract(
                        preprocess_image_for_ocr(frame),
                        temp_dir,
                        f"{stem}-{index}",
                    )
            except (UnidentifiedImageError, OSError, ValueError):
                text = ""

            if not text or text in seen:
                continue

            seen.add(text)
            snippets.append(text)

    return " ".join(snippets)


def extract_text_from_media_bytes(media_bytes: bytes, source: dict) -> str:
    stem = Path(source.get("name") or "media").stem or "media"
    suffix = Path(urlparse(source.get("url") or source.get("name") or "").path).suffix.lower()

    if source.get("kind") == "audio":
        return ""

    if source.get("kind") == "video":
        return extract_text_from_video_bytes(media_bytes, stem=stem, suffix=suffix)

    return extract_text_from_image_bytes(media_bytes, stem=stem)


async def extract_message_media_text(message: discord.Message, media_sources: list[dict] | None = None) -> str:
    if not is_command_available("tesseract"):
        return ""

    sources = (media_sources or collect_message_media_sources(message))[:MEDIA_TEXT_SCAN_MAX_SOURCES]
    if not sources:
        return ""

    timeout = aiohttp.ClientTimeout(total=MEDIA_TEXT_SCAN_DOWNLOAD_TIMEOUT)
    snippets = []
    seen = set()

    async with aiohttp.ClientSession(timeout=timeout) as session:
        for source in sources:
            media_bytes = await read_media_source_bytes(source, session)
            if not media_bytes:
                continue

            text = await asyncio.to_thread(extract_text_from_media_bytes, media_bytes, source)
            if not text or text in seen:
                continue

            seen.add(text)
            snippets.append(text)

    return " ".join(snippets)


async def detect_message_media_profanity(
    message: discord.Message,
    media_sources: list[dict] | None = None,
) -> str | None:
    context_text = build_message_media_context_text(message)
    if detect_profanity_ultra(context_text):
        return "Profanity (Media)"

    sources = media_sources or collect_message_media_sources(message)
    if not sources:
        return None

    extracted_text = await extract_message_media_text(message, media_sources=sources)
    if extracted_text and detect_profanity_ultra(extracted_text):
        return "Profanity (Media Text)"

    return None






















async def handle_media_message(message: discord.Message) -> None:
    member = message.author
    guild = message.guild
    now = time.time()

    if member.bot or guild is None:
        return

    block_role = guild.get_role(MEDIA_BLOCK_ROLE)
    author_roles = role_ids(member)
    content_lower = (message.content or "").lower()
    media_sources = collect_message_media_sources(message)
    has_media_link = bool(media_sources)
    is_gif_site = any(domain in content_lower for domain in ("tenor.com", "giphy.com", "klipy.com", "kilpy.com"))
    attachments = message.attachments
    embeds = message.embeds

    if block_role and block_role in member.roles and (attachments or has_media_link or is_gif_site):
        await message.delete()
        await add_warn(
            guild,
            member,
            moderator=guild.me,
            reason="No Media Permission",
            channel=message.channel,
            message_text=build_message_media_context_text(message),
        )
        await try_dm(member, f"You are not allowed to send media in **{guild.name}**.")
        return

    timestamps = user_media_times[member.id]
    for attachment in attachments if is_automod_enabled() else ():
        timestamps.append(now)
        while timestamps and now - timestamps[0] > MEDIA_SPAM_WINDOW:
            timestamps.popleft()

        if len(timestamps) > MEDIA_SPAM_LIMIT:
            await message.delete()
            await add_warn(
                guild,
                member,
                moderator=guild.me,
                reason="Media Spam",
                channel=message.channel,
                message_text=build_message_media_context_text(message),
            )
            return

    if not is_automod_enabled() or author_roles & AUTOMOD_BYPASS_ROLES:
        return

    has_media_context = bool(attachments) or bool(embeds) or bool(media_sources)
    if not has_media_context:
        return

    profanity_reason = await detect_message_media_profanity(message, media_sources=media_sources)
    if profanity_reason:
        await message.delete()
        await add_warn(
            guild,
            member,
            moderator=guild.me,
            reason=profanity_reason,
            channel=message.channel,
            message_text=build_message_media_context_text(message),
        )
    return

    for embed in embeds:
        urls_to_check = []

        if embed.video and embed.video.url:
            urls_to_check.append(embed.video.url)
        if embed.image and embed.image.url:
            urls_to_check.append(embed.image.url)
        if embed.thumbnail and embed.thumbnail.url:
            urls_to_check.append(embed.thumbnail.url)
        if embed.url and embed.url.endswith((".gif", ".mp4", ".png", ".jpg", ".jpeg", ".webp")):
            urls_to_check.append(embed.url)

        for url in urls_to_check:
            if not await check_nsfw_media(url):
                continue

            await message.delete()
            await add_warn(
                guild,
                member,
                moderator=guild.me,
                reason="NSFW Media",
                channel=message.channel,
                message_text=build_message_media_context_text(message),
            )

            if block_role and block_role not in member.roles:
                await member.add_roles(block_role, reason="NSFW GIF")

            await try_dm(member, "An unsafe media post was detected. Your media access has been restricted.")
            return

    timestamps = user_media_times[member.id]
    for attachment in attachments:
        timestamps.append(now)
        while timestamps and now - timestamps[0] > MEDIA_SPAM_WINDOW:
            timestamps.popleft()

        if len(timestamps) > MEDIA_SPAM_LIMIT:
            await message.delete()
            await add_warn(
                guild,
                member,
                moderator=guild.me,
                reason="Media Spam",
                channel=message.channel,
                message_text=build_message_media_context_text(message),
            )
            return

        if await check_nsfw_media(attachment.url):
            await message.delete()
            await add_warn(
                guild,
                member,
                moderator=guild.me,
                reason="NSFW Media",
                channel=message.channel,
                message_text=build_message_media_context_text(message),
            )

            if block_role and block_role not in member.roles:
                await member.add_roles(block_role, reason="NSFW content")

            await try_dm(member, "An unsafe media post was detected. Your media access has been restricted.")
            return

    if not is_automod_enabled() or author_roles & AUTOMOD_BYPASS_ROLES:
        return

    has_media_context = bool(attachments) or bool(embeds) or bool(media_sources)
    if not has_media_context:
        return

    profanity_reason = await detect_message_media_profanity(message, media_sources=media_sources)
    if profanity_reason:
        await message.delete()
        await add_warn(
            guild,
            member,
            moderator=guild.me,
            reason=profanity_reason,
            channel=message.channel,
            message_text=build_message_media_context_text(message),
        )


def ordinal(number: int) -> str:
    if 11 <= (number % 100) <= 13:
        return f"{number}th"

    suffix_map = {1: "st", 2: "nd", 3: "rd"}
    return f"{number}{suffix_map.get(number % 10, 'th')}"


def is_allowed_link(content: str) -> bool:
    lowered = content.lower()
    return any(domain in lowered for domain in ALLOWED_DOMAINS)


def parse_duration(duration: str):
    match = re.fullmatch(r"(\d+)([smhdw])", duration.lower())
    if not match:
        return None

    value, unit = match.groups()
    amount = int(value)
    return {
        "s": timedelta(seconds=amount),
        "m": timedelta(minutes=amount),
        "h": timedelta(hours=amount),
        "d": timedelta(days=amount),
        "w": timedelta(weeks=amount),
    }[unit]


async def try_dm(user, message: str) -> None:
    try:
        await user.send(embed=build_notice_embed(message, level="info", title="Server Notice"))
    except discord.Forbidden:
        pass


TRACKED_MODERATION_ACTIONS = {"Mute", "Unmute", "Kick", "Ban", "Unban"}
RECENT_MODERATION_LOG_WINDOW_SECONDS = 20
MAX_LOG_FIELD_VALUE_LENGTH = 1000
recent_moderation_logs: dict[tuple[int, str, int | None], datetime] = {}


async def resolve_guild_channel(guild, channel_id: int):
    from .app import bot

    channel = bot.get_channel(channel_id)
    if channel is not None and hasattr(channel, "send"):
        return channel

    channel = guild.get_channel(channel_id)
    if channel is not None and hasattr(channel, "send"):
        return channel

    try:
        fetched_channel = await guild.fetch_channel(channel_id)
    except (discord.NotFound, discord.Forbidden, discord.HTTPException, AttributeError):
        return None

    if hasattr(fetched_channel, "send"):
        return fetched_channel

    return None


async def send_moderation_log_embed(guild, embed: discord.Embed) -> bool:
    channel = await resolve_guild_channel(guild, MOD_LOG_CHANNEL_ID)
    if channel is None:
        return False

    try:
        await channel.send(embed=embed)
    except (discord.Forbidden, discord.HTTPException):
        return False

    return True


def format_log_channel(channel) -> str:
    if channel is None:
        return "Unknown"

    mention = getattr(channel, "mention", None)
    if mention:
        return mention

    name = getattr(channel, "name", None)
    if name:
        return f"#{name}"

    return str(channel)


def trim_log_value(value: str | None, limit: int = MAX_LOG_FIELD_VALUE_LENGTH) -> str:
    if not value:
        return "N/A"

    if len(value) <= limit:
        return value

    return f"{value[: limit - 3]}..."


def format_log_actor(actor) -> str:
    if actor is None:
        return "Unknown"

    actor_id = getattr(actor, "id", "Unknown")
    mention = getattr(actor, "mention", None)
    if mention:
        return f"{mention} (`{actor_id}`)"

    display_name = getattr(actor, "display_name", None)
    if display_name:
        return f"{display_name} (`{actor_id}`)"

    return f"{actor} (`{actor_id}`)"


async def log_moderation_command_use(
    guild,
    moderator,
    command_name: str,
    *,
    target=None,
    details: str | None = None,
) -> bool:
    moderator = moderator or guild.me or guild.owner
    if moderator is None:
        return False

    embed = build_embed(
        f"Moderation Command | !{command_name}",
        "A moderation utility command was used.",
        level="info",
        actor=moderator,
        target=target,
        fields=[
            ("Command", f"`!{command_name}`", False),
            ("Moderator", format_log_actor(moderator), False),
        ],
    )

    if target is not None:
        embed.add_field(name="Target", value=format_log_actor(target), inline=False)

    if details:
        embed.add_field(name="Details", value=trim_log_value(details), inline=False)

    return await send_moderation_log_embed(guild, embed)
    moderator = moderator or guild.me or guild.owner
    if moderator is None:
        return False

    embed = discord.Embed(
        title="🧰 Moderation Command Used",
        color=discord.Color.blurple(),
        timestamp=discord.utils.utcnow(),
    )
    embed.add_field(name="Command", value=command_name, inline=False)
    moderator_avatar = getattr(getattr(moderator, "display_avatar", None), "url", None)
    if moderator_avatar:
        embed.set_author(name=getattr(moderator, "display_name", str(moderator)), icon_url=moderator_avatar)
    else:
        embed.set_author(name=getattr(moderator, "display_name", str(moderator)))

    target_avatar = getattr(getattr(target, "display_avatar", None), "url", None)
    if target_avatar:
        embed.set_thumbnail(url=target_avatar)

    embed.add_field(name="Moderator", value=format_log_actor(moderator), inline=False)

    if target is not None:
        embed.add_field(name="Target", value=format_log_actor(target), inline=False)

    if details:
        embed.add_field(name="Details", value=trim_log_value(details), inline=False)

    return await send_moderation_log_embed(guild, embed)


async def log_automod_enforcement(
    guild,
    member,
    action: str,
    reason: str,
    *,
    channel=None,
    message_text: str | None = None,
    details: str | None = None,
) -> bool:
    embed = build_embed(
        f"AutoMod | {action}",
        "An automatic moderation rule was enforced.",
        level="error",
        actor=getattr(guild, "me", None) or getattr(guild, "owner", None),
        target=member,
        fields=[
            ("User", format_log_actor(member), False),
            ("Reason", trim_log_value(reason), False),
        ],
    )

    if channel is not None:
        embed.add_field(name="Channel", value=format_log_channel(channel), inline=False)

    if details:
        embed.add_field(name="Details", value=trim_log_value(details), inline=False)

    if message_text:
        embed.add_field(name="Message", value=trim_log_value(message_text), inline=False)

    return await send_moderation_log_embed(guild, embed)
    embed = discord.Embed(
        title=f"🤖 AutoMod {action}",
        color=discord.Color.red(),
        timestamp=discord.utils.utcnow(),
    )
    embed.add_field(name="User", value=f"{member} (`{member.id}`)", inline=False)
    embed.add_field(name="Reason", value=trim_log_value(reason), inline=False)

    if channel is not None:
        embed.add_field(name="Channel", value=format_log_channel(channel), inline=False)

    if details:
        embed.add_field(name="Details", value=trim_log_value(details), inline=False)

    if message_text:
        embed.add_field(name="Message", value=trim_log_value(message_text), inline=False)

    return await send_moderation_log_embed(guild, embed)


def prune_recent_moderation_logs(now: datetime | None = None) -> None:
    now = now or discord.utils.utcnow()
    expired_keys = [
        key
        for key, timestamp in recent_moderation_logs.items()
        if (now - timestamp).total_seconds() > RECENT_MODERATION_LOG_WINDOW_SECONDS
    ]
    for key in expired_keys:
        recent_moderation_logs.pop(key, None)


def remember_recent_moderation_log(guild_id: int, title: str, target_id: int | None) -> None:
    prune_recent_moderation_logs()
    recent_moderation_logs[(guild_id, title, target_id)] = discord.utils.utcnow()


def was_recent_moderation_log(guild_id: int, title: str, target_id: int | None) -> bool:
    prune_recent_moderation_logs()
    timestamp = recent_moderation_logs.get((guild_id, title, target_id))
    if timestamp is None:
        return False

    return (discord.utils.utcnow() - timestamp).total_seconds() <= RECENT_MODERATION_LOG_WINDOW_SECONDS


async def log_action(
    guild,
    title,
    moderator,
    target=None,
    duration=None,
    reason="No Reason",
    *,
    channel=None,
    details: str | None = None,
    message_text: str | None = None,
) -> None:
    moderator = moderator or guild.me or guild.owner
    if moderator is None:
        return

    embed = discord.Embed(
        title=f"🛡️ {title}",
        color=discord.Color.orange(),
        timestamp=discord.utils.utcnow(),
    )
    embed.add_field(name="Moderator", value=format_log_actor(moderator), inline=False)

    if target:
        embed.add_field(name="Target", value=format_log_actor(target), inline=False)

    if duration:
        embed.add_field(name="Duration", value=trim_log_value(str(duration)), inline=False)

    embed.add_field(name="Reason", value=trim_log_value(str(reason)), inline=False)

    if channel is not None:
        embed.add_field(name="Channel", value=format_log_channel(channel), inline=False)

    if details:
        embed.add_field(name="Details", value=trim_log_value(details), inline=False)

    if message_text:
        embed.add_field(name="Message", value=trim_log_value(message_text), inline=False)

    delivered = await send_moderation_log_embed(guild, embed)

    if delivered and title in TRACKED_MODERATION_ACTIONS:
        remember_recent_moderation_log(guild.id, title, target.id if target else None)


async def add_warn(guild, member, moderator, reason, *, channel=None, message_text: str | None = None):
    moderator = moderator or guild.me or guild.owner
    if moderator is None:
        return "warned"

    warns = load_warns()
    user_id = str(member.id)
    now = int(time.time())

    user = warns.setdefault(
        user_id,
        {
            "count": 0,
            "last_warn_time": now,
            "history": [],
        },
    )

    if now - user["last_warn_time"] >= WARN_RESET_TIME:
        user["count"] = 0
        user["history"] = []

    user["count"] += 1
    user["last_warn_time"] = now
    user["history"].append(
        {
            "moderator": moderator.id,
            "reason": reason,
            "time": now,
        }
    )

    await try_dm(
        member,
        f"Warning in **{guild.name}**\nReason: {reason}\nWarnings today: {user['count']}/{MAX_WARNINGS}",
    )
    await log_action(
        guild,
        "Warn",
        moderator,
        member,
        reason=reason,
        channel=channel,
        details=f"Warning {user['count']}/{MAX_WARNINGS} in the current warning window.",
        message_text=message_text,
    )

    if user["count"] >= MAX_WARNS:
        try:
            until = discord.utils.utcnow() + timedelta(seconds=MUTE_DURATION)
            await member.timeout(until, reason="Reached 10 warnings")
        except Exception:
            pass

        warns[user_id] = {
            "count": 0,
            "last_warn_time": now,
            "history": [],
        }
        save_warns(warns)

        await try_dm(member, f"You have been timed out for **1 day** after reaching {MAX_WARNINGS} warnings.")
        await log_action(
            guild,
            "Mute",
            guild.me,
            member,
            "1 day",
            reason=f"Reached {MAX_WARNINGS} warnings",
            channel=channel,
            details="Auto mute triggered after hitting the warning threshold.",
        )
        return "muted"

    save_warns(warns)
    return "warned"


def extract_embed_data(message) -> list[str]:
    embed_data = []

    for embed in message.embeds:
        parts = []
        if embed.title:
            parts.append(f"**Title:** {embed.title}")
        if embed.description:
            parts.append(f"**Desc:** {embed.description[:300]}")
        if embed.url:
            parts.append(f"**URL:** {embed.url}")

        if parts:
            embed_data.append("\n".join(parts))

    return embed_data


def extract_attachments(message) -> list[str]:
    return [attachment.url for attachment in message.attachments]


def has_admin_role(member) -> bool:
    return bool(role_ids(member) & ADMIN_GIVER_ROLES)
