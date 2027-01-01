import json
from datetime import datetime, timezone

import pytest

from conftest import add_user
from taskly import game, lists, tasks


@pytest.fixture
def uid(settings, conn):
    return add_user(settings, "maria")["id"]


def test_a_new_profile_has_three_quests_and_no_zone(conn, uid):
    p = game.profile(conn, uid)
    assert p["time_zone"] is None and p["daily_quest_count"] == 3
    assert conn.execute("SELECT COUNT(*) FROM game_profiles").fetchone()[0] == 1


def test_a_fresh_profile_shows_every_setting_with_its_default(conn, uid):
    s = game.state(conn, uid, "2026-12-10")["settings"]
    assert s == {"nudges": "normal", "quiet_hours": None, "season": None, "rest_days": [], "encounters_per_day": 2,
                 "debrief_at": "20:00", "rewards": [], "hero_class": None}
    assert conn.execute("SELECT settings FROM game_profiles").fetchone()[0] == "{}"  # storage keeps only what was set
    game.update_profile(conn, uid, settings={"nudges": "off"})
    assert conn.execute("SELECT settings FROM game_profiles").fetchone()[0] == '{"nudges": "off"}'


def test_stored_settings_that_stop_validating_fall_back_to_their_defaults(conn, uid):
    game.profile(conn, uid)
    bad = {"nudges": "loud", "debrief_at": "21:00", "colour": "red", "rewards": [{"id": "r", "level": 1, "text": "x"}]}
    with conn:
        conn.execute("UPDATE game_profiles SET settings = ? WHERE user_id = ?", (json.dumps(bad), uid))
    s = game.profile(conn, uid)["settings"]
    assert (s["nudges"], s["debrief_at"], s["rewards"]) == ("normal", "21:00", [])  # the keys that still validate stay
    assert game.state(conn, uid, D)["settings"]["debrief_at"] == "21:00"
    fixed = game.update_profile(conn, uid, settings={"nudges": "off"})["settings"]
    assert fixed["nudges"] == "off" and fixed["debrief_at"] == "21:00"
    assert json.loads(conn.execute("SELECT settings FROM game_profiles").fetchone()[0]) == {"debrief_at": "21:00", "nudges": "off"}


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
    assert p["settings"]["nudges"] == "off" and p["settings"]["debrief_at"] == "21:30" and p["settings"]["rest_days"] == [] and p["daily_quest_count"] == 4
    for bad in ({"colour": "red"}, {"encounters_per_day": 3}):
        with pytest.raises(game.GameError):
            game.update_profile(conn, uid, settings=bad)
    with pytest.raises(game.GameError):
        game.update_profile(conn, uid, time_zone="Mars/Olympus")
    with pytest.raises(game.GameError):
        game.update_profile(conn, uid, daily_quest_count=0)
    assert json.loads(conn.execute("SELECT settings FROM game_profiles").fetchone()[0]) == {"nudges": "off", "debrief_at": "21:30"}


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


D = "2026-12-10"


def _task(conn, uid, title, done=False):
    list_id = conn.execute("SELECT id FROM lists WHERE owner_id = ?", (uid,)).fetchone()
    list_id = list_id[0] if list_id else lists.create_list(conn, "Home", uid)
    task_id = f"t-{title}"
    tasks.create_task(conn, task_id, list_id, title, uid)
    if done:
        conn.execute("UPDATE tasks SET status = 'done', done_by = ? WHERE id = ?", (uid, task_id))
        conn.commit()
    return task_id


def _ledger(conn):
    return {r["source_key"]: (r["area_id"], r["xp"]) for r in conn.execute("SELECT * FROM xp_ledger")}


def test_planning_three_quests_and_finishing_them_by_hand_clears_the_day(conn, uid):
    ids = [_task(conn, uid, n, done=True) for n in "abc"]
    day = game.plan(conn, uid, D, [{"task_id": i, "area_id": None} for i in ids], [])
    assert day["verdict"] == "cleared" and day["cleared"] and not day["closed"]
    assert [q["outcome"] for q in day["quests"]] == ["done"] * 3
    assert game.day_of(conn, uid, "2026-12-11")["quests"] == []


def test_a_quest_added_to_a_cleared_day_is_a_bonus(conn, uid):
    game.plan(conn, uid, D, [{"task_id": _task(conn, uid, "a", True), "area_id": None}], [])
    day = game.plan(conn, uid, D, [{"task_id": _task(conn, uid, "b"), "area_id": None}], [])
    assert day["quests"][1]["kind"] == "bonus" and day["verdict"] == "cleared"


def test_a_done_task_planned_counts_as_done_at_once(conn, uid):
    t = _task(conn, uid, "a", True)
    day = game.plan(conn, uid, D, [{"task_id": t, "area_id": None}, {"task_id": t, "area_id": None}], [])
    assert len(day["quests"]) == 1
    assert day["quests"][0]["outcome"] == "done" and day["quests"][0]["done_by"] == uid and day["cleared"]


def test_removing_a_done_quest_is_refused(conn, uid):
    t = _task(conn, uid, "a", True)
    game.plan(conn, uid, D, [{"task_id": t, "area_id": None}], [])
    with pytest.raises(game.GameError):
        game.plan(conn, uid, D, [], [t])
    with pytest.raises(game.NotFound):
        game.plan(conn, uid, D, [], ["nope"])
    with pytest.raises(game.NotFound):
        game.plan(conn, uid, D, [{"task_id": "nope", "area_id": None}], [])
    open_t = _task(conn, uid, "b")
    game.plan(conn, uid, D, [{"task_id": open_t, "area_id": None}], [])
    assert len(game.plan(conn, uid, D, [], [open_t])["quests"]) == 1


def test_closing_needs_every_open_quest_resolved(conn, uid):
    a, b = _task(conn, uid, "Alpha"), _task(conn, uid, "Beta")
    game.plan(conn, uid, D, [{"task_id": a, "area_id": None}, {"task_id": b, "area_id": None}], [])
    with pytest.raises(game.GameError) as e:
        game.close_day(conn, uid, D, [{"task_id": a, "outcome": "drop"}], None)
    assert "Resolve these first" in str(e.value) and "Beta" in str(e.value) and "Alpha" not in str(e.value)
    day = game.day_of(conn, uid, D)
    assert not day["closed"] and all(q["outcome"] is None for q in day["quests"])
    for bad in ({"task_id": a, "outcome": "explode"}, {"task_id": a, "outcome": "reschedule", "date": "x"}):
        with pytest.raises(game.GameError):
            game.close_day(conn, uid, D, [bad, {"task_id": b, "outcome": "drop"}], None)


def _clock(monkeypatch, *when):
    """Pins game's clock to a UTC moment (year, month, day[, hour])."""
    moment = datetime(*when, tzinfo=timezone.utc) if len(when) > 3 else datetime(*when, 12, tzinfo=timezone.utc)

    class Fixed(datetime):
        @classmethod
        def now(cls, tz=None):
            return moment.astimezone(tz)

    monkeypatch.setattr(game, "datetime", Fixed)


def test_a_carried_quest_closes_only_on_its_new_day(conn, uid, monkeypatch):
    _clock(monkeypatch, 2026, 12, 11)
    t = _task(conn, uid, "a")
    game.plan(conn, uid, D, [{"task_id": t, "area_id": None}], [])
    closed = game.close_day(conn, uid, D, [{"task_id": t, "outcome": "carry"}], None)
    assert closed["quests"][0]["outcome"] == "carried" and closed["verdict"] == "rested" and not closed["cleared"]
    tomorrow = game.day_of(conn, uid, "2026-12-11")
    assert tomorrow["quests"][0]["carried_from"] == closed["quests"][0]["id"]
    tasks.update_task(conn, t, uid, status="done")
    assert game.day_of(conn, uid, D)["quests"][0]["outcome"] == "carried"
    after = game.day_of(conn, uid, "2026-12-11")
    assert after["quests"][0]["outcome"] == "done" and not after["cleared"]  # not planned yet
    assert game.plan(conn, uid, "2026-12-11", [], [])["cleared"]  # planning it, even with nothing to add, clears it


def test_a_carried_quest_done_before_the_morning_plan_leaves_the_plan_as_quests(conn, uid, monkeypatch):
    _clock(monkeypatch, 2026, 12, 11, 7)  # finished at 7 in the morning, before the brief
    x = _task(conn, uid, "x")
    game.plan(conn, uid, D, [{"task_id": x, "area_id": None}], [])
    game.close_day(conn, uid, D, [{"task_id": x, "outcome": "carry"}], None)
    tasks.update_task(conn, x, uid, status="done")
    assert not game.day_of(conn, uid, "2026-12-11")["cleared"] and _xp_sum(conn, uid) == 0
    day = game.plan(conn, uid, "2026-12-11", [{"task_id": _task(conn, uid, n), "area_id": None} for n in "abc"], [])
    assert not day["cleared"] and day["verdict"] == "open"
    assert [q["kind"] for q in day["quests"]] == ["quest"] * 4 and _xp_sum(conn, uid) == 0


