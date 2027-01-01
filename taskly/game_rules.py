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
HERO_CLASSES = ("knight", "mage", "archer", "druid", "necromancer", "monk")
# What a class's camp gains every 5 levels (frontend/src/campScene.ts draws the knight's), and the chapter that
# comes with it, from level 1 and then every 5 levels.
PROPS = {
    "knight": ["tent", "cooking pot", "banner", "treasure chest", "horse", "oath stone", "war drum", "forge", "keep",
               "dragon skull"],
    "mage": ["floating candles", "cauldron", "lectern", "crystal ball", "owl", "rune circle", "flying books",
             "alchemy bench", "orrery", "dragon hatchling"],
    "archer": ["leaf shelter", "kettle", "target", "lanterns", "fox", "moon gate", "harp", "bow rack", "tree hall",
               "white stag"],
    "druid": ["flower meadow", "cooking pot", "beehive", "glowing runes", "bear cub", "spring", "butterflies", "totem",
              "floating stones", "waking tree"],
    "necromancer": ["grave candles", "raven", "skeleton", "soul lanterns", "skeleton cat", "ghosts", "bone throne",
                    "skeleton band", "rift", "bone dragon"],
    "monk": ["paper lanterns", "training dummy", "temple bell", "koi pond", "panda", "cherry tree", "censer", "cranes",
             "waterfall", "cloud dragon"],
}
_CHAPTER_NAMES = {
    "knight": ["On the road", "Made camp", "Squire", "Knight-errant", "Champion", "Outrider", "Oathkeeper",
               "Gilded Captain", "Forgemaster", "Castellan", "Dragonslayer"],
    "mage": ["First Page", "Candlelighter", "Apprentice", "Scholar", "Adept", "Owlkeeper", "Runebinder", "Archmage",
             "Alchemist", "Stargazer", "Dragonkeeper"],
    "archer": ["Wayfarer", "Hidden Camp", "Scout", "Keen Eye", "Nightwatch", "Foxfriend", "Gatekeeper", "Silverleaf",
               "Bowyer", "Treewarden", "Stagfriend"],
    "druid": ["Seedling", "Bloomcaller", "Grovekeeper", "Beekeeper", "Stonewaker", "Bearfriend", "Springkeeper",
              "Archdruid", "Wildshaper", "Sunkeeper", "Treewaker"],
    "necromancer": ["Gravedigger", "Candlelit", "Acolyte", "Bonecaller", "Soulbinder", "Catfriend", "Ghostfriend",
                    "Bone Lord", "Bandleader", "Riftopener", "Dragonraiser"],
    "monk": ["Novice", "Lanternlit", "Disciple", "Bellringer", "Koikeeper", "Pandafriend", "Blossom", "Master",
             "Cranedancer", "Stillwater", "Cloud Dragon"],
}
CHAPTERS = {
    hero_class: list(zip([50, 45, 40, 35, 30, 25, 20, 15, 10, 5, 1], reversed(names)))
    for hero_class, names in _CHAPTER_NAMES.items()
}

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


def boss_xp(steps: int, difficulty: str = "medium") -> int:
    """The boss's capped base XP, scaled by difficulty and rounded up."""
    base = min(BOSS_MAX_XP, BOSS_BASE_XP + BOSS_STEP_XP * steps)
    if difficulty == "easy":
        return (base + 1) // 2
    if difficulty == "medium":
        return base
    if difficulty == "hard":
        return (3 * base + 1) // 2
    raise ValueError("difficulty must be easy, medium or hard")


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


def quest_count_after(count: int, cleared: int, planned: int) -> int:
    """The quests a day the recap suggests after a week: about 80% of days cleared is the aim, so one fewer below
    60%, one more from 90%. Under 3 planned days say too little to change anything. The server alone works it out."""
    if planned < 3:
        return count
    if cleared * 10 < planned * 6:
        return max(1, count - 1)
    return min(10, count + 1) if cleared * 10 >= planned * 9 else count


def armor_tier(level: int) -> str:
    for from_level, tier in ARMOR_TIERS:
        if level >= from_level:
            return tier
    return ARMOR_TIERS[-1][1]


def props(level: int, hero_class: str = "knight") -> list[str]:
    """One camp prop per 5 levels, until the list is used up. A class this server doesn't know is the knight."""
    return PROPS.get(hero_class, PROPS["knight"])[:level // LEVELS_PER_PROP]


def chapter(level: int, hero_class: str = "knight") -> str:
    chapters = CHAPTERS.get(hero_class, CHAPTERS["knight"])
    return next((name for from_level, name in chapters if level >= from_level), chapters[-1][1])


def fire_size(level: int, streak: int, best: int, boss_today: bool) -> str:
    """The campfire: roaring on the day a boss fell; else embers after a broken streak; else roaring in a
    long streak or for a champion; else steady."""
    if boss_today:
        return "roaring"
    if streak == 0 and best > 0:
        return "embers"
    return "roaring" if streak >= ROARING_STREAK or level >= ROARING_LEVEL else "steady"
