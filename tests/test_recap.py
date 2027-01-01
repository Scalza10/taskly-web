import uuid

import pytest

from conftest import add_user
from taskly import game, game_rules, lists, recap, tasks

WEEK = "2026-W51"  # Monday 2026-12-14 to Sunday 2026-12-20
SUN = "2026-12-20"


@pytest.fixture
def uid(settings, conn):
    return add_user(settings, "maria")["id"]


@pytest.fixture
def home(conn, uid):
    return lists.create_list(conn, "Home", uid)


def quest(conn, uid, home, day, title, *, done=False, area=None):
    task, _ = tasks.create_task(conn, str(uuid.uuid4()), home, title, uid)
    game.plan(conn, uid, day, [{"task_id": task["id"], "area_id": area}], [])
    if done:
        finish(conn, uid, task["id"], day)
    return task["id"]


def finish(conn, uid, task_id, day):
    with conn:  # as the hook does, on that day
        conn.execute("UPDATE day_quests SET outcome = 'done', resolved_at = ? WHERE task_id = ?", (f"{day}T12:00:00Z", task_id))
        for row in conn.execute("SELECT day_id FROM day_quests WHERE task_id = ?", (task_id,)).fetchall():
            game._settle_day(conn, row["day_id"], planned_only=True)


def test_an_empty_week_has_seven_dark_days_and_nothing_else(conn, uid):
    week = recap.recap(conn, uid, SUN)
    assert (week["week"], week["start"], week["end"]) == (WEEK, "2026-12-14", SUN)
    assert [d["light"] for d in week["days"]] == ["off"] * 7
    assert (week["xp"], week["areas"], week["bosses"], week["trackers"], week["new_props"]) == (0, [], [], [], [])
    assert week["suggestion"] == {"now": 3, "daily_quest_count": 3, "cleared": 0, "planned": 0}
    assert recap.weeks(conn, uid, SUN) == []


def test_the_days_the_areas_and_the_levels(conn, uid, home):
    work, body = (game.set_area(conn, uid, name)["id"] for name in ("Work", "Body"))
    quest(conn, uid, home, "2026-12-10", "The week before", done=True, area=work)
    for day in ("2026-12-14", "2026-12-15"):
        quest(conn, uid, home, day, f"Write {day}", done=True, area=work)
    quest(conn, uid, home, "2026-12-16", "Call")
    quest(conn, uid, home, "2026-12-16", "Run", done=True, area=body)
    quest(conn, uid, home, "2026-12-18", "Tidy")
    with conn:
        conn.execute("INSERT INTO xp_ledger (user_id, source, source_key, xp, day) VALUES (?, 'encounter', 'e', 5, '2026-12-19')", (uid,))
        conn.execute("INSERT INTO xp_ledger (user_id, source, source_key, xp, day) VALUES (?, 'encounter', 'later', 900, '2026-12-21')", (uid,))

    week = recap.recap(conn, uid, "2026-12-23", WEEK)
    assert [d["light"] for d in week["days"]] == ["full", "full", "some", "off", "off", "off", "off"]
    assert (week["days"][2]["planned"], week["days"][2]["done"]) == (2, 1)
    assert (week["cleared_days"], week["planned_days"], week["quests_done"], week["quests_planned"]) == (2, 4, 3, 5)
    assert week["xp"] == 35 and week["encounters_done"] == 1
    assert [(a["name"], a["xp"], a["quests_done"]) for a in week["areas"]] == [("Work", 10, 2), ("Body", 0, 1)]
    # 15 XP before, 50 after: level 2 costs 30; what came after the week doesn't count.
    assert (week["hero"]["level_before"], week["hero"]["level"], week["hero"]["into"]) == (1, 2, 20)
    assert week["suggestion"] == {"now": 3, "daily_quest_count": 2, "cleared": 2, "planned": 4}  # 2 of 4 cleared


def test_an_open_today_is_not_held_against_the_week(conn, uid, home):
    for day in ("2026-12-17", "2026-12-18", "2026-12-19"):
        quest(conn, uid, home, day, day, done=True)
    quest(conn, uid, home, SUN, "Still open")
    assert recap.recap(conn, uid, SUN)["suggestion"] == {"now": 3, "daily_quest_count": 4, "cleared": 3, "planned": 3}


def test_a_boss_that_fell_and_not_one_that_got_away(conn, uid, home):
    area, other = (game.set_area(conn, uid, name)["id"] for name in ("Work", "Money"))
    with conn:
        for id, where, status in (("won", area, "defeated"), ("lost", other, "failed")):
            conn.execute("INSERT INTO bosses (id, user_id, area_id, title, status, steps, started_on, ended_at) "
                         "VALUES (?, ?, ?, ?, ?, 4, '2026-12-14', '2026-12-17T01:00:00Z')", (id, uid, where, f"The {id}", status))
        conn.execute("INSERT INTO xp_ledger (user_id, area_id, source, source_key, xp, day) VALUES (?, ?, 'boss', 'won', 40, '2026-12-16')", (uid, area))
    assert [(b["title"], b["steps"], b["difficulty"], b["xp"], b["day"])
            for b in recap.recap(conn, uid, SUN)["bosses"]] == [("The won", 4, "medium", 40, "2026-12-16")]