def test_finishing_today_does_not_clear_tomorrow(conn, uid, monkeypatch):
    _clock(monkeypatch, 2026, 12, 10)
    t = _task(conn, uid, "a")
    game.plan(conn, uid, D, [{"task_id": t, "area_id": None}], [])
    game.plan(conn, uid, "2026-12-11", [{"task_id": t, "area_id": None}], [])
    tasks.update_task(conn, t, uid, status="done")
    assert game.day_of(conn, uid, D)["cleared"]
    tomorrow = game.day_of(conn, uid, "2026-12-11")
    assert tomorrow["quests"][0]["outcome"] == "done" and not tomorrow["cleared"]
    assert _xp_sum(conn, uid) == 10


def test_a_planned_day_finished_before_it_began_pays_once_its_date_comes(conn, uid, monkeypatch):
    _clock(monkeypatch, 2026, 12, 10, 23)  # the evening before: tomorrow planned, and its quest done tonight
    t = _task(conn, uid, "fountain")
    game.plan(conn, uid, "2026-12-11", [{"task_id": t, "area_id": None}], [])
    tasks.update_task(conn, t, uid, status="done")
    assert not game.day_of(conn, uid, "2026-12-11")["cleared"] and _xp_sum(conn, uid) == 0
    assert not game.state(conn, uid, D)["day"]["cleared"]  # loading the game the same evening pays nothing yet
    assert _xp_sum(conn, uid) == 0
    day = game.state(conn, uid, "2026-12-11")["day"]  # the next morning
    assert day["cleared"] and not day["closed"] and _xp_sum(conn, uid) == 10
    game.state(conn, uid, "2026-12-11")
    assert _xp_sum(conn, uid) == 10  # once


def test_loading_the_game_leaves_an_unplanned_carry_only_day_unpaid(conn, uid, monkeypatch):
    _clock(monkeypatch, 2026, 12, 11)
    x = _task(conn, uid, "x")
    game.plan(conn, uid, D, [{"task_id": x, "area_id": None}], [])
    game.close_day(conn, uid, D, [{"task_id": x, "outcome": "carry"}], None)
    tasks.update_task(conn, x, uid, status="done")
    day = game.state(conn, uid, "2026-12-11")["day"]
    assert day["verdict"] == "cleared" and not day["cleared"] and _xp_sum(conn, uid) == 0  # its plan may still add quests


def test_a_carry_only_day_closed_by_the_user_with_its_quest_done_is_cleared(conn, uid, monkeypatch):
    _clock(monkeypatch, 2026, 12, 11)
    x = _task(conn, uid, "x")
    game.plan(conn, uid, D, [{"task_id": x, "area_id": None}], [])
    game.close_day(conn, uid, D, [{"task_id": x, "outcome": "carry"}], None)
    tasks.update_task(conn, x, uid, status="done")
    assert not game.day_of(conn, uid, "2026-12-11")["cleared"]
    closed = game.close_day(conn, uid, "2026-12-11", [], "done")
    assert closed["cleared"] and closed["closed_by"] == "user" and closed["xp_today"] == 10


def test_carry_makes_a_quest_on_the_next_day_once(conn, uid):
    t = _task(conn, uid, "a")
    game.plan(conn, uid, D, [{"task_id": t, "area_id": None}], [])
    game.plan(conn, uid, "2026-12-11", [{"task_id": t, "area_id": None}], [])
    r = game.close_day(conn, uid, D, [{"task_id": t, "outcome": "carry"}], "ok")
    assert r["closed"] and r["closed_by"] == "user" and r["summary"] == "ok" and r["xp_today"] == 0
    assert len(game.day_of(conn, uid, "2026-12-11")["quests"]) == 1


def test_closing_twice_replaces_only_the_summary(conn, uid):
    t = _task(conn, uid, "a")
    game.plan(conn, uid, D, [{"task_id": t, "area_id": None}], [])
    game.close_day(conn, uid, D, [{"task_id": t, "outcome": "drop"}], "first")
    r = game.close_day(conn, uid, D, [{"task_id": t, "outcome": "carry"}], "second", closed_by="auto")
    assert r["summary"] == "second" and r["closed_by"] == "user" and r["quests"][0]["outcome"] == "dropped"
    assert game.day_of(conn, uid, "2026-12-11")["quests"] == []
    with pytest.raises(game.GameError):
        game.plan(conn, uid, D, [{"task_id": t, "area_id": None}], [])


def test_a_quest_whose_task_is_gone_needs_no_resolution(conn, uid):
    t = _task(conn, uid, "a")
    game.plan(conn, uid, D, [{"task_id": t, "area_id": None}], [])
    conn.execute("DELETE FROM tasks WHERE id = ?", (t,))
    conn.commit()
    assert game.close_day(conn, uid, D, [], None)["quests"] == []


def _delete(conn, *ids):
    for task_id in ids:
        assert tasks.delete_task(conn, task_id)


def test_an_open_quest_whose_task_is_deleted_leaves_the_day_which_then_clears(conn, uid):
    done, gone = _task(conn, uid, "a", True), _task(conn, uid, "b")
    game.plan(conn, uid, D, [{"task_id": done}, {"task_id": gone}], [])
    _delete(conn, gone)
    s = game.state(conn, uid, D)
    assert [q["title"] for q in s["day"]["quests"]] == ["a"]
    assert s["day"]["verdict"] == "cleared" and s["day"]["cleared"] and s["hero"]["xp"] == 10
    assert game.state(conn, uid, D)["hero"]["xp"] == 10  # paid once


def test_closing_a_day_after_a_quests_task_is_deleted_clears_it_too(conn, uid):
    done, gone = _task(conn, uid, "a", True), _task(conn, uid, "b")
    game.plan(conn, uid, D, [{"task_id": done}, {"task_id": gone}], [])
    _delete(conn, gone)
    day = game.close_day(conn, uid, D, [], None)
    assert day["cleared"] and day["xp_today"] == 10


def test_a_day_whose_every_quest_was_deleted_is_not_cleared(conn, uid):
    gone = _task(conn, uid, "a")
    game.plan(conn, uid, D, [{"task_id": gone}], [])
    _delete(conn, gone)
    s = game.state(conn, uid, D)
    assert s["day"]["quests"] == [] and not s["day"]["cleared"] and s["hero"]["xp"] == 0


def test_a_done_quest_and_a_closed_days_quests_stay_when_their_tasks_are_deleted(conn, uid):
    done, dropped = _task(conn, uid, "a", True), _task(conn, uid, "b")
    game.plan(conn, uid, D, [{"task_id": done}, {"task_id": dropped}], [])
    game.close_day(conn, uid, D, [{"task_id": dropped, "outcome": "drop"}], None)
    _delete(conn, done, dropped)
    assert [q["outcome"] for q in game.state(conn, uid, D)["day"]["quests"]] == ["done", "dropped"]


def test_a_later_day_is_not_cleared_early_by_a_deleted_quest(conn, uid):
    done, gone = _task(conn, uid, "a"), _task(conn, uid, "b")
    game.plan(conn, uid, "2026-12-11", [{"task_id": done}, {"task_id": gone}], [])
    tasks.update_task(conn, done, uid, status="done")
    _delete(conn, gone)
    game.state(conn, uid, D)
    assert not game.day_of(conn, uid, "2026-12-11")["cleared"]


def test_days_before_yesterday_close_themselves_and_their_quests_lapse(conn, uid):
    t = _task(conn, uid, "a")
    game.plan(conn, uid, "2026-12-08", [{"task_id": t, "area_id": None}], [])
    game.settle(conn, uid, D)
    day = game.day_of(conn, uid, "2026-12-08")
    assert day["closed"] and day["closed_by"] == "auto" and day["quests"][0]["outcome"] == "lapsed"
    assert [w["task_id"] for w in game.waiting(conn, uid, D)] == [t]
    conn.execute("UPDATE tasks SET status = 'done' WHERE id = ?", (t,))
    assert game.waiting(conn, uid, D) == []
    assert game.waiting(conn, uid, "2026-12-20") == []


def test_a_lapsed_quest_planned_again_today_is_not_still_waiting(conn, uid):
    t = _task(conn, uid, "a")
    game.plan(conn, uid, "2026-12-08", [{"task_id": t, "area_id": None}], [])
    game.settle(conn, uid, D)
    assert [w["task_id"] for w in game.waiting(conn, uid, D)] == [t]
    game.plan(conn, uid, D, [{"task_id": t, "area_id": None}], [])
    assert game.waiting(conn, uid, D) == []
    assert [q["task_id"] for q in game.state(conn, uid, D)["day"]["quests"]] == [t]


class _UserClosesMeanwhile:
    """A connection on which the user closes the day between settle's look for stale days and its update."""

    def __init__(self, conn, day):
        self._conn, self._day, self.fired = conn, day, False

    def __getattr__(self, name):
        return getattr(self._conn, name)

    def __enter__(self):
        return self._conn.__enter__()

    def __exit__(self, *exc):
        return self._conn.__exit__(*exc)

    def execute(self, sql, params=()):
        cur = self._conn.execute(sql, params)
        if not self.fired and "closed_at IS NULL AND day <" in sql:
            self.fired = True
            rows = cur.fetchall()
            game.close_day(self._conn, params[0], self._day, [], "mine")
            return _Rows(rows)
        return cur


