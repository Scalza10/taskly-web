import json
import uuid

import pytest
from fastapi.testclient import TestClient

from taskly import game
from conftest import add_user, connect_agent, login, new_list, new_task

HEADERS = {"Accept": "application/json, text/event-stream", "MCP-Protocol-Version": "2025-06-18"}


def rpc(client, token, method, params=None, headers=None):
    response = client.post("/mcp", json={"jsonrpc": "2.0", "id": 1, "method": method, "params": params or {}},
                           headers={**HEADERS, "Authorization": f"Bearer {token}", **(headers or {})})
    assert response.status_code == 200, response.text
    assert response.headers["cache-control"] == "no-store"
    return response.json()["result"]


def call(client, token, tool, **arguments):
    """A tool's answer, or the error text for a tool error."""
    result = rpc(client, token, "tools/call", {"name": tool, "arguments": arguments})
    text = result["content"][0]["text"]
    return text if result["isError"] else json.loads(text)


@pytest.fixture
def token(client):
    """maria's agent; client is maria's browser."""
    return connect_agent(client)["access_token"]


def test_initialize_and_the_tools(client, token):
    result = rpc(client, token, "initialize", {"protocolVersion": "2025-06-18", "capabilities": {},
                                               "clientInfo": {"name": "test", "version": "1"}})
    assert result["serverInfo"]["name"] == "Taskly" and "complete_task" in result["instructions"]
    tools = {tool["name"]: tool for tool in rpc(client, token, "tools/list")["tools"]}
    assert set(tools) == {"list_lists", "list_tasks", "create_list", "add_tasks", "complete_task", "set_task_status",
                          "update_task", "delete_task", "rename_list", "clear_done", "delete_list", "check_item",
                          "get_game", "plan_day", "close_day", "log_tracker", "offer_encounters",
                          "update_encounter", "start_boss", "set_area", "set_tracker", "update_game_settings"}
    assert tools["check_item"]["annotations"]["destructiveHint"] is False
    assert tools["check_item"]["inputSchema"]["required"] == ["task_id", "item"]
    assert tools["rename_list"]["annotations"]["destructiveHint"] is False
    assert tools["clear_done"]["annotations"]["destructiveHint"] is True
    assert tools["delete_list"]["annotations"]["destructiveHint"] is True
    assert tools["set_task_status"]["inputSchema"]["properties"]["status"]["enum"] == ["new", "progress", "done"]
    assert tools["list_tasks"]["annotations"]["readOnlyHint"] is True
    assert tools["add_tasks"]["annotations"]["destructiveHint"] is False
    assert tools["update_task"]["annotations"]["destructiveHint"] is False
    assert tools["delete_task"]["annotations"]["destructiveHint"] is True
    # Agents from before notes and due dates still send just these.
    assert tools["add_tasks"]["inputSchema"]["required"] == ["list"]
    assert tools["update_task"]["inputSchema"]["required"] == ["task_id"]
    # Each new task's fields are spelled out in place: some clients don't follow $ref.
    assert "$ref" not in json.dumps(tools["add_tasks"]["inputSchema"])
    item = tools["add_tasks"]["inputSchema"]["properties"]["tasks"]["anyOf"][0]["items"]
    assert {"title", "notes", "due_date", "due_time", "due_zone", "repeat", "checklist"} <= set(item["properties"])
    assert item["required"] == ["title"]
    assert "checklist" in tools["update_task"]["inputSchema"]["properties"] and "check_item" in result["instructions"]
    assert "repeat" in tools["update_task"]["inputSchema"]["properties"] and "FROM=DONE" in result["instructions"]
    assert "encounter done" in result["instructions"] and "XP comes only from closures" in result["instructions"]
    assert "finished quest or an ordinary task earns none" in result["instructions"]
    assert tools["get_game"]["annotations"]["readOnlyHint"] is True
    assert tools["plan_day"]["inputSchema"].get("required", []) == [] and "plan_day" in result["instructions"]
    assert tools["close_day"]["annotations"]["idempotentHint"] is True
    assert "$ref" not in json.dumps(tools["plan_day"]["inputSchema"])
    assert "$ref" not in json.dumps(tools["close_day"]["inputSchema"])
    assert tools["update_game_settings"]["description"].startswith("Call only after the user approved the change.")
    assert "$ref" not in json.dumps(tools["update_game_settings"]["inputSchema"])
    assert tools["set_tracker"]["inputSchema"]["required"] == ["name"]


def test_no_token_points_at_the_sign_in(anon):
    response = anon.post("/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"}, headers=HEADERS)
    assert response.status_code == 401
    assert response.headers["www-authenticate"] == (
        'Bearer resource_metadata="http://testserver/.well-known/oauth-protected-resource/mcp", scope="tasks"')
    assert response.headers["cache-control"] == "no-store"


def test_a_bad_token_is_refused(anon):
    response = anon.post("/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"},
                         headers={**HEADERS, "Authorization": "Bearer nonsense"})
    assert response.status_code == 401 and 'error="invalid_token"' in response.headers["www-authenticate"]


def test_a_token_is_for_this_address_only(client, token):
    response = client.post("/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"},
                           headers={**HEADERS, "Authorization": f"Bearer {token}", "Host": "other.example"})
    assert response.status_code == 401


def test_a_cross_site_request_is_refused(client, token):
    response = client.post("/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"},
                           headers={**HEADERS, "Authorization": f"Bearer {token}", "Origin": "https://evil.example"})
    assert response.status_code == 403


def test_a_trailing_slash_goes_to_the_address(client, token):
    response = client.post("/mcp/", json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"},
                           headers={**HEADERS, "Authorization": f"Bearer {token}"}, follow_redirects=False)
    assert response.status_code == 307 and response.headers["location"] == "http://testserver/mcp"


def test_a_disabled_user_is_cut_off(client, token, conn):
    conn.execute("UPDATE users SET disabled_at = '2026-01-01T00:00:00Z' WHERE username = 'maria'")
    conn.commit()
    response = client.post("/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"},
                           headers={**HEADERS, "Authorization": f"Bearer {token}"})
    assert response.status_code == 401


def test_create_a_list_and_add_tasks(client, token):
    made = call(client, token, "create_list", name="  Weekend ")
    assert (made["name"], made["owner"], made["role"]) == ("Weekend", "maria", "owner")
    added = call(client, token, "add_tasks", list="weekend", titles=["Bake bread", " Call mum "])
    assert added["list"] == {"id": made["id"], "name": "Weekend"}
    assert [t["title"] for t in added["added"]] == ["Bake bread", "Call mum"]
    assert all(t["created_by"] == "maria" and not t["done"] for t in added["added"])
    # The page sees them on its next sync.
    [weekend] = client.get("/api/sync").json()["lists"]
    assert {t["title"] for t in weekend["tasks"]} == {"Bake bread", "Call mum"}