def test_only_the_trackers_used_that_week(conn, uid):
    daily = game.set_tracker(conn, uid, "Water", unit="count", direction="at_least", target=8, period="day", week_days=2)["id"]
    weekly = game.set_tracker(conn, uid, "Pages", unit="pages", direction="at_least", target=50, period="week")["id"]
    game.set_tracker(conn, uid, "Untouched", unit="count", direction="at_least", target=1, period="week")
    undone = game.set_tracker(conn, uid, "Undone", unit="count", direction="at_least", target=5, period="week")["id"]
    for tracker, amount, day in ((daily, 8, "2026-12-14"), (daily, 9, "2026-12-15"), (daily, 3, "2026-12-16"), (weekly, 20, "2026-12-17"),
                                 (undone, 2, "2026-12-18"), (undone, -2, "2026-12-18"), (weekly, 90, "2026-12-13")):
        game.log_tracker(conn, uid, tracker, amount, day)
    found = {t["name"]: t for t in recap.recap(conn, uid, SUN)["trackers"]}
    assert set(found) == {"Water", "Pages"}
    assert (found["Water"]["hits"], found["Water"]["met"], found["Water"]["xp"]) == (2, True, game_rules.TRACKER_WEEK_XP)
    assert (found["Pages"]["total"], found["Pages"]["met"]) == (20, False)


def test_a_class_changed_that_week_shows_both(conn, uid):
    game.update_profile(conn, uid, settings={"hero_class": "druid"})
    with conn:
        conn.execute("INSERT INTO xp_ledger (user_id, source, source_key, xp, day, hero_class) VALUES (?, 'encounter', 'a', 30, '2026-12-14', 'knight')", (uid,))
        conn.execute("INSERT INTO xp_ledger (user_id, source, source_key, xp, day, hero_class) VALUES (?, 'encounter', 'b', 200, '2026-12-18', 'druid')", (uid,))
    week = recap.recap(conn, uid, SUN)
    assert (week["hero"]["class"], week["hero"]["xp"], week["xp"]) == ("druid", 200, 230)
    assert sorted((c["class"], c["xp"]) for c in week["classes"]) == [("druid", 200), ("knight", 30)]
    assert week["new_props"] == []
    assert week["knight"]["class"] == "druid" and week["knight"]["chapter"] == game_rules.chapter(week["hero"]["level"], "druid")


def test_the_new_prop_of_a_level_reached(conn, uid):
    with conn:
        conn.execute("INSERT INTO xp_ledger (user_id, source, source_key, xp, day) VALUES (?, 'encounter', 'a', 215, '2026-12-15')", (uid,))
    week = recap.recap(conn, uid, SUN)
    assert week["hero"]["level"] >= 5 and week["new_props"] == ["tent"]


@pytest.mark.parametrize("week", ["2026-W54", "2026-50", "2026-W5", "nonsense", "9999-W52", "0000-W01", "2027-W01", "٢٠٢٦-W51"])
def test_a_week_that_is_none_or_hasnt_begun_is_refused(conn, uid, week):
    with pytest.raises(game.GameError):
        recap.recap(conn, uid, SUN, week)


def test_which_weeks_can_be_watched(conn, uid, home):
    quest(conn, uid, home, "2026-12-15", "Write", done=True)
    assert recap.weeks(conn, uid, SUN) == [WEEK]
    assert recap.weeks(conn, uid, "2026-12-22") == [WEEK]
    assert recap.weeks(conn, uid, "2026-12-29") == []


def test_the_endpoint(client, anon):
    assert anon.get("/api/game/recap").status_code == 401
    answer = client.get("/api/game/recap", params={"today": SUN})
    assert answer.status_code == 200 and answer.json()["week"] == WEEK
    assert client.get("/api/game/recap", params={"today": SUN, "week": "2026-W99"}).status_code == 422
    assert client.get("/api/game", params={"today": SUN}).json()["recap_weeks"] == []


@pytest.mark.parametrize("count, cleared, planned, after", [
    (3, 0, 2, 3), (3, 1, 3, 2), (3, 3, 5, 3), (3, 6, 7, 3), (3, 7, 7, 4), (1, 0, 7, 1), (10, 7, 7, 10)])
def test_the_quest_count_after_a_week(count, cleared, planned, after):
    assert game_rules.quest_count_after(count, cleared, planned) == after
