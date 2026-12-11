from contextlib import closing
from datetime import datetime, timezone
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from conftest import PASSWORD, add_user, new_list, new_task
from taskly import db, game

DAY = "2026-12-10"


@pytest.fixture
def uid(client, conn):
    return conn.execute("SELECT id FROM users WHERE username = 'maria'").fetchone()["id"]


@pytest.fixture
def tracker(uid, conn):
    return game.set_tracker(conn, uid, "Water", unit="count", direction="at_least", target=8, period="day")["id"]


def log(client, tracker_id, **body):
    return client.post(f"/api/trackers/{tracker_id}/logs", json={"id": str(uuid4()), "amount": 2, "day": DAY, **body})


def test_game_needs_a_login(anon):
    assert anon.get("/api/game").status_code == 401
    assert anon.post(f"/api/trackers/{uuid4()}/logs", json={}).status_code == 401
    assert anon.patch(f"/api/encounters/{uuid4()}", json={}).status_code == 401
    assert anon.patch("/api/game/settings", json={}).status_code == 401


def test_game_answers_the_state(client, tracker):
    body = client.get("/api/game", params={"today": DAY}).json()
    assert body["hero"]["level"] == 1
    assert [t["name"] for t in body["trackers"]] == ["Water"]
    assert client.get("/api/game").status_code == 200  # today from the profile
    assert client.get("/api/game", params={"today": "2026-02-30"}).status_code == 422
    assert client.get("/api/game", params={"today": "9999-12-31"}).status_code == 422


def _clock(monkeypatch, moment=datetime(2026, 12, 10, 12, tzinfo=timezone.utc)):
    class Fixed(datetime):
        @classmethod
        def now(cls, tz=None):
            return moment.astimezone(tz)

    monkeypatch.setattr(game, "datetime", Fixed)


def test_a_today_more_than_a_day_ahead_is_refused_and_closes_nothing(client, conn, uid, monkeypatch):
    # A device with a wrong clock, or an agent with the wrong year, must not auto-close the real days.
    _clock(monkeypatch)
    for day in ("2026-12-08", "2026-12-09", DAY):
        game.day_of(conn, uid, day)
    open_days = "SELECT day FROM days WHERE closed_at IS NULL ORDER BY day"
    for ahead in ("2026-12-12", "2027-12-10"):
        r = client.get("/api/game", params={"today": ahead})
        assert r.status_code == 422 and "ahead" in r.json()["detail"]
        assert client.patch("/api/game/settings", json={"claim_reward": "x", "today": ahead}).status_code == 422
    assert [r["day"] for r in conn.execute(open_days)] == ["2026-12-08", "2026-12-09", DAY]
    # A day ahead is someone east of UTC: fine, and the server's today stays open.
    assert client.get("/api/game", params={"today": "2026-12-11"}).json()["today"] == "2026-12-11"
    assert [r["day"] for r in conn.execute(open_days)] == [DAY, "2026-12-11"]
    assert client.get("/api/game", params={"today": "2020-01-01"}).status_code == 200  # the past is harmless


def test_a_log_is_201_then_200_on_retry(client, tracker):
    same = {"id": str(uuid4())}
    first = log(client, tracker, **same)
    assert first.status_code == 201 and first.json()["created"] is True and first.json()["day_total"] == 2
    again = log(client, tracker, **same)
    assert again.status_code == 200 and again.json()["created"] is False and again.json()["day_total"] == 2


def test_an_archived_tracker_still_takes_logs(client, tracker, conn, uid):
    game.set_tracker(conn, uid, "Water", archived=True)
    assert log(client, tracker).status_code == 201


def test_the_same_log_id_on_another_tracker_is_409(client, tracker, conn, uid):
    other = game.set_tracker(conn, uid, "Pages", unit="pages", direction="at_least", target=5, period="day")["id"]
    same = {"id": str(uuid4())}
    assert log(client, tracker, **same).status_code == 201
    assert log(client, other, **same).status_code == 409


def test_someone_elses_tracker_is_404(client, tracker, settings):
    add_user(settings, "joe")
    with closing(db.connect(settings.db_path)) as conn:
        joe = conn.execute("SELECT id FROM users WHERE username = 'joe'").fetchone()["id"]
        theirs = game.set_tracker(conn, joe, "Run", unit="minutes", direction="at_least", target=5, period="week")["id"]
    assert log(client, theirs).status_code == 404
    assert log(client, uuid4()).status_code == 404


@pytest.mark.parametrize("body", [
    {"amount": 0}, {"amount": 100001}, {"amount": -100001}, {"amount": "lots"}, {"amount": 1.5}, {"amount": True},
    {"amount": 10**30}, {"day": "2026-02-30"}, {"day": "9999-12-31"}, {"day": "0001-01-01"}, {"day": "tomorrow"}, {"id": "nope"}, {"id": None}, {"day": None},
])
def test_a_bad_log_body_is_422(client, tracker, body):
    assert log(client, tracker, **body).status_code == 422