class _Rows(list):
    def fetchall(self):
        return list(self)


def test_settle_never_turns_a_users_close_into_an_auto_one(conn, uid):
    game.plan(conn, uid, "2026-12-08", [], [])
    racing = _UserClosesMeanwhile(conn, "2026-12-08")
    game.settle(racing, uid, D)
    assert racing.fired
    day = game.day_of(conn, uid, "2026-12-08")
    assert day["closed_by"] == "user" and day["summary"] == "mine"


def test_yesterday_stays_open_for_a_late_debrief(conn, uid):
    t = _task(conn, uid, "a")
    game.plan(conn, uid, "2026-12-09", [{"task_id": t, "area_id": None}], [])
    game.settle(conn, uid, D)
    day = game.day_of(conn, uid, "2026-12-09")
    assert not day["closed"] and day["quests"][0]["outcome"] is None
    with pytest.raises(game.GameError):
        game.settle(conn, uid, "2026-W50-4")


def test_a_cleared_day_pays_the_hero_and_each_area_once(conn, uid):
    health = game.set_area(conn, uid, "Health")["id"]
    ids = [_task(conn, uid, n, True) for n in "abc"]
    day = game.plan(conn, uid, D, [{"task_id": ids[0], "area_id": health}, {"task_id": ids[1], "area_id": "health"},
                                   {"task_id": ids[2], "area_id": None}], [])
    assert _ledger(conn) == {f"day:{day['id']}": (None, 10), f"day:{day['id']}:{health}": (health, 5)}
    game.plan(conn, uid, D, [{"task_id": _task(conn, uid, "d", True), "area_id": health}], [])
    game.close_day(conn, uid, D, [], None)
    assert len(_ledger(conn)) == 2
    assert game.close_day(conn, uid, D, [], None)["xp_today"] == 15


def test_a_carry_onto_a_closed_day_lapses_at_once_and_waits(conn, uid):
    t = _task(conn, uid, "a")
    game.plan(conn, uid, "2026-12-08", [{"task_id": t, "area_id": None}], [])
    game.close_day(conn, uid, "2026-12-09", [], None)
    before = game.day_of(conn, uid, "2026-12-09")["verdict"]
    game.close_day(conn, uid, "2026-12-08", [{"task_id": t, "outcome": "carry"}], None)
    nxt = game.day_of(conn, uid, "2026-12-09")
    assert nxt["quests"][0]["outcome"] == "lapsed" and nxt["verdict"] == before
    assert [w["task_id"] for w in game.waiting(conn, uid, D)] == [t]


def test_malformed_resolutions_and_ids_are_game_errors(conn, uid):
    for bad in (["x"], [{"task_id": [1], "outcome": "drop"}], [{"outcome": "drop"}],
                [{"task_id": "t", "outcome": ["drop"]}]):
        with pytest.raises(game.GameError):
            game.close_day(conn, uid, D, bad, None)
    with pytest.raises(game.GameError):
        game.plan(conn, uid, D, [], [[1]])
    with pytest.raises(game.GameError):
        game.plan(conn, uid, D, [{"task_id": _task(conn, uid, "a"), "area_id": [1]}], [])


def test_no_resolutions_at_all_means_none(conn, uid):
    assert game.close_day(conn, uid, D, None, None)["closed"]


# ---- the hook: finishing a task closes its quests ----

def _xp_sum(conn, user_id):
    return conn.execute("SELECT COALESCE(SUM(xp), 0) FROM xp_ledger WHERE user_id = ?", (user_id,)).fetchone()[0]


def test_finishing_a_planned_task_clears_the_day(conn, uid):
    t = _task(conn, uid, "a")
    game.plan(conn, uid, D, [{"task_id": t, "area_id": None}], [])
    tasks.update_task(conn, t, uid, status="done")
    day = game.day_of(conn, uid, D)
    assert day["quests"][0]["outcome"] == "done" and day["quests"][0]["done_by"] == uid
    assert day["cleared"] and _xp_sum(conn, uid) == 10


def test_the_last_checklist_tick_clears_the_day(conn, uid):
    t = _task(conn, uid, "a")
    tasks.update_task(conn, t, uid, checklist=[{"id": "c1", "text": "one", "done": False}])
    game.plan(conn, uid, D, [{"task_id": t, "area_id": None}], [])
    tasks.update_task(conn, t, uid, check=("c1", True))
    assert game.day_of(conn, uid, D)["cleared"]


def test_reopen_and_finish_again_pays_once(conn, uid):
    t = _task(conn, uid, "a")
    game.plan(conn, uid, D, [{"task_id": t, "area_id": None}], [])
    tasks.update_task(conn, t, uid, status="done")
    paid = _xp_sum(conn, uid)
    tasks.update_task(conn, t, uid, done=False)
    assert game.day_of(conn, uid, D)["cleared"]
    tasks.update_task(conn, t, uid, status="done")
    assert _xp_sum(conn, uid) == paid == 10 and game.day_of(conn, uid, D)["cleared"]


def test_a_list_member_finishing_closes_marias_quest(settings, conn, uid):
    ana = add_user(settings, "ana")["id"]
    t = _task(conn, uid, "a")
    list_id = conn.execute("SELECT list_id FROM tasks WHERE id = ?", (t,)).fetchone()[0]
    lists.add_member(conn, list_id, ana)
    game.plan(conn, uid, D, [{"task_id": t, "area_id": None}], [])
    tasks.update_task(conn, t, ana, status="done")
    assert game.day_of(conn, uid, D)["quests"][0]["done_by"] == ana
    assert _xp_sum(conn, uid) == 10 and _xp_sum(conn, ana) == 0


def test_a_repeating_quest_still_makes_its_next_task(conn, uid):
    t = _task(conn, uid, "a")
    tasks.update_task(conn, t, uid, due_date="2026-12-10", repeat="FREQ=DAILY")
    game.plan(conn, uid, D, [{"task_id": t, "area_id": None}], [])
    tasks.update_task(conn, t, uid, status="done", finished_on=D)
    assert conn.execute("SELECT COUNT(*) FROM tasks").fetchone()[0] == 2
    assert game.day_of(conn, uid, D)["cleared"]


def test_finishing_with_no_game_rows_writes_nothing(conn, uid):
    t = _task(conn, uid, "a")
    before = [conn.execute(f"SELECT COUNT(*) FROM {n}").fetchone()[0]
              for n in ("days", "day_quests", "xp_ledger", "game_profiles")]
    tasks.update_task(conn, t, uid, status="done")
    after = [conn.execute(f"SELECT COUNT(*) FROM {n}").fetchone()[0]
             for n in ("days", "day_quests", "xp_ledger", "game_profiles")]
    assert after == before


def test_a_finish_at_night_counts_on_the_users_day(conn, uid, monkeypatch):
    class Fixed(datetime):
        @classmethod
        def now(cls, tz=None):
            return datetime(2026, 12, 11, 2, 30, tzinfo=timezone.utc).astimezone(tz)

    monkeypatch.setattr(game, "datetime", Fixed)
    game.update_profile(conn, uid, time_zone="America/New_York")
    t = _task(conn, uid, "a")
    game.plan(conn, uid, D, [{"task_id": t, "area_id": None}], [])
    tasks.update_task(conn, t, uid, status="done")
    days = {r[0] for r in conn.execute("SELECT day FROM xp_ledger WHERE user_id = ?", (uid,))}
    assert days == {"2026-12-10"}


# ---- bosses, tracker weeks, encounters ----

def _boss_task(conn, uid, title="Ship it", steps=4):
    t = _task(conn, uid, title)
    tasks.update_task(conn, t, uid, checklist=[{"id": f"c{i}", "text": f"s{i}", "done": False} for i in range(steps)])
    return tasks.get_task(conn, t)


def test_a_boss_needs_steps_and_an_end(conn, uid):
    game.set_area(conn, uid, "Work")
    plain = tasks.get_task(conn, _task(conn, uid, "plain"))
    with pytest.raises(game.GameError, match="checklist"):
        game.start_boss(conn, uid, plain, "Work", D)
    done = _boss_task(conn, uid, "finished")
    tasks.update_task(conn, done["id"], uid, status="done")
    with pytest.raises(game.GameError, match="done"):
        game.start_boss(conn, uid, tasks.get_task(conn, done["id"]), "Work", D)
    rep = _boss_task(conn, uid, "weekly")
    tasks.update_task(conn, rep["id"], uid, due_date="2026-12-14", repeat="FREQ=WEEKLY;BYDAY=MO")
    with pytest.raises(game.GameError, match="end"):
        game.start_boss(conn, uid, tasks.get_task(conn, rep["id"]), "Work", D)
    assert conn.execute("SELECT COUNT(*) FROM bosses").fetchone()[0] == 0


