"""SQLite storage: one file, its schema versioned with PRAGMA user_version."""

import sqlite3
from collections.abc import Iterator
from contextlib import closing
from pathlib import Path

# Each entry takes the schema up one version, in order. Only ever append:
# a database that already ran an entry never runs it again, so editing one
# changes nothing on the VM.
MIGRATIONS = [
    # 1: one shared list, before accounts. Migration 3 moves its rows into tasks and drops it.
    """
    CREATE TABLE todos (
        id         INTEGER PRIMARY KEY AUTOINCREMENT,
        title      TEXT    NOT NULL,
        done       INTEGER NOT NULL DEFAULT 0,
        created_at TEXT    NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now')),
        updated_at TEXT    NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now'))
    );
    """,
    # 2: accounts. Users are disabled, never deleted, so "added by" survives.
    # Sessions store only the SHA-256 of the cookie's token.
    """
    CREATE TABLE users (
        id            INTEGER PRIMARY KEY AUTOINCREMENT,
        username      TEXT    NOT NULL UNIQUE COLLATE NOCASE,
        password_hash TEXT    NOT NULL,
        created_at    TEXT    NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now')),
        disabled_at   TEXT
    );
    CREATE TABLE sessions (
        token_hash   TEXT    PRIMARY KEY,
        user_id      INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
        device       TEXT    NOT NULL DEFAULT '',
        created_at   TEXT    NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now')),
        last_used_at TEXT    NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now'))
    );
    CREATE INDEX sessions_user_id ON sessions(user_id);
    ALTER TABLE todos ADD COLUMN created_by INTEGER REFERENCES users(id);
    ALTER TABLE todos ADD COLUMN done_by    INTEGER REFERENCES users(id);
    """,
    # 3: named lists. The old single list becomes "Taskly" (only if it had todos), owned by
    # the oldest active user, with every active user as a member; its todos become tasks.
    # IDs are version-4 UUIDs; (random() & 3) picks the variant digit without abs() overflow.
    """
    CREATE TABLE lists (
        id         TEXT    PRIMARY KEY,
        name       TEXT    NOT NULL,
        owner_id   INTEGER REFERENCES users(id),
        created_at TEXT    NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now')),
        updated_at TEXT    NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now'))
    );
    CREATE TABLE list_members (
        list_id   TEXT    NOT NULL REFERENCES lists(id) ON DELETE CASCADE,
        user_id   INTEGER NOT NULL REFERENCES users(id),
        joined_at TEXT    NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now')),
        PRIMARY KEY (list_id, user_id)
    );
    CREATE INDEX list_members_user_id ON list_members(user_id);
    CREATE TABLE tasks (
        id         TEXT    PRIMARY KEY,
        list_id    TEXT    NOT NULL REFERENCES lists(id) ON DELETE CASCADE,
        title      TEXT    NOT NULL,
        done       INTEGER NOT NULL DEFAULT 0,
        created_by INTEGER REFERENCES users(id),
        done_by    INTEGER REFERENCES users(id),
        created_at TEXT    NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now')),
        updated_at TEXT    NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now'))
    );
    CREATE INDEX tasks_list_id ON tasks(list_id);

    INSERT INTO lists (id, name, owner_id, created_at, updated_at)
    SELECT lower(hex(randomblob(4))) || '-' || lower(hex(randomblob(2))) || '-4'
           || substr(lower(hex(randomblob(2))), 2) || '-' || substr('89ab', 1 + (random() & 3), 1)
           || substr(lower(hex(randomblob(2))), 2) || '-' || lower(hex(randomblob(6))),
           'Taskly',
           (SELECT MIN(id) FROM users WHERE disabled_at IS NULL),
           (SELECT MIN(created_at) FROM todos),
           (SELECT MAX(updated_at) FROM todos)
    WHERE EXISTS (SELECT 1 FROM todos);

    INSERT INTO list_members (list_id, user_id)
    SELECT lists.id, users.id FROM lists, users WHERE users.disabled_at IS NULL;

    INSERT INTO tasks (id, list_id, title, done, created_by, done_by, created_at, updated_at)
    SELECT lower(hex(randomblob(4))) || '-' || lower(hex(randomblob(2))) || '-4'
           || substr(lower(hex(randomblob(2))), 2) || '-' || substr('89ab', 1 + (random() & 3), 1)
           || substr(lower(hex(randomblob(2))), 2) || '-' || lower(hex(randomblob(6))),
           (SELECT id FROM lists), title, done, created_by, done_by, created_at, updated_at
    FROM todos ORDER BY id;

    DROP TABLE todos;
    """,
    # 4: OAuth for MCP connectors (oauth.py). Codes and tokens are stored as SHA-256, like sessions.
    """
    CREATE TABLE oauth_clients (
        id            TEXT PRIMARY KEY,
        name          TEXT NOT NULL DEFAULT '',
        redirect_uris TEXT NOT NULL,
        created_at    TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now'))
    );
    CREATE TABLE oauth_grants (
        id           INTEGER PRIMARY KEY AUTOINCREMENT,
        client_id    TEXT    NOT NULL REFERENCES oauth_clients(id) ON DELETE CASCADE,
        user_id      INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
        resource     TEXT    NOT NULL,
        scope        TEXT    NOT NULL,
        created_at   TEXT    NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now')),
        last_used_at TEXT    NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now'))
    );
    CREATE INDEX oauth_grants_user_id ON oauth_grants(user_id);
    CREATE TABLE oauth_codes (
        code_hash      TEXT    PRIMARY KEY,
        client_id      TEXT    NOT NULL REFERENCES oauth_clients(id) ON DELETE CASCADE,
        user_id        INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
        redirect_uri   TEXT    NOT NULL,
        code_challenge TEXT    NOT NULL,
        resource       TEXT    NOT NULL,
        scope          TEXT    NOT NULL,
        expires_at     TEXT    NOT NULL
    );
    CREATE TABLE oauth_tokens (
        token_hash TEXT    PRIMARY KEY,
        grant_id   INTEGER NOT NULL REFERENCES oauth_grants(id) ON DELETE CASCADE,
        kind       TEXT    NOT NULL CHECK (kind IN ('access', 'refresh')),
        expires_at TEXT    NOT NULL
    );
    CREATE INDEX oauth_tokens_grant_id ON oauth_tokens(grant_id);
    """,
    # 5: tasks move through new, in progress and done (the page's board) instead of open or done.
    # Done tasks keep their done_by; the API still sends done (status = 'done') for older pages and agents.
    """
    ALTER TABLE tasks ADD COLUMN status TEXT NOT NULL DEFAULT 'new' CHECK (status IN ('new', 'progress', 'done'));
    UPDATE tasks SET status = 'done' WHERE done;
    ALTER TABLE tasks DROP COLUMN done;
    """,
    # 6: an optional due date per task: a calendar day ('2026-10-17'), no time or zone; the page
    # compares it with the device's own date. date() of anything else isn't the same text.
    """
    ALTER TABLE tasks ADD COLUMN due_date TEXT CHECK (due_date IS NULL OR date(due_date) IS due_date);
    """,
    # 7: an optional time with the due date (an appointment): the clock time ('15:00') in due_zone, the
    # time zone of whoever set it ('America/New_York'), so it is one moment for everyone and each page
    # shows it in its own time. A time needs a date; a time and its zone come together.
    """
    ALTER TABLE tasks ADD COLUMN due_time TEXT CHECK (due_time IS NULL OR (due_date IS NOT NULL
        AND (due_time GLOB '[01][0-9]:[0-5][0-9]' OR due_time GLOB '2[0-3]:[0-5][0-9]')));
    ALTER TABLE tasks ADD COLUMN due_zone TEXT CHECK ((due_zone IS NULL) = (due_time IS NULL));
    """,
    # 8: optional notes per task: plain text, links and details, line breaks kept. No note is NULL,
    # never '', so any text there is a note.
    """
    ALTER TABLE tasks ADD COLUMN notes TEXT CHECK (notes IS NULL OR notes <> '');
    """,
    # 9: how a task repeats, a rule like 'FREQ=WEEKLY;BYDAY=MO' (repeats.py): finishing it makes the
    # next one, which takes the rule over. Only with a due date, the schedule's day; no repeat is NULL.
    """
    ALTER TABLE tasks ADD COLUMN repeat TEXT CHECK (repeat IS NULL OR (due_date IS NOT NULL AND repeat GLOB 'FREQ=*'));
    """,
    # 10: a star on a task, shared by the list: open starred tasks sort above all others.
    """
    ALTER TABLE tasks ADD COLUMN starred INTEGER NOT NULL DEFAULT 0 CHECK (starred IN (0, 1));
    """,
    # 11: a checklist per task (checklist.py): a JSON array of {id, text, done}, ticked off one by one.
    # No checklist is NULL, never '[]'.
    """
    ALTER TABLE tasks ADD COLUMN checklist TEXT CHECK (checklist IS NULL OR (json_valid(checklist)
        AND json_type(checklist) = 'array' AND json_array_length(checklist) > 0));
    """,
    # 12: the Quest layer (game.py, game_rules.py): a daily-quest game over the tasks. Areas, days with their
    # quests, bosses, trackers and their logs, encounters, and an append-only XP ledger (xp > 0, one row per
    # source key). A task's deletion keeps its quest and boss rows (task_id SET NULL).
    """
    CREATE TABLE game_profiles (
        user_id INTEGER PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
        time_zone TEXT CHECK (time_zone IS NULL OR time_zone <> ''),
        daily_quest_count INTEGER NOT NULL DEFAULT 3 CHECK (daily_quest_count BETWEEN 1 AND 10),
        settings TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(settings) AND json_type(settings) = 'object'),
        created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now')), updated_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now')));
    CREATE TABLE areas (
        id TEXT PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
        name TEXT NOT NULL CHECK (length(name) BETWEEN 1 AND 40), emoji TEXT NOT NULL DEFAULT '' CHECK (length(emoji) <= 16),
        tone TEXT CHECK (tone IS NULL OR tone <> ''), position INTEGER NOT NULL DEFAULT 0, archived_at TEXT,
        created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now')));
    CREATE UNIQUE INDEX areas_user_name ON areas(user_id, name COLLATE NOCASE);
    CREATE TABLE days (
        id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
        day TEXT NOT NULL CHECK (date(day) IS day), cleared_at TEXT, closed_at TEXT,
        closed_by TEXT CHECK (closed_by IS NULL OR closed_by IN ('user', 'auto')),
        summary TEXT CHECK (summary IS NULL OR (summary <> '' AND closed_at IS NOT NULL)),
        CHECK ((closed_at IS NULL) = (closed_by IS NULL)), UNIQUE (user_id, day));
    CREATE TABLE day_quests (
        id INTEGER PRIMARY KEY AUTOINCREMENT, day_id INTEGER NOT NULL REFERENCES days(id) ON DELETE CASCADE,
        task_id TEXT REFERENCES tasks(id) ON DELETE SET NULL, area_id TEXT REFERENCES areas(id), title TEXT NOT NULL,
        kind TEXT NOT NULL DEFAULT 'quest' CHECK (kind IN ('quest', 'bonus')),
        outcome TEXT CHECK (outcome IS NULL OR outcome IN ('done', 'carried', 'rescheduled', 'dropped', 'lapsed')),
        done_by INTEGER REFERENCES users(id), resolved_at TEXT,
        carried_from INTEGER REFERENCES day_quests(id) ON DELETE SET NULL, position INTEGER NOT NULL DEFAULT 0,
        CHECK ((outcome IS NULL) = (resolved_at IS NULL)), CHECK (done_by IS NULL OR outcome = 'done'));
    CREATE INDEX day_quests_day_id ON day_quests(day_id);
    CREATE INDEX day_quests_task_id ON day_quests(task_id);
    CREATE UNIQUE INDEX day_quests_once ON day_quests(day_id, task_id);
    CREATE TABLE bosses (
        id TEXT PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
        area_id TEXT NOT NULL REFERENCES areas(id), task_id TEXT REFERENCES tasks(id) ON DELETE SET NULL,
        title TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'defeated', 'retired')),
        steps INTEGER CHECK (steps IS NULL OR steps >= 0), started_on TEXT NOT NULL CHECK (date(started_on) IS started_on),
        ended_at TEXT, CHECK ((status = 'active') = (ended_at IS NULL)));
    CREATE UNIQUE INDEX bosses_one_active ON bosses(user_id, area_id) WHERE status = 'active';
    CREATE INDEX bosses_task_id ON bosses(task_id);
    CREATE TABLE trackers (
        id TEXT PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
        area_id TEXT REFERENCES areas(id), name TEXT NOT NULL CHECK (length(name) BETWEEN 1 AND 60),
        unit TEXT NOT NULL CHECK (unit IN ('count', 'minutes', 'reps', 'pages', 'yesno')),
        direction TEXT NOT NULL CHECK (direction IN ('at_least', 'at_most')),
        target INTEGER NOT NULL CHECK (target BETWEEN 1 AND 100000),
        period TEXT NOT NULL CHECK (period IN ('day', 'week')),
        week_days INTEGER CHECK (((period = 'day') = (week_days IS NOT NULL)) AND (week_days IS NULL OR week_days BETWEEN 1 AND 7)),
        position INTEGER NOT NULL DEFAULT 0, archived_at TEXT, created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now')),
        CHECK (unit <> 'yesno' OR (target = 1 AND direction = 'at_least')));
    CREATE UNIQUE INDEX trackers_user_name ON trackers(user_id, name COLLATE NOCASE);
    CREATE TABLE tracker_logs (
        id TEXT PRIMARY KEY, tracker_id TEXT NOT NULL REFERENCES trackers(id) ON DELETE CASCADE,
        day TEXT NOT NULL CHECK (date(day) IS day),
        amount INTEGER NOT NULL CHECK (amount <> 0 AND amount BETWEEN -100000 AND 100000),
        created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now')));
    CREATE INDEX tracker_logs_tracker_day ON tracker_logs(tracker_id, day);
    CREATE TABLE encounters (
        id TEXT PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
        day TEXT NOT NULL CHECK (date(day) IS day), area_id TEXT REFERENCES areas(id),
        title TEXT NOT NULL CHECK (length(title) BETWEEN 1 AND 200),
        url TEXT NOT NULL CHECK (url GLOB 'http://*' OR url GLOB 'https://*'),
        kind TEXT NOT NULL CHECK (kind IN ('advance', 'explore')),
        minutes INTEGER NOT NULL DEFAULT 20 CHECK (minutes BETWEEN 1 AND 30), why TEXT CHECK (why IS NULL OR why <> ''),
        state TEXT NOT NULL DEFAULT 'offered' CHECK (state IN ('offered', 'taken', 'done', 'skipped', 'expired')),
        feedback INTEGER CHECK (feedback IS NULL OR feedback IN (-1, 1)),
        created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now')), updated_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now')));
    CREATE INDEX encounters_user_day ON encounters(user_id, day);
    CREATE TABLE xp_ledger (
        id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
        area_id TEXT REFERENCES areas(id),
        source TEXT NOT NULL CHECK (source IN ('day', 'boss', 'tracker_week', 'encounter')), source_key TEXT NOT NULL,
        xp INTEGER NOT NULL CHECK (xp > 0), day TEXT NOT NULL CHECK (date(day) IS day),
        created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now')), UNIQUE (user_id, source, source_key));
    CREATE INDEX xp_ledger_user_day ON xp_ledger(user_id, day);
    """,
    # 13: when a day was first planned (game.plan). Finishing a task clears a day only once it has been planned,
    # so a quest carried to it and finished early doesn't clear it before the morning's plan. NULL: not planned.
    """
    ALTER TABLE days ADD COLUMN planned_at TEXT;
    """,
    # 14: an encounter the user writes on the page needs no link: url may be ''. SQLite can't change a CHECK, so
    # the table is made again; nothing refers to it.
    """
    CREATE TABLE encounters_new (
        id TEXT PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
        day TEXT NOT NULL CHECK (date(day) IS day), area_id TEXT REFERENCES areas(id),
        title TEXT NOT NULL CHECK (length(title) BETWEEN 1 AND 200),
        url TEXT NOT NULL CHECK (url = '' OR url GLOB 'http://*' OR url GLOB 'https://*'),
        kind TEXT NOT NULL CHECK (kind IN ('advance', 'explore')),
        minutes INTEGER NOT NULL DEFAULT 20 CHECK (minutes BETWEEN 1 AND 30), why TEXT CHECK (why IS NULL OR why <> ''),
        state TEXT NOT NULL DEFAULT 'offered' CHECK (state IN ('offered', 'taken', 'done', 'skipped', 'expired')),
        feedback INTEGER CHECK (feedback IS NULL OR feedback IN (-1, 1)),
        created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now')), updated_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now')));
    INSERT INTO encounters_new (id, user_id, day, area_id, title, url, kind, minutes, why, state, feedback, created_at, updated_at)
        SELECT id, user_id, day, area_id, title, url, kind, minutes, why, state, feedback, created_at, updated_at
        FROM encounters ORDER BY rowid;
    DROP TABLE encounters;
    ALTER TABLE encounters_new RENAME TO encounters;
    CREATE INDEX encounters_user_day ON encounters(user_id, day);
    """,
    # 15: timed bosses store a deadline; an elapsed time limit fails the boss without changing its task.
    # Rebuild because SQLite cannot add a value to the existing status CHECK constraint.
    """
    CREATE TABLE bosses_new (
        id TEXT PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
        area_id TEXT NOT NULL REFERENCES areas(id), task_id TEXT REFERENCES tasks(id) ON DELETE SET NULL,
        title TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'defeated', 'retired', 'failed')),
        steps INTEGER CHECK (steps IS NULL OR steps >= 0), started_on TEXT NOT NULL CHECK (date(started_on) IS started_on),
        ended_at TEXT, deadline_at TEXT, CHECK ((status = 'active') = (ended_at IS NULL)));
    INSERT INTO bosses_new (id, user_id, area_id, task_id, title, status, steps, started_on, ended_at, deadline_at)
        SELECT id, user_id, area_id, task_id, title, status, steps, started_on, ended_at, NULL FROM bosses;
    DROP TABLE bosses;
    ALTER TABLE bosses_new RENAME TO bosses;
    CREATE UNIQUE INDEX bosses_one_active ON bosses(user_id, area_id) WHERE status = 'active';
    CREATE INDEX bosses_task_id ON bosses(task_id);
    """,
    # 16: each class has its own XP: a row records the class the person was when it was paid. What was earned
    # before is the knight's (the default), and an earlier version deployed again still writes rows without
    # the column, which become the knight's too.
    """
    ALTER TABLE xp_ledger ADD COLUMN hero_class TEXT NOT NULL DEFAULT 'knight';
    """,
    # 17: Google Calendar, Taskly to Google (calendar_sync.py). A user's Google connection with its refresh token
    # encrypted (the key is in .env, never here), the sign-ins under way, which of their own calendars each list
    # goes to, the event made for each task, and the disconnected tokens Google hasn't confirmed revoking yet. calendar_events has no foreign key to tasks: a deleted task's
    # row is how the sync knows to delete its event.
    """
    CREATE TABLE google_accounts (
        user_id       INTEGER PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
        email         TEXT    NOT NULL,
        refresh_token TEXT    NOT NULL,
        site          TEXT    NOT NULL,
        connected_at  TEXT    NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now')),
        problem       TEXT
    );
    CREATE TABLE google_states (
        state_hash TEXT    PRIMARY KEY,
        user_id    INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
        verifier   TEXT    NOT NULL,
        expires_at TEXT    NOT NULL
    );
    CREATE TABLE list_calendars (
        list_id       TEXT    NOT NULL REFERENCES lists(id) ON DELETE CASCADE,
        user_id       INTEGER NOT NULL REFERENCES google_accounts(user_id) ON DELETE CASCADE,
        calendar_id   TEXT    NOT NULL,
        calendar_name TEXT    NOT NULL,
        send_notes    INTEGER NOT NULL DEFAULT 0 CHECK (send_notes IN (0, 1)),
        PRIMARY KEY (list_id, user_id)
    );
    CREATE TABLE calendar_events (
        user_id     INTEGER NOT NULL REFERENCES google_accounts(user_id) ON DELETE CASCADE,
        task_id     TEXT    NOT NULL,
        calendar_id TEXT    NOT NULL,
        event_id    TEXT    NOT NULL,
        sent_hash   TEXT    NOT NULL,
        synced_at   TEXT    NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now')),
        PRIMARY KEY (user_id, task_id)
    );
    CREATE TABLE google_revocations (
        id            INTEGER PRIMARY KEY AUTOINCREMENT,
        refresh_token TEXT    NOT NULL,
        tries         INTEGER NOT NULL DEFAULT 1,
        next_at       TEXT    NOT NULL,
        created_at    TEXT    NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now'))
    );
    """,
    # 18: reminders as notifications (reminders.py). A device's push subscription (its address at its push
    # service and two keys), the user's reminder switches, what was sent (so nothing goes twice), and the
    # server's own keys (VAPID), kept here so a deploy or a backup keeps every device subscribed.
    """
    CREATE TABLE push_subscriptions (
        endpoint   TEXT    PRIMARY KEY CHECK (endpoint GLOB 'https://*'),
        user_id    INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
        p256dh     TEXT    NOT NULL,
        auth       TEXT    NOT NULL,
        site       TEXT    NOT NULL,
        time_zone  TEXT    CHECK (time_zone IS NULL OR time_zone <> ''),
        created_at TEXT    NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now')));
    CREATE INDEX push_subscriptions_user_id ON push_subscriptions(user_id);
    CREATE TABLE reminder_settings (
        user_id    INTEGER PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
        due        INTEGER NOT NULL DEFAULT 1 CHECK (due IN (0, 1)),
        morning    INTEGER NOT NULL DEFAULT 1 CHECK (morning IN (0, 1)),
        morning_at TEXT    NOT NULL DEFAULT '08:00'
                   CHECK (morning_at GLOB '[01][0-9]:[0-5][0-9]' OR morning_at GLOB '2[0-3]:[0-5][0-9]'),
        debrief    INTEGER NOT NULL DEFAULT 1 CHECK (debrief IN (0, 1)));
    CREATE TABLE reminders_sent (
        user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
        key     TEXT    NOT NULL,
        sent_at TEXT    NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now')),
        PRIMARY KEY (user_id, key));
    CREATE TABLE server_keys (name TEXT PRIMARY KEY, value TEXT NOT NULL);
    """,
    # 19: each user's own Quests list (kind 'quests'), where new quests go; it can't be renamed or deleted.
    # Made on first use (lists.quest_list), one per owner.
    """
    ALTER TABLE lists ADD COLUMN kind TEXT CHECK (kind IS NULL OR kind = 'quests');
    CREATE UNIQUE INDEX lists_one_quest_list ON lists(owner_id) WHERE kind = 'quests';
    """,
    # 20: Google Calendar both ways. calendar_events.agreed: the event's title, day, time and zone as both
    # sides last had them (JSON), so a change on one side can be told from one on the other; calendar_syncs:
    # where reading each synced calendar's changes left off (Google's sync token) and when it last looked.
    """
    ALTER TABLE calendar_events ADD COLUMN agreed TEXT;
    CREATE TABLE calendar_syncs (
        user_id     INTEGER NOT NULL REFERENCES google_accounts(user_id) ON DELETE CASCADE,
        calendar_id TEXT    NOT NULL,
        sync_token  TEXT,
        checked_at  TEXT,
        PRIMARY KEY (user_id, calendar_id));
    """,
    # 21: the chat, with each person's own Claude API key. ai_accounts: the key, encrypted (AI_KEYS_KEY), its last
    # characters to recognise it by, the model, and the lists whose notes may be sent (a JSON array of ids);
    # ai_usage: what each UTC day's chat used (cost in millionths of a dollar). Conversations aren't stored.
    """
    CREATE TABLE ai_accounts (
        user_id    INTEGER PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
        sealed_key TEXT NOT NULL,
        hint       TEXT NOT NULL,
        model      TEXT NOT NULL,
        note_lists TEXT NOT NULL DEFAULT '[]' CHECK (json_valid(note_lists)),
        updated_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now')));
    CREATE TABLE ai_usage (
        user_id       INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
        day           TEXT    NOT NULL CHECK (date(day) IS day),
        messages      INTEGER NOT NULL DEFAULT 0,
        input_tokens  INTEGER NOT NULL DEFAULT 0,
        output_tokens INTEGER NOT NULL DEFAULT 0,
        cost_micros   INTEGER NOT NULL DEFAULT 0,
        PRIMARY KEY (user_id, day));
    """,
    # 22: the chat with other AIs. ai_accounts gets a row per person and provider ('claude', 'gemini', 'openai', or
    # 'local' for a model on their own computer, which has no key), each with its own model and notes choice; chosen
    # marks the one they chat with, at most one.
    """
    CREATE TABLE ai_accounts_new (
        user_id    INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
        provider   TEXT    NOT NULL,
        chosen     INTEGER NOT NULL DEFAULT 0 CHECK (chosen IN (0, 1)),
        sealed_key TEXT CHECK ((sealed_key IS NULL) = (provider = 'local')),
        hint       TEXT    NOT NULL,
        model      TEXT    NOT NULL,
        note_lists TEXT    NOT NULL DEFAULT '[]' CHECK (json_valid(note_lists)),
        updated_at TEXT    NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now')),
        PRIMARY KEY (user_id, provider));
    INSERT INTO ai_accounts_new (user_id, provider, chosen, sealed_key, hint, model, note_lists, updated_at)
        SELECT user_id, 'claude', 1, sealed_key, hint, model, note_lists, updated_at FROM ai_accounts;
    DROP TABLE ai_accounts;
    ALTER TABLE ai_accounts_new RENAME TO ai_accounts;
    CREATE UNIQUE INDEX one_chosen_ai ON ai_accounts (user_id) WHERE chosen = 1;
    """,
    # 23: boss difficulty controls the XP multiplier; existing bosses keep the standard medium difficulty.
    """
    ALTER TABLE bosses ADD COLUMN difficulty TEXT NOT NULL DEFAULT 'medium'
        CHECK (difficulty IN ('easy', 'medium', 'hard'));
    """,
]


