"""The game played from the page alone: areas, trackers, bosses, encounters, rewards and closing the day,
with no agent (tests/test_game_api.py has the endpoints that came first)."""

from contextlib import closing
from datetime import datetime, timedelta, timezone
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from conftest import add_user, login, new_list, new_task
from taskly import db

DAY = datetime.now(timezone.utc).date().isoformat()
TOMORROW = (datetime.now(timezone.utc).date() + timedelta(days=1)).isoformat()


@pytest.fixture
def other(client, app, settings):
    """Another user's browser."""
    add_user(settings, "tom")
    browser = TestClient(app)
    login(browser, "tom")
    return browser


def state(client):
    response = client.get("/api/game", params={"today": DAY})
    assert response.status_code == 200, response.text
    return response.json()


def new_area(client, name="Work", emoji="💼"):
    response = client.post("/api/areas", json={"name": name, "emoji": emoji})
    assert response.status_code == 201, response.text
    return response.json()


TRACKER = {"name": "Pages", "unit": "pages", "direction": "at_least", "target": 10, "period": "day", "week_days": 5}


def new_tracker(client, **more):
    response = client.post("/api/trackers", json={**TRACKER, **more})
    assert response.status_code == 201, response.text
    return response.json()


def steps(*texts):
    return [{"id": str(uuid4()), "text": text} for text in texts]


def boss(client, area, **body):
    return client.post("/api/bosses", json={"area_id": area["id"], "today": DAY, **body})


def put_quest(client, task, **body):
    return client.put(f"/api/game/days/{DAY}/quests/{task['id']}", **({"json": body} if body else {}))


def close(client, day=DAY, **body):
    return client.post(f"/api/game/days/{day}/close", json=body)


@pytest.mark.parametrize("method, path", [
    ("POST", "/api/areas"), ("PATCH", f"/api/areas/{uuid4()}"), ("POST", "/api/trackers"), ("PATCH", f"/api/trackers/{uuid4()}"),
    ("POST", "/api/bosses"), ("DELETE", f"/api/bosses/{uuid4()}"), ("POST", "/api/encounters"), ("POST", f"/api/game/days/{DAY}/close")])
def test_all_need_a_login_and_refuse_other_sites(anon, client, method, path):
    assert TestClient(anon.app).request(method, path, json={}).status_code == 401
    assert client.request(method, path, json={}, headers={"Origin": "https://evil.example"}).status_code == 403


# ---- areas ----

def test_an_area_is_made_changed_and_removed(client):
    area = new_area(client)
    assert (area["name"], area["emoji"]) == ("Work", "💼")
    changed = client.patch(f"/api/areas/{area['id']}", json={"name": "Job"})
    assert changed.status_code == 200 and changed.json()["name"] == "Job" and changed.json()["emoji"] == "💼"
    assert [a["name"] for a in state(client)["areas"]] == ["Job"]
    assert client.patch(f"/api/areas/{area['id']}", json={"archived": True}).json()["archived"] is True
    assert state(client)["areas"] == []


def test_a_name_in_use_is_refused_and_a_removed_area_comes_back(client):
    area = new_area(client)
    again = client.post("/api/areas", json={"name": " work "})
    assert again.status_code == 409 and "already" in again.json()["detail"]
    client.patch(f"/api/areas/{area['id']}", json={"archived": True})
    back = new_area(client, "WORK", "🛠️")
    assert back["id"] == area["id"] and (back["name"], back["emoji"], back["archived"]) == ("WORK", "🛠️", False)


def test_bad_areas_are_4xx_and_an_unknown_id_makes_nothing(client):
    for body in ({}, {"name": "  "}, {"name": "x" * 41}, {"name": "Ok", "emoji": "x" * 17}):
        assert client.post("/api/areas", json=body).status_code == 422
    assert client.patch(f"/api/areas/{uuid4()}", json={"name": "Ghost"}).status_code == 404
    assert state(client)["areas"] == []


def test_an_area_with_an_active_boss_stays(client):
    area = new_area(client)
    task = boss(client, area, title="Taxes", list_id=new_list(client)["id"], steps=steps("Find papers")).json()["task_id"]
    refused = client.patch(f"/api/areas/{area['id']}", json={"archived": True})
    assert refused.status_code == 409 and "Taxes" in refused.json()["detail"]
    assert client.delete(f"/api/bosses/{task}").status_code == 200
    assert client.patch(f"/api/areas/{area['id']}", json={"archived": True}).status_code == 200


