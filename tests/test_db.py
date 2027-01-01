import re
import sqlite3
from contextlib import closing

import pytest

from taskly import db


def test_migrate_creates_the_file_and_folder(tmp_path):
    path = tmp_path / "nested" / "taskly.db"
    assert db.migrate(str(path)) == len(db.MIGRATIONS)
    assert path.exists()


def test_migrate_twice_changes_nothing(tmp_path):
    path = str(tmp_path / "taskly.db")
    db.migrate(path)
    with sqlite3.connect(path) as conn:
        conn.execute("INSERT INTO users (username, password_hash) VALUES ('keep', 'x')")
    assert db.migrate(path) == len(db.MIGRATIONS)
    with sqlite3.connect(path) as conn:
        assert conn.execute("SELECT username FROM users").fetchall() == [("keep",)]


def test_migrate_runs_only_new_migrations(tmp_path, monkeypatch):
    path = str(tmp_path / "taskly.db")
    db.migrate(path)
    monkeypatch.setattr(db, "MIGRATIONS", [*db.MIGRATIONS, "CREATE TABLE extra (id INTEGER);"])
    assert db.migrate(path) == len(db.MIGRATIONS)
    with sqlite3.connect(path) as conn:
        assert conn.execute("SELECT name FROM sqlite_master WHERE name = 'extra'").fetchone() is not None


def test_a_failed_migration_leaves_the_version_alone(tmp_path, monkeypatch):
    path = str(tmp_path / "taskly.db")
    version = db.migrate(path)
    monkeypatch.setattr(db, "MIGRATIONS", [*db.MIGRATIONS, "CREATE TABLE extra (id INTEGER); NOT SQL;"])
    try:
        db.migrate(path)
    except sqlite3.OperationalError:
        pass
    else:
        raise AssertionError("a broken migration should raise")
    with sqlite3.connect(path) as conn:
        assert conn.execute("PRAGMA user_version").fetchone()[0] == version
        assert conn.execute("SELECT name FROM sqlite_master WHERE name = 'extra'").fetchone() is None


def migrate_to(path, version, monkeypatch):
    """Bring a database to exactly `version`, as an older deploy would have left it."""
    with monkeypatch.context() as m:
        m.setattr(db, "MIGRATIONS", db.MIGRATIONS[:version])
        db.migrate(path)


def test_migration_23_keeps_existing_bosses_at_medium(tmp_path, monkeypatch):
    path = str(tmp_path / "taskly.db")
    migrate_to(path, 22, monkeypatch)
    with sqlite3.connect(path) as conn:
        conn.execute("PRAGMA foreign_keys = OFF")
        conn.execute(
            "INSERT INTO bosses (id, user_id, area_id, title, started_on) VALUES ('old', 1, 'old-area', 'Old', '2026-12-10')")
    migrate_to(path, 23, monkeypatch)
    with sqlite3.connect(path) as conn:
        assert conn.execute("SELECT difficulty FROM bosses WHERE id = 'old'").fetchone() == ("medium",)


def test_migration_2_keeps_todos_and_adds_accounts(tmp_path, monkeypatch):
    path = str(tmp_path / "taskly.db")
    migrate_to(path, 1, monkeypatch)
    with sqlite3.connect(path) as conn:
        conn.execute("INSERT INTO todos (title) VALUES ('from before accounts')")

    migrate_to(path, 2, monkeypatch)  # exactly 2: later migrations change todos again

    with sqlite3.connect(path) as conn:
        assert conn.execute("SELECT title, created_by, done_by FROM todos").fetchall() == [
            ("from before accounts", None, None)
        ]
        conn.execute("INSERT INTO users (username, password_hash) VALUES ('maria', 'x')")
        try:
            conn.execute("INSERT INTO users (username, password_hash) VALUES ('MARIA', 'y')")
        except sqlite3.IntegrityError:
            pass
        else:
            raise AssertionError("usernames must be unique regardless of case")
        conn.execute("INSERT INTO sessions (token_hash, user_id) VALUES ('h', 1)")
        assert conn.execute("SELECT device FROM sessions").fetchone() == ("",)


