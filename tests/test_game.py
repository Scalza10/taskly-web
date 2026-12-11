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
                 "debrief_at": "20:00", "rewards": []}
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
    assert view["status"] == "active" and view["hp"] == 4 and view["max_hp"] == 4 and view["ended_at"] is None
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
    assert s["knight"] == {"armor": "leather", "props": [], "pose": "idle",
                           "chapter": "On the road", "fire": "steady", "celebrate": None}
    assert s["day"]["quests"] == [] and s["areas"] == [] and s["trackers"] == [] and s["bosses"] == []
    assert s["streak"] == {"streak": 0, "best": 0, "shields": 0}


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