# ---- trackers ----

def test_a_tracker_is_made_changed_and_removed(client):
    area = new_area(client)
    tracker = new_tracker(client, area_id=area["id"])
    assert (tracker["area"], tracker["target"], tracker["week_days"]) == ("Work", 10, 5)
    path = f"/api/trackers/{tracker['id']}"
    changed = client.patch(path, json={"name": "Reading", "target": 20}).json()
    assert (changed["name"], changed["target"], changed["area"], changed["unit"]) == ("Reading", 20, "Work", "pages")
    assert client.patch(path, json={"area_id": None}).json()["area"] is None
    assert client.patch(path, json={"period": "week"}).json()["week_days"] is None
    client.patch(path, json={"archived": True})
    assert state(client)["trackers"] == []
    assert client.post("/api/trackers", json={**TRACKER, "name": "reading"}).json()["id"] == tracker["id"]  # it comes back


def test_bad_trackers_are_4xx_and_an_unknown_id_makes_nothing(client):
    new_tracker(client)
    assert client.post("/api/trackers", json=TRACKER).status_code == 409
    for bad in ({"target": 0}, {"unit": "miles"}, {"week_days": 8}, {"name": " "}, {"target": None}):
        assert client.post("/api/trackers", json={**TRACKER, "name": "Other", **bad}).status_code == 422, bad
    assert client.post("/api/trackers", json={**TRACKER, "name": "Other", "area_id": str(uuid4())}).status_code == 404
    assert client.patch(f"/api/trackers/{uuid4()}", json=TRACKER).status_code == 404
    assert len(state(client)["trackers"]) == 1


# ---- bosses ----

def test_a_new_boss_brings_its_task_and_steps(client):
    area, home = new_area(client), new_list(client)
    made = boss(client, area, title="Taxes", list_id=home["id"], steps=steps("Find papers", "Send them"))
    assert made.status_code == 201, made.text
    assert (made.json()["hp"], made.json()["max_hp"]) == (2, 2)
    assert made.json()["difficulty"] == "medium"
    task = client.get("/api/sync").json()["lists"][0]["tasks"][0]
    assert task["id"] == made.json()["task_id"] and [s["text"] for s in task["checklist"]] == ["Find papers", "Send them"]
    for step in task["checklist"]:
        client.patch(f"/api/tasks/{task['id']}", json={"check": {"id": step["id"], "done": True}})
    after = state(client)
    assert after["bosses"] == [] and [b["title"] for b in after["trophies"]] == ["Taxes"] and after["hero"]["xp"] > 0


def test_boss_difficulty_is_settable_and_scales_rounded_xp(client):
    area, home = new_area(client), new_list(client)
    started = boss(client, area, title="A hard task", list_id=home["id"], steps=steps("One"),
                   difficulty="easy")
    assert started.status_code == 201 and started.json()["difficulty"] == "easy"

    changed = client.patch(f"/api/bosses/{started.json()['task_id']}/difficulty", json={"difficulty": "hard"})
    assert changed.status_code == 200 and changed.json()["difficulty"] == "hard"
    task_id = started.json()["task_id"]
    item_id = client.get("/api/sync").json()["lists"][0]["tasks"][0]["checklist"][0]["id"]
    assert client.patch(f"/api/tasks/{task_id}", json={"check": {"id": item_id, "done": True}}).status_code == 200
    assert state(client)["hero"]["xp"] == 38


def test_bad_boss_difficulties_are_422(client):
    area, home = new_area(client), new_list(client)
    for difficulty in ("trivial", "", 1, True):
        response = boss(client, area, title="Invalid", list_id=home["id"], steps=steps("One"),
                        difficulty=difficulty)
        assert response.status_code == 422


def test_a_boss_can_be_started_with_an_optional_time_limit(client):
    area, home = new_area(client), new_list(client)
    started = boss(client, area, title="Deadline", list_id=home["id"], steps=steps("Finish"),
                   time_limit_hours=24)
    assert started.status_code == 201, started.text
    assert started.json()["deadline_at"] is not None
    assert state(client)["bosses"][0]["deadline_at"] == started.json()["deadline_at"]
    for hours in (0, -1, 8761, True, 1.5):
        response = boss(client, new_area(client, f"Area {hours}"), title="Invalid", list_id=home["id"],
                        steps=steps("Finish"), time_limit_hours=hours)
        assert response.status_code == 422