def test_odd_log_requests_are_not_5xx(client, tracker):
    assert client.post("/api/trackers/not-a-uuid/logs", json={"id": str(uuid4()), "amount": 1, "day": DAY}).status_code == 422
    assert client.post(f"/api/trackers/{tracker}/logs", json=[1]).status_code == 422
    assert client.post(f"/api/trackers/{tracker}/logs", content=b"{", headers={"content-type": "application/json"}).status_code == 422


@pytest.fixture
def encounter(conn, uid):
    return game.offer_encounters(conn, uid, DAY, [{"title": "Read", "url": "https://example.com/a", "kind": "advance",
                                                   "minutes": 10}])[0]["id"]


def test_encounter_patch_keeps_what_is_left_out(client, encounter):
    first = client.patch(f"/api/encounters/{encounter}", json={"state": "taken", "feedback": 1})
    assert first.status_code == 200 and first.json()["state"] == "taken" and first.json()["feedback"] == 1
    kept = client.patch(f"/api/encounters/{encounter}", json={"state": "done"}).json()
    assert kept["state"] == "done" and kept["feedback"] == 1 and kept["xp"] > 0
    kept = client.patch(f"/api/encounters/{encounter}", json={"feedback": -1}).json()
    assert kept["state"] == "done" and kept["feedback"] == -1
    cleared = client.patch(f"/api/encounters/{encounter}", json={"feedback": None}).json()
    assert cleared["state"] == "done" and cleared["feedback"] is None
    assert client.patch(f"/api/encounters/{encounter}", json={}).json()["state"] == "done"


def test_a_bad_encounter_patch_is_404_or_422(client, encounter):
    assert client.patch(f"/api/encounters/{uuid4()}", json={"state": "done"}).status_code == 404
    assert client.patch(f"/api/encounters/{encounter}", json={"state": "expired"}).status_code == 422
    assert client.patch(f"/api/encounters/{encounter}", json={"state": "offered"}).status_code == 422
    assert client.patch(f"/api/encounters/{encounter}", json={"feedback": 0}).status_code == 422
    assert client.patch(f"/api/encounters/{encounter}", json={"feedback": True}).status_code == 422
    assert client.patch("/api/encounters/nope", json={}).status_code == 422
    client.patch(f"/api/encounters/{encounter}", json={"state": "done"})
    assert client.patch(f"/api/encounters/{encounter}", json={"state": "taken"}).status_code == 422


def test_settings_change_and_return_the_profile(client):
    r = client.patch("/api/game/settings", json={"time_zone": "Europe/Paris", "daily_quest_count": 4,
                                                  "settings": {"nudges": "off"}})
    assert r.status_code == 200
    body = r.json()
    assert body["time_zone"] == "Europe/Paris" and body["daily_quest_count"] == 4
    assert body["settings"]["nudges"] == "off" and body["settings"]["debrief_at"] == "20:00"  # defaults filled in
    assert client.patch("/api/game/settings", json={}).json()["daily_quest_count"] == 4


@pytest.mark.parametrize("body", [
    {"time_zone": "Mars/Base"}, {"time_zone": 5}, {"daily_quest_count": 0}, {"daily_quest_count": 11},
    {"daily_quest_count": "x"}, {"settings": {"nudges": "loud"}}, {"settings": {"bogus": 1}}, {"settings": []},
    {"settings": {"rewards": "x"}}, {"claim_reward": 5}, {"claim_reward": "nothing"},
])
def test_bad_settings_are_never_5xx(client, body):
    assert client.patch("/api/game/settings", json=body).status_code == 422


def test_stored_settings_that_stop_validating_are_never_5xx(client, conn, uid):
    game.profile(conn, uid)
    with conn:
        conn.execute("UPDATE game_profiles SET settings = '{\"nudges\": \"loud\", \"colour\": 1}' WHERE user_id = ?", (uid,))
    r = client.get("/api/game", params={"today": DAY})
    assert r.status_code == 200 and r.json()["settings"]["nudges"] == "normal"
    assert client.patch("/api/game/settings", json={"daily_quest_count": 4}).status_code == 200


def test_a_reward_is_claimed_only_when_unlocked(client):
    rewards = [{"id": "r1", "level": 2, "area": None, "text": "Cake", "claimed_on": None}]
    assert client.patch("/api/game/settings", json={"settings": {"rewards": rewards}}).status_code == 200
    assert client.patch("/api/game/settings", json={"claim_reward": "Cake"}).status_code == 422  # still level 1
    assert client.get("/api/game").json()["hero"]["level"] == 1