def test_lists_and_their_counts(client, token):
    groceries = new_list(client, "Groceries")
    milk = new_task(client, groceries["id"], "Milk")
    eggs = new_task(client, groceries["id"], "Eggs")
    new_task(client, groceries["id"], "Bread")
    client.patch(f"/api/tasks/{milk['id']}", json={"done": True})
    client.patch(f"/api/tasks/{eggs['id']}", json={"status": "progress"})
    [found] = call(client, token, "list_lists")["lists"]
    assert (found["id"], found["name"], found["open"], found["in_progress"], found["done"]) == (
        groceries["id"], "Groceries", 2, 1, 1)


def test_open_and_all_tasks(client, token):
    groceries, work = new_list(client, "Groceries"), new_list(client, "Work")
    milk = new_task(client, groceries["id"], "Milk")
    new_task(client, groceries["id"], "Eggs")
    new_task(client, work["id"], "Report")
    client.patch(f"/api/tasks/{milk['id']}", json={"done": True})

    every = call(client, token, "list_tasks")["lists"]
    assert {l["name"]: [t["title"] for t in l["tasks"]] for l in every} == {"Groceries": ["Eggs"], "Work": ["Report"]}
    [one] = call(client, token, "list_tasks", list=groceries["id"], include_done=True)["lists"]
    assert sorted(t["title"] for t in one["tasks"]) == ["Eggs", "Milk"]


def test_agents_see_due_dates(client, token):
    groceries = new_list(client)
    milk = new_task(client, groceries["id"], "Milk")
    new_task(client, groceries["id"], "Eggs")
    client.patch(f"/api/tasks/{milk['id']}", json={"due_date": "2026-10-17", "due_time": "15:00", "due_zone": "America/New_York"})
    [one] = call(client, token, "list_tasks", list=groceries["id"])["lists"]
    seen = {t["title"]: (t["due_date"], t["due_time"], t["due_zone"]) for t in one["tasks"]}
    assert seen == {"Milk": ("2026-10-17", "15:00", "America/New_York"), "Eggs": (None, None, None)}


def test_agents_see_notes(client, token):
    groceries = new_list(client)
    client.post("/api/tasks", json={"id": str(uuid.uuid4()), "list_id": groceries["id"], "title": "Milk", "notes": "The oat one"})
    new_task(client, groceries["id"], "Eggs")
    [one] = call(client, token, "list_tasks", list=groceries["id"])["lists"]
    assert {t["title"]: t["notes"] for t in one["tasks"]} == {"Milk": "The oat one", "Eggs": None}


def test_add_tasks_with_notes_and_due_dates(client, token):
    groceries = new_list(client, "Groceries")
    added = call(client, token, "add_tasks", list="Groceries", titles=["Bread"], tasks=[
        {"title": " Plumber ", "notes": "  Call first\nhttps://example.com  ", "due_date": "2026-10-20"},
        {"title": "Dentist", "due_date": "2026-10-21", "due_time": "15:00", "due_zone": "America/New_York"},
        {"title": "Eggs", "notes": "   "},
    ])["added"]
    # Titles first, then tasks, in order.
    assert [t["title"] for t in added] == ["Bread", "Plumber", "Dentist", "Eggs"]
    assert {t["title"]: t["notes"] for t in added} == {"Bread": None, "Plumber": "Call first\nhttps://example.com",
                                                       "Dentist": None, "Eggs": None}
    assert [(t["due_date"], t["due_time"], t["due_zone"]) for t in added] == [
        (None, None, None), ("2026-10-20", None, None), ("2026-10-21", "15:00", "America/New_York"), (None, None, None)]
    # The page sees them on its next sync.
    seen = {t["title"]: (t["notes"], t["due_date"]) for t in client.get("/api/sync").json()["lists"][0]["tasks"]}
    assert seen["Plumber"] == ("Call first\nhttps://example.com", "2026-10-20")
    assert call(client, token, "add_tasks", list=groceries["id"], tasks=[{"title": "Only tasks"}])["added"][0]["title"] == "Only tasks"


def test_add_tasks_errors_add_nothing(client, token):
    new_list(client, "Groceries")
    errors = [
        call(client, token, "add_tasks", list="Groceries"),
        call(client, token, "add_tasks", list="Groceries", titles=[], tasks=[]),
        call(client, token, "add_tasks", list="Groceries", titles=["x"] * 30, tasks=[{"title": "y"}] * 21),
        call(client, token, "add_tasks", list="Groceries", tasks=[{"title": "Dentist", "due_date": "2026-10-21", "due_time": "15:00"}]),
        call(client, token, "add_tasks", list="Groceries", titles=["Milk"], tasks=[{"title": "Rent", "due_date": "2026-02-30"}]),
        call(client, token, "add_tasks", list="Groceries", titles=["Milk"], tasks=[{"title": "Rent", "notes": "x" * 2001}]),
        call(client, token, "add_tasks", list="Groceries", tasks=[{"notes": "no title"}]),
    ]
    assert "Give titles, or tasks" in errors[0] and "Give titles, or tasks" in errors[1]
    assert "50" in errors[2]
    assert "due_time and due_zone come together" in errors[3]
    assert "due_date" in errors[4] and "notes" in errors[5] and "title" in errors[6]
    assert client.get("/api/sync").json()["lists"][0]["tasks"] == []


