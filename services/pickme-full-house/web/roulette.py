import secrets

import db

SPIN_COST = 10
SMALL_WIN = 4
JACKPOT_WIN = 100
LUCKY_PERIOD = 60
LUCKY_SECOND = 17
LUCKY_MS = (200, 350)
MS_PER_SECOND = 1000
REEL_COUNT = 3
HISTORY_LIMIT = 10

SYMBOLS: tuple[str, ...] = (
    "🍒",
    "🍋",
    "🔔",
    "7️⃣",
    "🐱",
    "🪙",
    "🍇",
    "🍉",
    "🍊",
    "🍓",
    "🍀",
    "⭐",
    "💎",
    "🎲",
    "🍬",
    "🎁",
    "👑",
    "🐸",
    "🦄",
    "🔥",
    "🍄",
    "🎯",
    "🧿",
    "💰",
)


def is_lucky_time(moment: float) -> bool:
    millisecond = int(moment * MS_PER_SECOND) % MS_PER_SECOND
    return (
        int(moment) % LUCKY_PERIOD == LUCKY_SECOND
        and LUCKY_MS[0] <= millisecond < LUCKY_MS[1]
    )


def roll(moment: float) -> list[str]:
    reels = [secrets.choice(SYMBOLS) for _ in range(REEL_COUNT)]
    if is_lucky_time(moment):
        reels = [reels[0]] * REEL_COUNT
    return reels


def is_jackpot(reels: list[str]) -> bool:
    return len(set(reels)) == 1


def is_small_win(reels: list[str]) -> bool:
    return len(set(reels)) == 2


def history(username: str) -> list[dict[str, object]]:
    return db.list_user_spins(username, HISTORY_LIMIT)