UUID = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}")


def rows(path, sql):
    with sqlite3.connect(path) as conn:
        conn.row_factory = sqlite3.Row
        return [dict(row) for row in conn.execute(sql)]


def test_migration_3_moves_todos_into_the_taskly_list(tmp_path, monkeypatch):
    path = str(tmp_path / "taskly.db")
    migrate_to(path, 2, monkeypatch)
    with sqlite3.connect(path) as conn:
        conn.executescript("""
            INSERT INTO users (username, password_hash, disabled_at) VALUES ('ann', 'x', '2026-01-01T00:00:00Z');
            INSERT INTO users (username, password_hash) VALUES ('maria', 'x'), ('tom', 'x');
            INSERT INTO todos (title, done, created_by, done_by, created_at, updated_at) VALUES
                ('old', 1, 2, 3, '2026-01-01T00:00:00Z', '2026-01-02T00:00:00Z'),
                ('new', 0, NULL, NULL, '2026-02-01T00:00:00Z', '2026-02-01T00:00:00Z');
        """)

    migrate_to(path, 3, monkeypatch)  # exactly 3: migration 5 turns done into status

    [taskly] = rows(path, "SELECT * FROM lists")
    assert taskly["name"] == "Taskly"
    assert UUID.fullmatch(taskly["id"])
    assert taskly["owner_id"] == 2  # maria: the oldest *active* user
    assert (taskly["created_at"], taskly["updated_at"]) == ("2026-01-01T00:00:00Z", "2026-02-01T00:00:00Z")
    assert [r["user_id"] for r in rows(path, "SELECT user_id FROM list_members ORDER BY user_id")] == [2, 3]

    tasks = rows(path, "SELECT * FROM tasks ORDER BY created_at")
    assert [(t["title"], t["done"], t["created_by"], t["done_by"], t["created_at"], t["updated_at"]) for t in tasks] == [
        ("old", 1, 2, 3, "2026-01-01T00:00:00Z", "2026-01-02T00:00:00Z"),
        ("new", 0, None, None, "2026-02-01T00:00:00Z", "2026-02-01T00:00:00Z"),
    ]
    assert all(t["list_id"] == taskly["id"] and UUID.fullmatch(t["id"]) for t in tasks)
    assert tasks[0]["id"] != tasks[1]["id"]
    assert rows(path, "SELECT name FROM sqlite_master WHERE name = 'todos'") == []


def test_migration_3_without_todos_makes_no_list(tmp_path, monkeypatch):
    path = str(tmp_path / "taskly.db")
    migrate_to(path, 2, monkeypatch)
    db.migrate(path)
    assert rows(path, "SELECT * FROM lists") == []


def test_migration_3_without_users_leaves_the_list_unowned(tmp_path, monkeypatch):
    path = str(tmp_path / "taskly.db")
    migrate_to(path, 2, monkeypatch)
    with sqlite3.connect(path) as conn:
        conn.execute("INSERT INTO todos (title) VALUES ('from before accounts')")
    db.migrate(path)
    [taskly] = rows(path, "SELECT * FROM lists")
    assert taskly["owner_id"] is None
    assert rows(path, "SELECT * FROM list_members") == []
    assert [t["title"] for t in rows(path, "SELECT title FROM tasks")] == ["from before accounts"]


def test_migration_5_turns_done_into_a_status(tmp_path, monkeypatch):
    path = str(tmp_path / "taskly.db")
    migrate_to(path, 4, monkeypatch)
    with sqlite3.connect(path) as conn:
        conn.executescript("""
            INSERT INTO users (username, password_hash) VALUES ('maria', 'x');
            INSERT INTO lists (id, name, owner_id) VALUES ('l1', 'Food', 1);
            INSERT INTO tasks (id, list_id, title, done, done_by, updated_at) VALUES
                ('t1', 'l1', 'Milk', 1, 1, '2026-01-02T00:00:00Z'),
                ('t2', 'l1', 'Eggs', 0, NULL, '2026-01-03T00:00:00Z');
        """)

    assert db.migrate(path) == len(db.MIGRATIONS)

    assert rows(path, "SELECT id, status, done_by, updated_at FROM tasks ORDER BY id") == [
        {"id": "t1", "status": "done", "done_by": 1, "updated_at": "2026-01-02T00:00:00Z"},
        {"id": "t2", "status": "new", "done_by": None, "updated_at": "2026-01-03T00:00:00Z"},
    ]
    assert "done" not in [c["name"] for c in rows(path, "PRAGMA table_info(tasks)")]
    with sqlite3.connect(path) as conn:
        try:
            conn.execute("UPDATE tasks SET status = 'later' WHERE id = 't1'")
        except sqlite3.IntegrityError:
            pass
        else:
            raise AssertionError("status must be new, progress or done")