def connect(path: str) -> sqlite3.Connection:
    # check_same_thread=False: FastAPI may open the connection in one worker
    # thread and use it in another, but a connection still serves one request.
    conn = sqlite3.connect(path, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA busy_timeout = 5000")
    return conn


def migrate(path: str) -> int:
    """Create the file if needed and apply any new migrations. Returns the schema version."""
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    with closing(connect(path)) as conn:
        # WAL lets the page read while a write is in progress. It is stored in the file.
        conn.execute("PRAGMA journal_mode = WAL")
        version = conn.execute("PRAGMA user_version").fetchone()[0]
        for number, sql in enumerate(MIGRATIONS[version:], start=version + 1):
            # One transaction per migration, version bump included, so a failed one leaves nothing half done.
            conn.executescript(f"BEGIN;\n{sql}\nPRAGMA user_version = {number};\nCOMMIT;")
        return conn.execute("PRAGMA user_version").fetchone()[0]


def current_version(path: str) -> int:
    """The schema version of the file, 0 if there is no file yet. Never creates it."""
    if not Path(path).exists():
        return 0
    with closing(connect(path)) as conn:
        return conn.execute("PRAGMA user_version").fetchone()[0]


def session(path: str) -> Iterator[sqlite3.Connection]:
    """A connection per request (a FastAPI dependency via deps.get_db)."""
    with closing(connect(path)) as conn:
        yield conn
