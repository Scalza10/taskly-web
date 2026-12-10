from datetime import datetime, timezone

import pytest

from conftest import add_user
from taskly import game


@pytest.fixture
def uid(settings, conn):
    return add_user(settings, "maria")["id"]


def test_a_new_profile_has_three_quests_and_no_zone(conn, uid):
    p = game.profile(conn, uid)
    assert p["time_zone"] is None and p["daily_quest_count"] == 3 and p["settings"] == {}
    assert conn.execute("SELECT COUNT(*) FROM game_profiles").fetchone()[0] == 1


def test_today_uses_the_given_day_then_the_zone_then_utc(conn, uid, monkeypatch):
    class Fixed(datetime):
        @classmethod
        def now(cls, tz=None):
            return datetime(2026, 12, 10, 12, 0, tzinfo=timezone.utc).astimezone(tz)

    monkeypatch.setattr(game, "datetime", Fixed)
    assert game.today_for(conn, uid, "2026-01-02") == "2026-01-02"
    assert game.today_for(conn, uid, None) == "2026-12-10"
    game.update_profile(conn, uid, time_zone="Pacific/Kiritimati")
    assert game.today_for(conn, uid, None) == "2026-12-11"


def test_settings_merge_and_refuse_unknown_keys(conn, uid):
    game.update_profile(conn, uid, settings={"nudges": "off"})
    p = game.update_profile(conn, uid, settings={"debrief_at": "21:30"}, daily_quest_count=4)
    assert p["settings"] == {"nudges": "off", "debrief_at": "21:30"} and p["daily_quest_count"] == 4
    for bad in ({"colour": "red"}, {"encounters_per_day": 3}):
        with pytest.raises(game.GameError):
            game.update_profile(conn, uid, settings=bad)
    with pytest.raises(game.GameError):
        game.update_profile(conn, uid, time_zone="Mars/Olympus")
    with pytest.raises(game.GameError):
        game.update_profile(conn, uid, daily_quest_count=0)
    assert game.profile(conn, uid)["settings"] == {"nudges": "off", "debrief_at": "21:30"}


def test_areas_are_found_by_name_in_any_case_and_renamed(conn, uid):
    a = game.set_area(conn, uid, "Health", emoji="x", tone="green")
    assert game.set_area(conn, uid, "health")["id"] == a["id"]
    assert game.find_area(conn, uid, "HEALTH")["id"] == a["id"]
    assert game.find_area(conn, uid, a["id"])["name"] == "Health"
    b = game.set_area(conn, uid, "HEALTH", new_name="Body", tone="")
    assert (b["id"], b["name"], b["tone"], b["emoji"]) == (a["id"], "Body", None, "x")
    assert game.set_area(conn, uid, "body", archived=True)["archived"] is True
    with pytest.raises(game.NotFound, match="Body"):
        game.find_area(conn, uid, "nope")


def test_a_new_tracker_needs_unit_direction_target_and_period(conn, uid):
    with pytest.raises(game.GameError) as e:
        game.set_tracker(conn, uid, "Water")
    for word in ("unit", "direction", "target", "period"):
        assert word in str(e.value)
    t = game.set_tracker(conn, uid, "Water", unit="count", direction="at_least", target=8, period="day")
    assert t["week_days"] == 5
    assert game.find_tracker(conn, uid, "water")["id"] == t["id"]
    t2 = game.set_tracker(conn, uid, "water", target=10, new_name="Glasses")
    assert (t2["id"], t2["target"], t2["name"]) == (t["id"], 10, "Glasses")


def test_a_yesno_tracker_is_at_least_one(conn, uid):
    t = game.set_tracker(conn, uid, "Floss", unit="yesno", direction="at_most", target=5, period="day")
    assert (t["target"], t["direction"]) == (1, "at_least")


def _water(conn, uid):
    return game.set_tracker(conn, uid, "Water", unit="count", direction="at_least", target=8, period="week")["id"]


def test_a_log_retry_counts_once(conn, uid):
    tid = _water(conn, uid)
    first = game.log_tracker(conn, uid, tid, 1, "2026-12-10", "log-1")
    again = game.log_tracker(conn, uid, tid, 1, "2026-12-10", "log-1")
    assert first["created"] is True and again["created"] is False
    assert again["day_total"] == 1 and again["week_total"] == 1 and again["xp"] == 0


def test_the_same_log_id_on_another_tracker_conflicts(conn, uid):
    a = _water(conn, uid)
    b = game.set_tracker(conn, uid, "Pages", unit="pages", direction="at_least", target=5, period="day")["id"]
    game.log_tracker(conn, uid, a, 1, "2026-12-10", "log-1")
    with pytest.raises(game.Conflict):
        game.log_tracker(conn, uid, b, 1, "2026-12-10", "log-1")


def test_a_negative_log_corrects_but_totals_never_go_below_zero(conn, uid):
    tid = _water(conn, uid)
    game.log_tracker(conn, uid, tid, 3, "2026-12-10")
    r = game.log_tracker(conn, uid, tid, -2, "2026-12-10")
    assert (r["day_total"], r["week_total"]) == (1, 1)
    r = game.log_tracker(conn, uid, tid, -5, "2026-12-10")
    assert (r["day_total"], r["week_total"]) == (0, 0)
    assert conn.execute("SELECT SUM(amount) FROM tracker_logs").fetchone()[0] == -4


def test_a_log_day_must_be_a_calendar_date(conn, uid):
    tid = _water(conn, uid)
    for bad in ("2026-W50-4", "2026-02-30", "20261210"):
        with pytest.raises(game.GameError):
            game.log_tracker(conn, uid, tid, 1, bad)
    with pytest.raises(game.GameError):
        game.today_for(conn, uid, "2026-W50-4")