def test_migration_6_adds_an_empty_due_date(tmp_path, monkeypatch):
    path = str(tmp_path / "taskly.db")
    migrate_to(path, 5, monkeypatch)
    with sqlite3.connect(path) as conn:
        conn.executescript("""
            INSERT INTO users (username, password_hash) VALUES ('maria', 'x');
            INSERT INTO lists (id, name, owner_id) VALUES ('l1', 'Food', 1);
            INSERT INTO tasks (id, list_id, title, status) VALUES ('t1', 'l1', 'Milk', 'progress');
        """)

    assert db.migrate(path) == len(db.MIGRATIONS)

    assert rows(path, "SELECT id, status, due_date FROM tasks") == [{"id": "t1", "status": "progress", "due_date": None}]
    with sqlite3.connect(path) as conn:
        conn.execute("UPDATE tasks SET due_date = '2026-10-17' WHERE id = 't1'")
        for wrong in ["2026-02-30", "2026-10-17 09:00", "tomorrow"]:
            try:
                conn.execute("UPDATE tasks SET due_date = ? WHERE id = 't1'", (wrong,))
            except sqlite3.IntegrityError:
                pass
            else:
                raise AssertionError(f"{wrong!r} isn't a calendar day")
    assert rows(path, "SELECT due_date FROM tasks") == [{"due_date": "2026-10-17"}]


def test_migration_7_adds_a_time_that_needs_a_date_and_a_zone(tmp_path, monkeypatch):
    path = str(tmp_path / "taskly.db")
    migrate_to(path, 6, monkeypatch)
    with sqlite3.connect(path) as conn:
        conn.executescript("""
            INSERT INTO users (username, password_hash) VALUES ('maria', 'x');
            INSERT INTO lists (id, name, owner_id) VALUES ('l1', 'Food', 1);
            INSERT INTO tasks (id, list_id, title, due_date) VALUES ('t1', 'l1', 'Milk', '2026-10-17'), ('t2', 'l1', 'Eggs', NULL);
        """)

    assert db.migrate(path) == len(db.MIGRATIONS)

    assert rows(path, "SELECT id, due_date, due_time, due_zone FROM tasks ORDER BY id") == [
        {"id": "t1", "due_date": "2026-10-17", "due_time": None, "due_zone": None},
        {"id": "t2", "due_date": None, "due_time": None, "due_zone": None},
    ]
    with sqlite3.connect(path) as conn:
        conn.execute("UPDATE tasks SET due_time = '15:00', due_zone = 'America/New_York' WHERE id = 't1'")
        for task, time, zone in [("t2", "15:00", "UTC"), ("t1", "24:00", "UTC"), ("t1", "9:00", "UTC"),
                                 ("t1", "15:00", None), ("t1", None, "UTC")]:
            try:
                conn.execute("UPDATE tasks SET due_time = ?, due_zone = ? WHERE id = ?", (time, zone, task))
            except sqlite3.IntegrityError:
                pass
            else:
                raise AssertionError(f"{task}: {time!r} in {zone!r} should be refused")
        try:
            conn.execute("UPDATE tasks SET due_date = NULL WHERE id = 't1'")  # a time without its date
        except sqlite3.IntegrityError:
            pass
        else:
            raise AssertionError("a time needs its date")
    assert rows(path, "SELECT due_time, due_zone FROM tasks WHERE id = 't1'") == [{"due_time": "15:00", "due_zone": "America/New_York"}]