def test_an_overdue_boss_can_be_retaken_with_more_time(client, monkeypatch):
    from taskly import game

    area, home = new_area(client), new_list(client)
    monkeypatch.setattr(game, "_stamp", lambda: "2026-12-10T12:00:00Z")
    started = boss(client, area, title="Deadline", list_id=home["id"], steps=steps("Finish"),
                   time_limit_hours=1)
    assert started.status_code == 201
    task_id = started.json()["task_id"]
    monkeypatch.setattr(game, "_stamp", lambda: "2026-12-10T13:00:00Z")
    assert state(client)["failed_bosses"][0]["id"] == started.json()["id"]

    retaken = client.post(f"/api/bosses/{task_id}/retake", json={"time_limit_hours": 4})
    assert retaken.status_code == 200, retaken.text
    assert retaken.json()["id"] == started.json()["id"]
    assert retaken.json()["status"] == "active"
    assert retaken.json()["deadline_at"] == "2026-12-10T17:00:00Z"
    assert state(client)["failed_bosses"] == []

    monkeypatch.setattr(game, "_stamp", lambda: "2026-12-10T17:00:00Z")
    assert state(client)["failed_bosses"]
    without_timer = client.post(f"/api/bosses/{task_id}/retake", json={})
    assert without_timer.status_code == 200, without_timer.text
    assert without_timer.json()["deadline_at"] is None
    for hours in (0, -1, 8761, True, 1.5):
        response = client.post(f"/api/bosses/{task_id}/retake", json={"time_limit_hours": hours})
        assert response.status_code == 422


def test_an_active_boss_timer_can_be_changed_or_removed(client, monkeypatch):
    from taskly import game

    area, home = new_area(client), new_list(client)
    monkeypatch.setattr(game, "_stamp", lambda: "2026-12-10T12:00:00Z")
    started = boss(client, area, title="Deadline", list_id=home["id"], steps=steps("Finish"),
                   time_limit_hours=5)
    task_id = started.json()["task_id"]
    monkeypatch.setattr(game, "_stamp", lambda: "2026-12-10T13:00:00Z")
    assert client.patch(f"/api/bosses/{task_id}/timer", json={"time_limit_hours": 2}).json()["deadline_at"] == \
        "2026-12-10T15:00:00Z"
    assert client.patch(f"/api/bosses/{task_id}/timer", json={"time_limit_hours": None}).json()["deadline_at"] is None
    assert client.patch(f"/api/bosses/{task_id}/timer", json={"time_limit_hours": 1}).json()["deadline_at"] == \
        "2026-12-10T14:00:00Z"
    assert client.patch(f"/api/bosses/{task_id}/timer", json={}).status_code == 422
    for hours in (0, -1, 8761, True, 1.5):
        response = client.patch(f"/api/bosses/{task_id}/timer", json={"time_limit_hours": hours})
        assert response.status_code == 422

    monkeypatch.setattr(game, "_stamp", lambda: "2026-12-10T14:00:00Z")
    assert client.patch(f"/api/bosses/{task_id}/timer", json={"time_limit_hours": 2}).status_code == 404
    assert state(client)["overdue_bosses"][0]["id"] == started.json()["id"]


def test_a_task_becomes_a_boss_and_gets_steps_only_if_it_has_none(client):
    work, body, home = new_area(client), new_area(client, "Body"), new_list(client)
    plain = new_task(client, home["id"], "Move house")
    assert boss(client, work, task_id=plain["id"]).status_code == 422  # no steps, no health
    assert boss(client, work, task_id=plain["id"], steps=steps("Pack")).json()["max_hp"] == 1
    other = new_task(client, home["id"], "Run 10k")
    client.patch(f"/api/tasks/{other['id']}", json={"checklist": steps("3k", "5k")})
    assert boss(client, body, task_id=other["id"], steps=steps("ignored")).json()["max_hp"] == 2


