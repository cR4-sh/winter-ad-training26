import secrets
import time

import db
import economy
from config import AD_BANNERS

ROUND_SECONDS = 900
CHAIR_COUNT = 2
SURVIVAL_REWARD = 30
PRICK_PENALTY = 30
HISTORY_LIMIT = 20
PERCENT_SCALE = 100
PERCENT_DIGITS = 1

BADGE_MASTER_TITLE = "Мастер стульев"
BADGE_BROKEN_ACE_TITLE = "Порванный туз"
BADGE_NEWBIE_TITLE = "Новичок"


def current_round(now: int) -> int:
    return now // ROUND_SECONDS


def format_remaining(seconds: int) -> str:
    minutes, seconds = divmod(max(0, seconds), 60)
    return f"{minutes:02d}:{seconds:02d}"


def is_valid_chair(chair: int) -> bool:
    return 1 <= chair <= CHAIR_COUNT


def badge_for(survived: int, pricked: int = 0) -> str:
    if survived > pricked:
        return BADGE_MASTER_TITLE
    if pricked > survived:
        return BADGE_BROKEN_ACE_TITLE
    return BADGE_NEWBIE_TITLE


_ad_round: int | None = None
_current_ad = AD_BANNERS[0]


def current_ad() -> str:
    return _current_ad


def _rotate_ad(round_id: int) -> None:
    global _ad_round, _current_ad
    if round_id == _ad_round:
        return
    _ad_round = round_id
    _current_ad = secrets.choice(AD_BANNERS)


def sync_rounds(now: int) -> int:
    round_id = current_round(now)
    for old_round in db.list_unresolved_chair_rounds(round_id):
        spike = secrets.randbelow(CHAIR_COUNT) + 1
        result = db.finalize_chair_round(old_round, spike, now)
        if result is None:
            continue
        survivors, pricked = result
        if survivors:
            db.increment_chairs_survived(survivors)
            for username in survivors:
                economy.credit(username, SURVIVAL_REWARD)
        if pricked:
            db.increment_chairs_pricked(pricked)
            for username in pricked:
                economy.penalize(username, PRICK_PENALTY)
    _rotate_ad(round_id)
    return round_id


def sit(username: str, chair: int, now: int | None = None) -> int:
    if not is_valid_chair(chair):
        raise ValueError("Некорректный номер стула")
    current_time = int(time.time()) if now is None else now
    round_id = sync_rounds(current_time)
    db.save_chair_pick(round_id, username, chair)
    return round_id


def _normalized_counts(raw_counts: dict[int, int]) -> dict[int, int]:
    return {
        chair: raw_counts.get(chair, 0)
        for chair in range(1, CHAIR_COUNT + 1)
    }


def _shares(counts: dict[int, int]) -> dict[int, float]:
    total = sum(counts.values())
    if total == 0:
        return {chair: 0 for chair in counts}
    return {
        chair: round(count * PERCENT_SCALE / total, PERCENT_DIGITS)
        for chair, count in counts.items()
    }


def _history_item(item: dict[str, object]) -> dict[str, object]:
    raw_counts = item["counts"]
    counts = _normalized_counts(raw_counts)
    spike = int(item["spike_chair"])
    return {
        "round_id": int(item["round_id"]),
        "spike_chair": spike,
        "counts": counts,
        "pricked": counts.get(spike, 0),
        "survived": sum(
            count for chair, count in counts.items() if chair != spike
        ),
    }


def get_state(username: str, now: int | None = None) -> dict[str, object]:
    current_time = int(time.time()) if now is None else now
    round_id = sync_rounds(current_time)
    counts = _normalized_counts(db.get_chair_counts(round_id))
    history = [
        _history_item(item)
        for item in db.list_chair_history(HISTORY_LIMIT)
    ]
    survived_total, pricked_total = db.get_chair_stats(username)
    remaining_seconds = ROUND_SECONDS - current_time % ROUND_SECONDS
    last_result = (
        history[0]
        if history and int(history[0]["round_id"]) == round_id - 1
        else None
    )
    return {
        "round_id": round_id,
        "counts": counts,
        "shares": _shares(counts),
        "my_chair": db.get_chair_pick(round_id, username),
        "history": history,
        "last_result": last_result,
        "survived": survived_total,
        "pricked": pricked_total,
        "badge": badge_for(survived_total, pricked_total),
        "remaining_seconds": remaining_seconds,
        "remaining_display": format_remaining(remaining_seconds),
    }