def test_a_claim_settles_the_page_s_day_not_the_server_s(client, conn, uid):
    # No time zone set, so the server's own today is UTC's: a day ahead on an evening west of UTC.
    # The page sends its day, and the claim must settle that day: today's encounters stay, yesterday stays open.
    page_day, yesterday = "2026-06-10", "2026-06-09"  # in the past, so the server's own today is always later
    with conn:
        conn.execute("INSERT INTO xp_ledger (user_id, area_id, source, source_key, xp, day) "
                     "VALUES (?, NULL, 'day', 'test', 30, ?)", (uid, yesterday))  # level 2
    game.day_of(conn, uid, yesterday)
    offered = game.offer_encounters(conn, uid, page_day, [{"title": "Read", "url": "https://example.com/a",
                                                           "kind": "advance", "minutes": 10}])[0]["id"]
    rewards = [{"id": "r1", "level": 2, "area": None, "text": "Cake", "claimed_on": None}]
    assert client.patch("/api/game/settings", json={"settings": {"rewards": rewards}}).status_code == 200

    r = client.patch("/api/game/settings", json={"claim_reward": "r1", "today": page_day})
    assert r.status_code == 200
    assert r.json()["settings"]["rewards"][0]["claimed_on"] == page_day
    assert conn.execute("SELECT state FROM encounters WHERE id = ?", (offered,)).fetchone()["state"] == "offered"
    assert conn.execute("SELECT closed_at FROM days WHERE user_id = ? AND day = ?",
                        (uid, yesterday)).fetchone()["closed_at"] is None


def test_a_claim_s_today_must_be_a_day(client):
    assert client.patch("/api/game/settings", json={"today": "tomorrow"}).status_code == 422
    assert client.patch("/api/game/settings", json={"today": "2026-12-10"}).status_code == 200  # alone, it changes nothing


def test_cross_site_writes_are_refused(client, tracker, encounter):
    evil = {"Origin": "https://evil.example"}
    assert client.post(f"/api/trackers/{tracker}/logs", json={"id": str(uuid4()), "amount": 1, "day": DAY},
                       headers=evil).status_code == 403
    assert client.patch(f"/api/encounters/{encounter}", json={"state": "done"}, headers=evil).status_code == 403
    assert client.patch("/api/game/settings", json={"daily_quest_count": 5}, headers=evil).status_code == 403


# ---- the day's quests, from the page ----

def quest_path(task, day=DAY):
    return f"/api/game/days/{day}/quests/{task['id']}"


@pytest.fixture
def task(client):
    return new_task(client, new_list(client)["id"])


def test_the_page_adds_a_quest_and_a_retry_changes_nothing(client, task):
    for _ in range(2):
        r = client.put(quest_path(task))
        assert r.status_code == 200
        assert [(q["task_id"], q["title"], q["kind"], q["outcome"]) for q in r.json()["quests"]] == [(task["id"], "Milk", "quest", None)]
    client.patch(f"/api/tasks/{task['id']}", json={"status": "done"})
    day = client.get("/api/game", params={"today": DAY}).json()["day"]
    assert day["quests"][0]["outcome"] == "done"


def test_the_page_takes_a_quest_off_the_day_and_the_task_stays(client, task):
    client.put(quest_path(task))
    for _ in range(2):  # a retry, or one Claude took off meanwhile, is not an error
        r = client.delete(quest_path(task))
        assert r.status_code == 200 and r.json()["quests"] == []
    assert [t["id"] for t in client.get("/api/sync").json()["lists"][0]["tasks"]] == [task["id"]]


def test_a_quest_whose_task_was_deleted_is_still_taken_off_without_an_error(client, task):
    client.put(quest_path(task))
    client.delete(f"/api/tasks/{task['id']}")
    assert client.delete(quest_path(task)).status_code == 200


def test_quest_changes_that_cannot_apply_are_4xx(client, task, conn, uid, settings):
    assert client.put(quest_path({"id": uuid4()})).status_code == 404
    for day in ("2026-02-30", "9999-12-31", "soon"):
        assert client.put(quest_path(task, day)).status_code == 422
        assert client.delete(quest_path(task, day)).status_code == 422
    client.put(quest_path(task))
    client.patch(f"/api/tasks/{task['id']}", json={"status": "done"})
    assert client.delete(quest_path(task)).status_code == 422  # done: it stays
    other = new_task(client, task["list_id"], "Eggs")
    game.close_day(conn, uid, DAY, [], None)
    assert client.put(quest_path(other)).status_code == 422
    assert client.put(quest_path(task)).status_code == 200  # on it already: a late retry asks for nothing
    assert client.delete(quest_path(other)).status_code == 200


def test_only_tasks_on_my_lists_can_be_my_quests(client, task, settings):
    add_user(settings, "joe")
    with_joe = TestClient(client.app)
    assert with_joe.post("/api/login", json={"username": "joe", "password": PASSWORD}).status_code in (200, 204)
    assert with_joe.put(quest_path(task)).status_code == 404
    client.cookies.clear()
    assert client.put(quest_path(task)).status_code == 401
    assert client.delete(quest_path(task)).status_code == 401
