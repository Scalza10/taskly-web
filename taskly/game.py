"""The quest layer's data: profiles, areas, trackers and their logs. Plain SQL returning dicts.
Days, quests, bosses and the rest are added to this module by later tasks."""

import json
import sqlite3
import uuid
import zoneinfo
from datetime import date, datetime, timedelta, timezone
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, ValidationError

from taskly import game_rules


KEEP = object()  # "leave as it is" for an argument where None means "clear"


class GameError(ValueError):
    """A request the rules refuse; the message is for humans."""


class NotFound(LookupError):
    pass


class Conflict(Exception):
    pass


Clock = Annotated[str, StringConstraints(pattern=r"^([01][0-9]|2[0-3]):[0-5][0-9]$")]


class QuietHours(BaseModel):
    model_config = ConfigDict(extra="forbid")
    start: Clock
    end: Clock


class Season(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(max_length=60)
    theme: str = Field(max_length=200)


HeroClass = Literal["knight", "mage", "archer", "druid", "necromancer", "monk"]


class Reward(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str
    level: int = Field(ge=2)
    area: str | None = None
    # The class whose level unlocks it; None on an area's, and on one stored before classes (the knight's).
    hero_class: HeroClass | None = None
    text: str = Field(max_length=200)
    claimed_on: date | None = None


class GameSettings(BaseModel):
    model_config = ConfigDict(extra="forbid")
    nudges: Literal["off", "light", "normal", "eager"] = "normal"
    quiet_hours: QuietHours | None = None
    season: Season | None = None
    rest_days: list[Literal["mon", "tue", "wed", "thu", "fri", "sat", "sun"]] = []
    encounters_per_day: int = Field(2, ge=0, le=game_rules.ENCOUNTERS_PER_DAY_MAX)
    debrief_at: Clock = "20:00"
    rewards: list[Reward] = []
    # The character and scene the user sees; None until they choose (the class test opens while it is None).
    hero_class: HeroClass | None = None


def _check_day(day: str) -> str:
    """Only a calendar date written 2026-12-10, in years 1900 to 2999 (week maths overflows at the extremes)."""
    try:
        if date.fromisoformat(day).isoformat() != day or not 1900 <= int(day[:4]) <= 2999:
            raise ValueError
    except (ValueError, TypeError):
        raise GameError("day must be a date like 2026-12-10") from None
    return day


def _new_id() -> str:
    return str(uuid.uuid4())


def _profile_dict(row) -> dict:
    return {"time_zone": row["time_zone"], "daily_quest_count": row["daily_quest_count"],
            "settings": json.loads(row["settings"])}


def profile(conn: sqlite3.Connection, user_id: int) -> dict:
    """The profile with its settings' defaults filled in, so clients never see a missing field. Storage keeps
    only what was set (`_stored_profile`)."""
    out = _stored_profile(conn, user_id)
    out["settings"] = GameSettings.model_validate(_valid_settings(out["settings"])).model_dump(mode="json")
    return out


def _valid_settings(stored: dict) -> dict:
    """The stored settings that still validate. A key that stopped validating (an older or hand-edited row)
    falls back to its default instead of failing every read with a 500."""
    try:
        GameSettings.model_validate(stored)
        return stored
    except ValidationError:
        pass
    kept = {}
    for key, value in stored.items():
        try:
            GameSettings.model_validate({key: value})
        except ValidationError:
            continue
        kept[key] = value
    return kept


def _stored_profile(conn: sqlite3.Connection, user_id: int) -> dict:
    row = conn.execute("SELECT * FROM game_profiles WHERE user_id = ?", (user_id,)).fetchone()
    if row is None:
        with conn:
            conn.execute("INSERT OR IGNORE INTO game_profiles (user_id) VALUES (?)", (user_id,))
        row = conn.execute("SELECT * FROM game_profiles WHERE user_id = ?", (user_id,)).fetchone()
    return _profile_dict(row)


def today_for(conn: sqlite3.Connection, user_id: int, given: str | None) -> str:
    """The user's today: `given` (the caller's date), else today in the game's zone, else UTC's. A given
    today more than a day ahead of UTC's date is refused: settling up to it would close the real days."""
    if given:
        _check_day(given)
        utc_today = datetime.now(timezone.utc).date()
        if given > (utc_today + timedelta(days=1)).isoformat():
            raise GameError(f"today {given} is more than a day ahead of the server's date ({utc_today.isoformat()}): "
                            "check the device's clock, or the year")
        return given
    zone = profile(conn, user_id)["time_zone"]
    try:
        tz = zoneinfo.ZoneInfo(zone) if zone else timezone.utc
    except (zoneinfo.ZoneInfoNotFoundError, ValueError, OSError):
        tz = timezone.utc
    return datetime.now(tz).date().isoformat()


def _today_readonly(conn: sqlite3.Connection, user_id: int) -> str:
    """Today in the user's zone without writing or committing anything, and never raising: for the
    finish hook, which runs inside another transaction."""
    tz = timezone.utc
    try:
        row = conn.execute("SELECT time_zone FROM game_profiles WHERE user_id = ?", (user_id,)).fetchone()
        if row is not None and row["time_zone"]:
            tz = zoneinfo.ZoneInfo(row["time_zone"])
    except (sqlite3.Error, zoneinfo.ZoneInfoNotFoundError, ValueError, OSError, TypeError):
        tz = timezone.utc
    return datetime.now(tz).date().isoformat()


def _class_readonly(conn: sqlite3.Connection, user_id: int) -> str:
    """The class the user is now, for the XP they earn, without writing or committing anything, and never
    raising: for the finish hook. No class chosen, or one this server doesn't know, is the knight."""
    try:
        row = conn.execute("SELECT settings FROM game_profiles WHERE user_id = ?", (user_id,)).fetchone()
        chosen = json.loads(row["settings"]).get("hero_class") if row is not None else None
        return chosen if chosen in game_rules.HERO_CLASSES else "knight"
    except (sqlite3.Error, ValueError, TypeError, AttributeError):
        return "knight"


def update_profile(conn: sqlite3.Connection, user_id: int, *, time_zone: str | None = None,
                   daily_quest_count: int | None = None, settings: dict | None = None) -> dict:
    current = _stored_profile(conn, user_id)
    if time_zone is not None:
        from taskly.routes import _time_zone  # imported here to avoid a cycle
        try:
            _time_zone(time_zone)
        except ValueError:
            raise GameError(f"{time_zone!r} is not a time zone") from None
    if daily_quest_count is not None and not 1 <= daily_quest_count <= 10:
        raise GameError("daily_quest_count must be between 1 and 10")
    merged = _valid_settings(current["settings"])
    if settings is not None:
        merged = {**merged, **settings}
        try:
            GameSettings.model_validate(merged)
        except ValidationError as e:
            raise GameError("; ".join(f"{'.'.join(map(str, err['loc']))}: {err['msg']}" for err in e.errors())) from None
    with conn:
        conn.execute(
            """UPDATE game_profiles SET time_zone = ?, daily_quest_count = ?, settings = ?,
               updated_at = strftime('%Y-%m-%dT%H:%M:%SZ', 'now') WHERE user_id = ?""",
            (time_zone if time_zone is not None else current["time_zone"],
             daily_quest_count if daily_quest_count is not None else current["daily_quest_count"],
             json.dumps(merged), user_id))
    return profile(conn, user_id)


def _area_dict(row) -> dict:
    return {"id": row["id"], "name": row["name"], "emoji": row["emoji"], "tone": row["tone"],
            "archived": row["archived_at"] is not None}


def _area_row(conn, user_id: int, ref: str):
    return conn.execute(
        "SELECT * FROM areas WHERE user_id = ? AND (id = ? OR name = ? COLLATE NOCASE)", (user_id, ref, ref)).fetchone()


def find_area(conn: sqlite3.Connection, user_id: int, ref: str) -> dict:
    row = _area_row(conn, user_id, ref)
    if row is None:
        names = [r["name"] for r in conn.execute("SELECT name FROM areas WHERE user_id = ? ORDER BY position, name", (user_id,))]
        raise NotFound(f"No area {ref!r}. Areas: {', '.join(names) if names else 'none yet'}")
    return _area_dict(row)


def set_area(conn: sqlite3.Connection, user_id: int, name: str, *, emoji: str | None = None, tone: str | None = None,
             new_name: str | None = None, archived: bool | None = None) -> dict:
    name = name.strip()
    for label, value, limit in (("name", name, 40), ("new_name", new_name, 40), ("emoji", emoji, 16)):
        if value is not None and (len(value) > limit or (label != "emoji" and not value.strip())):
            raise GameError(f"area {label} must be 1 to {limit} characters" if label != "emoji" else "emoji is at most 16 characters")
    row = _area_row(conn, user_id, name)
    try:
        with conn:
            if row is None:
                area_id = _new_id()
                position = conn.execute("SELECT COALESCE(MAX(position) + 1, 0) FROM areas WHERE user_id = ?", (user_id,)).fetchone()[0]
                conn.execute("INSERT INTO areas (id, user_id, name, emoji, tone, position, archived_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
                             (area_id, user_id, (new_name or name).strip(), emoji or "", tone or None, position,
                              _stamp() if archived else None))
            else:
                area_id = row["id"]
                conn.execute(
                    """UPDATE areas SET name = ?, emoji = ?, tone = ?,
                       archived_at = CASE WHEN ? IS NULL THEN archived_at WHEN ? THEN COALESCE(archived_at, ?) END
                       WHERE id = ?""",
                    ((new_name or row["name"]).strip(), row["emoji"] if emoji is None else emoji,
                     row["tone"] if tone is None else (tone or None),
                     None if archived is None else 1, bool(archived), _stamp(), area_id))
    except sqlite3.IntegrityError:
        raise Conflict(f"There is already an area named {(new_name or name)!r}") from None
    return _area_dict(conn.execute("SELECT * FROM areas WHERE id = ?", (area_id,)).fetchone())


def add_area(conn: sqlite3.Connection, user_id: int, name: str, *, emoji: str | None = None, tone: str | None = None) -> dict:
    """The page's "new area": a name in use is refused (set_area would change that area), a removed one's comes
    back with its levels."""
    row = _area_row(conn, user_id, name.strip())
    if row is not None and row["archived_at"] is None:
        raise Conflict(f"There is already an area named {row['name']!r}")
    if row is not None:
        return set_area(conn, user_id, row["id"], emoji=emoji, tone=tone, new_name=name, archived=False)
    return set_area(conn, user_id, name, emoji=emoji, tone=tone)


def change_area(conn: sqlite3.Connection, user_id: int, area_id: str, *, name: str | None = None, emoji: str | None = None,
                tone: str | None = None, archived: bool | None = None) -> dict:
    """The page's change or removal of an area, by id. One with an active boss isn't removed: the boss would
    be left without it."""
    find_area(conn, user_id, area_id)  # set_area would make an area it doesn't find
    if archived:
        boss = conn.execute("SELECT title FROM bosses WHERE user_id = ? AND area_id = ? AND status = 'active'",
                            (user_id, area_id)).fetchone()
        if boss is not None:
            raise Conflict(f"Its boss {boss['title']!r} is still active: defeat or retire it first")
    return set_area(conn, user_id, area_id, emoji=emoji, tone=tone, new_name=name, archived=archived)


def _stamp() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


UNITS = ("count", "minutes", "reps", "pages", "yesno")
DIRECTIONS = ("at_least", "at_most")
PERIODS = ("day", "week")


def _tracker_dict(conn, row) -> dict:
    area = None
    if row["area_id"]:
        area = conn.execute("SELECT name FROM areas WHERE id = ?", (row["area_id"],)).fetchone()["name"]
    return {"id": row["id"], "name": row["name"], "area": area, "unit": row["unit"], "direction": row["direction"],
            "target": row["target"], "period": row["period"], "week_days": row["week_days"],
            "archived": row["archived_at"] is not None}


def _tracker_row(conn, user_id: int, ref: str):
    return conn.execute(
        "SELECT * FROM trackers WHERE user_id = ? AND (id = ? OR name = ? COLLATE NOCASE)", (user_id, ref, ref)).fetchone()


def find_tracker(conn: sqlite3.Connection, user_id: int, ref: str) -> dict:
    row = _tracker_row(conn, user_id, ref)
    if row is None:
        names = [r["name"] for r in conn.execute("SELECT name FROM trackers WHERE user_id = ? ORDER BY position, name", (user_id,))]
        raise NotFound(f"No tracker {ref!r}. Trackers: {', '.join(names) if names else 'none yet'}")
    return _tracker_dict(conn, row)


def set_tracker(conn: sqlite3.Connection, user_id: int, name: str, *, area: str | None = None, unit: str | None = None,
                direction: str | None = None, target: int | None = None, period: str | None = None,
                week_days: int | None = None, new_name: str | None = None, archived: bool | None = None,
                no_area: bool = False) -> dict:
    """area "" or None keeps the tracker's area; no_area=True (the page) takes it away."""
    name = name.strip()
    row = _tracker_row(conn, user_id, name)
    if row is None:
        missing = [k for k, v in (("unit", unit), ("direction", direction), ("target", target), ("period", period)) if v is None]
        if missing:
            raise GameError(f"A new tracker needs {', '.join(missing)}")
    for label, value, allowed in (("unit", unit, UNITS), ("direction", direction, DIRECTIONS), ("period", period, PERIODS)):
        if value is not None and value not in allowed:
            raise GameError(f"{label} must be one of {', '.join(allowed)}")
    for label, value in (("name", name), ("new_name", new_name)):
        if value is not None and not 1 <= len(value.strip()) <= 60:
            raise GameError(f"tracker {label} must be 1 to 60 characters")
    area_id = row["area_id"] if row and not no_area else None
    if area:
        area_id = _area_row_or_raise(conn, user_id, area)["id"]
    cur = row or {"unit": None, "direction": None, "target": None, "period": None, "week_days": None, "archived_at": None}
    unit = unit or cur["unit"]
    direction = direction or cur["direction"]
    period = period or cur["period"]
    target = target if target is not None else cur["target"]
    if unit == "yesno":
        target, direction = 1, "at_least"
    if not 1 <= target <= 100000:
        raise GameError("target must be between 1 and 100000")
    if period == "day":
        week_days = week_days if week_days is not None else (cur["week_days"] or 5)
        if not 1 <= week_days <= 7:
            raise GameError("week_days must be between 1 and 7")
    else:
        week_days = None
    try:
        with conn:
            if row is None:
                tracker_id = _new_id()
                position = conn.execute("SELECT COALESCE(MAX(position) + 1, 0) FROM trackers WHERE user_id = ?", (user_id,)).fetchone()[0]
                conn.execute(
                    """INSERT INTO trackers (id, user_id, area_id, name, unit, direction, target, period, week_days, position, archived_at)
                       VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                    (tracker_id, user_id, area_id, (new_name or name).strip(), unit, direction, target, period, week_days,
                     position, _stamp() if archived else None))
            else:
                tracker_id = row["id"]
                conn.execute(
                    """UPDATE trackers SET area_id = ?, name = ?, unit = ?, direction = ?, target = ?, period = ?, week_days = ?,
                       archived_at = CASE WHEN ? IS NULL THEN archived_at WHEN ? THEN COALESCE(archived_at, ?) END
                       WHERE id = ?""",
                    (area_id, (new_name or row["name"]).strip(), unit, direction, target, period, week_days,
                     None if archived is None else 1, bool(archived), _stamp(), tracker_id))
    except sqlite3.IntegrityError:
        raise Conflict(f"There is already a tracker named {(new_name or name)!r}") from None
    return _tracker_dict(conn, conn.execute("SELECT * FROM trackers WHERE id = ?", (tracker_id,)).fetchone())


def add_tracker(conn: sqlite3.Connection, user_id: int, name: str, **fields) -> dict:
    """The page's "new tracker": a name in use is refused, a removed one's comes back with its logs."""
    row = _tracker_row(conn, user_id, name.strip())
    if row is not None and row["archived_at"] is None:
        raise Conflict(f"There is already a tracker named {row['name']!r}")
    if row is not None:
        return set_tracker(conn, user_id, row["id"], new_name=name, archived=False, no_area=not fields.get("area"), **fields)
    return set_tracker(conn, user_id, name, **fields)


def _area_row_or_raise(conn, user_id: int, ref: str):
    find_area(conn, user_id, ref)
    return _area_row(conn, user_id, ref)


def _totals(conn: sqlite3.Connection, tracker_id: str, day: str) -> tuple[int, int]:
    """(day total, total over the ISO week containing day), neither below 0."""
    d = date.fromisoformat(day)
    monday = d - timedelta(days=d.weekday())
    day_total = conn.execute("SELECT COALESCE(SUM(amount), 0) FROM tracker_logs WHERE tracker_id = ? AND day = ?",
                             (tracker_id, day)).fetchone()[0]
    week_total = conn.execute("SELECT COALESCE(SUM(amount), 0) FROM tracker_logs WHERE tracker_id = ? AND day BETWEEN ? AND ?",
                              (tracker_id, monday.isoformat(), (monday + timedelta(days=6)).isoformat())).fetchone()[0]
    return max(day_total, 0), max(week_total, 0)


def _settle_tracker_week(conn: sqlite3.Connection, user_id: int, tracker, week: str, *, day: str | None = None,
                         today: str | None = None) -> int:
    """Pays the tracker's ISO week (2026-W50) once when it is met; returns the XP paid now. Runs in the caller's
    transaction. A 'week' at-most tracker is judged only once its week is over. day dates the XP."""
    row = conn.execute("SELECT * FROM trackers WHERE id = ? AND user_id = ?", (tracker["id"], user_id)).fetchone()
    if row is None:
        return 0
    try:
        monday = date.fromisocalendar(int(week[:4]), int(week[6:]), 1)
        if game_rules.iso_week(monday.isoformat()) != week:
            raise ValueError
    except (ValueError, TypeError):
        raise GameError("week must be like 2026-W50") from None
    sunday = monday + timedelta(days=6)
    if row["direction"] == "at_most" and row["period"] == "week" and sunday.isoformat() >= (today or _today_readonly(conn, user_id)):
        return 0
    totals = {r["day"]: r["t"] for r in conn.execute(
        "SELECT day, SUM(amount) AS t FROM tracker_logs WHERE tracker_id = ? AND day BETWEEN ? AND ? GROUP BY day",
        (row["id"], monday.isoformat(), sunday.isoformat()))}
    # Only days the user closed, and only from the day the tracker existed, are judged: auto-closed days and
    # days before it began never count as hits.
    closed = {r["day"] for r in conn.execute(
        "SELECT day FROM days WHERE user_id = ? AND closed_by = 'user' AND day BETWEEN ? AND ? AND day >= date(?)",
        (user_id, monday.isoformat(), sunday.isoformat(), row["created_at"]))}
    days = [{"total": totals.get(d.isoformat(), 0), "closed": d.isoformat() in closed}
            for d in (monday + timedelta(days=i) for i in range(7))]
    spec = {k: row[k] for k in ("target", "period", "week_days", "direction")}
    if not game_rules.tracker_week_met(spec, days):
        return 0
    cur = conn.execute(
        "INSERT OR IGNORE INTO xp_ledger (user_id, area_id, source, source_key, xp, day, hero_class) "
        "VALUES (?, ?, 'tracker_week', ?, ?, ?, ?)",
        (user_id, row["area_id"], f"{row['id']}:{week}", game_rules.TRACKER_WEEK_XP, day or sunday.isoformat(),
         _class_readonly(conn, user_id)))
    return game_rules.TRACKER_WEEK_XP if cur.rowcount else 0


def log_tracker(conn: sqlite3.Connection, user_id: int, tracker_id: str, amount: int, day: str,
                log_id: str | None = None) -> dict:
    row = conn.execute("SELECT id, direction FROM trackers WHERE id = ? AND user_id = ?", (tracker_id, user_id)).fetchone()
    if row is None:
        raise NotFound(f"No tracker {tracker_id!r}")
    if amount == 0 or not -100000 <= amount <= 100000:
        raise GameError("amount must be a non-zero number between -100000 and 100000")
    _check_day(day)
    log_id = log_id or _new_id()
    xp = 0
    with conn:
        created = conn.execute("INSERT OR IGNORE INTO tracker_logs (id, tracker_id, day, amount) VALUES (?, ?, ?, ?)",
                               (log_id, tracker_id, day, amount)).rowcount == 1
        if created:
            if row["direction"] == "at_least":  # an at-most week is judged when its days close
                xp = _settle_tracker_week(conn, user_id, row, game_rules.iso_week(day), day=day)
        elif conn.execute("SELECT tracker_id FROM tracker_logs WHERE id = ?", (log_id,)).fetchone()["tracker_id"] != tracker_id:
            raise Conflict(f"Log id {log_id!r} belongs to another tracker")
    day_total, week_total = _totals(conn, tracker_id, day)
    return {"created": created, "day_total": day_total, "week_total": week_total, "xp": xp}


# ---- days and quests ----

_RESOLUTIONS = {"carry": "carried", "reschedule": "rescheduled", "drop": "dropped"}


def _day_row(conn: sqlite3.Connection, user_id: int, day: str):
    _check_day(day)
    with conn:
        conn.execute("INSERT OR IGNORE INTO days (user_id, day) VALUES (?, ?)", (user_id, day))
    return conn.execute("SELECT * FROM days WHERE user_id = ? AND day = ?", (user_id, day)).fetchone()


def _quest_rows(conn: sqlite3.Connection, day_id: int) -> list[sqlite3.Row]:
    return conn.execute("SELECT * FROM day_quests WHERE day_id = ? ORDER BY position, id", (day_id,)).fetchall()


def _day_dict(conn: sqlite3.Connection, row) -> dict:
    quests = [{"id": q["id"], "task_id": q["task_id"], "title": q["title"], "area_id": q["area_id"], "kind": q["kind"],
               "outcome": q["outcome"], "done_by": q["done_by"], "carried_from": q["carried_from"]}
              for q in _quest_rows(conn, row["id"])]
    return {"id": row["id"], "day": row["day"], "verdict": game_rules.day_verdict(quests),
            "cleared": row["cleared_at"] is not None, "planned": row["planned_at"] is not None,
            "closed": row["closed_at"] is not None,
            "closed_by": row["closed_by"], "summary": row["summary"], "quests": quests}


def day_of(conn: sqlite3.Connection, user_id: int, day: str) -> dict:
    return _day_dict(conn, _day_row(conn, user_id, day))


def _settle_day(conn: sqlite3.Connection, day_id: int, *, planned_only: bool = False) -> None:
    """Clears the day once, and pays it. Runs in the caller's transaction. planned_only (the finish hook)
    leaves a day that was never planned alone: its plan may still add quests."""
    row = conn.execute("SELECT * FROM days WHERE id = ?", (day_id,)).fetchone()
    if row is None or row["cleared_at"] is not None or (planned_only and row["planned_at"] is None):
        return
    quests = _quest_rows(conn, day_id)
    if game_rules.day_verdict([dict(q) for q in quests]) != "cleared":
        return
    conn.execute("UPDATE days SET cleared_at = strftime('%Y-%m-%dT%H:%M:%SZ', 'now') WHERE id = ? AND cleared_at IS NULL",
                 (day_id,))
    done_areas = [q["area_id"] for q in quests if q["kind"] == "quest" and q["outcome"] == "done"]
    hero_class = _class_readonly(conn, row["user_id"])
    for area_id, key, xp in game_rules.day_awards(day_id, done_areas):
        conn.execute("INSERT OR IGNORE INTO xp_ledger (user_id, area_id, source, source_key, xp, day, hero_class) "
                     "VALUES (?, ?, 'day', ?, ?, ?, ?)",
                     (row["user_id"], area_id, key, xp, row["day"], hero_class))


def _fail_expired_bosses(conn: sqlite3.Connection, user_id: int, now: str) -> None:
    conn.execute("UPDATE bosses SET status = 'failed', ended_at = ? WHERE user_id = ? AND status = 'active' "
                 "AND task_id IS NOT NULL AND deadline_at IS NOT NULL AND deadline_at <= ?", (now, user_id, now))


def _defeat_boss(conn: sqlite3.Connection, task: dict) -> None:
    """Plain SQL in the finish transaction; never raises, never commits."""
    try:
        boss = conn.execute("SELECT * FROM bosses WHERE task_id = ? AND status = 'active'", (task["id"],)).fetchone()
        if boss is None:
            return
        checklist = task.get("checklist")
        steps = len(checklist) if isinstance(checklist, list) else 0
        now = _stamp()
        if boss["deadline_at"] is not None and boss["deadline_at"] <= now:
            conn.execute("UPDATE bosses SET status = 'failed', steps = ?, ended_at = ? WHERE id = ? AND status = 'active'",
                         (steps, now, boss["id"]))
            return
        conn.execute("UPDATE bosses SET status = 'defeated', steps = ?, ended_at = ? WHERE id = ? AND status = 'active'",
                     (steps, now, boss["id"]))
        conn.execute("INSERT OR IGNORE INTO xp_ledger (user_id, area_id, source, source_key, xp, day, hero_class) "
                     "VALUES (?, ?, 'boss', ?, ?, ?, ?)",
                     (boss["user_id"], boss["area_id"], boss["id"], game_rules.boss_xp(steps, boss["difficulty"]),
                      _today_readonly(conn, boss["user_id"]), _class_readonly(conn, boss["user_id"])))
    except (sqlite3.Error, KeyError, TypeError, ValueError):
        pass


def task_finished(conn: sqlite3.Connection, task: dict, user_id: int) -> None:
    """A task was just finished: its open quests on open days are done, and those days may clear: only
    days up to the quest owner's today that have been planned (a later plan may still add quests to the
    others; plan and close_day settle them). Called inside tasks.update_task's transaction, on every
    finish, so it is plain SQL that can't raise, never commits, and writes nothing when the task is no
    one's quest. The XP goes to the quest's owner (the day's user); user_id, the finisher, is only
    recorded as done_by. It also defeats the task's active boss and pays its owner."""
    _defeat_boss(conn, task)
    days = conn.execute(
        """SELECT DISTINCT d.id, d.user_id, d.day FROM day_quests q JOIN days d ON d.id = q.day_id
           WHERE q.task_id = ? AND q.outcome IS NULL AND d.closed_at IS NULL""", (task["id"],)).fetchall()
    if not days:
        return
    conn.execute(
        """UPDATE day_quests SET outcome = 'done', done_by = ?, resolved_at = strftime('%Y-%m-%dT%H:%M:%SZ', 'now')
           WHERE task_id = ? AND outcome IS NULL AND day_id IN (SELECT id FROM days WHERE closed_at IS NULL)""",
        (user_id, task["id"]))
    for day_id, owner, day in days:
        if day <= _today_readonly(conn, owner):
            _settle_day(conn, day_id, planned_only=True)


def plan(conn: sqlite3.Connection, user_id: int, day: str, add: list[dict], remove: list[str]) -> dict:
    drow = _day_row(conn, user_id, day)
    if drow["closed_at"] is not None and (add or remove):
        raise GameError(f"{day} is closed; its quests can't change")
    removals = []
    for task_id in remove:
        if not isinstance(task_id, str):
            raise GameError("remove takes task ids")
        quest = conn.execute("SELECT * FROM day_quests WHERE day_id = ? AND task_id = ?", (drow["id"], task_id)).fetchone()
        if quest is None:
            raise NotFound(f"Task {task_id!r} is not planned on {day}")
        if quest["outcome"] == "done":
            raise GameError(f"{quest['title']!r} is already done and can't be removed")
        removals.append(quest["id"])
    additions = []
    for item in add:
        task_id = item.get("task_id") if isinstance(item, dict) else None
        if not isinstance(task_id, str) or not task_id:
            raise GameError("each quest to add needs a task_id")
        task = conn.execute("SELECT id, title, status, done_by FROM tasks WHERE id = ?", (task_id,)).fetchone()
        if task is None:
            raise NotFound(f"No task {task_id!r}")
        area_ref = item.get("area_id")
        if area_ref is not None and not isinstance(area_ref, str):
            raise GameError("area_id must be text")
        area_id = find_area(conn, user_id, area_ref)["id"] if area_ref else None
        additions.append((task, area_id))
    with conn:
        for quest_id in removals:
            conn.execute("DELETE FROM day_quests WHERE id = ?", (quest_id,))
        conn.execute("UPDATE days SET planned_at = COALESCE(planned_at, ?) WHERE id = ?", (_stamp(), drow["id"]))
        cleared = conn.execute("SELECT cleared_at FROM days WHERE id = ?", (drow["id"],)).fetchone()[0] is not None
        for task, area_id in additions:
            if conn.execute("SELECT 1 FROM day_quests WHERE day_id = ? AND task_id = ?", (drow["id"], task["id"])).fetchone():
                continue
            position = conn.execute("SELECT COALESCE(MAX(position) + 1, 0) FROM day_quests WHERE day_id = ?",
                                    (drow["id"],)).fetchone()[0]
            done = task["status"] == "done"
            conn.execute(
                """INSERT INTO day_quests (day_id, task_id, area_id, title, kind, outcome, done_by, resolved_at, position)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (drow["id"], task["id"], area_id, task["title"], "bonus" if cleared else "quest",
                 "done" if done else None, (task["done_by"] or user_id) if done else None,
                 _stamp() if done else None, position))
        _settle_day(conn, drow["id"])
    return day_of(conn, user_id, day)


def add_quest(conn: sqlite3.Connection, user_id: int, day: str, task_id: str, area_id=KEEP) -> dict:
    """The page's "add to today's quests". On the day already (a resend, or a quest decided since): no change,
    except that an area_id given (None: no area) becomes the quest's while the day is neither cleared, which
    paid the areas, nor closed."""
    if not _planned(conn, user_id, day, task_id):
        return plan(conn, user_id, day, [{"task_id": task_id, "area_id": None if area_id is KEEP else area_id}], [])
    if area_id is not KEEP:
        area = find_area(conn, user_id, area_id)["id"] if area_id else None
        with conn:
            conn.execute("""UPDATE day_quests SET area_id = ? WHERE task_id = ? AND day_id IN
                            (SELECT id FROM days WHERE user_id = ? AND day = ? AND cleared_at IS NULL AND closed_at IS NULL)""",
                         (area, task_id, user_id, day))
    return day_of(conn, user_id, day)


def remove_quest(conn: sqlite3.Connection, user_id: int, day: str, task_id: str) -> dict:
    """The page's "take off today's quests"; the task stays. Not on the day (a resend, or its task is gone): no change."""
    if not _planned(conn, user_id, day, task_id):
        return day_of(conn, user_id, day)
    return plan(conn, user_id, day, [], [task_id])


def _planned(conn: sqlite3.Connection, user_id: int, day: str, task_id: str) -> bool:
    return conn.execute("SELECT 1 FROM day_quests WHERE day_id = ? AND task_id = ?",
                        (_day_row(conn, user_id, day)["id"], task_id)).fetchone() is not None


def _drop_gone(conn: sqlite3.Connection, day_id: int, *, clear: bool) -> None:
    """An open day's undecided quests whose task was deleted leave it, as if taken off by hand: they could
    never be finished, so the day could never clear. In the caller's transaction."""
    gone = conn.execute(
        """DELETE FROM day_quests WHERE day_id = ? AND task_id IS NULL AND outcome IS NULL
           AND day_id IN (SELECT id FROM days WHERE closed_at IS NULL)""", (day_id,)).rowcount
    if gone and clear:
        _settle_day(conn, day_id)


def _xp_today(conn: sqlite3.Connection, user_id: int, day: str) -> int:
    return conn.execute("SELECT COALESCE(SUM(xp), 0) FROM xp_ledger WHERE user_id = ? AND day = ?", (user_id, day)).fetchone()[0]


def close_day(conn: sqlite3.Connection, user_id: int, day: str, resolutions: list[dict], summary: str | None,
              closed_by: str = "user", tracker_amounts: list[dict] | None = None) -> dict:
    drow = _day_row(conn, user_id, day)
    summary = (summary or "").strip() or None
    if closed_by not in ("user", "auto"):
        raise GameError("closed_by must be user or auto")
    if drow["closed_at"] is not None:
        if summary is not None:
            with conn:
                conn.execute("UPDATE days SET summary = ? WHERE id = ?", (summary, drow["id"]))
        return {**day_of(conn, user_id, day), "xp_today": _xp_today(conn, user_id, day)}
    amounts = []
    for item in tracker_amounts or []:
        if not isinstance(item, dict) or not isinstance(item.get("tracker_id"), str):
            raise GameError("each tracker amount needs a tracker_id and an amount")
        amount = item.get("amount")
        if isinstance(amount, bool) or not isinstance(amount, int) or amount == 0 or not -100000 <= amount <= 100000:
            raise GameError("amount must be a non-zero number between -100000 and 100000")
        if conn.execute("SELECT 1 FROM trackers WHERE id = ? AND user_id = ?", (item["tracker_id"], user_id)).fetchone() is None:
            raise NotFound(f"No tracker {item['tracker_id']!r}")
        amounts.append((item["tracker_id"], amount))
    with conn:
        _drop_gone(conn, drow["id"], clear=False)  # the close below clears it
    open_quests = [q for q in _quest_rows(conn, drow["id"]) if q["outcome"] is None]
    by_task: dict[str, dict] = {}
    resolutions = resolutions or []
    for r in resolutions:
        if not isinstance(r, dict) or not isinstance(r.get("task_id"), str):
            raise GameError("each resolution needs a task_id and an outcome")
        outcome, task_id = r.get("outcome"), r.get("task_id")
        if not isinstance(outcome, str) or outcome not in _RESOLUTIONS:
            raise GameError("outcome must be one of carry, reschedule, drop")
        if r.get("date") is not None:
            _check_day(r["date"] if isinstance(r["date"], str) else "")
        by_task[task_id] = r
    unnamed = [q["title"] for q in open_quests if q["task_id"] is not None and q["task_id"] not in by_task]
    if unnamed:
        raise GameError("Resolve these first: " + ", ".join(unnamed))
    open_tasks = {q["task_id"] for q in open_quests}
    stray = [t for t in by_task if t not in open_tasks]
    if stray:
        raise GameError(f"Not an open quest on {day}: {', '.join(map(str, stray))}")
    today = _today_readonly(conn, user_id)
    with conn:
        for tracker_id, amount in amounts:
            conn.execute("INSERT INTO tracker_logs (id, tracker_id, day, amount) VALUES (?, ?, ?, ?)",
                         (_new_id(), tracker_id, day, amount))
        for q in open_quests:
            r = by_task.get(q["task_id"]) if q["task_id"] is not None else None
            outcome = _RESOLUTIONS[r["outcome"]] if r else "dropped"
            conn.execute("UPDATE day_quests SET outcome = ?, resolved_at = ? WHERE id = ?", (outcome, _stamp(), q["id"]))
            if outcome == "carried":
                next_day = (date.fromisoformat(day) + timedelta(days=1)).isoformat()
                nrow = _day_row_in(conn, user_id, next_day)
                position = conn.execute("SELECT COALESCE(MAX(position) + 1, 0) FROM day_quests WHERE day_id = ?",
                                        (nrow["id"],)).fetchone()[0]
                shut = nrow["closed_at"] is not None  # nothing can resolve it there: it lapses at once
                conn.execute(
                    """INSERT OR IGNORE INTO day_quests (day_id, task_id, area_id, title, kind, outcome, resolved_at, carried_from, position)
                       VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                    (nrow["id"], q["task_id"], q["area_id"], q["title"],
                     "bonus" if nrow["cleared_at"] is not None else "quest", "lapsed" if shut else None,
                     _stamp() if shut else None, q["id"], position))
        _settle_day(conn, drow["id"])
        conn.execute("UPDATE days SET closed_at = strftime('%Y-%m-%dT%H:%M:%SZ', 'now'), closed_by = ?, summary = ? WHERE id = ?",
                     (closed_by, summary, drow["id"]))
        _settle_trackers(conn, user_id, day, today)
    return {**day_of(conn, user_id, day), "xp_today": _xp_today(conn, user_id, day)}


def close_and_move(conn: sqlite3.Connection, user_id: int, day: str, resolutions: list[dict], summary: str | None,
                   tracker_amounts: list[dict]) -> dict:
    """The user's close_day, for the page and the agents: a rescheduled quest's task also gets the new due date,
    keeping its time. The caller has checked that the user may change those tasks. A day closed before moves nothing."""
    from taskly import tasks  # imported here to avoid a cycle
    moved = [r for r in resolutions if r["outcome"] == "reschedule"]
    if any(not r.get("date") for r in moved):
        raise GameError("reschedule needs a date, YYYY-MM-DD.")
    before = {r["task_id"]: tasks.get_task(conn, r["task_id"]) for r in moved}
    was_open = not day_of(conn, user_id, day)["closed"]
    result = close_day(conn, user_id, day, resolutions, summary, "user", tracker_amounts)
    for r in moved if was_open else []:
        task = before[r["task_id"]]
        if task is not None:
            tasks.update_task(conn, task["id"], user_id, due_date=r["date"], due_time=task["due_time"], due_zone=task["due_zone"])
    return result


def _settle_trackers(conn: sqlite3.Connection, user_id: int, day: str, today: str) -> None:
    """Judges every live tracker's week containing the just-closed day. In the caller's transaction."""
    week = game_rules.iso_week(day)
    for tracker in conn.execute("SELECT id FROM trackers WHERE user_id = ? AND archived_at IS NULL", (user_id,)).fetchall():
        _settle_tracker_week(conn, user_id, tracker, week, day=day, today=today)


def _day_row_in(conn: sqlite3.Connection, user_id: int, day: str):
    """The day's row, made if needed, inside the caller's transaction."""
    conn.execute("INSERT OR IGNORE INTO days (user_id, day) VALUES (?, ?)", (user_id, day))
    return conn.execute("SELECT * FROM days WHERE user_id = ? AND day = ?", (user_id, day)).fetchone()


def settle(conn: sqlite3.Connection, user_id: int, today: str) -> None:
    """Takes quests whose task is gone off the open days (which may clear them), closes every day before
    yesterday that is still open (what it left undecided lapses), clears the planned days up to today whose
    quests are all done, judges the weeks of days closed in the last 4 weeks,
    expires earlier days' encounters, fails overdue bosses and retires bosses whose task is gone."""
    _check_day(today)
    cutoff = (date.fromisoformat(today) - timedelta(days=1)).isoformat()
    since = (date.fromisoformat(today) - timedelta(days=28)).isoformat()
    stale = conn.execute("SELECT id FROM days WHERE user_id = ? AND closed_at IS NULL AND day < ?", (user_id, cutoff)).fetchall()
    gone = conn.execute("""SELECT DISTINCT d.id, d.day FROM days d JOIN day_quests q ON q.day_id = d.id
                           WHERE d.user_id = ? AND d.closed_at IS NULL AND q.task_id IS NULL AND q.outcome IS NULL""",
                        (user_id,)).fetchall()
    with conn:
        for row in gone:
            _drop_gone(conn, row["id"], clear=row["day"] <= today)  # a later day may still get quests
        for row in stale:
            # Only if it is still open: a user's close landing meanwhile stays the user's.
            if conn.execute("UPDATE days SET closed_at = strftime('%Y-%m-%dT%H:%M:%SZ', 'now'), closed_by = 'auto' "
                            "WHERE id = ? AND closed_at IS NULL", (row["id"],)).rowcount == 0:
                continue
            conn.execute("UPDATE day_quests SET outcome = 'lapsed', resolved_at = ? WHERE day_id = ? AND outcome IS NULL",
                         (_stamp(), row["id"]))
            _settle_day(conn, row["id"])
        # A planned day whose quests were all finished before it began (the hook leaves a later day alone)
        # pays once its date comes, so a day the page shows as done doesn't wait for the close to pay.
        for row in conn.execute("SELECT id FROM days WHERE user_id = ? AND closed_at IS NULL AND cleared_at IS NULL "
                                "AND planned_at IS NOT NULL AND day <= ?", (user_id, today)).fetchall():
            _settle_day(conn, row["id"], planned_only=True)
        closed = [r["day"] for r in conn.execute(
            "SELECT day FROM days WHERE user_id = ? AND closed_at IS NOT NULL AND day >= ? AND day < ? ORDER BY day",
            (user_id, since, today))]
        trackers = conn.execute("SELECT id FROM trackers WHERE user_id = ? AND archived_at IS NULL", (user_id,)).fetchall()
        weeks = {}
        for d in closed:
            weeks.setdefault(game_rules.iso_week(d), d)
        for week, d in weeks.items():
            for tracker in trackers:
                _settle_tracker_week(conn, user_id, tracker, week, day=d, today=today)
        conn.execute("UPDATE encounters SET state = 'expired', updated_at = ? WHERE user_id = ? AND day < ? AND state IN ('offered', 'taken')",
                     (_stamp(), user_id, today))
        now = _stamp()
        conn.execute("UPDATE bosses SET status = 'retired', ended_at = ? WHERE user_id = ? AND status = 'active' AND task_id IS NULL",
                     (now, user_id))
        _fail_expired_bosses(conn, user_id, now)


def waiting(conn: sqlite3.Connection, user_id: int, today: str) -> list[dict]:
    """Quests that lapsed in the last 7 days and still wait: the task exists, isn't done and isn't one of
    today's quests already."""
    _check_day(today)
    since = (date.fromisoformat(today) - timedelta(days=7)).isoformat()
    rows = conn.execute(
        """SELECT q.id, q.task_id, q.title, q.area_id, d.day FROM day_quests q
           JOIN days d ON d.id = q.day_id JOIN tasks t ON t.id = q.task_id
           WHERE d.user_id = ? AND q.outcome = 'lapsed' AND d.day >= ? AND d.day <= ? AND t.status <> 'done'
             AND q.task_id NOT IN (SELECT tq.task_id FROM day_quests tq JOIN days td ON td.id = tq.day_id
                                   WHERE td.user_id = ? AND td.day = ? AND tq.task_id IS NOT NULL)
           ORDER BY d.day DESC, q.position, q.id""", (user_id, since, today, user_id, today)).fetchall()
    return [dict(r) for r in rows]


# ---- bosses ----

def _unticked(raw) -> tuple[int, int]:
    """(unticked steps, steps) of a task's stored checklist."""
    try:
        items = json.loads(raw) if raw else []
    except (TypeError, ValueError):
        items = []
    items = [i for i in items if isinstance(i, dict)] if isinstance(items, list) else []
    return sum(1 for i in items if not i.get("done")), len(items)


def boss_view(conn: sqlite3.Connection, boss) -> dict:
    hp = max_hp = 0
    if boss["status"] == "failed" and boss["task_id"]:
        task = conn.execute("SELECT checklist FROM tasks WHERE id = ?", (boss["task_id"],)).fetchone()
        if task is not None:
            hp, max_hp = _unticked(task["checklist"])
        else:
            max_hp = hp = boss["steps"] or 0
    elif boss["status"] != "active":
        max_hp = boss["steps"] or 0
        hp = 0 if boss["status"] == "defeated" else max_hp
    else:
        task = conn.execute("SELECT checklist FROM tasks WHERE id = ?", (boss["task_id"],)).fetchone() if boss["task_id"] else None
        if task is not None:
            hp, max_hp = _unticked(task["checklist"])
        else:
            max_hp = hp = boss["steps"] or 0
    return {"id": boss["id"], "task_id": boss["task_id"], "title": boss["title"], "area_id": boss["area_id"], "status": boss["status"],
            "hp": hp, "max_hp": max_hp, "started_on": boss["started_on"], "ended_at": boss["ended_at"],
            "deadline_at": boss["deadline_at"], "difficulty": boss["difficulty"]}


def _check_boss_time_limit(time_limit_hours: int | None) -> None:
    if time_limit_hours is not None and (
        isinstance(time_limit_hours, bool) or not isinstance(time_limit_hours, int) or not 1 <= time_limit_hours <= 8760
    ):
        raise GameError("time_limit_hours must be between 1 and 8760")


def _check_boss_difficulty(difficulty: str) -> None:
    if not isinstance(difficulty, str) or difficulty not in ("easy", "medium", "hard"):
        raise GameError("difficulty must be easy, medium or hard")


def _boss_deadline(now: str, time_limit_hours: int | None) -> str | None:
    if time_limit_hours is None:
        return None
    started = datetime.strptime(now, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
    return (started + timedelta(hours=time_limit_hours)).strftime("%Y-%m-%dT%H:%M:%SZ")


def start_boss(conn: sqlite3.Connection, user_id: int, task: dict, area_id: str, today: str,
               time_limit_hours: int | None = None, difficulty: str = "medium") -> dict:
    """task is the task dict, found and authorised by the caller."""
    _check_day(today)
    _check_boss_time_limit(time_limit_hours)
    _check_boss_difficulty(difficulty)
    now = _stamp()
    with conn:
        _fail_expired_bosses(conn, user_id, now)
    if task.get("repeat"):
        raise GameError("A boss needs an end; a repeating task has none")
    if task.get("status") == "done":
        raise GameError("That task is already done")
    if not task.get("checklist"):
        raise GameError("A boss needs a checklist: its steps are its health")
    area = find_area(conn, user_id, area_id)
    if conn.execute("SELECT 1 FROM bosses WHERE task_id = ? AND status = 'active'", (task["id"],)).fetchone():
        raise GameError(f"{task['title']!r} is already a boss")
    if conn.execute("SELECT 1 FROM bosses WHERE task_id = ? AND status = 'failed'", (task["id"],)).fetchone():
        raise GameError(f"{task['title']!r} is overdue; retake its boss instead")
    other = conn.execute("SELECT title FROM bosses WHERE user_id = ? AND area_id = ? AND status = 'active'",
                         (user_id, area["id"])).fetchone()
    if other is not None:
        raise GameError(f"{area['name']} already has an active boss: {other['title']!r}")
    boss_id = _new_id()
    deadline = _boss_deadline(now, time_limit_hours)
    try:
        with conn:
            conn.execute("INSERT INTO bosses (id, user_id, area_id, task_id, title, started_on, deadline_at, difficulty) "
                         "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                         (boss_id, user_id, area["id"], task["id"], task["title"], today, deadline, difficulty))
    except sqlite3.IntegrityError:
        raise GameError(f"{area['name']} already has an active boss") from None
    return boss_view(conn, conn.execute("SELECT * FROM bosses WHERE id = ?", (boss_id,)).fetchone())


def retake_boss(conn: sqlite3.Connection, user_id: int, task_id: str,
                time_limit_hours: int | None = None) -> dict:
    """Reactivate an overdue boss. The optional time limit starts at the moment of retake."""
    _check_boss_time_limit(time_limit_hours)
    now = _stamp()
    with conn:
        _fail_expired_bosses(conn, user_id, now)
    try:
        with conn:
            boss = conn.execute("SELECT * FROM bosses WHERE user_id = ? AND task_id = ? AND status = 'failed' "
                                "ORDER BY ended_at DESC LIMIT 1", (user_id, task_id)).fetchone()
            if boss is None:
                raise NotFound(f"No overdue boss for task {task_id!r}")
            task = conn.execute("SELECT status, checklist, repeat FROM tasks WHERE id = ?", (task_id,)).fetchone()
            if task is None:
                raise NotFound(f"No task {task_id!r}")
            if task["repeat"]:
                raise GameError("A boss needs an end; a repeating task has none")
            if task["checklist"] is None:
                raise GameError("A boss needs a checklist: its steps are its health")
            area = conn.execute("SELECT archived_at FROM areas WHERE id = ? AND user_id = ?",
                                (boss["area_id"], user_id)).fetchone()
            if area is None:
                raise NotFound("No area for this boss")
            if area["archived_at"] is not None:
                raise GameError("Restore the area before retaking its boss")
            if conn.execute("SELECT title FROM bosses WHERE user_id = ? AND area_id = ? AND status = 'active'",
                            (user_id, boss["area_id"])).fetchone():
                raise Conflict("This area already has an active boss")

            if task["status"] == "done":
                items = json.loads(task["checklist"])
                items = [{**item, "done": False} for item in items]
                conn.execute("UPDATE tasks SET status = 'new', done_by = NULL, checklist = ?, updated_at = ? WHERE id = ?",
                             (json.dumps(items, separators=(",", ":")), now, task_id))
            conn.execute("UPDATE bosses SET status = 'active', steps = NULL, started_on = ?, ended_at = NULL, "
                         "deadline_at = ? WHERE id = ? AND status = 'failed'",
                         (now[:10], _boss_deadline(now, time_limit_hours), boss["id"]))
    except sqlite3.IntegrityError:
        raise Conflict("This area already has an active boss") from None
    return boss_view(conn, conn.execute("SELECT * FROM bosses WHERE id = ?", (boss["id"],)).fetchone())


def modify_boss_timer(conn: sqlite3.Connection, user_id: int, task_id: str,
                      time_limit_hours: int | None) -> dict:
    """Set an active boss's remaining time from now, or clear its deadline."""
    _check_boss_time_limit(time_limit_hours)
    now = _stamp()
    with conn:
        _fail_expired_bosses(conn, user_id, now)
    with conn:
        boss = conn.execute("SELECT * FROM bosses WHERE user_id = ? AND task_id = ? AND status = 'active'",
                            (user_id, task_id)).fetchone()
        if boss is None:
            raise NotFound(f"No active boss for task {task_id!r}")
        conn.execute("UPDATE bosses SET deadline_at = ? WHERE id = ? AND status = 'active'",
                     (_boss_deadline(now, time_limit_hours), boss["id"]))
    return boss_view(conn, conn.execute("SELECT * FROM bosses WHERE id = ?", (boss["id"],)).fetchone())


def modify_boss_difficulty(conn: sqlite3.Connection, user_id: int, task_id: str, difficulty: str) -> dict:
    """Change the XP multiplier for an active boss."""
    _check_boss_difficulty(difficulty)
    now = _stamp()
    with conn:
        _fail_expired_bosses(conn, user_id, now)
    with conn:
        boss = conn.execute("SELECT * FROM bosses WHERE user_id = ? AND task_id = ? AND status = 'active'",
                            (user_id, task_id)).fetchone()
        if boss is None:
            raise NotFound(f"No active boss for task {task_id!r}")
        conn.execute("UPDATE bosses SET difficulty = ? WHERE id = ? AND status = 'active'",
                     (difficulty, boss["id"]))
    return boss_view(conn, conn.execute("SELECT * FROM bosses WHERE id = ?", (boss["id"],)).fetchone())


def retire_boss(conn: sqlite3.Connection, user_id: int, task_id: str) -> dict:
    boss = conn.execute("SELECT * FROM bosses WHERE user_id = ? AND task_id = ? AND status = 'active'", (user_id, task_id)).fetchone()
    if boss is None:
        raise NotFound(f"No active boss for task {task_id!r}")
    task = conn.execute("SELECT checklist FROM tasks WHERE id = ?", (task_id,)).fetchone()
    steps = _unticked(task["checklist"])[1] if task is not None else 0
    now = _stamp()
    status = "failed" if boss["deadline_at"] is not None and boss["deadline_at"] <= now else "retired"
    with conn:
        conn.execute("UPDATE bosses SET status = ?, steps = ?, ended_at = ? WHERE id = ? AND status = 'active'",
                     (status, steps, now, boss["id"]))
    return boss_view(conn, conn.execute("SELECT * FROM bosses WHERE id = ?", (boss["id"],)).fetchone())


# ---- encounters ----

_ENCOUNTER_KINDS = ("advance", "explore")
_ENCOUNTER_MOVES = {"offered": ("taken", "done", "skipped"), "taken": ("done", "skipped"), "skipped": ("done",), "expired": ("done",)}


def _encounter_dict(row) -> dict:
    return {"id": row["id"], "day": row["day"], "area_id": row["area_id"], "title": row["title"], "url": row["url"],
            "kind": row["kind"], "minutes": row["minutes"], "why": row["why"], "state": row["state"],
            "feedback": row["feedback"]}


def offer_encounters(conn: sqlite3.Connection, user_id: int, day: str, items: list[dict], *,
                     link_needed: bool = True) -> list[dict]:
    """link_needed=False: the user's own, written on the page, may have no link (url "")."""
    _check_day(day)
    limit = min(profile(conn, user_id)["settings"].get("encounters_per_day", 2), game_rules.ENCOUNTERS_PER_DAY_MAX)
    rows = []
    for item in items or []:
        if not isinstance(item, dict):
            raise GameError("each encounter needs a title, url, kind and minutes")
        title, url, kind = item.get("title"), item.get("url"), item.get("kind")
        why, minutes, area_ref = item.get("why"), item.get("minutes", 20), item.get("area_id")
        if not isinstance(title, str) or not 1 <= len(title.strip()) <= 200:
            raise GameError("an encounter title must be 1 to 200 characters")
        if not link_needed and url == "":
            pass
        elif not isinstance(url, str) or not url.startswith(("http://", "https://")) or url != url.strip() or len(url) > 2000:
            raise GameError("an encounter url must be a web link (http or https)")
        if kind not in _ENCOUNTER_KINDS:
            raise GameError("an encounter kind must be advance or explore")
        if isinstance(minutes, bool) or not isinstance(minutes, int) or not 1 <= minutes <= 30:
            raise GameError("an encounter takes 1 to 30 minutes")
        if why is not None and not isinstance(why, str):
            raise GameError("why must be text")
        if area_ref is not None and not isinstance(area_ref, str):
            raise GameError("area_id must be text")
        area_id = find_area(conn, user_id, area_ref)["id"] if area_ref else None
        rows.append((title.strip(), url, kind, area_id, minutes, (why or "").strip() or None))
    out = []
    with conn:
        if not conn.in_transaction:
            conn.execute("BEGIN IMMEDIATE")
        have = conn.execute("SELECT COUNT(*) FROM encounters WHERE user_id = ? AND day = ?", (user_id, day)).fetchone()[0]
        if have + len(rows) > limit:
            raise GameError(f"At most {limit} encounters a day; {day} has {have}")
        for title, url, kind, area_id, minutes, why in rows:
            enc_id = _new_id()
            conn.execute("INSERT INTO encounters (id, user_id, day, area_id, title, url, kind, minutes, why) "
                         "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)", (enc_id, user_id, day, area_id, title, url, kind, minutes, why))
            out.append(enc_id)
    return [_encounter_dict(conn.execute("SELECT * FROM encounters WHERE id = ?", (i,)).fetchone()) for i in out]


def update_encounter(conn: sqlite3.Connection, user_id: int, encounter_id: str, state: str | None = None,
                     feedback=KEEP) -> dict:
    row = conn.execute("SELECT * FROM encounters WHERE id = ? AND user_id = ?", (encounter_id, user_id)).fetchone()
    if row is None:
        raise NotFound(f"No encounter {encounter_id!r}")
    if feedback is not KEEP and feedback is not None and (isinstance(feedback, bool) or feedback not in (-1, 1)):
        raise GameError("feedback must be -1, 1 or null")
    if state is not None and state not in ("offered", "taken", "done", "skipped", "expired"):
        raise GameError("state must be taken, done or skipped")
    new_state = row["state"]
    if state is not None and state != row["state"]:
        if state not in _ENCOUNTER_MOVES.get(row["state"], ()):
            raise GameError(f"An encounter that is {row['state']} can't become {state}")
        new_state = state
    today = _today_readonly(conn, user_id)
    xp = 0
    with conn:
        conn.execute("UPDATE encounters SET state = ?, feedback = ?, updated_at = ? WHERE id = ?",
                     (new_state, row["feedback"] if feedback is KEEP else feedback, _stamp(), encounter_id))
        if new_state == "done":
            xp = game_rules.ENCOUNTER_XP * conn.execute(
                "INSERT OR IGNORE INTO xp_ledger (user_id, area_id, source, source_key, xp, day, hero_class) "
                "VALUES (?, ?, 'encounter', ?, ?, ?, ?)",
                (user_id, row["area_id"], encounter_id, game_rules.ENCOUNTER_XP, today,
                 _class_readonly(conn, user_id))).rowcount
    return {**_encounter_dict(conn.execute("SELECT * FROM encounters WHERE id = ?", (encounter_id,)).fetchone()), "xp": xp}


def _reward_class(reward: dict) -> str | None:
    """The class whose level unlocks a reward: none for an area's; the knight's when none is stored (from before
    classes)."""
    return None if reward.get("area") else reward.get("hero_class") or "knight"


def _area_ids(conn: sqlite3.Connection, user_id: int) -> dict[str, str]:
    """Every area's id by its id and by its name (casefolded), the archived ones too."""
    ids = {}
    for r in conn.execute("SELECT id, name FROM areas WHERE user_id = ?", (user_id,)):
        ids[r["id"]] = ids[r["name"].casefold()] = r["id"]
    return ids


def _area_key(ids: dict[str, str], ref: str) -> str:
    """Which area a reward's `area` is: its id, whether written as the id or the name. A name no area has is
    compared as text."""
    return ids.get(ref) or ids.get(ref.casefold()) or ref.casefold()


def _unlocked_by(conn: sqlite3.Connection, user_id: int, classes: list[dict]):
    """A function saying whether a reward is unlocked: the area's level, else its class's. `state` and the claim
    both use it, so what shows as unlocked is what can be claimed."""
    class_level = {c["class"]: c["level"] for c in classes}
    ids = _area_ids(conn, user_id)
    area_levels = {}
    for area_id in set(ids.values()):
        area_xp = conn.execute("SELECT COALESCE(SUM(xp), 0) FROM xp_ledger WHERE user_id = ? AND area_id = ?",
                               (user_id, area_id)).fetchone()[0]
        area_levels[area_id] = game_rules.level_for(area_xp)["level"]

    def unlocked(reward: dict) -> bool:
        ref = reward.get("area")
        have = area_levels.get(_area_key(ids, str(ref)), 0) if ref else class_level[_reward_class(reward)]
        return have >= reward["level"]
    return unlocked


def _match_old_rewards(conn: sqlite3.Connection, user_id: int, old: list[dict], sent: list[dict]) -> list[dict]:
    """The stored reward each sent one stands for, or {}: the first not taken yet with its text and level, and
    on the same area (an id and its name are one) or, for one that names a class, the same class. A sent one
    that names neither takes any without an area. The ones that name something go first, so a bare one can't
    take what a later one asks for."""
    ids = _area_ids(conn, user_id)
    taken, found = set(), [{}] * len(sent)
    named = [i for i, r in enumerate(sent) if r.get("area") or r.get("hero_class")]
    for i in named + [i for i in range(len(sent)) if i not in named]:
        r = sent[i]
        for j, was in enumerate(old):
            if j in taken or was["text"].casefold() != r["text"].casefold() or was["level"] != r["level"]:
                continue
            if r.get("area"):
                fits = bool(was.get("area")) and _area_key(ids, was["area"]) == _area_key(ids, r["area"])
            else:
                fits = not was.get("area") and (not r.get("hero_class") or _reward_class(was) == r["hero_class"])
            if fits:
                taken.add(j)
                found[i] = was
                break
    return found


def rewards_after(conn: sqlite3.Connection, user_id: int, rewards: list[dict] | None, claim: str | None,
                  today: str | None = None, hero_class: str | None = None) -> list[dict]:
    """The reward list a settings change leaves: `rewards` (each {level, text, area or hero_class}) replaces them
    all, a reward with the same text, level and area (or class) keeping its id and claim; `claim` (an id or
    text) marks one claimed today. Settled in memory, so a refusal (GameError) writes nothing; the caller saves
    it with update_profile. `today` is the caller's day (the page's); without it, today in the user's zone, else
    UTC's. It matters: checking the level settles the game up to that day, closing the days before its yesterday.
    One sent with neither area nor class (an older page sends none) keeps the class it had, else gets the
    current one: `hero_class`, the one the same call sets, else the stored one."""
    old_settings = profile(conn, user_id)["settings"]
    old = old_settings.get("rewards", [])
    if rewards is not None:
        now = hero_class if hero_class in game_rules.HERO_CLASSES else old_settings.get("hero_class") or "knight"
        listed = []
        for r, was in zip(rewards, _match_old_rewards(conn, user_id, old, rewards)):
            area = r.get("area")
            # An old version could store two with one id: the second gets its own, or removing one removes both.
            rid = was.get("id")
            if not rid or any(x["id"] == rid for x in listed):
                rid = _new_id()
            listed.append({"id": rid, "level": r["level"], "area": area,
                           "hero_class": None if area else r.get("hero_class") or (_reward_class(was) if was else now),
                           "text": r["text"], "claimed_on": was.get("claimed_on")})
    else:
        listed = [dict(r) for r in old]
    if claim is not None:
        today = today_for(conn, user_id, today)
        ref = claim.strip()
        named = [r for r in listed if r["id"] == ref] or [r for r in listed if r["text"].casefold() == ref.casefold()]
        if not named:
            raise GameError(f"No reward {claim!r}. Rewards come from get_game.")
        unlocked = _unlocked_by(conn, user_id, state(conn, user_id, today)["classes"])
        # Two classes can have the same text: the one that can be claimed, else one that is unlocked.
        found = next((r for r in named if unlocked(r) and not r.get("claimed_on")), None) or next(
            (r for r in named if unlocked(r)), named[0])
        if not unlocked(found):
            raise GameError(f"{found['text']!r} is not unlocked yet (level {found['level']} needed)")
        found["claimed_on"] = today
    return listed


# ---- the whole game, for agents and the page ----

_WEEKDAYS = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")


def _periods(today: str) -> dict[str, tuple[str, str]]:
    d = date.fromisoformat(today)
    monday = d - timedelta(days=d.weekday())
    next_month = date(d.year + (d.month == 12), d.month % 12 + 1, 1)
    return {"week": (monday.isoformat(), (monday + timedelta(days=6)).isoformat()),
            "month": (d.replace(day=1).isoformat(), (next_month - timedelta(days=1)).isoformat()),
            "year": (date(d.year, 1, 1).isoformat(), date(d.year, 12, 31).isoformat())}


def class_levels(conn: sqlite3.Connection, user_id: int) -> list[dict]:
    """Every class's XP and level, in HERO_CLASSES order: each class earns its own."""
    earned = {r["hero_class"]: r["xp"] for r in conn.execute(
        "SELECT hero_class, SUM(xp) AS xp FROM xp_ledger WHERE user_id = ? GROUP BY hero_class", (user_id,))}
    out = []
    for name in game_rules.HERO_CLASSES:
        xp = earned.get(name, 0)
        level = game_rules.level_for(xp)
        out.append({"class": name, "xp": xp, **level, "roman": game_rules.roman(level["level"])})
    return out


def _current(classes: list[dict], settings: dict) -> dict:
    """The current class's entry of class_levels: the knight when none is chosen (or none known)."""
    return next((c for c in classes if c["class"] == settings["hero_class"]), classes[0])


def _area_state(conn: sqlite3.Connection, user_id: int, row, periods: dict) -> dict:
    xp = conn.execute("SELECT COALESCE(SUM(xp), 0) FROM xp_ledger WHERE user_id = ? AND area_id = ?",
                      (user_id, row["id"])).fetchone()[0]
    level = game_rules.level_for(xp)
    out = {"id": row["id"], "name": row["name"], "emoji": row["emoji"], "tone": row["tone"], "xp": xp, **level,
           "roman": game_rules.roman(level["level"])}
    for label, (start, end) in periods.items():
        out[label] = {
            "quests_done": conn.execute(
                """SELECT COUNT(*) FROM day_quests q JOIN days d ON d.id = q.day_id
                   WHERE d.user_id = ? AND q.area_id = ? AND q.outcome = 'done' AND d.day BETWEEN ? AND ?""",
                (user_id, row["id"], start, end)).fetchone()[0],
            "xp": conn.execute(
                "SELECT COALESCE(SUM(xp), 0) FROM xp_ledger WHERE user_id = ? AND area_id = ? AND day BETWEEN ? AND ?",
                (user_id, row["id"], start, end)).fetchone()[0]}
    return out


def _tracker_state(conn: sqlite3.Connection, user_id: int, row, today: str, monday: date) -> dict:
    day_total, week_total = _totals(conn, row["id"], today)
    sunday = monday + timedelta(days=6)
    totals = {r["day"]: r["t"] for r in conn.execute(
        "SELECT day, SUM(amount) AS t FROM tracker_logs WHERE tracker_id = ? AND day BETWEEN ? AND ? GROUP BY day",
        (row["id"], monday.isoformat(), sunday.isoformat()))}
    closed = {r["day"] for r in conn.execute(
        "SELECT day FROM days WHERE user_id = ? AND closed_by = 'user' AND day BETWEEN ? AND ? AND day >= date(?)",
        (user_id, monday.isoformat(), sunday.isoformat(), row["created_at"]))}
    days = [{"total": totals.get(d.isoformat(), 0), "closed": d.isoformat() in closed}
            for d in (monday + timedelta(days=i) for i in range(7))]
    spec = {k: row[k] for k in ("target", "period", "week_days", "direction")}
    today_closed = conn.execute("SELECT 1 FROM days WHERE user_id = ? AND day = ? AND closed_by = 'user'",
                                (user_id, today)).fetchone() is not None
    met = game_rules.tracker_week_met(spec, days)
    if row["direction"] == "at_most" and row["period"] == "week" and sunday.isoformat() >= today:
        met = False  # judged only once its week is over, as when it pays
    return {**_tracker_dict(conn, row), "today_total": day_total, "week_total": week_total, "week_met": met,
            "day_hit": game_rules.tracker_day_hit(row["direction"], row["target"], day_total, today_closed)}


def state(conn: sqlite3.Connection, user_id: int, today: str) -> dict:
    """Everything the game knows about the user on `today`. Settles first; writes nothing else except that
    today's (empty) day row is made if it didn't exist."""
    _check_day(today)
    settle(conn, user_id, today)
    prof = profile(conn, user_id)
    settings = prof["settings"]
    periods = _periods(today)

    classes = class_levels(conn, user_id)
    current = _current(classes, settings)
    hero = {k: current[k] for k in ("xp", "level", "into", "need", "roman")}
    areas = [_area_state(conn, user_id, r, periods) for r in conn.execute(
        "SELECT * FROM areas WHERE user_id = ? AND archived_at IS NULL ORDER BY position, name", (user_id,))]

    day_rows = conn.execute("SELECT * FROM days WHERE user_id = ?", (user_id,)).fetchall()
    cleared_days = sum(1 for r in day_rows if r["cleared_at"] is not None)
    streak = _streak(conn, user_id, settings, today)

    today_day = day_of(conn, user_id, today)
    for quest in today_day["quests"]:
        task = conn.execute("SELECT status, list_id FROM tasks WHERE id = ?", (quest["task_id"],)).fetchone() \
            if quest["task_id"] else None
        quest["status"] = task["status"] if task else None
        quest["list_id"] = task["list_id"] if task else None

    monday = date.fromisoformat(periods["week"][0])
    trackers = [_tracker_state(conn, user_id, r, today, monday) for r in conn.execute(
        "SELECT * FROM trackers WHERE user_id = ? AND archived_at IS NULL ORDER BY position, name", (user_id,))]

    bosses = _active_bosses(conn, user_id)
    trophies = [boss_view(conn, r) for r in conn.execute(
        "SELECT * FROM bosses WHERE user_id = ? AND status = 'defeated' ORDER BY ended_at DESC, id LIMIT 5", (user_id,))]
    overdue_bosses = [boss_view(conn, r) for r in conn.execute(
        "SELECT * FROM bosses WHERE user_id = ? AND status = 'failed' AND task_id IS NOT NULL "
        "ORDER BY ended_at DESC, id", (user_id,))]
    encounters = [_encounter_dict(r) for r in conn.execute(
        "SELECT * FROM encounters WHERE user_id = ? AND day = ? ORDER BY created_at, id", (user_id, today))]
    feedback = [{"title": r["title"], "kind": r["kind"], "area_id": r["area_id"], "feedback": r["feedback"]}
                for r in conn.execute("SELECT * FROM encounters WHERE user_id = ? AND feedback IS NOT NULL "
                                      "ORDER BY updated_at DESC, id LIMIT 20", (user_id,))]

    unlocked = _unlocked_by(conn, user_id, classes)
    rewards = [{**reward, "hero_class": _reward_class(reward), "claimed_on": reward.get("claimed_on"),
                "unlocked": unlocked(reward)} for reward in settings.get("rewards", [])]

    recent = []
    for r in conn.execute("SELECT * FROM days WHERE user_id = ? AND day <= ? ORDER BY day DESC LIMIT 7", (user_id, today)):
        quests = [dict(q) for q in _quest_rows(conn, r["id"])]
        recent.append({"day": r["day"], "verdict": game_rules.day_verdict(quests), "summary": r["summary"]})

    return {"today": today, "time_zone": prof["time_zone"], "daily_quest_count": prof["daily_quest_count"],
            "settings": settings, "hero": hero, "classes": classes, "areas": areas,
            "compound": {"cleared_days": cleared_days, "value": game_rules.compound(cleared_days),
                         "label": game_rules.compound_label(cleared_days)},
            "streak": streak, "day": today_day, "waiting": waiting(conn, user_id, today), "bosses": bosses,
            "trophies": trophies, "overdue_bosses": overdue_bosses, "failed_bosses": overdue_bosses,
            "trackers": trackers, "encounters": encounters, "feedback": feedback,
            "rewards": rewards, "recent_days": recent,
            "knight": _knight(conn, user_id, hero["level"], today_day, streak, settings["hero_class"])}


def _streak(conn: sqlite3.Connection, user_id: int, settings: dict, today: str) -> dict:
    rest = [_WEEKDAYS.index(x) for x in settings.get("rest_days", []) if x in _WEEKDAYS]
    rows = conn.execute("SELECT day, cleared_at FROM days WHERE user_id = ?", (user_id,)).fetchall()
    return game_rules.streak([{"day": r["day"], "cleared": r["cleared_at"] is not None} for r in rows], today, rest)


def _knight(conn: sqlite3.Connection, user_id: int, level: int, day: dict, streak: dict,
            hero_class: str | None = None) -> dict:
    """The hero (the knight until a class is chosen: class is never null) and the camp on `day`. celebrate is
    what he won that day with the XP it paid: the latest boss, else the cleared day (a boss settles the day it
    was won with), unless a live tracker's week was met that day after either: then that tracker, with its name. pose, for pages from before the camp,
    says "victory" for a boss or the day only (those pages read it as a boss fallen today). Its event is the
    page's (celebrations.ts), so a view can tell one win from the next."""
    boss = conn.execute("SELECT id, source_key, xp FROM xp_ledger WHERE user_id = ? AND source = 'boss' AND day = ? "
                        "ORDER BY id DESC LIMIT 1", (user_id, day["day"])).fetchone()
    tracker = conn.execute(
        """SELECT l.id, l.source_key, l.xp, t.name FROM xp_ledger l JOIN trackers t ON t.id = substr(l.source_key, 1, instr(l.source_key, ':') - 1)
           WHERE l.user_id = ? AND l.source = 'tracker_week' AND l.day = ? AND t.archived_at IS NULL ORDER BY l.id DESC LIMIT 1""",
        (user_id, day["day"])).fetchone()
    won, won_at = None, None  # what to celebrate, and its ledger id
    if boss is not None:
        won, won_at = {"kind": "boss", "event": f"boss:{boss['source_key']}", "xp": boss["xp"]}, boss["id"]
    elif day["cleared"]:
        paid = conn.execute("SELECT COALESCE(SUM(xp), 0), MAX(id) FROM xp_ledger WHERE user_id = ? AND source = 'day' AND day = ?",
                            (user_id, day["day"])).fetchone()
        won, won_at = {"kind": "day", "event": f"day:{day['day']}", "xp": paid[0]}, paid[1]
    hero_won = won is not None
    if tracker is not None and (won_at is None or tracker["id"] > won_at):
        won = {"kind": "tracker", "event": f"tracker:{tracker['source_key']}", "xp": tracker["xp"], "name": tracker["name"]}
    hero_class = hero_class or "knight"
    return {"class": hero_class, "armor": game_rules.armor_tier(level), "props": game_rules.props(level, hero_class),
            "pose": "victory" if hero_won else "rest" if day["closed"] else "idle",
            "chapter": game_rules.chapter(level, hero_class),
            "fire": game_rules.fire_size(level, streak["streak"], streak["best"], boss is not None),
            "celebrate": won}


def card(conn: sqlite3.Connection, user_id: int, day: dict, today: str) -> dict:
    """What the knight's card (mcp_app.py) draws besides a day just planned or closed, with state's keys."""
    settings = profile(conn, user_id)["settings"]
    hero = _current(class_levels(conn, user_id), settings)
    return {"today": today, "hero": {"xp": hero["xp"], "level": hero["level"]},
            "areas": [dict(r) for r in conn.execute("SELECT id, name, emoji FROM areas WHERE user_id = ?", (user_id,))],
            "bosses": _active_bosses(conn, user_id),
            "knight": _knight(conn, user_id, hero["level"], day, _streak(conn, user_id, settings, today),
                              settings["hero_class"])}


def _active_bosses(conn: sqlite3.Connection, user_id: int) -> list[dict]:
    return [boss_view(conn, r) for r in conn.execute(
        "SELECT * FROM bosses WHERE user_id = ? AND status = 'active' ORDER BY started_on, id", (user_id,))]
