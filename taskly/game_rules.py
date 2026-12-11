"""The Quest's rules, pure: no database, no clock.

frontend/src/gameRules.ts works them out the same way; both are tested on frontend/src/game.cases.json.
"""

from datetime import date, timedelta

DAY_HERO_XP = 10
DAY_AREA_XP = 5
TRACKER_WEEK_XP = 15
ENCOUNTER_XP = 5
ENCOUNTERS_PER_DAY_MAX = 2
SHIELDS_MAX = 2
# What the knight's camp gains every 5 levels, and the chapter that comes with it (frontend/src/campScene.ts draws them).
PROPS = [
    "tent",
    "cooking pot",
    "banner",
    "treasure chest",
    "horse",
    "oath stone",
    "war drum",
    "forge",
    "keep",
    "dragon skull",
]
CHAPTERS = [
    (50, "Dragonslayer"),
    (45, "Castellan"),
    (40, "Forgemaster"),
    (35, "Gilded Captain"),
    (30, "Oathkeeper"),
    (25, "Outrider"),
    (20, "Champion"),
    (15, "Knight-errant"),
    (10, "Squire"),
    (5, "Made camp"),
    (1, "On the road"),
]

LEVEL_FIRST_COST = 30
LEVEL_COST_STEP = 15
BOSS_BASE_XP = 20
BOSS_STEP_XP = 5
BOSS_MAX_XP = 100
COMPOUND_RATE = 1.01
SHIELD_EVERY = 7
MISSES_TO_BREAK = 2
LEVELS_PER_PROP = 5
ARMOR_TIERS = [(35, "gilded"), (10, "plate"), (1, "leather")]
ROARING_STREAK = 7
ROARING_LEVEL = 20
ROMAN_DIGITS = [
    (1000, "M"), (900, "CM"), (500, "D"), (400, "CD"), (100, "C"), (90, "XC"),
    (50, "L"), (40, "XL"), (10, "X"), (9, "IX"), (5, "V"), (4, "IV"), (1, "I"),
]


def level_for(xp: int) -> dict:
    """Level 1 costs 30 XP, and each next level 15 more than the one before."""
    level, need, left = 1, LEVEL_FIRST_COST, max(xp, 0)
    while left >= need:
        left -= need
        level += 1
        need += LEVEL_COST_STEP
    return {"level": level, "into": left, "need": need}


def roman(n: int) -> str:
    """Standard numerals; from 4000 on, more leading Ms."""
    out = ""
    for value, digits in ROMAN_DIGITS:
        count, n = divmod(n, value)
        out += digits * count
    return out


def compound(cleared: int) -> float:
    return COMPOUND_RATE**cleared


def compound_label(cleared: int) -> str:
    return f"×{compound(cleared):.2f}"


def day_verdict(quests: list[dict]) -> str:
    """cleared: every quest done (and there is one); open: one still undecided; else rested. Bonus ones don't count."""
    outcomes = [q["outcome"] for q in quests if q["kind"] == "quest"]
    if any(outcome is None for outcome in outcomes):
        return "open"
    if outcomes and all(outcome == "done" for outcome in outcomes):
        return "cleared"
    return "rested"


def day_awards(day_id: int, done_areas: list[str | None]) -> list[tuple[str | None, str, int]]:
    awards: list[tuple[str | None, str, int]] = [(None, f"day:{day_id}", DAY_HERO_XP)]
    for area in sorted({a for a in done_areas if a is not None}):
        awards.append((area, f"day:{day_id}:{area}", DAY_AREA_XP))
    return awards


def boss_xp(steps: int) -> int:
    return min(BOSS_MAX_XP, BOSS_BASE_XP + BOSS_STEP_XP * steps)


def iso_week(day: str) -> str:
    year, week, _ = date.fromisoformat(day).isocalendar()
    return f"{year}-W{week:02d}"


def tracker_day_hit(direction: str, target: int, total: int, closed: bool) -> bool:
    total = max(total, 0)
    if direction == "at_least":
        return total >= target
    return closed and total <= target


def tracker_week_met(tracker: dict, days: list[dict]) -> bool:
    target = tracker["target"]
    if tracker["period"] == "day":
        hits = sum(tracker_day_hit(tracker["direction"], target, d["total"], d["closed"]) for d in days)
        return hits >= tracker["week_days"]
    total = sum(max(d["total"], 0) for d in days)
    if tracker["direction"] == "at_least":
        return total >= target
    return any(d["closed"] for d in days) and total <= target


def streak(days: list[dict], today: str, rest_weekdays: list[int]) -> dict:
    """Cleared days in a row, today's too once it is cleared (an open today is never a miss). One miss is
    forgiven; a second in a row ends the run unless a shield (one earned per 7 cleared days, at most
    SHIELDS_MAX) covers it. Rest weekdays (0 = Monday) don't count against it. The walk starts at the first
    cleared day: the days before it change nothing."""
    cleared = {d["day"] for d in days if d["cleared"] and d["day"] <= today}
    run = best = shields = misses = 0
    if cleared:
        day = date.fromisoformat(min(cleared))
        end = date.fromisoformat(today)
        while day <= end:
            if day.isoformat() in cleared:
                run += 1
                if run % SHIELD_EVERY == 0:
                    shields = min(SHIELDS_MAX, shields + 1)
                misses = 0
            elif day < end and day.weekday() not in rest_weekdays:
                misses += 1
                if misses >= MISSES_TO_BREAK:
                    if shields:
                        shields -= 1
                    else:
                        run = shields = 0
                    misses = 0
            best = max(best, run)
            day += timedelta(days=1)
    return {"streak": run, "best": best, "shields": shields}


def armor_tier(level: int) -> str:
    for from_level, tier in ARMOR_TIERS:
        if level >= from_level:
            return tier
    return ARMOR_TIERS[-1][1]


def props(level: int) -> list[str]:
    """One camp prop per 5 levels, until the list is used up."""
    return PROPS[:level // LEVELS_PER_PROP]


def chapter(level: int) -> str:
    return next((name for from_level, name in CHAPTERS if level >= from_level), CHAPTERS[-1][1])


def fire_size(level: int, streak: int, best: int, boss_today: bool) -> str:
    """The campfire: roaring on the day a boss fell; else embers after a broken streak; else roaring in a
    long streak or for a champion; else steady."""
    if boss_today:
        return "roaring"
    if streak == 0 and best > 0:
        return "embers"
    return "roaring" if streak >= ROARING_STREAK or level >= ROARING_LEVEL else "steady"