def test_a_refused_boss_leaves_nothing_behind(client):
    area, home = new_area(client), new_list(client)
    plain = new_task(client, home["id"], "Plain")
    assert boss(client, area, title="First", list_id=home["id"], steps=steps("One")).status_code == 201
    second = boss(client, area, title="Second", list_id=home["id"], steps=steps("One"))
    assert second.status_code == 422 and "First" in second.json()["detail"]
    assert boss(client, area, task_id=plain["id"], steps=steps("One")).status_code == 422
    assert boss(client, new_area(client, "Body"), title="No steps", list_id=home["id"]).status_code == 422
    assert boss(client, {"id": str(uuid4())}, title="No area", list_id=home["id"], steps=steps("One")).status_code == 404
    assert boss(client, area).status_code == 422
    tasks = {t["title"]: t["checklist"] for t in client.get("/api/sync").json()["lists"][0]["tasks"]}
    assert set(tasks) == {"First", "Plain"} and tasks["Plain"] == []


def test_bosses_stay_on_my_own_lists_and_areas(client, other):
    area, home = new_area(client), new_list(client)
    theirs = new_area(other)
    task = new_task(client, home["id"])
    assert boss(other, theirs, task_id=task["id"], steps=steps("One")).status_code == 404
    assert boss(other, theirs, title="Mine", list_id=home["id"], steps=steps("One")).status_code == 404
    assert boss(client, theirs, task_id=task["id"], steps=steps("One")).status_code == 404
    assert boss(client, area, task_id=task["id"], steps=steps("One")).status_code == 201
    assert other.delete(f"/api/bosses/{task['id']}").status_code == 404
    assert client.delete(f"/api/bosses/{task['id']}").json()["status"] == "retired"
    assert len(client.get("/api/sync").json()["lists"][0]["tasks"]) == 1  # the task stays


# ---- a quest's area ----

def test_a_quest_takes_an_area_and_pays_it(client):
    area, task = new_area(client), new_task(client, new_list(client)["id"])
    assert put_quest(client, task).json()["quests"][0]["area_id"] is None
    assert put_quest(client, task, area_id=area["id"]).json()["quests"][0]["area_id"] == area["id"]
    assert put_quest(client, task).json()["quests"][0]["area_id"] == area["id"]  # an older page's resend keeps it
    client.patch(f"/api/tasks/{task['id']}", json={"status": "done"})
    after = state(client)
    assert after["day"]["cleared"] is True and after["areas"][0]["xp"] > 0
    paid = after["areas"][0]["xp"]
    put_quest(client, task, area_id=new_area(client, "Body")["id"])  # a cleared day has paid: its areas stay
    after = state(client)
    assert after["day"]["quests"][0]["area_id"] == area["id"] and [a["xp"] for a in after["areas"]] == [paid, 0]


def test_a_quest_is_added_with_its_area_or_taken_out_of_it(client, other):
    area, home = new_area(client), new_list(client)
    task = new_task(client, home["id"])
    assert put_quest(client, task, area_id=area["id"]).json()["quests"][0]["area_id"] == area["id"]
    cleared = client.put(f"/api/game/days/{DAY}/quests/{task['id']}", json={"area_id": None})
    assert cleared.json()["quests"][0]["area_id"] is None
    assert put_quest(client, task, area_id=new_area(other)["id"]).status_code == 404
    assert put_quest(client, new_task(client, home["id"]), area_id=str(uuid4())).status_code == 404


# ---- closing the day ----