def test_update_task_notes_and_due_dates(client, token):
    milk = new_task(client, new_list(client)["id"], "Milk")
    update = lambda **arguments: call(client, token, "update_task", task_id=milk["id"], **arguments)

    assert update(notes="  The oat one  ")["notes"] == "The oat one"
    renamed = update(title="Oat milk")
    assert (renamed["title"], renamed["notes"]) == ("Oat milk", "The oat one")  # left out: kept
    assert update(title="Oat milk (2)", notes=None)["notes"] == "The oat one"  # null: kept too
    assert update(notes="")["notes"] is None  # "": removed

    dated = update(due_date="2026-10-20")
    assert (dated["due_date"], dated["due_time"], dated["title"]) == ("2026-10-20", None, "Oat milk (2)")
    timed = update(due_date="2026-10-21", due_time="09:30", due_zone="Atlantic/Canary")
    assert (timed["due_date"], timed["due_time"], timed["due_zone"]) == ("2026-10-21", "09:30", "Atlantic/Canary")
    assert update(notes="Two cartons")["due_time"] == "09:30"  # other changes leave it
    cleared = update(due_date="")
    assert (cleared["due_date"], cleared["due_time"], cleared["due_zone"], cleared["notes"]) == (None, None, None, "Two cartons")
    assert client.get("/api/sync").json()["lists"][0]["tasks"][0]["notes"] == "Two cartons"

    assert "Nothing to change" in update()
    assert "Nothing to change" in update(title=None, notes=None)
    assert "due_time and due_zone come together" in update(due_date="2026-10-21", due_time="09:30")
    assert "with their due_date" in update(due_time="09:30", due_zone="Atlantic/Canary")
    assert "a due_time needs a due_date" in update(due_date="", due_time="09:30", due_zone="Atlantic/Canary")
    assert "due_date" in update(due_date="2026-02-30")
    assert "due_date" in update(due_date="Friday")
    assert "due_zone" in update(due_date="2026-10-21", due_time="09:30", due_zone="Mars/Olympus")
    assert "notes" in update(notes="x" * 2001)
    assert update(title="Oat milk (3)")["due_date"] is None


def test_add_repeating_tasks(client, token):
    new_list(client, "Chores")
    added = call(client, token, "add_tasks", list="Chores", tasks=[
        {"title": "Bins", "due_date": "2026-10-19", "repeat": "FREQ=WEEKLY"},
        {"title": "Plants", "due_date": "2026-10-19", "repeat": "rrule:freq=daily;interval=3;from=done"},
        {"title": "Rent", "due_date": "2026-10-19", "repeat": ""},
    ])["added"]
    # Canonical, with the parts left out taken from the due date.
    assert [t["repeat"] for t in added] == ["FREQ=WEEKLY;BYDAY=MO", "FREQ=DAILY;INTERVAL=3;FROM=DONE", None]
    [chores] = call(client, token, "list_tasks", list="Chores")["lists"]
    assert {t["title"]: t["repeat"] for t in chores["tasks"]} == {
        "Bins": "FREQ=WEEKLY;BYDAY=MO", "Plants": "FREQ=DAILY;INTERVAL=3;FROM=DONE", "Rent": None}
    assert "a repeat needs a due_date" in call(client, token, "add_tasks", list="Chores", titles=["Milk"],
                                               tasks=[{"title": "Bins", "repeat": "FREQ=WEEKLY"}])
    assert "FREQ" in call(client, token, "add_tasks", list="Chores", tasks=[{"title": "x", "due_date": "2026-10-19", "repeat": "HOURLY"}])
    assert len(call(client, token, "list_tasks", list="Chores")["lists"][0]["tasks"]) == 3  # nothing more added


def test_update_task_repeats(client, token):
    bins = new_task(client, new_list(client)["id"], "Bins")
    update = lambda **arguments: call(client, token, "update_task", task_id=bins["id"], **arguments)

    assert "needs a due date" in update(repeat="FREQ=WEEKLY")
    assert update(due_date="2026-10-19", repeat="FREQ=WEEKLY")["repeat"] == "FREQ=WEEKLY;BYDAY=MO"
    assert update(title="Bins out", repeat=None)["repeat"] == "FREQ=WEEKLY;BYDAY=MO"  # null: kept
    assert update(due_date="2026-10-20")["repeat"] == "FREQ=WEEKLY;BYDAY=TU"  # set from the date: moves with it
    assert update(repeat="FREQ=WEEKLY;BYDAY=MO,TH")["repeat"] == "FREQ=WEEKLY;BYDAY=MO,TH"
    assert update(repeat="")["repeat"] is None  # "": stopped
    update(repeat="FREQ=DAILY")
    assert update(due_date="")["repeat"] is None  # no due date, no repeat
    assert "FREQ" in update(due_date="2026-10-19", repeat="FREQ=HOURLY")
    assert "Nothing to change" in update(repeat=None) and "repeat" in update()


def test_stars(client, token):
    new_list(client, "Work")
    added = call(client, token, "add_tasks", list="Work", titles=["Report"], tasks=[
        {"title": "Call the bank", "starred": True}, {"title": "Emails", "starred": None}])["added"]
    assert {t["title"]: t["starred"] for t in added} == {"Report": False, "Call the bank": True, "Emails": False}
    report = added[0]
    update = lambda **arguments: call(client, token, "update_task", task_id=report["id"], **arguments)

    assert update(starred=True)["starred"] is True
    assert update(title="Report (Q3)", starred=None)["starred"] is True  # null: kept
    # Starred first, in list_tasks as on the page.
    [work] = call(client, token, "list_tasks", list="Work")["lists"]
    assert [t["title"] for t in work["tasks"]] == ["Report (Q3)", "Call the bank", "Emails"]
    assert update(starred=False)["starred"] is False
    assert "Nothing to change" in update(starred=None) and "starred" in update()


def test_checklists(client, token):
    new_list(client, "School")
    [study] = call(client, token, "add_tasks", list="School", tasks=[
        {"title": "Study for the test", "checklist": ["Chapter 1", "Chapter 2", "Chapter 3"]}])["added"]
    assert [(i["text"], i["done"]) for i in study["checklist"]] == [("Chapter 1", False), ("Chapter 2", False), ("Chapter 3", False)]
    check = lambda item, **arguments: call(client, token, "check_item", task_id=study["id"], item=item, **arguments)

    # By text, any case, or by id; the first tick starts it, the last finishes it.
    first = check("chapter 1")
    assert (first["status"], first["checklist"][0]["done"]) == ("progress", True)
    assert check(study["checklist"][1]["id"])["status"] == "progress"
    assert check("Chapter 3")["status"] == "done"
    assert check("Chapter 3", done=False)["status"] == "progress"
    assert 'no step "Chapter 9". Its steps: "Chapter 1", "Chapter 2", "Chapter 3"' in check("Chapter 9")

    # update_task rewrites the steps: one with the same text keeps its tick, the new one is unticked,
    # and the status stays.
    update = lambda **arguments: call(client, token, "update_task", task_id=study["id"], **arguments)
    edited = update(checklist=["Chapter 1", "Chapter 4"])
    assert [(i["text"], i["done"]) for i in edited["checklist"]] == [("Chapter 1", True), ("Chapter 4", False)]
    assert edited["checklist"][0]["id"] == study["checklist"][0]["id"]
    assert edited["status"] == "progress"
    assert update(title="Study", checklist=None)["checklist"] == edited["checklist"]  # null: kept
    assert update(checklist=[])["checklist"] == []
    assert "no checklist" in check("Chapter 1")
    plain = call(client, token, "add_tasks", list="School", titles=["Pens"])["added"][0]
    assert plain["checklist"] == []


