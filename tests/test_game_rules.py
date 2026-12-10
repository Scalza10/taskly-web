import json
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
    assert game_rules.boss_xp(case["in"]) == case["out"]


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