def test_closing_the_day_settles_every_quest(client):
    home = new_list(client)
    kept, moved, dropped = (new_task(client, home["id"], t) for t in ("Kept", "Moved", "Dropped"))
    client.patch(f"/api/tasks/{moved['id']}", json={"due_date": DAY, "due_time": "15:00", "due_zone": "America/New_York"})
    for task in (kept, moved, dropped):
        put_quest(client, task)
    tracker = new_tracker(client, name="Reels", unit="minutes", direction="at_most", target=30)

    unresolved = close(client, resolutions=[{"task_id": kept["id"], "outcome": "carry"}])
    assert unresolved.status_code == 422 and "Moved" in unresolved.json()["detail"]
    assert close(client, resolutions=[{"task_id": moved["id"], "outcome": "reschedule"}]).status_code == 422
    assert state(client)["day"]["closed"] is False

    closed = close(client, summary=" A calm day ", trackers=[{"tracker_id": tracker["id"], "amount": 20}], resolutions=[
        {"task_id": kept["id"], "outcome": "carry"}, {"task_id": moved["id"], "outcome": "reschedule", "date": "2027-01-05"},
        {"task_id": dropped["id"], "outcome": "drop"}])
    assert closed.status_code == 200, closed.text
    assert {q["title"]: q["outcome"] for q in closed.json()["quests"]} == {"Kept": "carried", "Moved": "rescheduled", "Dropped": "dropped"}
    after = state(client)
    assert (after["day"]["closed_by"], after["day"]["summary"]) == ("user", "A calm day")
    assert after["trackers"][0]["today_total"] == 20 and after["trackers"][0]["day_hit"] is True
    tasks = {t["title"]: t for t in client.get("/api/sync").json()["lists"][0]["tasks"]}
    assert (tasks["Moved"]["due_date"], tasks["Moved"]["due_time"]) == ("2027-01-05", "15:00")
    assert len(tasks) == 3 and tasks["Dropped"]["status"] == "new"  # a dropped quest's task stays
    assert [q["title"] for q in client.get("/api/game", params={"today": TOMORROW}).json()["day"]["quests"]] == ["Kept"]


def test_a_closed_day_only_takes_a_new_summary(client):
    tracker = new_tracker(client)
    assert close(client, trackers=[{"tracker_id": tracker["id"], "amount": 4}]).status_code == 200
    again = close(client, summary="Later thought", trackers=[{"tracker_id": tracker["id"], "amount": 4}])
    assert again.status_code == 200 and again.json()["summary"] == "Later thought"
    assert state(client)["trackers"][0]["today_total"] == 4


def test_days_that_have_not_come_and_odd_bodies_are_refused(client, other):
    assert close(client, day="2999-01-01").status_code == 422
    assert close(client, trackers=[{"tracker_id": str(uuid4()), "amount": 1}]).status_code == 404
    assert close(client, trackers=[{"tracker_id": new_tracker(other)["id"], "amount": 1}]).status_code == 404
    task = new_task(other, new_list(other)["id"])
    assert close(client, resolutions=[{"task_id": task["id"], "outcome": "reschedule", "date": DAY}]).status_code == 404
    assert close(client, resolutions=[{"task_id": task["id"], "outcome": "drop"}]).status_code == 422
    assert state(client)["day"]["closed"] is False


def test_a_quest_on_a_list_i_left_can_still_be_dropped(client, other):
    home = new_list(other)
    other.post(f"/api/lists/{home['id']}/members", json={"username": "maria"})
    task = new_task(other, home["id"])
    assert put_quest(client, task).status_code == 200
    client.delete(f"/api/lists/{home['id']}/members/maria")
    assert close(client, resolutions=[{"task_id": task["id"], "outcome": "drop"}]).status_code == 200


# ---- encounters ----

def test_my_own_side_quest_needs_no_link_and_pays(client):
    area = new_area(client)
    made = client.post("/api/encounters", json={"title": "Walk", "day": DAY, "minutes": 15, "area_id": area["id"]})
    assert made.status_code == 201, made.text
    assert (made.json()["url"], made.json()["kind"], made.json()["state"]) == ("", "explore", "offered")
    client.patch(f"/api/encounters/{made.json()['id']}", json={"state": "done"})
    assert state(client)["areas"][0]["xp"] > 0


def test_side_quests_keep_the_daily_limit_and_real_links(client):
    def make(**body):
        return client.post("/api/encounters", json={"title": "Read", "day": DAY, **body})
    for bad in ({"url": "javascript:alert(1)"}, {"url": "example.com"}, {"title": " "}, {"minutes": 31}, {"day": "2999-01-01"}):
        assert make(**bad).status_code == 422, bad
    assert make(area_id=str(uuid4())).status_code == 404
    assert make(url=" https://example.com/a ").json()["url"] == "https://example.com/a"
    assert make().status_code == 201
    third = make()
    assert third.status_code == 422 and "At most 2" in third.json()["detail"]


# ---- rewards ----

def save_rewards(client, *rewards):
    return client.patch("/api/game/settings", json={"rewards": list(rewards)})