def test_the_last_tick_on_a_repeating_task_answers_with_the_next(client, token):
    chores = new_list(client)
    [review] = call(client, token, "add_tasks", list=chores["id"], tasks=[
        {"title": "Weekly review", "due_date": "2026-11-16", "repeat": "FREQ=WEEKLY", "checklist": ["Inbox", "Calendar"]}])["added"]
    call(client, token, "check_item", task_id=review["id"], item="Inbox")
    done = call(client, token, "check_item", task_id=review["id"], item="Calendar", today="2026-11-16")
    assert (done["status"], done["next"]["due_date"]) == ("done", "2026-11-23")
    assert [(i["text"], i["done"]) for i in done["next"]["checklist"]] == [("Inbox", False), ("Calendar", False)]


def test_finishing_a_repeating_task_answers_with_the_next(client, token):
    chores = new_list(client)
    bins = call(client, token, "add_tasks", list=chores["id"], tasks=[
        {"title": "Bins", "notes": "Both", "due_date": "2026-10-19", "repeat": "FREQ=WEEKLY;BYDAY=MO"}])["added"][0]

    done = call(client, token, "complete_task", task_id=bins["id"])

    assert (done["status"], done["repeat"]) == ("done", None)
    made = done["next"]
    assert (made["title"], made["notes"], made["status"], made["repeat"]) == ("Bins", "Both", "new", "FREQ=WEEKLY;BYDAY=MO")
    assert made["due_date"] > "2026-10-19"
    assert "next" not in call(client, token, "complete_task", task_id=bins["id"])  # done already: nothing more
    # The board's way, and a plain task: no next.
    finished = call(client, token, "set_task_status", task_id=made["id"], status="done")
    assert finished["next"]["repeat"] == "FREQ=WEEKLY;BYDAY=MO" and finished["next"]["due_date"] > made["due_date"]
    plain = new_task(client, chores["id"], "Milk")
    assert "next" not in call(client, token, "set_task_status", task_id=plain["id"], status="done")
    assert len(client.get("/api/sync").json()["lists"][0]["tasks"]) == 4


def test_days_after_its_done_count_from_the_users_today(client, token):
    # Late in the evening west of UTC, UTC's date is already tomorrow: the agent says which day it is.
    chores = new_list(client)
    plants = call(client, token, "add_tasks", list=chores["id"], tasks=[
        {"title": "Plants", "due_date": "2026-10-19", "repeat": "FREQ=DAILY;INTERVAL=3;FROM=DONE"}])["added"][0]
    done = call(client, token, "complete_task", task_id=plants["id"], today="2026-10-18")
    assert done["next"]["due_date"] == "2026-10-21"
    again = call(client, token, "set_task_status", task_id=done["next"]["id"], status="done", today="2026-10-20")
    assert again["next"]["due_date"] == "2026-10-23"
    assert "today" in call(client, token, "complete_task", task_id=plants["id"], today="2026-02-30")


def test_close_and_reopen_a_task(client, token):
    milk = new_task(client, new_list(client)["id"], "Milk")
    closed = call(client, token, "complete_task", task_id=milk["id"])
    assert (closed["status"], closed["done"], closed["done_by"]) == ("done", True, "maria")
    reopened = call(client, token, "complete_task", task_id=milk["id"], done=False)
    assert (reopened["status"], reopened["done"]) == ("new", False)


def test_set_a_tasks_status(client, token):
    milk = new_task(client, new_list(client)["id"], "Milk")
    started = call(client, token, "set_task_status", task_id=milk["id"], status="progress")
    assert (started["status"], started["done"]) == ("progress", False)
    # An in-progress task isn't finished, so done=false leaves it in progress.
    assert call(client, token, "complete_task", task_id=milk["id"], done=False)["status"] == "progress"
    finished = call(client, token, "set_task_status", task_id=milk["id"], status="done")
    assert (finished["status"], finished["done"], finished["done_by"]) == ("done", True, "maria")
    assert call(client, token, "set_task_status", task_id=milk["id"], status="new")["done_by"] is None
    assert "status" in call(client, token, "set_task_status", task_id=milk["id"], status="later")
    assert "No such task" in call(client, token, "set_task_status", task_id="not-an-id", status="done")


def test_rename_a_task(client, token):
    groceries = new_list(client)
    milk = new_task(client, groceries["id"], "Milk")
    renamed = call(client, token, "update_task", task_id=milk["id"], title="  Oat milk ")
    assert (renamed["id"], renamed["title"], renamed["status"]) == (milk["id"], "Oat milk", "new")
    assert client.get("/api/sync").json()["lists"][0]["tasks"][0]["title"] == "Oat milk"
    assert "title" in call(client, token, "update_task", task_id=milk["id"], title="  ")
    assert "title" in call(client, token, "update_task", task_id=milk["id"], title="x" * 501)
    assert "No such task" in call(client, token, "update_task", task_id="not-an-id", title="Eggs")


def test_delete_a_task(client, token):
    groceries = new_list(client)
    milk = new_task(client, groceries["id"], "Milk")
    bread = new_task(client, groceries["id"], "Bread")
    deleted = call(client, token, "delete_task", task_id=milk["id"])
    assert deleted["deleted"]["id"] == milk["id"] and deleted["deleted"]["title"] == "Milk"
    assert [t["id"] for t in client.get("/api/sync").json()["lists"][0]["tasks"]] == [bread["id"]]
    assert "No such task" in call(client, token, "delete_task", task_id=milk["id"])


def test_rename_a_list(client, token):
    groceries = new_list(client, "Groceries")
    renamed = call(client, token, "rename_list", list="groceries", name="  Food ")
    assert (renamed["id"], renamed["name"], renamed["owner"]) == (groceries["id"], "Food", "maria")
    assert client.get("/api/sync").json()["lists"][0]["name"] == "Food"
    assert "name" in call(client, token, "rename_list", list="Food", name="  ")
    assert "name" in call(client, token, "rename_list", list="Food", name="x" * 101)
    assert "no list called" in call(client, token, "rename_list", list="Groceries", name="Shop")