def test_one_active_boss_per_area(conn, uid):
    game.set_area(conn, uid, "Work")
    a, b = _boss_task(conn, uid, "A"), _boss_task(conn, uid, "B")
    view = game.start_boss(conn, uid, a, "Work", D)
    assert view["status"] == "active" and view["hp"] == 4 and view["max_hp"] == 4
    assert view["ended_at"] is None and view["deadline_at"] is None
    with pytest.raises(game.GameError, match="Work"):
        game.start_boss(conn, uid, b, "Work", D)
    game.set_area(conn, uid, "Body")
    with pytest.raises(game.GameError, match="already a boss"):
        game.start_boss(conn, uid, a, "Body", D)
    tasks.update_task(conn, a["id"], uid, check=("c0", True))
    row = conn.execute("SELECT * FROM bosses").fetchone()
    assert game.boss_view(conn, row)["hp"] == 3
    retired = game.retire_boss(conn, uid, a["id"])
    assert retired["status"] == "retired" and retired["ended_at"] and _xp_sum(conn, uid) == 0
    assert game.start_boss(conn, uid, b, "Work", D)["status"] == "active"
    with pytest.raises(game.NotFound):
        game.retire_boss(conn, uid, a["id"])


@pytest.mark.parametrize(("difficulty", "expected"), [("easy", 13), ("medium", 25), ("hard", 38)])
def test_boss_difficulty_scales_the_xp_award(conn, uid, difficulty, expected):
    game.set_area(conn, uid, "Work")
    task = _boss_task(conn, uid, steps=1)
    boss = game.start_boss(conn, uid, task, "Work", D, difficulty=difficulty)

    tasks.update_task(conn, task["id"], uid, status="done")

    assert conn.execute("SELECT xp FROM xp_ledger WHERE source = 'boss' AND source_key = ?",
                        (boss["id"],)).fetchone()["xp"] == expected


def test_a_timed_boss_fails_on_expiry_and_does_not_award_xp(conn, uid, monkeypatch):
    game.set_area(conn, uid, "Work")
    task = _boss_task(conn, uid, "Timed", steps=2)
    monkeypatch.setattr(game, "_stamp", lambda: "2026-12-10T12:00:00Z")
    boss = game.start_boss(conn, uid, task, "Work", D, time_limit_hours=2)
    assert boss["deadline_at"] == "2026-12-10T14:00:00Z"

    monkeypatch.setattr(game, "_stamp", lambda: "2026-12-10T14:00:00Z")
    state = game.state(conn, uid, D)
    failed = conn.execute("SELECT * FROM bosses WHERE id = ?", (boss["id"],)).fetchone()
    assert game.boss_view(conn, failed)["status"] == "failed"
    assert failed["ended_at"] == "2026-12-10T14:00:00Z"
    assert state["bosses"] == [] and state["failed_bosses"][0]["id"] == boss["id"]
    assert tasks.get_task(conn, task["id"])["status"] == "new"
    assert _xp_sum(conn, uid) == 0


def test_starting_a_boss_fails_an_expired_boss_before_checking_the_area(conn, uid, monkeypatch):
    game.set_area(conn, uid, "Work")
    first, second = _boss_task(conn, uid, "First"), _boss_task(conn, uid, "Second")
    monkeypatch.setattr(game, "_stamp", lambda: "2026-12-10T12:00:00Z")
    old = game.start_boss(conn, uid, first, "Work", D, time_limit_hours=1)
    monkeypatch.setattr(game, "_stamp", lambda: "2026-12-10T13:00:00Z")

    replacement = game.start_boss(conn, uid, second, "Work", D)

    assert replacement["status"] == "active"
    assert conn.execute("SELECT status FROM bosses WHERE id = ?", (old["id"],)).fetchone()[0] == "failed"


def test_retake_reactivates_the_same_boss_with_a_fresh_optional_deadline(conn, uid, monkeypatch):
    game.set_area(conn, uid, "Work")
    task = _boss_task(conn, uid, "Retake", steps=2)
    monkeypatch.setattr(game, "_stamp", lambda: "2026-12-10T12:00:00Z")
    boss = game.start_boss(conn, uid, task, "Work", D, time_limit_hours=1)
    monkeypatch.setattr(game, "_stamp", lambda: "2026-12-10T13:00:00Z")
    game.settle(conn, uid, D)

    retaken = game.retake_boss(conn, uid, task["id"], time_limit_hours=3)

    assert retaken["id"] == boss["id"]
    assert retaken["status"] == "active" and retaken["deadline_at"] == "2026-12-10T16:00:00Z"
    assert game.state(conn, uid, D)["failed_bosses"] == []
    assert tasks.get_task(conn, task["id"])["status"] == "new"

    monkeypatch.setattr(game, "_stamp", lambda: "2026-12-10T16:00:00Z")
    game.settle(conn, uid, D)
    untimed = game.retake_boss(conn, uid, task["id"])
    assert untimed["id"] == boss["id"] and untimed["deadline_at"] is None


def test_retaking_a_late_completed_boss_reopens_its_task_and_resets_its_steps(conn, uid, monkeypatch):
    game.set_area(conn, uid, "Work")
    task = _boss_task(conn, uid, "Late", steps=2)
    monkeypatch.setattr(game, "_stamp", lambda: "2026-12-10T12:00:00Z")
    boss = game.start_boss(conn, uid, task, "Work", D, time_limit_hours=1)
    monkeypatch.setattr(game, "_stamp", lambda: "2026-12-10T13:00:00Z")
    tasks.update_task(conn, task["id"], uid, status="done")
    assert game.state(conn, uid, D)["failed_bosses"][0]["id"] == boss["id"]

    retaken = game.retake_boss(conn, uid, task["id"], time_limit_hours=2)

    reopened = tasks.get_task(conn, task["id"])
    assert retaken["status"] == "active" and retaken["hp"] == retaken["max_hp"] == 2
    assert reopened["status"] == "new" and all(not item["done"] for item in reopened["checklist"])


def test_retake_fails_when_another_boss_is_active_in_the_same_area(conn, uid, monkeypatch):
    game.set_area(conn, uid, "Work")
    overdue_task, active_task = _boss_task(conn, uid, "Overdue"), _boss_task(conn, uid, "Active")
    monkeypatch.setattr(game, "_stamp", lambda: "2026-12-10T12:00:00Z")
    overdue = game.start_boss(conn, uid, overdue_task, "Work", D, time_limit_hours=1)
    monkeypatch.setattr(game, "_stamp", lambda: "2026-12-10T13:00:00Z")
    game.settle(conn, uid, D)
    game.start_boss(conn, uid, active_task, "Work", D)

    with pytest.raises(game.Conflict, match="active boss"):
        game.retake_boss(conn, uid, overdue_task["id"])
    assert conn.execute("SELECT status FROM bosses WHERE id = ?", (overdue["id"],)).fetchone()[0] == "failed"


def test_changing_a_boss_timer_resets_it_from_now_or_removes_it(conn, uid, monkeypatch):
    game.set_area(conn, uid, "Work")
    task = _boss_task(conn, uid, "Timer")
    monkeypatch.setattr(game, "_stamp", lambda: "2026-12-10T12:00:00Z")
    boss = game.start_boss(conn, uid, task, "Work", D, time_limit_hours=5)

    monkeypatch.setattr(game, "_stamp", lambda: "2026-12-10T13:00:00Z")
    changed = game.modify_boss_timer(conn, uid, task["id"], 2)
    assert changed["id"] == boss["id"] and changed["deadline_at"] == "2026-12-10T15:00:00Z"

    removed = game.modify_boss_timer(conn, uid, task["id"], None)
    assert removed["id"] == boss["id"] and removed["deadline_at"] is None


def test_an_expired_boss_timer_cannot_be_edited_instead_of_retaken(conn, uid, monkeypatch):
    game.set_area(conn, uid, "Work")
    task = _boss_task(conn, uid, "Timer")
    monkeypatch.setattr(game, "_stamp", lambda: "2026-12-10T12:00:00Z")
    boss = game.start_boss(conn, uid, task, "Work", D, time_limit_hours=1)
    monkeypatch.setattr(game, "_stamp", lambda: "2026-12-10T13:00:00Z")

    with pytest.raises(game.NotFound, match="No active boss"):
        game.modify_boss_timer(conn, uid, task["id"], 2)
    assert conn.execute("SELECT status FROM bosses WHERE id = ?", (boss["id"],)).fetchone()[0] == "failed"


def test_finishing_a_timed_boss_at_its_deadline_fails_instead_of_defeating_it(conn, uid, monkeypatch):
    area = game.set_area(conn, uid, "Work")["id"]
    task = _boss_task(conn, uid, "Late", steps=1)
    monkeypatch.setattr(game, "_stamp", lambda: "2026-12-10T12:00:00Z")
    boss = game.start_boss(conn, uid, task, "Work", D, time_limit_hours=1)
    monkeypatch.setattr(game, "_stamp", lambda: "2026-12-10T13:00:00Z")

    tasks.update_task(conn, task["id"], uid, status="done")

    row = conn.execute("SELECT * FROM bosses WHERE id = ?", (boss["id"],)).fetchone()
    assert game.boss_view(conn, row)["status"] == "failed"
    assert _ledger(conn) == {}
    assert conn.execute("SELECT area_id FROM bosses WHERE id = ?", (boss["id"],)).fetchone()[0] == area