def give_xp(settings, hero_class, xp=1000):
    with closing(db.connect(settings.db_path)) as conn, conn:
        conn.execute("INSERT INTO xp_ledger (user_id, source, source_key, xp, day, hero_class) VALUES (1, 'day', ?, ?, ?, ?)",
                     (f"x:{hero_class}", xp, DAY, hero_class))


def be(client, hero_class):
    assert client.patch("/api/game/settings", json={"settings": {"hero_class": hero_class}}).status_code == 200


def test_rewards_are_replaced_and_keep_their_claims(client, settings):
    game_on, trip = {"level": 2, "text": "New game"}, {"level": 5, "text": "Trip", "area": "Work"}
    saved = save_rewards(client, game_on, trip).json()["settings"]["rewards"]
    assert [(r["text"], r["level"], r["area"], r["claimed_on"]) for r in saved] == [("New game", 2, None, None), ("Trip", 5, "Work", None)]
    with closing(db.connect(settings.db_path)) as conn, conn:
        conn.execute("INSERT INTO xp_ledger (user_id, source, source_key, xp, day) VALUES (1, 'day', 'x', 1000, ?)", (DAY,))
    assert client.patch("/api/game/settings", json={"claim_reward": saved[0]["id"], "today": DAY}).status_code == 200
    after = save_rewards(client, game_on).json()["settings"]["rewards"]
    assert [(r["id"], r["claimed_on"]) for r in after] == [(saved[0]["id"], DAY)]
    for bad in ({"level": 1, "text": "x"}, {"level": 2, "text": ""}, {"level": 2}):
        assert save_rewards(client, bad).status_code == 422
    assert save_rewards(client).json()["settings"]["rewards"] == []


def test_rewards_sent_without_a_class_keep_theirs_and_a_new_one_gets_the_current(client, settings):
    cake, walk = {"level": 2, "text": "Cake"}, {"level": 2, "text": "Walk"}
    save_rewards(client, {**cake, "hero_class": "knight"}, {**walk, "hero_class": "druid"})
    before = {r["text"]: r for r in state(client)["rewards"]}
    be(client, "mage")
    save_rewards(client, walk, {"level": 3, "text": "New"}, {"level": 4, "text": "Trip", "area": "Work"})  # an old page
    after = {r["text"]: r for r in state(client)["rewards"]}
    assert {text: r["hero_class"] for text, r in after.items()} == {"Walk": "druid", "New": "mage", "Trip": None}
    assert after["Walk"]["id"] == before["Walk"]["id"]


def test_two_classes_can_have_the_same_reward_and_each_keeps_its_claim(client, settings):
    cakes = [{"level": 2, "text": "Cake", "hero_class": "knight"}, {"level": 2, "text": "Cake", "hero_class": "druid"}]
    save_rewards(client, *cakes)
    knights, druids = state(client)["rewards"]
    assert knights["id"] != druids["id"]
    give_xp(settings, "druid")
    claim = lambda ref: client.patch("/api/game/settings", json={"claim_reward": ref, "today": DAY})
    assert claim(knights["id"]).status_code == 422  # the druid's level doesn't count
    assert claim("cake").status_code == 200  # by its text: the one that can be claimed
    for sent in (cakes, cakes[::-1], [{"level": 2, "text": "Cake"}] * 2):  # the last as an old page sends them
        save_rewards(client, *sent)
        assert {r["hero_class"]: r["claimed_on"] for r in state(client)["rewards"]} == {"knight": None, "druid": DAY}


def test_a_new_reward_sent_with_a_class_change_gets_the_new_class(client):
    be(client, "mage")
    changed = client.patch("/api/game/settings", json={"settings": {"hero_class": "druid"},
                                                       "rewards": [{"level": 2, "text": "Cake"}]})
    assert changed.status_code == 200 and [r["hero_class"] for r in state(client)["rewards"]] == ["druid"]
    refused = client.patch("/api/game/settings", json={"settings": {"hero_class": "bard"},
                                                       "rewards": [{"level": 2, "text": "Tea"}]})
    assert refused.status_code == 422
    after = state(client)
    assert after["settings"]["hero_class"] == "druid" and [r["text"] for r in after["rewards"]] == ["Cake"]


def test_a_rewards_class_must_be_one_of_the_six(client):
    assert save_rewards(client, {"level": 2, "text": "Cake", "hero_class": "bard"}).status_code == 422