def test_clear_done(client, token):
    groceries, work = new_list(client, "Groceries"), new_list(client, "Work")
    milk, eggs = new_task(client, groceries["id"], "Milk"), new_task(client, groceries["id"], "Eggs")
    bread = new_task(client, groceries["id"], "Bread")
    report = new_task(client, work["id"], "Report")
    for task in [milk, eggs, report]:
        client.patch(f"/api/tasks/{task['id']}", json={"status": "done"})
    client.patch(f"/api/tasks/{bread['id']}", json={"status": "progress"})

    cleared = call(client, token, "clear_done", list="Groceries")
    assert cleared["list"] == {"id": groceries["id"], "name": "Groceries"}
    assert sorted(t["title"] for t in cleared["deleted"]) == ["Eggs", "Milk"]
    tasks_now = {l["name"]: [t["title"] for t in l["tasks"]] for l in client.get("/api/sync").json()["lists"]}
    assert tasks_now == {"Groceries": ["Bread"], "Work": ["Report"]}  # only that list's done ones
    assert call(client, token, "clear_done", list="Groceries")["deleted"] == []


def test_delete_a_list(client, token):
    groceries = new_list(client, "Groceries")
    new_list(client, "Work")
    for title in ["Milk", "Eggs"]:
        new_task(client, groceries["id"], title)
    deleted = call(client, token, "delete_list", list="Groceries")["deleted"]
    assert deleted == {"id": groceries["id"], "name": "Groceries", "members": ["maria"], "tasks": 2}
    assert [l["name"] for l in call(client, token, "list_lists")["lists"]] == ["Work"]
    assert "no list called" in call(client, token, "delete_list", list=groceries["id"])


def test_errors_are_tool_errors(client, token):
    assert "create_list makes one" in call(client, token, "list_tasks", list="Groceries")
    new_list(client, "Groceries")
    new_list(client, "Work")
    assert 'no list called "Shopping". Your lists: "Groceries", "Work"' in call(client, token, "add_tasks",
                                                                                list="Shopping", titles=["Milk"])
    assert "No such task" in call(client, token, "complete_task", task_id="not-an-id")
    assert "No such task" in call(client, token, "complete_task", task_id="00000000-0000-4000-8000-000000000000")
    assert "titles" in call(client, token, "add_tasks", list="Groceries", titles=[])
    assert "titles" in call(client, token, "add_tasks", list="Groceries", titles=["  "])
    assert "name" in call(client, token, "create_list", name="x" * 101)


def test_two_lists_with_one_name(client, token):
    first, second = new_list(client, "Groceries"), new_list(client, "groceries")
    error = call(client, token, "add_tasks", list="Groceries", titles=["Milk"])
    assert "2 lists are called" in error and first["id"] in error and second["id"] in error
    assert call(client, token, "add_tasks", list=second["id"], titles=["Milk"])["list"]["id"] == second["id"]


def test_the_agent_has_the_users_rights(app, settings, client, token):
    """maria's agent can't see tom's list; in a list tom shares with her, it works like a member."""
    add_user(settings, "tom")
    # Not `with`: a second lifespan would replace the running MCP session manager. tom only uses /api.
    tom = TestClient(app)
    login(tom, "tom")
    private = new_list(tom, "Tom's")
    secret = new_task(tom, private["id"], "Secret")
    shared = new_list(tom, "Shared")
    assert tom.post(f"/api/lists/{shared['id']}/members", json={"username": "maria"}).status_code == 201
    chore = new_task(tom, shared["id"], "Chore")

    assert [l["name"] for l in call(client, token, "list_lists")["lists"]] == ["Shared"]
    assert "no list called" in call(client, token, "list_tasks", list=private["id"])
    assert "No such task" in call(client, token, "complete_task", task_id=secret["id"])
    assert call(client, token, "complete_task", task_id=chore["id"])["done_by"] == "maria"
    assert "No such task" in call(client, token, "set_task_status", task_id=secret["id"], status="progress")
    assert call(client, token, "set_task_status", task_id=chore["id"], status="progress")["status"] == "progress"
    assert "No such task" in call(client, token, "update_task", task_id=secret["id"], title="Mine now")
    assert call(client, token, "update_task", task_id=chore["id"], title="Chores")["title"] == "Chores"
    assert "No such task" in call(client, token, "delete_task", task_id=secret["id"])
    assert call(client, token, "delete_task", task_id=chore["id"])["deleted"]["id"] == chore["id"]
    assert call(client, token, "add_tasks", list="shared", titles=["More"])["added"][0]["created_by"] == "maria"
    # A member clears done tasks, as on the page; renaming and deleting the list are the owner's.
    more = call(client, token, "list_tasks", list="Shared")["lists"][0]["tasks"][0]
    call(client, token, "complete_task", task_id=more["id"])
    assert [t["title"] for t in call(client, token, "clear_done", list="Shared")["deleted"]] == ["More"]
    assert "Only the list's owner can do that (it's tom's)" in call(client, token, "rename_list", list="Shared", name="Mine")
    assert "Only the list's owner can do that (it's tom's)" in call(client, token, "delete_list", list="Shared")
    for tool, arguments in [("rename_list", {"name": "Mine"}), ("delete_list", {}), ("clear_done", {})]:
        assert "no list called" in call(client, token, tool, list=private["id"], **arguments)
    assert [l["name"] for l in tom.get("/api/sync").json()["lists"]] == ["Shared", "Tom's"]


def test_the_2026_protocol_works_too(client, token):
    """Stateless MCP (2026-07-28): no initialize, the version and capabilities ride on every request."""
    meta = {"io.modelcontextprotocol/protocolVersion": "2026-07-28", "io.modelcontextprotocol/clientCapabilities": {},
            "io.modelcontextprotocol/clientInfo": {"name": "test", "version": "1"}}
    new_list(client, "Groceries")
    result = rpc(client, token, "tools/call", {"name": "list_lists", "arguments": {}, "_meta": meta},
                 headers={"MCP-Protocol-Version": "2026-07-28", "Mcp-Method": "tools/call", "Mcp-Name": "list_lists"})
    assert json.loads(result["content"][0]["text"])["lists"][0]["name"] == "Groceries"


DAY = "2026-12-10"


def test_a_day_planned_and_finished_through_tools_is_cleared(client, token):
    chores = new_list(client, "Chores")
    old = new_task(client, chores["id"], "Old one")
    planned = call(client, token, "plan_day", day=DAY, today=DAY, add=[
        {"title": "Sweep", "list": "Chores"}, {"title": "Mop", "list": chores["id"]}, {"task_id": old["id"]}])
    assert [q["title"] for q in planned["quests"]] == ["Sweep", "Mop", "Old one"]
    for quest in planned["quests"]:
        call(client, token, "complete_task", task_id=quest["task_id"], today=DAY)
    game = call(client, token, "get_game", today=DAY)
    assert game["day"]["verdict"] == "cleared" and game["hero"]["xp"] == 10