@pytest.mark.parametrize("hours", [0, -1, 8761, True, 1.5])
def test_a_boss_time_limit_must_be_whole_hours_in_range(conn, uid, hours):
    game.set_area(conn, uid, "Work")
    task = _boss_task(conn, uid, "Timed", steps=1)
    with pytest.raises(game.GameError, match="time_limit_hours"):
        game.start_boss(conn, uid, task, "Work", D, time_limit_hours=hours)
    assert conn.execute("SELECT COUNT(*) FROM bosses").fetchone()[0] == 0


def test_ticking_every_step_defeats_the_boss_and_pays_once(conn, uid):
    area = game.set_area(conn, uid, "Work")["id"]
    t = _boss_task(conn, uid)
    boss = game.start_boss(conn, uid, t, "Work", D)
    for i in range(4):
        tasks.update_task(conn, t["id"], uid, check=(f"c{i}", True))
    view = game.boss_view(conn, conn.execute("SELECT * FROM bosses").fetchone())
    assert view["status"] == "defeated" and view["hp"] == 0 and view["max_hp"] == 4 and view["ended_at"]
    assert _ledger(conn) == {boss["id"]: (area, 40)}
    tasks.update_task(conn, t["id"], uid, done=False)
    tasks.update_task(conn, t["id"], uid, status="done")
    assert _xp_sum(conn, uid) == 40


def test_a_boss_whose_task_is_gone_is_retired(conn, uid):
    game.set_area(conn, uid, "Work")
    t = _boss_task(conn, uid)
    game.start_boss(conn, uid, t, "Work", D)
    conn.execute("DELETE FROM tasks WHERE id = ?", (t["id"],))
    conn.commit()
    game.settle(conn, uid, D)
    row = conn.execute("SELECT * FROM bosses").fetchone()
    assert row["status"] == "retired" and row["task_id"] is None and row["ended_at"]
    assert game.boss_view(conn, row)["status"] == "retired"
    assert _xp_sum(conn, uid) == 0


def test_a_daily_tracker_met_five_days_pays_the_week_once(conn, uid):
    area = game.set_area(conn, uid, "Mind")["id"]
    tid = game.set_tracker(conn, uid, "Pages", unit="pages", direction="at_least", target=5, period="day",
                           week_days=5, area="Mind")["id"]
    paid = [game.log_tracker(conn, uid, tid, 5, f"2026-12-{d:02d}")["xp"] for d in (7, 8, 9, 10, 11)]
    assert paid == [0, 0, 0, 0, 15]
    assert game.log_tracker(conn, uid, tid, 1, "2026-12-12")["xp"] == 0
    assert _ledger(conn) == {f"{tid}:2026-W50": (area, 15)}
    assert game.log_tracker(conn, uid, tid, 5, "2026-12-14")["xp"] == 0  # next week starts over


def _born(conn, tracker_id, day="2026-01-01"):
    conn.execute("UPDATE trackers SET created_at = ? WHERE id = ?", (f"{day}T00:00:00Z", tracker_id))
    conn.commit()


def _paid(conn):
    return {k.split(":")[0] for k in _ledger(conn)}


def test_an_at_most_tracker_is_judged_only_on_closed_days(conn, uid):
    reels = game.set_tracker(conn, uid, "Reels", unit="minutes", direction="at_most", target=60, period="day", week_days=1)["id"]
    chat = game.set_tracker(conn, uid, "Chat", unit="minutes", direction="at_most", target=60, period="day", week_days=1)["id"]
    _born(conn, reels)
    _born(conn, chat)
    assert game.log_tracker(conn, uid, reels, 20, D)["xp"] == 0
    assert game.log_tracker(conn, uid, chat, 20, D)["xp"] == 0
    assert _xp_sum(conn, uid) == 0  # not closed yet
    with pytest.raises(game.NotFound):
        game.close_day(conn, uid, D, [], None, tracker_amounts=[{"tracker_id": "nope", "amount": 1}])
    with pytest.raises(game.GameError):
        game.close_day(conn, uid, D, [], None, tracker_amounts=[{"tracker_id": reels, "amount": 0}])
    game.close_day(conn, uid, D, [], None,
                   tracker_amounts=[{"tracker_id": reels, "amount": 50}, {"tracker_id": chat, "amount": 25}])
    assert _ledger(conn) == {f"{chat}:2026-W50": (None, 15)}  # reels 70 > 60; chat 45 counts
    assert game._totals(conn, reels, D)[0] == 70
    game.log_tracker(conn, uid, reels, 5, "2026-12-02")
    game.log_tracker(conn, uid, reels, -5, "2026-12-02")
    game.close_day(conn, uid, "2026-12-02", [], None)
    assert f"{reels}:2026-W49" in _ledger(conn)  # a quiet closed day is a hit


def test_a_new_tracker_is_not_paid_for_weeks_before_it_existed(conn, uid):
    for d in ("2026-11-09", "2026-11-16", "2026-11-23", "2026-11-30"):
        game.close_day(conn, uid, d, [], None)
    tid = game.set_tracker(conn, uid, "Reels", unit="minutes", direction="at_most", target=60, period="day", week_days=1)["id"]
    _born(conn, tid, D)
    game.settle(conn, uid, D)
    assert _xp_sum(conn, uid) == 0
    game.close_day(conn, uid, D, [], None)
    assert _paid(conn) == {tid}  # the day it began counts


def test_auto_closed_days_never_count_for_an_at_most_tracker(conn, uid):
    tid = game.set_tracker(conn, uid, "Reels", unit="minutes", direction="at_most", target=60, period="day", week_days=1)["id"]
    _born(conn, tid)
    game.plan(conn, uid, "2026-12-01", [], [])
    game.settle(conn, uid, D)
    assert conn.execute("SELECT closed_by FROM days WHERE day = '2026-12-01'").fetchone()[0] == "auto"
    assert _xp_sum(conn, uid) == 0


def test_encounters_are_capped_and_need_a_web_link(conn, uid):
    game.set_area(conn, uid, "Mind")
    item = {"title": "Read", "url": "https://example.com/a", "kind": "advance", "area_id": "Mind", "minutes": 10, "why": "fits"}
    for bad in ({**item, "url": "javascript:alert(1)"}, {**item, "url": "ftp://x"}, {**item, "minutes": 45},
                {**item, "kind": "other"}, {**item, "title": ""}):
        with pytest.raises(game.GameError):
            game.offer_encounters(conn, uid, D, [bad])
    out = game.offer_encounters(conn, uid, D, [item, {**item, "kind": "explore", "area_id": None}])
    assert [e["state"] for e in out] == ["offered", "offered"] and out[0]["area_id"] and out[1]["area_id"] is None
    with pytest.raises(game.GameError, match="At most 2"):
        game.offer_encounters(conn, uid, D, [item])
    game.update_profile(conn, uid, settings={"encounters_per_day": 1})
    with pytest.raises(game.GameError):
        game.offer_encounters(conn, uid, "2026-12-11", [item, item])
    assert len(game.offer_encounters(conn, uid, "2026-12-11", [item])) == 1
    assert conn.execute("SELECT COUNT(*) FROM encounters").fetchone()[0] == 3


def test_yesterdays_offered_encounter_expires_but_doing_it_still_pays(conn, uid):
    area = game.set_area(conn, uid, "Mind")["id"]
    item = {"title": "Read", "url": "http://example.com", "kind": "advance", "area_id": "Mind", "minutes": 10}
    e1, e2 = game.offer_encounters(conn, uid, "2026-12-09", [item, {**item, "title": "Other"}])
    game.update_encounter(conn, uid, e2["id"], "taken")
    game.settle(conn, uid, D)
    assert {r["id"]: r["state"] for r in conn.execute("SELECT * FROM encounters")} == {e1["id"]: "expired", e2["id"]: "expired"}
    done = game.update_encounter(conn, uid, e1["id"], "done")
    assert done["state"] == "done" and done["xp"] == 5
    assert game.update_encounter(conn, uid, e1["id"], "done")["xp"] == 0
    assert {k: v for k, v in _ledger(conn).items()} == {e1["id"]: (area, 5)}
    with pytest.raises(game.GameError):
        game.update_encounter(conn, uid, e1["id"], "skipped")
    with pytest.raises(game.GameError):
        game.update_encounter(conn, uid, e2["id"], "taken")

    with pytest.raises(game.NotFound):
        game.update_encounter(conn, uid, "nope", "done")


