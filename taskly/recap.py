"""The week in review: what the page's recap (RecapWindow.tsx) and get_recap's card tell of one ISO week, read
from the days, the quests, the tracker logs and the XP ledger. Nothing is stored for it, so any week can be asked
for. It settles first, as game.state does, and writes nothing else."""

import re
import sqlite3
from datetime import date, timedelta

from . import game, game_rules


def bounds(week: str) -> tuple[date, date]:
    """The Monday and Sunday of an ISO week like 2026-W52."""
    try:
        if not re.fullmatch(r"\d{4}-W\d{2}", week, re.ASCII):
            raise ValueError
        monday = date.fromisocalendar(int(week[:4]), int(week[6:]), 1)
        game._check_day(monday.isoformat())
    except ValueError:
        raise game.GameError("week must be an ISO week like 2026-W50") from None
    return monday, monday + timedelta(days=6)


def played(conn: sqlite3.Connection, user_id: int, start: str, end: str) -> bool:
    """Whether the days from start to end have anything to tell: a quest, XP or a tracker's log."""
    return conn.execute(
        """SELECT EXISTS (SELECT 1 FROM day_quests q JOIN days d ON d.id = q.day_id WHERE d.user_id = :user AND d.day BETWEEN :start AND :end)
           OR EXISTS (SELECT 1 FROM xp_ledger WHERE user_id = :user AND day BETWEEN :start AND :end)
           OR EXISTS (SELECT 1 FROM tracker_logs l JOIN trackers t ON t.id = l.tracker_id
                      WHERE t.user_id = :user AND l.day BETWEEN :start AND :end)""",
        {"user": user_id, "start": start, "end": end}).fetchone()[0] == 1


def weeks(conn: sqlite3.Connection, user_id: int, today: str) -> list[str]:
    """Which of last week and this one have a recap to watch, for the page's "Your week is ready"."""
    monday = date.fromisoformat(today) - timedelta(days=date.fromisoformat(today).weekday())
    return [game_rules.iso_week(start.isoformat()) for start in (monday - timedelta(days=7), monday)
            if played(conn, user_id, start.isoformat(), (start + timedelta(days=6)).isoformat())]


def _levels(before: int, after: int) -> dict:
    level = game_rules.level_for(after)
    return {"level_before": game_rules.level_for(before)["level"], **level, "roman": game_rules.roman(level["level"])}


def _days(conn: sqlite3.Connection, user_id: int, monday: date) -> list[dict]:
    rows = {r["day"]: r for r in conn.execute(
        """SELECT d.day, d.cleared_at, d.closed_at,
                  COUNT(CASE WHEN q.kind = 'quest' THEN 1 END) AS planned,
                  COUNT(CASE WHEN q.kind = 'quest' AND q.outcome = 'done' THEN 1 END) AS done,
                  COUNT(CASE WHEN q.outcome = 'done' THEN 1 END) AS any_done
           FROM days d LEFT JOIN day_quests q ON q.day_id = d.id
           WHERE d.user_id = ? AND d.day BETWEEN ? AND ? GROUP BY d.id""",
        (user_id, monday.isoformat(), (monday + timedelta(days=6)).isoformat()))}
    out = []
    for day in ((monday + timedelta(days=i)).isoformat() for i in range(7)):
        row = rows.get(day)
        cleared = row is not None and row["cleared_at"] is not None
        light = "full" if cleared else "some" if row is not None and row["any_done"] else "off"
        out.append({"day": day, "planned": row["planned"] if row else 0, "done": row["done"] if row else 0,
                    "cleared": cleared, "closed": row is not None and row["closed_at"] is not None, "light": light})
    return out


def _areas(conn: sqlite3.Connection, user_id: int, start: str, end: str) -> list[dict]:
    """The areas with XP or a finished quest that week, the most XP first; archived ones too."""
    out = []
    for r in conn.execute(
            """SELECT a.id, a.name, a.emoji,
                      (SELECT COALESCE(SUM(xp), 0) FROM xp_ledger WHERE user_id = a.user_id AND area_id = a.id AND day < :start) AS before,
                      (SELECT COALESCE(SUM(xp), 0) FROM xp_ledger WHERE user_id = a.user_id AND area_id = a.id AND day BETWEEN :start AND :end) AS xp,
                      (SELECT COUNT(*) FROM day_quests q JOIN days d ON d.id = q.day_id WHERE d.user_id = a.user_id AND q.area_id = a.id
                         AND q.kind = 'quest' AND q.outcome = 'done' AND d.day BETWEEN :start AND :end) AS quests_done
               FROM areas a WHERE a.user_id = :user ORDER BY a.position, a.name""",
            {"user": user_id, "start": start, "end": end}):
        if r["xp"] or r["quests_done"]:
            out.append({"id": r["id"], "name": r["name"], "emoji": r["emoji"], "xp": r["xp"], "quests_done": r["quests_done"],
                        **_levels(r["before"], r["before"] + r["xp"])})
    return sorted(out, key=lambda a: (-a["xp"], -a["quests_done"]))


