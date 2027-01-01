import json
import time
from pathlib import Path

import pytest

from taskly import game_rules

# The same cases test frontend/src/gameRules.ts, so the page works out offline what the server will.
CASES = json.loads((Path(__file__).parents[1] / "frontend" / "src" / "game.cases.json").read_text(encoding="utf-8"))


def named(group: str):
    return pytest.mark.parametrize("case", CASES[group], ids=[case["name"] for case in CASES[group]])


@named("level")
def test_level(case):
    assert game_rules.level_for(case["in"]) == case["out"]


@named("roman")
def test_roman(case):
    assert game_rules.roman(case["in"]) == case["out"]


@named("compound")
def test_compound(case):
    assert game_rules.compound_label(case["in"]) == case["out"]
    assert abs(game_rules.compound(case["in"]) - 1.01 ** case["in"]) < 1e-9


@named("verdict")
def test_verdict(case):
    assert game_rules.day_verdict(case["in"]) == case["out"]


@named("awards")
def test_awards(case):
    got = game_rules.day_awards(case["in"]["day_id"], case["in"]["done_areas"])
    assert [list(award) for award in got] == case["out"]


@named("boss_xp")
def test_boss_xp(case):
    assert game_rules.boss_xp(**case["in"]) == case["out"]


@named("iso_week")
def test_iso_week(case):
    assert game_rules.iso_week(case["in"]) == case["out"]


@named("tracker_day")
def test_tracker_day(case):
    i = case["in"]
    assert game_rules.tracker_day_hit(i["direction"], i["target"], i["total"], i["closed"]) == case["out"]


@named("tracker_week")
def test_tracker_week(case):
    assert game_rules.tracker_week_met(case["in"]["tracker"], case["in"]["days"]) == case["out"]


@named("streak")
def test_streak(case):
    i = case["in"]
    assert game_rules.streak(i["days"], i["today"], i["rest"]) == case["out"]


@named("armor")
def test_armor(case):
    assert game_rules.armor_tier(case["in"]) == case["out"]


@named("props")
def test_props(case):
    assert game_rules.props(case["in"]) == case["out"]


@named("chapter")
def test_chapter(case):
    assert game_rules.chapter(case["in"]) == case["out"]


@named("class_chapter")
def test_class_chapter(case):
    assert game_rules.chapter(**case["in"]) == case["out"]


@named("class_props")
def test_class_props(case):
    assert game_rules.props(**case["in"]) == case["out"]


def test_every_class_has_ten_props_and_eleven_chapters():
    assert game_rules.HERO_CLASSES == ("knight", "mage", "archer", "druid", "necromancer", "monk")
    for hero_class in game_rules.HERO_CLASSES:
        assert len(game_rules.PROPS[hero_class]) == 10
        assert len(game_rules.CHAPTERS[hero_class]) == 11


def test_a_class_the_server_doesnt_know_has_the_knights_words():
    assert game_rules.chapter(5, "bard") == "Made camp" and game_rules.props(5, "bard") == ["tent"]


@named("fire")
def test_fire(case):
    assert game_rules.fire_size(**case["in"]) == case["out"]


def test_streak_walks_from_the_first_cleared_day_not_the_oldest_row():
    # A stray row from 1900 once made every read walk four centuries of days.
    days = [{"day": "1900-01-01", "cleared": False}, {"day": "2999-12-30", "cleared": True}]
    started = time.perf_counter()
    assert game_rules.streak(days, "2999-12-31", []) == {"streak": 1, "best": 1, "shields": 0}
    assert time.perf_counter() - started < 0.05