def test_get_game_refuses_a_today_more_than_a_day_ahead(client, token, conn, monkeypatch):
    from datetime import datetime, timezone

    class Fixed(datetime):
        @classmethod
        def now(cls, tz=None):
            return datetime(2026, 12, 10, 12, tzinfo=timezone.utc).astimezone(tz)

    monkeypatch.setattr(game, "datetime", Fixed)
    maria = _maria(conn)
    for day in ("2026-12-08", "2026-12-09", DAY):
        game.day_of(conn, maria, day)
    error = call(client, token, "get_game", today="2026-12-12")
    assert isinstance(error, str) and "ahead" in error
    assert conn.execute("SELECT COUNT(*) FROM days WHERE closed_at IS NOT NULL").fetchone()[0] == 0
    assert call(client, token, "get_game", today="2026-12-11")["today"] == "2026-12-11"


def test_plan_day_refuses_what_is_not_the_users(client, token):
    assert "No such task" in call(client, token, "plan_day", today=DAY, add=[{"task_id": str(uuid.uuid4())}])
    assert "task_id" in call(client, token, "plan_day", today=DAY, add=[{"title": "x"}])
    new_list(client, "Chores")
    assert "zzz" in call(client, token, "plan_day", today=DAY, add=[{"title": "x", "list": "Chores", "area": "zzz"}])
    assert "not planned" in call(client, token, "plan_day", today=DAY, remove=["abc"])


def test_close_day_lists_what_is_unresolved(client, token):
    new_list(client, "Chores")
    call(client, token, "plan_day", today=DAY, add=[{"title": "Sweep", "list": "Chores"}, {"title": "Mop", "list": "Chores"}])
    error = call(client, token, "close_day", today=DAY)
    assert "Sweep" in error and "Mop" in error


def test_close_day_reschedule_moves_the_due_date(client, token):
    chores = new_list(client, "Chores")
    sweep = new_task(client, chores["id"], "Sweep")
    call(client, token, "plan_day", today=DAY, add=[{"task_id": sweep["id"]}])
    assert "date" in call(client, token, "close_day", today=DAY,
                          resolutions=[{"task_id": sweep["id"], "outcome": "reschedule"}])
    closed = call(client, token, "close_day", today=DAY, summary="Slow day",
                  resolutions=[{"task_id": sweep["id"], "outcome": "reschedule", "date": "2026-12-15"}])
    assert closed["closed"] is True and closed["summary"] == "Slow day"
    [task] = call(client, token, "list_tasks", list="Chores")["lists"][0]["tasks"]
    assert task["due_date"] == "2026-12-15"
    assert call(client, token, "close_day", today=DAY)["closed"] is True  # idempotent


def _titles(client, token):
    return [t["title"] for t in call(client, token, "list_tasks", list="Chores", include_done=True)["lists"][0]["tasks"]]


def test_plan_day_that_is_refused_creates_no_task(client, token):
    new_list(client, "Chores")
    error = call(client, token, "plan_day", today=DAY, add=[{"title": "Orphan", "list": "Chores"},
                                                           {"title": "y", "list": "Chores", "area": "zzz"}])
    assert "zzz" in error and _titles(client, token) == []
    assert "not planned" in call(client, token, "plan_day", today=DAY, remove=["abc"],
                                 add=[{"title": "Orphan", "list": "Chores"}])
    assert _titles(client, token) == []
    call(client, token, "close_day", today=DAY)
    assert "closed" in call(client, token, "plan_day", today=DAY, add=[{"title": "Orphan", "list": "Chores"}])
    assert _titles(client, token) == []


def test_reclosing_a_day_moves_nothing_and_a_move_keeps_the_time(client, token):
    chores = new_list(client, "Chores")
    sweep = new_task(client, chores["id"], "Sweep")
    call(client, token, "update_task", task_id=sweep["id"], due_date="2026-12-10", due_time="09:30",
         due_zone="America/New_York")
    call(client, token, "plan_day", today=DAY, add=[{"task_id": sweep["id"]}])
    call(client, token, "close_day", today=DAY,
         resolutions=[{"task_id": sweep["id"], "outcome": "reschedule", "date": "2026-12-15"}])
    [task] = call(client, token, "list_tasks", list="Chores")["lists"][0]["tasks"]
    assert (task["due_date"], task["due_time"], task["due_zone"]) == ("2026-12-15", "09:30", "America/New_York")
    call(client, token, "close_day", today=DAY,
         resolutions=[{"task_id": sweep["id"], "outcome": "reschedule", "date": "2026-12-20"}])
    [task] = call(client, token, "list_tasks", list="Chores")["lists"][0]["tasks"]
    assert task["due_date"] == "2026-12-15"


def _maria(conn):
    return conn.execute("SELECT id FROM users WHERE username = 'maria'").fetchone()["id"]


def test_log_tracker_by_name_answers_the_totals(client, token, conn):
    game.set_tracker(conn, _maria(conn), "Water", unit="count", direction="at_least", target=8, period="week")
    first = call(client, token, "log_tracker", tracker="water", amount=3, today=DAY)
    assert first["created"] is True and first["day_total"] == 3 and first["week_total"] == 3
    again = call(client, token, "log_tracker", tracker="Water", today=DAY)
    assert again["day_total"] == 4
    assert "No tracker" in call(client, token, "log_tracker", tracker="nope", today=DAY)
    same = call(client, token, "log_tracker", tracker="Water", id="log-1", today=DAY)
    assert call(client, token, "log_tracker", tracker="Water", id="log-1", today=DAY)["created"] is False
    assert same["created"] is True


def test_offer_encounters_needs_a_web_link(client, token):
    good = {"title": "Read", "url": "https://example.com/a", "kind": "explore"}
    for url in ("javascript:alert(1)", "ftp://example.com/x"):
        assert "url" in call(client, token, "offer_encounters", today=DAY, encounters=[{**good, "url": url}])
    assert "encounters" in call(client, token, "offer_encounters", today=DAY, encounters=[good, good, good])
    offered = call(client, token, "offer_encounters", today=DAY, encounters=[good])
    assert offered["encounters"][0]["title"] == "Read" and offered["encounters"][0]["minutes"] == 20