def _bosses(conn: sqlite3.Connection, user_id: int, start: str, end: str) -> list[dict]:
    """The bosses that fell, on the day they paid. One that got away isn't told."""
    return [dict(r) for r in conn.execute(
        """SELECT b.id, b.title, b.area_id, b.steps, b.difficulty, l.xp, l.day
           FROM xp_ledger l JOIN bosses b ON b.id = l.source_key
           WHERE l.user_id = ? AND l.source = 'boss' AND l.day BETWEEN ? AND ? ORDER BY l.id""", (user_id, start, end))]


def _trackers(conn: sqlite3.Connection, user_id: int, week: str, start: str, end: str) -> list[dict]:
    """The trackers logged or met that week. met is what the ledger paid: an "at most" week is judged once it's over."""
    met = {r["source_key"].rsplit(":", 1)[0]: r["xp"] for r in conn.execute(
        "SELECT source_key, xp FROM xp_ledger WHERE user_id = ? AND source = 'tracker_week' AND source_key LIKE '%:' || ?",
        (user_id, week))}
    closed = {r["day"] for r in conn.execute(
        "SELECT day FROM days WHERE user_id = ? AND closed_by = 'user' AND day BETWEEN ? AND ?", (user_id, start, end))}
    out = []
    for t in conn.execute("SELECT * FROM trackers WHERE user_id = ? ORDER BY position, name", (user_id,)):
        totals = {r["day"]: r["t"] for r in conn.execute(
            "SELECT day, SUM(amount) AS t FROM tracker_logs WHERE tracker_id = ? AND day BETWEEN ? AND ? GROUP BY day",
            (t["id"], start, end))}
        if t["id"] not in met and (t["archived_at"] is not None or not any(totals.values())):
            continue
        since = max(start, t["created_at"][:10])
        hits = sum(game_rules.tracker_day_hit(t["direction"], t["target"], totals.get(day, 0), day in closed)
                   for day in closed | set(totals) if t["direction"] == "at_least" or day >= since)
        out.append({k: t[k] for k in ("id", "name", "unit", "direction", "period", "target", "week_days")}
                   | {"total": max(sum(totals.values()), 0), "hits": hits, "met": t["id"] in met, "xp": met.get(t["id"], 0)})
    return out


def recap(conn: sqlite3.Connection, user_id: int, today: str, week: str | None = None) -> dict:
    """The week that holds `today`, or `week` (2026-W52). Levels are as they stood when it ended."""
    game._check_day(today)
    week = week or game_rules.iso_week(today)
    monday, sunday = bounds(week)
    if monday.isoformat() > today:
        raise game.GameError(f"{week} hasn't begun yet")
    game.settle(conn, user_id, today)
    prof = game.profile(conn, user_id)
    settings = prof["settings"]
    start, end = monday.isoformat(), sunday.isoformat()

    days = _days(conn, user_id, monday)
    bosses = _bosses(conn, user_id, start, end)
    earned = {r["hero_class"]: r for r in conn.execute(
        """SELECT hero_class, SUM(CASE WHEN day < :start THEN xp ELSE 0 END) AS before,
                  SUM(CASE WHEN day >= :start THEN xp ELSE 0 END) AS xp
           FROM xp_ledger WHERE user_id = :user AND day <= :end GROUP BY hero_class""",
        {"user": user_id, "start": start, "end": end})}
    classes = []
    for name in game_rules.HERO_CLASSES:
        before, xp = (earned[name]["before"], earned[name]["xp"]) if name in earned else (0, 0)
        classes.append({"class": name, "xp": xp, **_levels(before, before + xp)})
    hero = next((c for c in classes if c["class"] == settings["hero_class"]), classes[0])

    # An open today isn't a miss yet.
    judged = [d for d in days if d["planned"] and (d["cleared"] or d["closed"] or d["day"] < today)]
    count, judged_cleared = prof["daily_quest_count"], sum(d["cleared"] for d in judged)
    streak = game._streak(conn, user_id, settings, min(today, end))
    props = game_rules.props(hero["level"], hero["class"])
    return {
        "week": week, "start": start, "end": end, "today": today,
        "days": days, "cleared_days": sum(d["cleared"] for d in days), "planned_days": sum(d["planned"] > 0 for d in days),
        "quests_done": sum(d["done"] for d in days), "quests_planned": sum(d["planned"] for d in days),
        "xp": sum(r["xp"] for r in earned.values()),
        "hero": hero, "classes": [c for c in classes if c["xp"]], "areas": _areas(conn, user_id, start, end),
        "bosses": bosses, "trackers": _trackers(conn, user_id, week, start, end),
        "encounters_done": conn.execute(
            "SELECT COUNT(*) FROM xp_ledger WHERE user_id = ? AND source = 'encounter' AND day BETWEEN ? AND ?",
            (user_id, start, end)).fetchone()[0],
        "new_props": props[len(game_rules.props(hero["level_before"], hero["class"])):],
        "streak": streak,
        "suggestion": {"now": count, "daily_quest_count": game_rules.quest_count_after(count, judged_cleared, len(judged)),
                       "cleared": judged_cleared, "planned": len(judged)},
        "knight": {"class": hero["class"], "chapter": game_rules.chapter(hero["level"], hero["class"]), "props": props,
                   "fire": game_rules.fire_size(hero["level"], streak["streak"], streak["best"], False)},
    }
