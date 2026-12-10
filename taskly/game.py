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


class Reward(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str
    level: int = Field(ge=2)
    area: str | None = None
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


def _check_day(day: str) -> str:
    """Only a calendar date written 2026-12-10; ISO week dates and the like are refused."""
    try:
        if date.fromisoformat(day).isoformat() != day:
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
    row = conn.execute("SELECT * FROM game_profiles WHERE user_id = ?", (user_id,)).fetchone()
    if row is None:
        with conn:
            conn.execute("INSERT OR IGNORE INTO game_profiles (user_id) VALUES (?)", (user_id,))
        row = conn.execute("SELECT * FROM game_profiles WHERE user_id = ?", (user_id,)).fetchone()
    return _profile_dict(row)


def today_for(conn: sqlite3.Connection, user_id: int, given: str | None) -> str:
    if given:
        return _check_day(given)
    zone = profile(conn, user_id)["time_zone"]
    try:
        tz = zoneinfo.ZoneInfo(zone) if zone else timezone.utc
    except (zoneinfo.ZoneInfoNotFoundError, ValueError, OSError):
        tz = timezone.utc
    return datetime.now(tz).date().isoformat()


def update_profile(conn: sqlite3.Connection, user_id: int, *, time_zone: str | None = None,
                   daily_quest_count: int | None = None, settings: dict | None = None) -> dict:
    current = profile(conn, user_id)
    if time_zone is not None:
        from taskly.routes import _time_zone  # imported here to avoid a cycle
        try:
            _time_zone(time_zone)
        except ValueError:
            raise GameError(f"{time_zone!r} is not a time zone") from None
    if daily_quest_count is not None and not 1 <= daily_quest_count <= 10:
        raise GameError("daily_quest_count must be between 1 and 10")
    merged = current["settings"]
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
                week_days: int | None = None, new_name: str | None = None, archived: bool | None = None) -> dict:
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
    area_id = row["area_id"] if row else None
    if area:  # "" or None keeps; an area is never detached here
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


def _settle_tracker_week(conn: sqlite3.Connection, user_id: int, tracker_id: str, day: str) -> int:
    """Pays the tracker's week when it is met. Filled in by the settlement task; pays nothing yet."""
    return 0


def log_tracker(conn: sqlite3.Connection, user_id: int, tracker_id: str, amount: int, day: str,
                log_id: str | None = None) -> dict:
    row = conn.execute("SELECT id FROM trackers WHERE id = ? AND user_id = ?", (tracker_id, user_id)).fetchone()
    if row is None:
        raise NotFound(f"No tracker {tracker_id!r}")
    if amount == 0 or not -100000 <= amount <= 100000:
        raise GameError("amount must be a non-zero number between -100000 and 100000")
    _check_day(day)
    log_id = log_id or _new_id()
    existing = conn.execute("SELECT tracker_id FROM tracker_logs WHERE id = ?", (log_id,)).fetchone()
    if existing is not None and existing["tracker_id"] != tracker_id:
        raise Conflict(f"Log id {log_id!r} belongs to another tracker")
    created = existing is None
    if created:
        with conn:
            conn.execute("INSERT INTO tracker_logs (id, tracker_id, day, amount) VALUES (?, ?, ?, ?)",
                         (log_id, tracker_id, day, amount))
    day_total, week_total = _totals(conn, tracker_id, day)
    xp = _settle_tracker_week(conn, user_id, tracker_id, day) if created else 0
    return {"created": created, "day_total": day_total, "week_total": week_total, "xp": xp}