def test_migration_8_adds_empty_notes(tmp_path, monkeypatch):
    path = str(tmp_path / "taskly.db")
    migrate_to(path, 7, monkeypatch)
    with sqlite3.connect(path) as conn:
        conn.executescript("""
            INSERT INTO users (username, password_hash) VALUES ('maria', 'x');
            INSERT INTO lists (id, name, owner_id) VALUES ('l1', 'Food', 1);
            INSERT INTO tasks (id, list_id, title, due_date) VALUES ('t1', 'l1', 'Milk', '2026-10-17');
        """)

    assert db.migrate(path) == len(db.MIGRATIONS)

    assert rows(path, "SELECT id, due_date, notes FROM tasks") == [{"id": "t1", "due_date": "2026-10-17", "notes": None}]
    with sqlite3.connect(path) as conn:
        conn.execute("UPDATE tasks SET notes = 'The oat one\nhttps://example.com' WHERE id = 't1'")
        try:
            conn.execute("UPDATE tasks SET notes = '' WHERE id = 't1'")  # no note is NULL, never ''
        except sqlite3.IntegrityError:
            pass
        else:
            raise AssertionError("an empty note should be refused")
    assert rows(path, "SELECT notes FROM tasks") == [{"notes": "The oat one\nhttps://example.com"}]


def test_migration_9_adds_no_repeats(tmp_path, monkeypatch):
    path = str(tmp_path / "taskly.db")
    migrate_to(path, 8, monkeypatch)
    with sqlite3.connect(path) as conn:
        conn.executescript("""
            INSERT INTO users (username, password_hash) VALUES ('maria', 'x');
            INSERT INTO lists (id, name, owner_id) VALUES ('l1', 'Food', 1);
            INSERT INTO tasks (id, list_id, title, due_date) VALUES ('t1', 'l1', 'Bins', '2026-10-19');
            INSERT INTO tasks (id, list_id, title) VALUES ('t2', 'l1', 'Milk');
        """)

    assert db.migrate(path) == len(db.MIGRATIONS)

    assert rows(path, "SELECT id, repeat FROM tasks ORDER BY id") == [{"id": "t1", "repeat": None}, {"id": "t2", "repeat": None}]
    with sqlite3.connect(path) as conn:
        conn.execute("UPDATE tasks SET repeat = 'FREQ=WEEKLY;BYDAY=MO' WHERE id = 't1'")
        for refused in ["UPDATE tasks SET repeat = 'FREQ=DAILY' WHERE id = 't2'",  # no due date
                        "UPDATE tasks SET repeat = '' WHERE id = 't1'",
                        "UPDATE tasks SET due_date = NULL WHERE id = 't1'"]:  # it repeats
            try:
                conn.execute(refused)
            except sqlite3.IntegrityError:
                pass
            else:
                raise AssertionError(f"should be refused: {refused}")
    assert rows(path, "SELECT repeat FROM tasks WHERE id = 't1'") == [{"repeat": "FREQ=WEEKLY;BYDAY=MO"}]


def test_migration_10_stars_nothing(tmp_path, monkeypatch):
    path = str(tmp_path / "taskly.db")
    migrate_to(path, 9, monkeypatch)
    with sqlite3.connect(path) as conn:
        conn.executescript("""
            INSERT INTO users (username, password_hash) VALUES ('maria', 'x');
            INSERT INTO lists (id, name, owner_id) VALUES ('l1', 'Food', 1);
            INSERT INTO tasks (id, list_id, title) VALUES ('t1', 'l1', 'Milk');
        """)

    assert db.migrate(path) == len(db.MIGRATIONS)

    assert rows(path, "SELECT id, starred FROM tasks") == [{"id": "t1", "starred": 0}]
    with sqlite3.connect(path) as conn:
        conn.execute("UPDATE tasks SET starred = 1 WHERE id = 't1'")
        for refused in ["UPDATE tasks SET starred = 2 WHERE id = 't1'", "UPDATE tasks SET starred = NULL WHERE id = 't1'"]:
            try:
                conn.execute(refused)
            except sqlite3.IntegrityError:
                pass
            else:
                raise AssertionError(f"should be refused: {refused}")
    assert rows(path, "SELECT starred FROM tasks") == [{"starred": 1}]


