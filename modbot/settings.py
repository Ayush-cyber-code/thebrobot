import logging
import os
import re
from datetime import timedelta
from pathlib import Path

import discord

BASE_DIR = Path(__file__).resolve().parent
COMMAND_PREFIX = ("!", "?", "$")
TOKEN = os.getenv("DISCORD_BOT_TOKEN", "")
SIGHTENGINE_USER = os.getenv("SIGHTENGINE_USER", "")
SIGHTENGINE_SECRET = os.getenv("SIGHTENGINE_SECRET", "")


def validate_settings() -> None:
    if not TOKEN:
        raise RuntimeError("Set the DISCORD_BOT_TOKEN environment variable before starting the bot.")


handler = logging.FileHandler(
    filename=BASE_DIR / "discord.log",
    encoding="utf-8",
    mode="w",
)

intents = discord.Intents.default()
intents.members = True
intents.message_content = True

SPAM_HISTORY_WINDOW = 20
SPAM_BURST_LIMIT = 7
SPAM_BURST_WINDOW = 4
SPAM_SUSTAINED_LIMIT = 12
SPAM_SUSTAINED_WINDOW = 12
SPAM_DUPLICATE_LIMIT = 3
SPAM_DUPLICATE_WINDOW = 18
SPAM_SIMILAR_LIMIT = 4
SPAM_PATTERN_LIMIT = 5
SPAM_PATTERN_WINDOW = 8
SPAM_LOW_VALUE_BURST_LIMIT = 5
SPAM_FAST_MESSAGE_LIMIT = 8
SPAM_FAST_MESSAGE_WINDOW = 8
SPAM_FAST_MESSAGE_INTERVAL = 0.85
SPAM_MENTION_SINGLE_LIMIT = 6
SPAM_MENTION_WINDOW = 12
SPAM_MENTION_WINDOW_LIMIT = 10
SPAM_DELETE_LOOKBACK = 20
SPAM_DELETE_HISTORY_LIMIT = 25
MEDIA_SPAM_WINDOW = 1
MEDIA_SPAM_LIMIT = 5
MEDIA_TEXT_SCAN_MAX_BYTES = 25 * 1024 * 1024
MEDIA_TEXT_SCAN_MAX_SOURCES = 4
MEDIA_TEXT_SCAN_MAX_FRAMES = 6
MEDIA_TEXT_SCAN_FRAME_INTERVAL_SECONDS = 2
MEDIA_TEXT_SCAN_COMMAND_TIMEOUT = 20
MEDIA_TEXT_SCAN_DOWNLOAD_TIMEOUT = 20
MEDIA_TEXT_SCAN_MIN_DIMENSION = 1200

WELCOME_CHANNEL_ID = 1469458549221625856
MSG_LOG_CHANNEL_ID = 1536972729994059836
MOD_LOG_CHANNEL_ID = 1477024997678645389
INVITE_TRACK_LOG_CHANNEL_ID = 1570501778456317952
COUNTING_GAME_CHANNEL_ID = 1570501963668529229
TICKETS_CATEGORY_ID = 1570501020386201681  # Replace with the category ID for ticket channels.
TICKET_TRANSCRIPTS_CHANNEL_ID = 1536978487561429033  # Channel where transcript files and ticket summary embeds are posted.
EXCHANGER_ROLE_ID = 1569619513459220550  # Replace with the exchanger team role ID.
SALES_TEAM_ROLE_ID = 1567959140502868098  # Replace with the buy/sell team role ID.
SALES_PING_ROLE_ID = 1581350502174687374
CUSTOMER_ROLE_ID = 1537454783269703891
TICKET_STATE_FILE = BASE_DIR / "tickets.json"
MM_FORM_STATE_FILE = BASE_DIR / "mm_forms.json"

ADMIN_GIVER_ROLES = {1469373886805053460, 1477005909812318322, 1536834479526776863}
AUTOMOD_BYPASS_ROLES = set(ADMIN_GIVER_ROLES)

UNVERIFIED_ROLE_ID = 1570496819698602054
VERIFIED_ROLE_ID = 1570496785032675338
AUTO_ROLES = [1469396623313469685, UNVERIFIED_ROLE_ID]
BOT_OWNER_ID = 1382988908568117281
MMFORM_COMMAND_ROLE_ID = 1469379431951761561
MIDDLEMAN_TEAM_ROLE_ID = 1469379431951761561
LOCKDOWN_COMMAND_ROLE_IDS = set(ADMIN_GIVER_ROLES)
MODERATOR_ROLE_ID = 1536964783171960864
MODERATOR_ROLES = {MODERATOR_ROLE_ID}
SPECIAL_ROLE_ID = 1570535754503815189
ALL_MOD_ROLES = ADMIN_GIVER_ROLES

KICK_ROLES = ADMIN_GIVER_ROLES
BAN_ROLES = ADMIN_GIVER_ROLES

MEDIA_BLOCK_ROLE = 1570500680798441636