def test_doing_an_encounter_pays_five(client, token):
    item = {"title": "Read", "url": "https://example.com/a", "kind": "advance"}
    [enc] = call(client, token, "offer_encounters", today=DAY, encounters=[item])["encounters"]
    taken = call(client, token, "update_encounter", encounter_id=enc["id"], state="taken", feedback="up")
    assert taken["state"] == "taken" and taken["feedback"] == 1 and taken["xp"] == 0
    kept = call(client, token, "update_encounter", encounter_id=enc["id"], state="done")
    assert kept["feedback"] == 1 and kept["xp"] == 5
    cleared = call(client, token, "update_encounter", encounter_id=enc["id"], feedback="")
    assert cleared["feedback"] is None and cleared["xp"] == 0
    assert call(client, token, "update_encounter", encounter_id=enc["id"], feedback="down")["feedback"] == -1
    assert call(client, token, "get_game", today=DAY)["hero"]["xp"] == 5
    assert "No encounter" in call(client, token, "update_encounter", encounter_id="zzz", state="done")


def test_start_boss_with_steps_then_ticking_them_defeats_it(client, token, conn):
    game.set_area(conn, _maria(conn), "Health")
    work = new_list(client, "Work")
    task = new_task(client, work["id"], "Ship it")
    boss = call(client, token, "start_boss", task_id=task["id"], area="health", today=DAY,
                steps=["One", "Two", "Three"])
    assert boss["max_hp"] == 3 and boss["hp"] == 3 and boss["status"] == "active"
    for step in ("One", "Two", "Three"):
        call(client, token, "check_item", task_id=task["id"], item=step, today=DAY)
    state = call(client, token, "get_game", today=DAY)
    assert state["trophies"][0]["max_hp"] == 3


def test_a_refused_start_boss_leaves_the_task_alone(client, token, conn):
    game.set_area(conn, _maria(conn), "Health")
    work = new_list(client, "Work")
    task = new_task(client, work["id"], "Daily")
    call(client, token, "update_task", task_id=task["id"], due_date="2026-12-10", repeat="FREQ=DAILY")
    assert "end" in call(client, token, "start_boss", task_id=task["id"], area="Health", steps=["a"], today=DAY)
    [after] = call(client, token, "list_tasks", list="Work")["lists"][0]["tasks"]
    assert after["checklist"] == []
    assert "No area" in call(client, token, "start_boss", task_id=task["id"], area="zzz", steps=["a"], today=DAY)
    plain = new_task(client, work["id"], "Plain")
    assert "checklist" in call(client, token, "start_boss", task_id=plain["id"], area="Health", today=DAY)


def test_start_boss_retire(client, token, conn):
    game.set_area(conn, _maria(conn), "Health")
    work = new_list(client, "Work")
    task = new_task(client, work["id"], "Ship it")
    call(client, token, "start_boss", task_id=task["id"], area="Health", today=DAY, steps=["a", "b"])
    retired = call(client, token, "start_boss", task_id=task["id"], area="Health", retire=True)
    assert retired["status"] == "retired"


def test_set_area_creates_then_updates(client, token):
    made = call(client, token, "set_area", name="Health", emoji="H", tone="calm")
    assert made["name"] == "Health" and made["emoji"] == "H" and made["tone"] == "calm" and made["archived"] is False
    renamed = call(client, token, "set_area", name="health", new_name="Body", tone="")
    assert renamed["id"] == made["id"] and renamed["name"] == "Body" and renamed["tone"] is None
    assert renamed["emoji"] == "H"
    assert call(client, token, "set_area", name="Body", archived=True)["archived"] is True


def test_set_tracker_reports_missing_fields(client, token):
    error = call(client, token, "set_tracker", name="Water")
    assert "unit" in error and "target" in error
    made = call(client, token, "set_tracker", name="Water", unit="count", direction="at_least", target=8, period="week")
    assert made["name"] == "Water" and made["target"] == 8
    again = call(client, token, "set_tracker", name="water", target=10)
    assert again["id"] == made["id"] and again["target"] == 10 and again["unit"] == "count"


def test_update_game_settings_refuses_a_bad_zone(client, token):
    assert "time zone" in call(client, token, "update_game_settings", time_zone="Mars/Base")
    assert "daily_quest_count" in call(client, token, "update_game_settings", daily_quest_count=11)
    ok = call(client, token, "update_game_settings", time_zone="America/New_York", daily_quest_count=4,
              nudges="light", quiet_hours={"start": "22:00", "end": "07:00"}, rest_days=["sun"])
    assert ok["time_zone"] == "America/New_York" and ok["daily_quest_count"] == 4
    assert ok["settings"]["nudges"] == "light" and ok["settings"]["quiet_hours"]["end"] == "07:00"
    kept = call(client, token, "update_game_settings", encounters_per_day=1)
    assert kept["settings"]["nudges"] == "light" and kept["settings"]["encounters_per_day"] == 1
    cleared = call(client, token, "update_game_settings", quiet_hours="", season="")
    assert cleared["settings"]["quiet_hours"] is None and cleared["settings"]["season"] is None
    assert "debrief_at" in call(client, token, "update_game_settings", debrief_at="25:00")


def test_claiming_a_reward_dates_it(client, token, conn):
    conn.execute("INSERT INTO xp_ledger (user_id, source, source_key, xp, day) VALUES (?, 'day', 'k', 40, ?)",
                 (_maria(conn), DAY))
    conn.commit()
    done = call(client, token, "update_game_settings", rewards=[
        {"level": 2, "text": "A movie night"}, {"level": 30, "text": "A trip", "area": None}])
    first, second = done["settings"]["rewards"]
    assert first["id"] and first["claimed_on"] is None and first["id"] != second["id"]
    assert "not unlocked yet (level 30 needed)" in call(client, token, "update_game_settings", claim_reward="a trip")
    assert "No reward" in call(client, token, "update_game_settings", claim_reward="zzz")
    claimed = call(client, token, "update_game_settings", claim_reward="A MOVIE night")
    got = claimed["settings"]["rewards"][0]["claimed_on"]
    assert got and got[:2] == "20"
    # Replacing the list keeps the claim of a reward with the same text and level.
    again = call(client, token, "update_game_settings", rewards=[
        {"level": 2, "text": "a movie night"}, {"level": 3, "text": "New"}])
    assert again["settings"]["rewards"][0]["claimed_on"] == got and again["settings"]["rewards"][1]["claimed_on"] is None
    assert call(client, token, "update_game_settings", rewards=[])["settings"]["rewards"] == []
    assert "level" in call(client, token, "update_game_settings", rewards=[{"level": 1, "text": "x"}])