def test_migration_11_adds_no_checklists(tmp_path, monkeypatch):
    path = str(tmp_path / "taskly.db")
    migrate_to(path, 10, monkeypatch)
    with sqlite3.connect(path) as conn:
        conn.executescript("""
            INSERT INTO users (username, password_hash) VALUES ('maria', 'x');
            INSERT INTO lists (id, name, owner_id) VALUES ('l1', 'School', 1);
            INSERT INTO tasks (id, list_id, title) VALUES ('t1', 'l1', 'Study for the test');
        """)

    assert db.migrate(path) == len(db.MIGRATIONS)

    assert rows(path, "SELECT id, checklist FROM tasks") == [{"id": "t1", "checklist": None}]
    items = '[{"id": "a", "text": "Chapter 1", "done": false}]'
    with sqlite3.connect(path) as conn:
        conn.execute("UPDATE tasks SET checklist = ? WHERE id = 't1'", (items,))
        for refused in ["'[]'", "''", "'not json'", "'{}'", "'3'"]:  # no checklist is NULL; else a JSON array
            try:
                conn.execute(f"UPDATE tasks SET checklist = {refused} WHERE id = 't1'")
            except (sqlite3.IntegrityError, sqlite3.OperationalError):  # json_type of bad JSON is an error
                pass
            else:
                raise AssertionError(f"should be refused: {refused}")
    assert rows(path, "SELECT checklist FROM tasks") == [{"checklist": items}]


def test_deleting_a_list_deletes_its_tasks_and_members(tmp_path):
    path = str(tmp_path / "taskly.db")
    db.migrate(path)
    with closing(db.connect(path)) as conn, conn:
        conn.execute("INSERT INTO users (username, password_hash) VALUES ('maria', 'x')")
        conn.execute("INSERT INTO lists (id, name, owner_id) VALUES ('l1', 'Food', 1)")
        conn.execute("INSERT INTO list_members (list_id, user_id) VALUES ('l1', 1)")
        conn.execute("INSERT INTO tasks (id, list_id, title) VALUES ('t1', 'l1', 'Milk')")
        conn.execute("DELETE FROM lists WHERE id = 'l1'")
    assert rows(path, "SELECT * FROM tasks") == []
    assert rows(path, "SELECT * FROM list_members") == []


def test_migration_12_adds_the_game_tables(tmp_path, monkeypatch):
    path = str(tmp_path / "taskly.db")
    migrate_to(path, 11, monkeypatch)
    assert db.migrate(path) == len(db.MIGRATIONS)
    with closing(db.connect(path)) as conn, conn:
        conn.execute("INSERT INTO users (username, password_hash) VALUES ('maria', 'x')")
        conn.execute("INSERT INTO areas (id, user_id, name) VALUES ('a1', 1, 'Health')")
        conn.execute("INSERT INTO days (user_id, day) VALUES (1, '2026-12-10')")
        conn.commit()  # a refused statement rolls back its transaction: keep the setup

        def refused(sql):
            try:
                with conn:
                    conn.execute(sql)
            except sqlite3.IntegrityError:
                return
            raise AssertionError(f"should be refused: {sql}")

        ledger = "INSERT INTO xp_ledger (user_id, source, source_key, xp, day) VALUES (1, 'day', 'k', {xp}, '2026-12-10')"
        refused(ledger.format(xp=0))
        conn.execute(ledger.format(xp=10))
        refused(ledger.format(xp=10))  # same (user, source, source_key)

        boss = "INSERT INTO bosses (id, user_id, area_id, title, started_on, {extra}) VALUES ('{id}', 1, 'a1', 'B', '2026-12-10', {vals})"
        conn.execute(boss.format(extra="status", id="b1", vals="'active'"))
        refused(boss.format(extra="status", id="b2", vals="'active'"))
        conn.execute("UPDATE bosses SET status = 'defeated', ended_at = '2026-12-11T00:00:00Z' WHERE id = 'b1'")
        conn.execute(boss.format(extra="status", id="b2", vals="'active'"))

        refused("INSERT INTO encounters (id, user_id, day, title, url, kind) "
                "VALUES ('e1', 1, '2026-12-10', 'T', 'javascript:alert(1)', 'explore')")
        refused("UPDATE days SET summary = 'hello' WHERE user_id = 1")