ALLOWED_BOTS = {
    1563815749443788831,
    616754792965865495,
    845153824742440991,
    1281308669299920907,
    720351927581278219,
    530082442967646230,
    1481306849218265180,
    1325579039888511056,
    557628352828014614,
    155149108183695360
}

MAX_MODERATOR_MUTE = timedelta(days=7)
MAX_WARNINGS = 10
MAX_WARNS = 10
MUTE_DURATION = 60 * 60 * 24
WARN_RESET_TIME = 60 * 60 * 24

WARN_FILE = BASE_DIR / "warns.json"
ROLE_FILE = BASE_DIR / "saved_roles.json"
LOCKDOWN_DATA_FILE = BASE_DIR / "lockdown_data.json"
AUTOMOD_STATE_FILE = BASE_DIR / "automod_state.json"
INVITE_CACHE_FILE = BASE_DIR / "invite_cache.json"
INVITE_HISTORY_FILE = BASE_DIR / "invite_history.json"
COUNTING_STATE_FILE = BASE_DIR / "counting_state.json"

LINK_REGEX = re.compile(
    r"(https?://)?(www\.)?(discord\.gg/[A-Za-z0-9]+|discord\.com/invite/[A-Za-z0-9]+|discord(app)?\.com/channels/\d+/\d+(/\d+)?)",
    re.IGNORECASE,
)

ALLOWED_DOMAINS = (
    "cdn.discordapp.com",
    "media.discordapp.net",
    "tenor.com",
    "giphy.com",
    "klipy.com",
    "kilpy.com",
)

ZERO_WIDTH_PATTERN = re.compile(r"[\u200B-\u200F\uFEFF]")

LEET_MAP = {
    "l": "i", "$": "g", "@": "a", "1": "i", "!": "i",
    "3": "e", "0": "o", "7": "t", "5": "s", "v": "u",
    "k": "c", "x": "c", "z": "s", "q": "g", "8": "b",
    "4": "a", "6": "g", "9": "g", "|": "i", "(": "c",
    "[": "c", "{": "c", "£": "l", "¥": "y"
}

CYRILLIC_MAP = {
    "а": "a", "е": "e", "о": "o", "р": "p",
    "с": "c", "у": "y", "х": "x", "і": "i"
}

ALLOWED_BASE = [
    "ass",
    "asses",
    "asshat",
    "asshole",
    "bullshit",
    "dipshit",
    "femboy",
    "fuck",
    "fucked",
    "fucker",
    "fuckface",
    "fucking",
    "fuckwit",
    "gay",
    "jackass",
    "shit",
    "shite",
    "shits",
    "shitted",
    "shitface",
    "shithead",
    "shitty",
    "shity",
]

SEVERE_BASE = [
    "anal",
    "analingus",
    "anus",
    "bastard",
    "bdsm",
    "bitch",
    "bitches",
    "beaner",
    "blowjob",
    "boner",
    "boob",
    "boobies",
    "boobs",
    "buttplug",
    "buttplugs",
    "chink",
    "clit",
    "cock",
    "cocks",
    "cocksucker",
    "cocky",
    "condom",
    "condoms",
    "contraceptive",
    "creampie",
    "cum",
    "cumshot",
    "cunt",
    "deepthroat",
    "dick",
    "dickhead",
    "dicks",
    "dildo",
    "dildos",
    "douche",
    "douchebag",
    "erection",
    "escort",
    "facial",
    "fag",
    "fags",
    "faggot",
    "fetish",
    "fisting",
    "gangbang",
    "gook",
    "handjob",
    "hentai",
    "hoe",
    "hoes",
    "horny",
    "jerkoff",
    "jew",
    "jewish",
    "kike",
    "kinky",
    "labia",
    "masturbate",
    "masturbation",
    "milf",
    "motherfucker",
    "naked",
    "nig",
    "niga",
    "niger",
    "nigga",
    "niggas",
    "niggah",
    "nigger",
    "niggers",
    "nga",
    "nggr",
    "ngr",
    "nsfw",
    "nudes",
    "nudity",
    "nugga",
    "nut",
    "nutsack",
    "orgasm",
    "orgasms",
    "pedo",
    "pedophile",
    "pegging",
    "penis",
    "porn",
    "porno",
    "pornography",
    "pussies",
    "pussy",
    "rape",
    "raped",
    "raping",
    "rapist",
    "raghead",
    "rimjob",
    "rimjobs",
    "semen",
    "sex",
    "sexy",
    "sexiest",
    "spic",
    "slut",
    "slutty",
    "sperm",
    "stripper",
    "testis",
    "threesome",
    "tit",
    "tits",
    "titties",
    "titty",
    "towelhead",
    "twat",
    "twats",
    "vagi",
    "vagina",
    "vulva",
    "wanker",
    "wetback",
    "whore",
    "whoring",
    "xxx",
]