def test_a_claim_takes_the_users_today(client, token, conn):
    schema = {t["name"]: t for t in rpc(client, token, "tools/list")["tools"]}["update_game_settings"]["inputSchema"]
    assert schema["properties"]["today"]["description"].startswith("The user's date today")
    conn.execute("INSERT INTO xp_ledger (user_id, source, source_key, xp, day) VALUES (?, 'day', 'k', 40, '2026-06-09')",
                 (_maria(conn),))
    conn.commit()
    call(client, token, "update_game_settings", rewards=[{"level": 2, "text": "Cake"}])
    claimed = call(client, token, "update_game_settings", claim_reward="cake", today="2026-06-10")
    assert claimed["settings"]["rewards"][0]["claimed_on"] == "2026-06-10"
    assert "ahead" in call(client, token, "update_game_settings", claim_reward="cake", today="2999-01-01")


def test_a_refused_claim_changes_no_settings(client, token):
    base = call(client, token, "update_game_settings", rewards=[{"level": 9, "text": "Old"}])
    old_id = base["settings"]["rewards"][0]["id"]
    error = call(client, token, "update_game_settings", rewards=[{"level": 30, "text": "A trip"}],
                 claim_reward="a trip", nudges="eager", time_zone="America/New_York")
    assert "not unlocked yet (level 30 needed)" in error
    after = call(client, token, "get_game", today=DAY)
    assert [r["text"] for r in after["settings"]["rewards"]] == ["Old"]
    assert after["settings"].get("nudges") != "eager" and after["time_zone"] != "America/New_York"
    again = call(client, token, "update_game_settings", rewards=[{"level": 9, "text": "old"}])
    assert again["settings"]["rewards"][0]["id"] == old_id


def test_the_knight_app_is_offered_and_self_contained(client, token):
    uri = "ui://taskly/knight.html"
    listed = rpc(client, token, "resources/list")["resources"]
    assert uri in [r["uri"] for r in listed]
    content = rpc(client, token, "resources/read", {"uri": uri})["contents"][0]
    assert content["mimeType"] == "text/html;profile=mcp-app"
    html = content["text"]
    assert "ui/initialize" in html and "ui/notifications/tool-result" in html
    import re
    assert not re.findall(r'(?:src|href)\s*=\s*["\']?\s*(?:https?:)?//', html, re.I)
    assert "http://" not in html and "https://" not in html
    csp = content["_meta"]["ui"]["csp"]
    assert not any(csp.get(key) for key in ("connectDomains", "resourceDomains", "frameDomains", "baseUriDomains"))
    tools = {tool["name"]: tool for tool in rpc(client, token, "tools/list")["tools"]}
    for name in ("get_game", "plan_day", "close_day"):
        assert tools[name]["_meta"]["ui"]["resourceUri"] == uri
        assert tools[name]["_meta"]["ui/resourceUri"] == uri
    assert "_meta" not in tools["complete_task"] or "ui" not in tools["complete_task"]["_meta"]


def test_the_knight_app_reports_its_height_and_follows_the_hosts_theme(client, token):
    # Without its height a host keeps the frame at a default one and cuts the card off (Duet, December 2026).
    html = rpc(client, token, "resources/read", {"uri": "ui://taskly/knight.html"})["contents"][0]["text"]
    assert "ui/notifications/size-changed" in html and "ResizeObserver" in html
    assert "ui/notifications/host-context-changed" in html and "hostContext" in html


def test_planning_and_closing_a_day_answer_with_what_the_card_draws(client, token):
    call(client, token, "create_list", name="Chores")
    work = call(client, token, "set_area", name="Work", emoji="W")
    planned = call(client, token, "plan_day", today=DAY, add=[{"title": "Sweep", "list": "Chores", "area": "Work"}])
    card = planned["card"]
    assert card["today"] == DAY and card["hero"]["level"] == 1
    assert card["areas"] == [{"id": work["id"], "name": "Work", "emoji": "W"}] and card["bosses"] == []
    assert card["knight"] == {"armor": "leather", "props": [], "pose": "idle",
                              "chapter": "On the road", "fire": "steady", "celebrate": None}
    call(client, token, "complete_task", task_id=planned["quests"][0]["task_id"], today=DAY)
    closed = call(client, token, "close_day", today=DAY)
    assert closed["cleared"] and closed["card"]["knight"]["pose"] == "victory"
    assert closed["card"]["knight"]["celebrate"] == {"kind": "day", "event": f"day:{DAY}", "xp": 15}


def test_the_card_of_another_day_poses_for_that_day(client, token):
    call(client, token, "create_list", name="Chores")
    call(client, token, "close_day", today=DAY)
    tomorrow = call(client, token, "plan_day", today=DAY, day="2026-12-11", add=[{"title": "Sweep", "list": "Chores"}])
    assert tomorrow["day"] == "2026-12-11" and tomorrow["card"]["today"] == DAY
    assert tomorrow["card"]["knight"]["pose"] == "idle"
    assert call(client, token, "get_game", today=DAY)["knight"]["pose"] == "rest"


def test_the_card_carries_the_built_3d_knight_when_there_is_one(tmp_path):
    from taskly import mcp_app
    plain = mcp_app.knight_html(tmp_path)  # no build: the card draws its own simple knight
    assert "<canvas" in plain and "boom" not in plain
    (tmp_path / "card").mkdir()
    (tmp_path / "card" / "knight.js").write_text('var boom = "</script><!-- é";', encoding="utf-8")
    full = mcp_app.knight_html(tmp_path)
    assert "boom" in full and "é" in full and full.endswith("</html>\n")
    assert full.count("</script") == plain.count("</script") + 1 and "<!--" not in full  # the script can't end itself early


def test_a_refused_today_leaves_the_day_as_it_was(client, token):
    call(client, token, "create_list", name="Chores")
    wrong = "2199-01-01"
    assert "ahead" in call(client, token, "plan_day", day=DAY, today=wrong, add=[{"title": "Sweep", "list": "Chores"}])
    assert "ahead" in call(client, token, "close_day", day=DAY, today=wrong)
    day = call(client, token, "get_game", today=DAY)["day"]
    assert day["quests"] == [] and not day["closed"]


def test_the_tools_the_card_calls_exist_and_are_open_to_it(client, token):
    import re
    html = rpc(client, token, "resources/read", {"uri": "ui://taskly/knight.html"})["contents"][0]["text"]
    called = set(re.findall(r'callTool\("(\w+)"', html))
    assert called == {"complete_task", "get_game"}
    tools = {tool["name"]: tool for tool in rpc(client, token, "tools/list")["tools"]}
    for name in called:  # left out, a tool is open to the model and the card both
        assert "app" in tools[name].get("_meta", {}).get("ui", {}).get("visibility", ["app"])