def test_migration_13_adds_when_a_day_was_planned(tmp_path, monkeypatch):
    path = str(tmp_path / "taskly.db")
    migrate_to(path, 12, monkeypatch)
    with sqlite3.connect(path) as conn:
        conn.executescript("""
            INSERT INTO users (username, password_hash) VALUES ('maria', 'x');
            INSERT INTO days (user_id, day) VALUES (1, '2026-12-10');
        """)

    assert db.migrate(path) == len(db.MIGRATIONS)

    assert rows(path, "SELECT day, planned_at FROM days") == [{"day": "2026-12-10", "planned_at": None}]


def test_deleting_a_quests_task_keeps_the_record(tmp_path):
    path = str(tmp_path / "taskly.db")
    db.migrate(path)
    with closing(db.connect(path)) as conn, conn:
        conn.execute("INSERT INTO users (username, password_hash) VALUES ('maria', 'x')")
        conn.execute("INSERT INTO lists (id, name, owner_id) VALUES ('l1', 'Food', 1)")
        conn.execute("INSERT INTO tasks (id, list_id, title) VALUES ('t1', 'l1', 'Milk')")
        conn.execute("INSERT INTO areas (id, user_id, name) VALUES ('a1', 1, 'Health')")
        conn.execute("INSERT INTO days (user_id, day) VALUES (1, '2026-12-10')")
        conn.execute("INSERT INTO day_quests (day_id, task_id, title) VALUES (1, 't1', 'Milk')")
        conn.execute("INSERT INTO bosses (id, user_id, area_id, task_id, title, started_on) "
                     "VALUES ('b1', 1, 'a1', 't1', 'Milk', '2026-12-10')")
        conn.execute("DELETE FROM tasks WHERE id = 't1'")
        conn.execute("DELETE FROM lists WHERE id = 'l1'")
    assert rows(path, "SELECT task_id FROM day_quests") == [{"task_id": None}]
    assert rows(path, "SELECT task_id FROM bosses") == [{"task_id": None}]


def test_migration_14_lets_an_encounter_have_no_link_and_keeps_the_old_ones(tmp_path, monkeypatch):
    path = str(tmp_path / "taskly.db")
    migrate_to(path, 13, monkeypatch)
    insert = "INSERT INTO encounters (id, user_id, day, title, url, kind, feedback) VALUES (?, 1, '2026-12-10', ?, ?, 'explore', ?)"
    with sqlite3.connect(path) as conn:
        conn.execute("INSERT INTO users (username, password_hash) VALUES ('maria', 'x')")
        conn.execute(insert, ("e1", "Read", "https://example.com", 1))
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute(insert, ("e2", "Walk", "", None))

    assert db.migrate(path) == len(db.MIGRATIONS)
    with sqlite3.connect(path) as conn:
        conn.execute("PRAGMA foreign_keys = ON")
        assert conn.execute("SELECT id, title, url, state, feedback FROM encounters").fetchall() == [("e1", "Read", "https://example.com", "offered", 1)]
        conn.execute(insert, ("e2", "Walk", "", None))
        for bad in ("javascript:alert(1)", "example.com"):
            with pytest.raises(sqlite3.IntegrityError):
                conn.execute(insert, ("e3", "Bad", bad, None))
        assert conn.execute("SELECT name FROM sqlite_master WHERE type = 'index' AND name = 'encounters_user_day'").fetchone()
        conn.execute("DELETE FROM users")
        assert conn.execute("SELECT COUNT(*) FROM encounters").fetchone()[0] == 0  # they still go with their user