def test_encounter_feedback_is_kept_in_any_state(conn, uid):
    item = {"title": "Read", "url": "https://example.com", "kind": "explore"}
    e = game.offer_encounters(conn, uid, D, [item])[0]
    assert e["minutes"] == 20
    assert game.update_encounter(conn, uid, e["id"], "taken", 1)["feedback"] == 1
    assert game.update_encounter(conn, uid, e["id"], "done")["feedback"] == 1  # keep
    assert game.update_encounter(conn, uid, e["id"], None, -1)["feedback"] == -1  # even when done
    assert game.update_encounter(conn, uid, e["id"], None, None)["feedback"] is None
    with pytest.raises(game.GameError):
        game.update_encounter(conn, uid, e["id"], None, 2)
    with pytest.raises(game.GameError):
        game.update_encounter(conn, uid, e["id"], "bogus")


def test_a_skipped_encounter_can_still_be_done_once(conn, uid):
    e = game.offer_encounters(conn, uid, D, [{"title": "Read", "url": "https://example.com", "kind": "advance"}])[0]
    game.update_encounter(conn, uid, e["id"], "skipped")
    assert game.update_encounter(conn, uid, e["id"], "done")["xp"] == 5
    assert _xp_sum(conn, uid) == 5


def test_an_ended_boss_reports_its_stored_steps_not_the_live_checklist(conn, uid):
    game.set_area(conn, uid, "Work")
    t = _boss_task(conn, uid, steps=4)
    game.start_boss(conn, uid, t, "Work", D)
    game.retire_boss(conn, uid, t["id"])
    tasks.update_task(conn, t["id"], uid, checklist=[{"id": "x", "text": "x", "done": True}])
    view = game.boss_view(conn, conn.execute("SELECT * FROM bosses").fetchone())
    assert (view["status"], view["hp"], view["max_hp"]) == ("retired", 4, 4)


def test_state_of_a_new_player(conn, uid):
    s = game.state(conn, uid, D)
    assert s["today"] == D and s["daily_quest_count"] == 3 and s["time_zone"] is None
    assert (s["hero"]["level"], s["hero"]["xp"], s["hero"]["need"], s["hero"]["roman"]) == (1, 0, 30, "I")
    assert s["compound"] == {"cleared_days": 0, "value": 1.0, "label": "×1.00"}
    assert s["knight"] == {"class": "knight", "armor": "leather", "props": [], "pose": "idle",
                           "chapter": "On the road", "fire": "steady", "celebrate": None}
    assert s["day"]["quests"] == [] and s["areas"] == [] and s["trackers"] == [] and s["bosses"] == []
    assert s["streak"] == {"streak": 0, "best": 0, "shields": 0}


def test_a_new_class_starts_at_level_1_and_the_rest_stays(conn, uid):
    conn.execute("INSERT INTO xp_ledger (user_id, source, source_key, xp, day) VALUES (?, 'day', 'x', 95, ?)", (uid, D))
    conn.commit()
    before = game.state(conn, uid, D)
    assert before["settings"]["hero_class"] is None and before["knight"]["class"] == "knight"
    assert (before["hero"]["level"], before["hero"]["xp"]) == (3, 95)
    game.update_profile(conn, uid, settings={"hero_class": "archer"})
    after = game.state(conn, uid, D)
    assert after["knight"]["class"] == "archer" and after["knight"]["chapter"] == "Wayfarer"
    assert (after["hero"]["level"], after["hero"]["xp"]) == (1, 0)  # the archer's own: the knight's XP stays his
    for key in ("streak", "areas", "compound", "day", "rewards"):
        assert after[key] == before[key]
    assert after["knight"]["armor"] == before["knight"]["armor"]


def test_a_stored_class_this_server_doesnt_know_is_the_knight(conn, uid):
    game.profile(conn, uid)
    with conn:
        conn.execute("UPDATE game_profiles SET settings = ? WHERE user_id = ?", ('{"hero_class": "bard", "nudges": "off"}', uid))
    state = game.state(conn, uid, D)
    assert state["knight"]["class"] == "knight" and state["settings"]["nudges"] == "off"


def test_state_after_a_cleared_day(conn, uid):
    t = _task(conn, uid, "a", True)
    game.plan(conn, uid, D, [{"task_id": t, "area_id": None}], [])
    s = game.state(conn, uid, D)
    assert s["hero"]["xp"] == 10 and s["compound"]["label"] == "×1.01" and s["knight"]["pose"] == "victory"
    q = s["day"]["quests"][0]
    assert q["status"] == "done" and q["list_id"]
    assert s["recent_days"] == [{"day": D, "verdict": "cleared", "summary": None}]
    conn.execute("DELETE FROM tasks WHERE id = ?", (t,))
    conn.commit()
    q = game.state(conn, uid, D)["day"]["quests"][0]
    assert q["status"] is None and q["list_id"] is None


def test_the_knight_celebrates_a_cleared_day_and_a_boss_before_it(conn, uid):
    work = game.set_area(conn, uid, "Work")["id"]
    t = _task(conn, uid, "a", True)
    game.plan(conn, uid, D, [{"task_id": t, "area_id": work}], [])
    assert game.state(conn, uid, D)["knight"]["celebrate"] == {"kind": "day", "event": f"day:{D}", "xp": 15}
    boss = _boss_task(conn, uid, steps=2)
    first = game.start_boss(conn, uid, boss, "Work", D)["id"]
    for step in range(2):
        tasks.update_task(conn, boss["id"], uid, check=(f"c{step}", True))
    conn.execute("UPDATE xp_ledger SET day = ? WHERE source = 'boss'", (D,))  # paid on the real today
    conn.commit()
    knight = game.state(conn, uid, D)["knight"]
    assert knight["celebrate"] == {"kind": "boss", "event": f"boss:{first}", "xp": 30}
    assert (knight["fire"], knight["pose"]) == ("roaring", "victory")
    # A second boss the same day is its own event, with its own XP.
    other = _boss_task(conn, uid, "Another", steps=1)
    second = game.start_boss(conn, uid, other, "Work", D)["id"]
    tasks.update_task(conn, other["id"], uid, status="done")
    conn.execute("UPDATE xp_ledger SET day = ? WHERE source = 'boss'", (D,))
    conn.commit()
    assert game.state(conn, uid, D)["knight"]["celebrate"] == {"kind": "boss", "event": f"boss:{second}", "xp": 25}


def _workouts(conn, uid, name="Workouts", target=2):
    return game.set_tracker(conn, uid, name, unit="count", direction="at_least", target=target, period="week")["id"]


def test_the_knight_celebrates_a_trackers_week(conn, uid):
    t = _workouts(conn, uid)
    game.log_tracker(conn, uid, t, 1, D)
    assert game.state(conn, uid, D)["knight"]["celebrate"] is None
    game.log_tracker(conn, uid, t, 1, D)
    knight = game.state(conn, uid, D)["knight"]
    assert knight["celebrate"] == {"kind": "tracker", "event": f"tracker:{t}:2026-W50", "xp": 15, "name": "Workouts"}
    # Pages read "victory" as a boss or the day won: a tracker leaves the pose and the fire alone.
    assert knight["pose"] == "idle" and knight["fire"] == "steady"


def test_an_archived_trackers_week_is_not_celebrated(conn, uid):
    t = _workouts(conn, uid, target=1)
    game.log_tracker(conn, uid, t, 1, D)
    game.set_tracker(conn, uid, t, archived=True)
    assert game.state(conn, uid, D)["knight"]["celebrate"] is None


def test_the_later_of_the_day_and_a_trackers_week_is_named(conn, uid):
    t = _workouts(conn, uid, target=1)
    game.log_tracker(conn, uid, t, 1, D)
    game.plan(conn, uid, D, [{"task_id": _task(conn, uid, "a", True), "area_id": None}], [])
    assert game.state(conn, uid, D)["knight"]["celebrate"]["kind"] == "day"
    late = _workouts(conn, uid, "Reading", target=1)
    game.log_tracker(conn, uid, late, 1, D)
    assert game.state(conn, uid, D)["knight"]["celebrate"] == {
        "kind": "tracker", "event": f"tracker:{late}:2026-W50", "xp": 15, "name": "Reading"}


def test_a_trackers_week_paid_on_another_day_names_nothing_today(conn, uid):
    t = _workouts(conn, uid, target=1)
    game.log_tracker(conn, uid, t, 1, "2026-12-08")
    assert game.state(conn, uid, D)["knight"]["celebrate"] is None


def test_a_boss_and_a_trackers_week_the_later_one_is_named(conn, uid):
    game.set_area(conn, uid, "Work")
    early = _workouts(conn, uid, "Early", target=1)
    game.log_tracker(conn, uid, early, 1, D)
    boss = _boss_task(conn, uid, steps=1)
    first = game.start_boss(conn, uid, boss, "Work", D)["id"]
    tasks.update_task(conn, boss["id"], uid, status="done")
    conn.execute("UPDATE xp_ledger SET day = ? WHERE source = 'boss'", (D,))  # paid on the real today
    conn.commit()
    assert game.state(conn, uid, D)["knight"]["celebrate"]["event"] == f"boss:{first}"
    late = _workouts(conn, uid, "Late", target=1)
    game.log_tracker(conn, uid, late, 1, D)
    assert game.state(conn, uid, D)["knight"]["celebrate"]["event"] == f"tracker:{late}:2026-W50"