SAFE_WORDS = [
    "acumen",
    "adorn",
    "analysis",
    "analyses",
    "analysis-based",
    "analytic",
    "analytics",
    "analytical",
    "analytically",
    "analyze",
    "analyzed",
    "analyzing",
    "analog",
    "analogue",
    "analogy",
    "analogous",
    "analyst",
    "analysts",
    "assess",
    "assessed",
    "assessing",
    "assessment",
    "assessments",
    "asset",
    "assets",
    "assemble",
    "assembled",
    "assembling",
    "assignment",
    "assignments",
    "assign",
    "assigned",
    "assigning",
    "assist",
    "assistance",
    "assistant",
    "assistants",
    "assistantship",
    "assisted",
    "assume",
    "assumed",
    "assuming",
    "assumption",
    "assumptions",
    "association",
    "associated",
    "bass",
    "become",
    "becomes",
    "becoming",
    "brim",
    "butternut",
    "but",
    "canal",
    "canals",
    "chemical",
    "chestnut",
    "chestnuts",
    "class",
    "classes",
    "classic",
    "classical",
    "classification",
    "classroom",
    "cockatoo",
    "cockatoos",
    "cockpit",
    "cockpits",
    "cocktail",
    "cocktails",
    "coconut",
    "coconuts",
    "come",
    "comes",
    "coming",
    "compass",
    "condominium",
    "condominiums",
    "condone",
    "condoned",
    "condoning",
    "conduct",
    "conductor",
    "conductors",
    "condor",
    "condors",
    "corner",
    "cumulative",
    "cumulus",
    "dictate",
    "dictated",
    "dictation",
    "dictations",
    "dictionary",
    "dictionaries",
    "document",
    "documentary",
    "documentation",
    "documented",
    "documents",
    "documenting",
    "donut",
    "donuts",
    "doughnut",
    "doughnuts",
    "glass",
    "glasses",
    "glassware",
    "grass",
    "grassland",
    "gratitude",
    "grim",
    "handbook",
    "handbooks",
    "handmade",
    "handshake",
    "handshakes",
    "handling",
    "hancock",
    "harass",
    "harassing",
    "hazelnut",
    "hazelnuts",
    "horn",
    "hornet",
    "hornets",
    "horns",
    "important",
    "importance",
    "it",
    "istg",
    "its",
    "income",
    "latitude",
    "longitude",
    "master",
    "mastered",
    "mastering",
    "mastermind",
    "masterpiece",
    "masterpieces",
    "masters",
    "mastery",
    "mechanical",
    "morning",
    "nutmeg",
    "nutrient",
    "nutrients",
    "nutrition",
    "nutritional",
    "nutritionist",
    "nutritious",
    "nutty",
    "opportunities",
    "opportunity",
    "organ",
    "organic",
    "organically",
    "organics",
    "organism",
    "organisms",
    "organization",
    "organizations",
    "organizational",
    "organize",
    "organized",
    "organizer",
    "organizers",
    "organizing",
    "outcome",
    "panel",
    "paneling",
    "panels",
    "pass",
    "passcode",
    "passes",
    "passport",
    "passing",
    "passion",
    "passionate",
    "peacock",
    "peacocks",
    "peanut",
    "peanuts",
    "peninsula",
    "peninsular",
    "pointless",
    "portfolio",
    "portfolios",
    "portion",
    "portions",
    "predict",
    "predictable",
    "prediction",
    "predictions",
    "proportion",
    "rim",
    "rims",
    "scorn",
    "scrim",
    "sexagesimal",
    "sextant",
    "sextants",
    "sexton",
    "shamrock",
    "shuttlecock",
    "so",
    "striped",
    "striping",
    "stripe",
    "stripes",
    "surpass",
    "technical",
    "thorn",
    "thorns",
    "title",
    "titles",
    "titan",
    "titanic",
    "titans",
    "titular",
    "trim",
    "trimming",
    "unisex",
    "verdict",
    "verdicts",
    "walnut",
    "walnuts",
    "welcome",
    "welcomes",
    "witch",
]

PROFANITY_EXACT_ONLY_TERMS = {
    "anal",
    "ass",
    "asses",
    "anus",
    "boob",
    "boobs",
    "cock",
    "cocks",
    "cum",
    "cunt",
    "dick",
    "dicks",
    "beaner",
    "chink",
    "fag",
    "fags",
    "gook",
    "hoe",
    "hoes",
    "jew",
    "jewish",
    "kike",
    "nig",
    "niga",
    "niger",
    "nigga",
    "niggas",
    "niggah",
    "nigger",
    "niggers",
    "ngga",
    "nggr",
    "ngr",
    "nugga",
    "nut",
    "penis",
    "pussies",
    "pussy",
    "raghead",
    "sex",
    "sexiest",
    "sexy",
    "sperm",
    "spic",
    "testis",
    "tit",
    "tits",
    "towelhead",
    "twat",
    "twats",
    "vagina",
    "wetback",
    "xxx",
}



LOCKDOWN_CHANNEL_IDS = [1469357059140096002, 1538926545836711936, 1469357223539904534]

# Verify Panel Config