def test_migration_15_adds_boss_deadlines_and_failed_status(tmp_path, monkeypatch):
    path = str(tmp_path / "taskly.db")
    migrate_to(path, 14, monkeypatch)
    with sqlite3.connect(path) as conn:
        conn.executescript("""
            INSERT INTO users (username, password_hash) VALUES ('maria', 'x');
            INSERT INTO lists (id, name, owner_id) VALUES ('l1', 'Home', 1);
            INSERT INTO tasks (id, list_id, title) VALUES ('t1', 'l1', 'Timed');
            INSERT INTO areas (id, user_id, name) VALUES ('a1', 1, 'Work');
            INSERT INTO bosses (id, user_id, area_id, task_id, title, started_on)
                VALUES ('b1', 1, 'a1', 't1', 'Timed', '2026-12-10');
        """)

    assert db.migrate(path) == len(db.MIGRATIONS)
    with closing(db.connect(path)) as conn, conn:
        boss = conn.execute("SELECT status, deadline_at FROM bosses WHERE id = 'b1'").fetchone()
        assert (boss["status"], boss["deadline_at"]) == ("active", None)
        conn.execute("UPDATE bosses SET status = 'failed', ended_at = '2026-12-10T12:00:00Z' WHERE id = 'b1'")
        assert conn.execute("PRAGMA foreign_key_check").fetchall() == []
        assert conn.execute("SELECT name FROM sqlite_master WHERE type = 'index' AND name = 'bosses_one_active'").fetchone()
        assert conn.execute("SELECT name FROM sqlite_master WHERE type = 'index' AND name = 'bosses_task_id'").fetchone()


def test_migration_16_gives_the_xp_so_far_to_the_knight(tmp_path, monkeypatch):
    path = str(tmp_path / "taskly.db")
    migrate_to(path, 15, monkeypatch)
    insert = "INSERT INTO xp_ledger (user_id, source, source_key, xp, day) VALUES (1, 'day', ?, 10, '2026-12-10')"
    with sqlite3.connect(path) as conn:
        conn.execute("INSERT INTO users (username, password_hash) VALUES ('maria', 'x')")
        conn.execute(insert, ("day:1",))

    assert db.migrate(path) == len(db.MIGRATIONS)
    with sqlite3.connect(path) as conn:
        conn.execute(insert, ("day:2",))  # an earlier version, deployed again, still pays
        assert conn.execute("SELECT source_key, xp, hero_class FROM xp_ledger ORDER BY id").fetchall() == [
            ("day:1", 10, "knight"), ("day:2", 10, "knight")]


def test_migration_18_adds_reminders_and_they_go_with_their_user(tmp_path, monkeypatch):
    path = str(tmp_path / "taskly.db")
    migrate_to(path, 17, monkeypatch)
    with sqlite3.connect(path) as conn:
        conn.execute("INSERT INTO users (username, password_hash) VALUES ('maria', 'x')")

    assert db.migrate(path) == len(db.MIGRATIONS)
    with closing(db.connect(path)) as conn, conn:
        conn.execute("INSERT INTO push_subscriptions (endpoint, user_id, p256dh, auth, site) VALUES ('https://fcm.googleapis.com/x', 1, 'k', 'a', 'https://s')")
        conn.execute("INSERT INTO reminder_settings (user_id) VALUES (1)")
        conn.execute("INSERT INTO reminders_sent (user_id, key) VALUES (1, 'morning:2026-12-21')")
        assert tuple(conn.execute("SELECT due, morning, morning_at, debrief FROM reminder_settings").fetchone()) == (1, 1, "08:00", 1)
        for bad in ("INSERT INTO push_subscriptions (endpoint, user_id, p256dh, auth, site) VALUES ('http://x', 1, 'k', 'a', 's')",
                    "UPDATE reminder_settings SET morning_at = '8:00'"):
            with pytest.raises(sqlite3.IntegrityError):
                conn.execute(bad)
        conn.execute("DELETE FROM users")
        assert [conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
                for table in ("push_subscriptions", "reminder_settings", "reminders_sent")] == [0, 0, 0]