def test_a_day_says_whether_it_was_planned(conn, uid):
    assert game.state(conn, uid, D)["day"]["planned"] is False
    game.plan(conn, uid, D, [{"task_id": _task(conn, uid, "a"), "area_id": None}], [])
    assert game.state(conn, uid, D)["day"]["planned"] is True


def test_the_fire_burns_low_after_a_broken_streak(conn, uid):
    for day in ("2026-12-01", "2026-12-02"):
        game.plan(conn, uid, day, [{"task_id": _task(conn, uid, day, True), "area_id": None}], [])
    assert game.state(conn, uid, "2026-12-03")["knight"]["fire"] == "steady"
    assert game.state(conn, uid, "2026-12-09")["knight"]["fire"] == "embers"


def test_state_pose_is_rest_for_a_closed_uncleared_day(conn, uid):
    game.close_day(conn, uid, D, [], None)
    assert game.state(conn, uid, D)["knight"]["pose"] == "rest"


def test_state_counts_progress_per_area_for_the_week_month_and_year(conn, uid):
    game.set_area(conn, uid, "Work", emoji="w")
    game.set_area(conn, uid, "Old", archived=True)
    for day, names in (("2026-12-10", "ab"), ("2026-12-01", "cd"), ("2026-03-02", "e")):
        ids = [_task(conn, uid, n, True) for n in names]
        game.plan(conn, uid, day, [{"task_id": i, "area_id": "Work"} for i in ids], [])
    s = game.state(conn, uid, D)
    assert [a["name"] for a in s["areas"]] == ["Work"]
    a = s["areas"][0]
    assert a["xp"] == 15 and (a["week"], a["month"], a["year"]) == (
        {"quests_done": 2, "xp": 5}, {"quests_done": 4, "xp": 10}, {"quests_done": 5, "xp": 15})
    assert (a["level"], a["into"], a["need"], a["roman"]) == (1, 15, 30, "I")
    assert s["hero"]["xp"] == 45 and s["compound"]["cleared_days"] == 3


def test_state_tracker_totals_and_week_met(conn, uid):
    tid = game.set_tracker(conn, uid, "Pages", unit="pages", direction="at_least", target=5, period="day", week_days=1)["id"]
    s = game.state(conn, uid, D)["trackers"][0]
    assert (s["today_total"], s["week_total"], s["week_met"], s["day_hit"]) == (0, 0, False, False)
    game.log_tracker(conn, uid, tid, 5, D)
    game.close_day(conn, uid, D, [], None)
    s = game.state(conn, uid, D)["trackers"][0]
    assert (s["today_total"], s["week_total"], s["week_met"], s["day_hit"]) == (5, 5, True, True)
    assert s["id"] == tid and s["name"] == "Pages"


def test_rewards_unlock_at_their_level(conn, uid):
    game.set_area(conn, uid, "Work")
    game.update_profile(conn, uid, settings={"rewards": [
        {"id": "r1", "level": 2, "text": "A coffee"},
        {"id": "r2", "level": 2, "area": "Work", "text": "A book"},
        {"id": "r3", "level": 5, "text": "A trip", "claimed_on": "2026-12-01"}]})
    assert [(r["id"], r["unlocked"]) for r in game.state(conn, uid, D)["rewards"]] == [("r1", False), ("r2", False), ("r3", False)]
    conn.execute("INSERT INTO xp_ledger (user_id, area_id, source, source_key, xp, day) VALUES (?, NULL, 'day', 'x', 30, ?)", (uid, D))
    conn.commit()
    rewards = {r["id"]: r for r in game.state(conn, uid, D)["rewards"]}
    assert rewards["r1"]["unlocked"] is True and rewards["r2"]["unlocked"] is False and rewards["r3"]["unlocked"] is False
    assert rewards["r3"]["claimed_on"] == "2026-12-01" and rewards["r1"]["claimed_on"] is None


def test_state_pose_is_victory_the_day_a_boss_falls(conn, uid):
    game.set_area(conn, uid, "Work")
    t = _boss_task(conn, uid)
    game.start_boss(conn, uid, t, "Work", D)
    today = game.today_for(conn, uid, None)
    assert game.state(conn, uid, today)["knight"]["pose"] == "idle"
    for i in range(4):
        tasks.update_task(conn, t["id"], uid, check=(f"c{i}", True))
    s = game.state(conn, uid, today)
    assert s["knight"]["pose"] == "victory" and len(s["trophies"]) == 1


def test_an_at_most_trackers_day_hit_needs_a_day_the_user_closed(conn, uid):
    game.set_tracker(conn, uid, "Sugar", unit="count", direction="at_most", target=5, period="day")
    game.close_day(conn, uid, D, [], None, closed_by="auto")
    assert game.state(conn, uid, D)["trackers"][0]["day_hit"] is False
    game.close_day(conn, uid, "2026-12-11", [], None)
    assert game.state(conn, uid, "2026-12-11")["trackers"][0]["day_hit"] is True


@pytest.mark.parametrize("day", ["0001-01-01", "9999-12-31", "1899-12-31", "3000-01-01"])
def test_days_outside_1900_to_2999_are_refused(conn, uid, day):
    tid = game.set_tracker(conn, uid, "Water", unit="count", direction="at_least", target=8, period="day")["id"]
    with pytest.raises(game.GameError):
        game._check_day(day)
    with pytest.raises(game.GameError):
        game.log_tracker(conn, uid, tid, 1, day)
    with pytest.raises(game.GameError):
        game.today_for(conn, uid, day)
    assert game._check_day("1900-01-01") == "1900-01-01" and game._check_day("2999-12-31") == "2999-12-31"


# ---- each class has its own XP ----

def _be(conn, uid, hero_class):
    game.update_profile(conn, uid, settings={"hero_class": hero_class})


def _earned(conn, source):
    return [r["hero_class"] for r in conn.execute("SELECT hero_class FROM xp_ledger WHERE source = ? ORDER BY id", (source,))]


def _class_xp(state):
    return {c["class"]: c["xp"] for c in state["classes"]}


def test_each_class_has_its_own_level(conn, uid):
    conn.execute("INSERT INTO xp_ledger (user_id, source, source_key, xp, day) VALUES (?, 'day', 'x', 95, ?)", (uid, D))
    conn.commit()
    assert (game.state(conn, uid, D)["hero"]["level"], game.state(conn, uid, D)["hero"]["xp"]) == (3, 95)
    _be(conn, uid, "druid")
    s = game.state(conn, uid, D)
    assert (s["hero"]["level"], s["hero"]["xp"], s["hero"]["roman"]) == (1, 0, "I")
    assert s["knight"]["class"] == "druid" and s["knight"]["props"] == []
    assert [c["class"] for c in s["classes"]] == ["knight", "mage", "archer", "druid", "necromancer", "monk"]
    assert s["classes"][0] == {"class": "knight", "xp": 95, "level": 3, "into": 20, "need": 60, "roman": "III"}
    assert game.card(conn, uid, game.day_of(conn, uid, D), D)["hero"] == {"xp": 0, "level": 1}
    _be(conn, uid, "knight")
    assert game.state(conn, uid, D)["hero"]["xp"] == 95


def test_a_cleared_day_pays_the_class_of_the_moment_and_once(conn, uid):
    game.set_area(conn, uid, "Work")
    area = game.find_area(conn, uid, "Work")["id"]
    _be(conn, uid, "druid")
    game.plan(conn, uid, D, [{"task_id": _task(conn, uid, "a", True), "area_id": area}], [])
    assert _class_xp(game.state(conn, uid, D)) == {"knight": 0, "mage": 0, "archer": 0, "druid": 15, "necromancer": 0, "monk": 0}
    _be(conn, uid, "mage")
    s = game.state(conn, uid, D)
    assert _class_xp(s)["druid"] == 15 and _class_xp(s)["mage"] == 0  # the day stays the druid's
    assert s["day"]["cleared"] and s["areas"][0]["xp"] == 5 and s["streak"]["streak"] == 1  # shared


def test_a_boss_pays_the_current_class(conn, uid):
    game.set_area(conn, uid, "Work")
    _be(conn, uid, "archer")
    boss = _boss_task(conn, uid, steps=1)
    game.start_boss(conn, uid, boss, "Work", D)
    tasks.update_task(conn, boss["id"], uid, status="done")
    assert _earned(conn, "boss") == ["archer"]


def test_a_trackers_week_pays_the_current_class(conn, uid):
    _be(conn, uid, "archer")
    t = _workouts(conn, uid)
    game.log_tracker(conn, uid, t, 1, D)
    game.log_tracker(conn, uid, t, 1, D)
    assert _earned(conn, "tracker_week") == ["archer"]


def test_an_encounter_pays_the_current_class(conn, uid):
    game.set_area(conn, uid, "Mind")
    _be(conn, uid, "archer")
    e = game.offer_encounters(conn, uid, D, [{"title": "Read", "url": "https://example.com", "kind": "advance", "area_id": "Mind"}])[0]
    game.update_encounter(conn, uid, e["id"], "taken")
    game.update_encounter(conn, uid, e["id"], "done")
    assert _earned(conn, "encounter") == ["archer"]