def test_migration_19_gives_each_owner_at_most_one_quests_list(tmp_path, monkeypatch):
    path = str(tmp_path / "taskly.db")
    migrate_to(path, 18, monkeypatch)
    with sqlite3.connect(path) as conn:
        conn.execute("INSERT INTO users (username, password_hash) VALUES ('maria', 'x')")
        conn.execute("INSERT INTO lists (id, name, owner_id) VALUES ('a', 'Chores', 1)")
    assert db.migrate(path) == len(db.MIGRATIONS)
    with closing(db.connect(path)) as conn, conn:
        assert conn.execute("SELECT kind FROM lists").fetchone()[0] is None  # what was there stays ordinary
        conn.execute("INSERT INTO lists (id, name, owner_id, kind) VALUES ('q', 'Quests', 1, 'quests')")
        for bad in ("INSERT INTO lists (id, name, owner_id, kind) VALUES ('q2', 'More', 1, 'quests')",
                    "INSERT INTO lists (id, name, owner_id, kind) VALUES ('x', 'X', 1, 'other')"):
            with pytest.raises(sqlite3.IntegrityError):
                conn.execute(bad)


def test_migration_20_reads_google_both_ways(tmp_path, monkeypatch):
    path = str(tmp_path / "taskly.db")
    migrate_to(path, 19, monkeypatch)
    with sqlite3.connect(path) as conn:
        conn.execute("INSERT INTO users (username, password_hash) VALUES ('maria', 'x')")
        conn.execute("INSERT INTO google_accounts (user_id, email, refresh_token, site) VALUES (1, 'm@x', 't', 's')")
        conn.execute("INSERT INTO calendar_events (user_id, task_id, calendar_id, event_id, sent_hash) VALUES (1, 'a', 'c', 'e', 'h')")
    assert db.migrate(path) == len(db.MIGRATIONS)
    with closing(db.connect(path)) as conn, conn:
        assert conn.execute("SELECT agreed FROM calendar_events").fetchone()[0] is None  # release 1's: Taskly's then
        conn.execute("INSERT INTO calendar_syncs (user_id, calendar_id, sync_token) VALUES (1, 'c', 'tok')")
        conn.execute("DELETE FROM google_accounts")
        assert conn.execute("SELECT COUNT(*) FROM calendar_syncs").fetchone()[0] == 0


def test_migration_21_keeps_everything_and_goes_with_the_account(tmp_path, monkeypatch):
    path = str(tmp_path / "taskly.db")
    migrate_to(path, 20, monkeypatch)
    with sqlite3.connect(path) as conn:
        conn.execute("INSERT INTO users (username, password_hash) VALUES ('maria', 'x')")
    assert db.migrate(path) == len(db.MIGRATIONS) == 23
    with closing(db.connect(path)) as conn, conn:
        conn.execute("INSERT INTO ai_accounts (user_id, provider, sealed_key, hint, model) VALUES (1, 'claude', 's', '1234', 'm')")
        conn.execute("INSERT INTO ai_usage (user_id, day) VALUES (1, '2026-12-23')")
        conn.execute("DELETE FROM users")
        for table in ("ai_accounts", "ai_usage"):
            assert conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0] == 0


def test_migration_22_keeps_each_claude_key_as_the_one_chosen(tmp_path, monkeypatch):
    path = str(tmp_path / "taskly.db")
    migrate_to(path, 21, monkeypatch)
    with sqlite3.connect(path) as conn:
        conn.execute("INSERT INTO users (username, password_hash) VALUES ('maria', 'x')")
        conn.execute("INSERT INTO ai_accounts (user_id, sealed_key, hint, model, note_lists) VALUES (1, 's', '1234', 'm', '[\"a\"]')")
    db.migrate(path)
    with closing(db.connect(path)) as conn, conn:
        row = dict(conn.execute("SELECT * FROM ai_accounts").fetchone())
        assert (row["provider"], row["chosen"], row["sealed_key"], row["hint"], row["model"], row["note_lists"]) == \
            ("claude", 1, "s", "1234", "m", '["a"]')
        with pytest.raises(sqlite3.IntegrityError):  # one chosen at a time
            conn.execute("INSERT INTO ai_accounts (user_id, provider, chosen, sealed_key, hint, model) VALUES (1, 'gemini', 1, 's', '', 'm')")