def test_a_members_finish_pays_the_quest_owners_class(settings, conn, uid):
    ana = add_user(settings, "ana")["id"]
    t = _task(conn, uid, "a")
    list_id = conn.execute("SELECT list_id FROM tasks WHERE id = ?", (t,)).fetchone()[0]
    lists.add_member(conn, list_id, ana)
    _be(conn, uid, "archer")
    _be(conn, ana, "mage")
    game.plan(conn, uid, D, [{"task_id": t, "area_id": None}], [])
    tasks.update_task(conn, t, ana, status="done")
    assert _earned(conn, "day") == ["archer"]


@pytest.mark.parametrize("stored", ['{"hero_class": "bard"}', '{"hero_class": 5}', '{"hero_class": null}'])
def test_a_finish_with_damaged_settings_pays_the_knight(conn, uid, stored):
    game.profile(conn, uid)
    with conn:
        conn.execute("UPDATE game_profiles SET settings = ? WHERE user_id = ?", (stored, uid))
    t = _task(conn, uid, "a")
    game.plan(conn, uid, D, [{"task_id": t, "area_id": None}], [])
    tasks.update_task(conn, t, uid, status="done")
    assert tasks.get_task(conn, t)["status"] == "done"
    assert _earned(conn, "day") == ["knight"]


def test_the_class_of_the_moment_is_the_knight_when_nothing_can_be_read(conn, uid):
    assert game._class_readonly(conn, uid) == "knight"  # no profile row yet
    _be(conn, uid, "mage")
    assert game._class_readonly(conn, uid) == "mage"
    conn.execute("PRAGMA ignore_check_constraints = ON")  # the table refuses a settings that isn't an object
    with conn:
        conn.execute("UPDATE game_profiles SET settings = '[]' WHERE user_id = ?", (uid,))
    conn.execute("PRAGMA ignore_check_constraints = OFF")
    assert game._class_readonly(conn, uid) == "knight"


def _save_rewards(conn, uid, *rewards, claimed=(), **more):
    """What a settings change leaves: rewards_after, stored; `claimed` are the positions to mark claimed."""
    listed = game.rewards_after(conn, uid, list(rewards), None, **more)
    for i in claimed:
        listed[i]["claimed_on"] = "2026-12-01"
    game.update_profile(conn, uid, settings={"rewards": listed})
    return listed


def test_a_reward_is_the_same_one_only_on_the_same_area(conn, uid):
    game.set_area(conn, uid, "Work")
    game.set_area(conn, uid, "Home")
    work, home = {"level": 2, "text": "Cake", "area": "Work"}, {"level": 2, "text": "Cake", "area": "Home"}
    first = _save_rewards(conn, uid, work, home, claimed=[0])
    assert [r["claimed_on"] for r in first] == ["2026-12-01", None]
    only_home = game.rewards_after(conn, uid, [home], None)  # removing Work's leaves Home's as it was
    assert [(r["id"], r["claimed_on"]) for r in only_home] == [(first[1]["id"], None)]
    swapped = game.rewards_after(conn, uid, [home, work], None)
    assert [(r["id"], r["claimed_on"]) for r in swapped] == [(first[1]["id"], None), (first[0]["id"], "2026-12-01")]
    alone = _save_rewards(conn, uid, work, claimed=[0])
    moved = game.rewards_after(conn, uid, [home], None)  # another area: a new one, not Work's claim
    assert moved[0]["id"] != alone[0]["id"] and moved[0]["claimed_on"] is None


def test_an_areas_id_and_name_are_the_same_area_even_archived(conn, uid):
    work = game.set_area(conn, uid, "Work")["id"]
    home = game.set_area(conn, uid, "Home")["id"]
    stored = _save_rewards(conn, uid, {"level": 2, "text": "Cake", "area": work}, {"level": 2, "text": "Cake", "area": home},
                           claimed=[0])  # stored by id, sent by name or id
    for ref in ("Home", "home", home):
        assert game.rewards_after(conn, uid, [{"level": 2, "text": "Cake", "area": ref}], None)[0]["id"] == stored[1]["id"]
    for ref in ("Work", "WORK", work):
        assert game.rewards_after(conn, uid, [{"level": 2, "text": "Cake", "area": ref}], None)[0]["id"] == stored[0]["id"]
    game.set_area(conn, uid, "Work", archived=True)
    game.set_area(conn, uid, "Home", archived=True)
    for i, ref in enumerate(("WORK", "home")):
        by_name = game.rewards_after(conn, uid, [{"level": 2, "text": "Cake", "area": ref}], None)
        assert by_name[0]["id"] == stored[i]["id"]
    by_name = _save_rewards(conn, uid, {"level": 2, "text": "Cake", "area": "Gym"}, claimed=[0])  # no such area: text
    assert game.rewards_after(conn, uid, [{"level": 2, "text": "Cake", "area": "gym"}], None)[0]["id"] == by_name[0]["id"]


def test_the_rewards_that_name_a_class_are_matched_before_the_ones_that_dont(conn, uid):
    stored = _save_rewards(conn, uid, {"level": 2, "text": "Cake", "hero_class": "knight"}, claimed=[0])
    _be(conn, uid, "druid")
    sent = game.rewards_after(conn, uid, [{"level": 2, "text": "Cake"}, {"level": 2, "text": "Cake", "hero_class": "knight"}], None)
    assert [(r["hero_class"], r["claimed_on"]) for r in sent] == [("druid", None), ("knight", "2026-12-01")]
    assert sent[1]["id"] == stored[0]["id"] and sent[0]["id"] != stored[0]["id"]


def test_a_new_reward_in_the_call_that_changes_the_class_gets_the_new_class(conn, uid):
    _save_rewards(conn, uid, {"level": 2, "text": "Old", "hero_class": "mage"})
    sent = game.rewards_after(conn, uid, [{"level": 2, "text": "Old"}, {"level": 2, "text": "New"}], None, hero_class="druid")
    assert [r["hero_class"] for r in sent] == ["mage", "druid"]
    sent = game.rewards_after(conn, uid, [{"level": 2, "text": "New"}], None, hero_class="bard")  # not a class: ignored here, and the settings check refuses it
    assert sent[0]["hero_class"] == "knight"


def test_claiming_by_text_again_takes_the_one_that_can_be_claimed(conn, uid):
    conn.execute("INSERT INTO xp_ledger (user_id, source, source_key, xp, day, hero_class) VALUES (?, 'day', 'x', 30, ?, 'knight')", (uid, D))
    conn.commit()
    stored = _save_rewards(conn, uid, {"level": 2, "text": "Cake", "hero_class": "druid"},
                           {"level": 2, "text": "Cake", "hero_class": "knight"})
    claimed = game.rewards_after(conn, uid, None, "cake", D)  # the knight's: the druid's is locked
    assert [r["claimed_on"] for r in claimed] == [None, D]
    game.update_profile(conn, uid, settings={"rewards": claimed})
    again = game.rewards_after(conn, uid, None, "cake", D)  # claimed already: still not "not unlocked"
    assert [r["claimed_on"] for r in again] == [None, D]
    assert stored[0]["id"] == again[0]["id"]


def test_a_reward_unlocks_at_its_own_classs_level(conn, uid):
    game.update_profile(conn, uid, settings={"rewards": [
        {"id": "old", "level": 2, "text": "A coffee"},
        {"id": "druid", "level": 2, "text": "A walk", "hero_class": "druid"}]})
    conn.execute("INSERT INTO xp_ledger (user_id, source, source_key, xp, day, hero_class) VALUES (?, 'day', 'x', 30, ?, 'druid')", (uid, D))
    conn.commit()
    for now in ("knight", "druid", "mage"):  # whatever class they are
        _be(conn, uid, now)
        assert [(r["id"], r["hero_class"], r["unlocked"]) for r in game.state(conn, uid, D)["rewards"]] == [
            ("old", "knight", False), ("druid", "druid", True)]


def test_two_stored_rewards_sharing_an_id_get_two_ids_and_keep_their_claims(conn, uid):
    """The version before class levels could store two with one id (same text and level on two areas)."""
    game.set_area(conn, uid, "Work")
    game.set_area(conn, uid, "Home")
    shared = [{"id": "same", "level": 2, "text": "Cake", "area": "Work", "hero_class": None, "claimed_on": "2026-12-01"},
              {"id": "same", "level": 2, "text": "Cake", "area": "Home", "hero_class": None, "claimed_on": None}]
    game.update_profile(conn, uid, settings={"rewards": shared})
    again = game.rewards_after(conn, uid, [{"level": 2, "text": "Cake", "area": "Work"},
                                           {"level": 2, "text": "Cake", "area": "Home"}], None)
    assert again[0]["id"] == "same" and again[1]["id"] != "same"
    assert [r["claimed_on"] for r in again] == ["2026-12-01", None]
