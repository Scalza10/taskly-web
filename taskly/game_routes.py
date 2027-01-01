"""The quest layer's endpoints for the page: GET /api/game, the day's quests, tracker logs, encounters and settings,
and, so that the game can be played without an agent, making and changing areas, trackers, bosses and encounters
and closing the day. Those go straight to the server (they need a connection) and the form shows a refusal.

PUT and DELETE /api/game/days/{day}/quests/{task_id}, POST /api/trackers/{id}/logs and
PATCH /api/encounters/{id} are queued by the page while offline and replayed later, so a change that can't be applied answers 404, 409 or 422, never a 5xx."""

import sqlite3
from typing import Annotated, Literal
from uuid import UUID, uuid4

from fastapi import APIRouter, HTTPException, Response
from pydantic import BaseModel, Field, StrictInt, field_validator

from . import game, lists, recap, tasks
from .auth import CurrentUser
from .deps import Conn
from .routes import Checklist, DueDate, DueZone, Title, require_role, stored_checklist, task_for

router = APIRouter()

AMOUNT_MAX = 100000


def _refuse(error: Exception) -> HTTPException:
    if isinstance(error, game.NotFound):
        return HTTPException(status_code=404, detail=str(error))
    if isinstance(error, game.Conflict):
        return HTTPException(status_code=409, detail=str(error))
    return HTTPException(status_code=422, detail=str(error))


class LogBody(BaseModel):
    id: UUID  # made by the page, so a replayed request is the same log
    amount: Annotated[StrictInt, Field(ge=-AMOUNT_MAX, le=AMOUNT_MAX)]
    day: DueDate

    @field_validator("amount")
    @classmethod
    def _not_zero(cls, amount: int) -> int:
        if amount == 0:
            raise ValueError("amount can't be 0")
        return amount


class EncounterPatch(BaseModel):
    state: Literal["taken", "done", "skipped"] | None = None
    feedback: StrictInt | None = None  # -1 or 1; null clears it; left out, it stays

    @field_validator("feedback")
    @classmethod
    def _thumb(cls, feedback: int | None) -> int | None:
        if feedback not in (None, -1, 1):
            raise ValueError("feedback must be -1, 1 or null")
        return feedback


class QuestBody(BaseModel):
    area_id: UUID | None = None  # left out: a quest there keeps its area; null: no area


class AreaBody(BaseModel):
    name: Annotated[str, Field(max_length=200)]  # the game checks the real bounds, and says so in words
    emoji: Annotated[str, Field(max_length=16)] | None = None
    tone: Annotated[str, Field(max_length=500)] | None = None


class AreaPatch(BaseModel):
    name: Annotated[str, Field(max_length=200)] | None = None
    emoji: Annotated[str, Field(max_length=16)] | None = None
    tone: Annotated[str, Field(max_length=500)] | None = None
    archived: bool | None = None


class TrackerFields(BaseModel):
    area_id: UUID | None = None  # in a PATCH, left out stays and null takes it away
    unit: Literal["count", "minutes", "reps", "pages", "yesno"] | None = None
    direction: Literal["at_least", "at_most"] | None = None
    target: StrictInt | None = None
    period: Literal["day", "week"] | None = None
    week_days: StrictInt | None = None

    def fields(self) -> dict:
        return {**self.model_dump(include={"unit", "direction", "target", "period", "week_days"}),
                "area": str(self.area_id) if self.area_id else None}


class TrackerBody(TrackerFields):
    name: Annotated[str, Field(max_length=200)]


class TrackerPatch(TrackerFields):
    name: Annotated[str, Field(max_length=200)] | None = None
    archived: bool | None = None


class BossBody(BaseModel):
    """An existing task (task_id; steps only if it has none yet), or a new one (title and list_id, with its steps)."""
    area_id: UUID
    today: DueDate
    task_id: UUID | None = None
    title: Title | None = None
    list_id: UUID | None = None
    steps: Checklist = []
    time_limit_hours: Annotated[StrictInt, Field(ge=1, le=8760)] | None = None
    difficulty: Literal["easy", "medium", "hard"] = "medium"


class RetakeBossBody(BaseModel):
    time_limit_hours: Annotated[StrictInt, Field(ge=1, le=8760)] | None = None


class BossTimerBody(BaseModel):
    time_limit_hours: Annotated[StrictInt, Field(ge=1, le=8760)] | None


class BossDifficultyBody(BaseModel):
    difficulty: Literal["easy", "medium", "hard"]


class EncounterBody(BaseModel):
    title: Annotated[str, Field(max_length=200)]
    day: DueDate
    url: Annotated[str, Field(max_length=2000)] = ""
    kind: Literal["advance", "explore"] = "explore"
    minutes: StrictInt = 20
    why: Annotated[str, Field(max_length=300)] | None = None
    area_id: UUID | None = None


class ResolutionBody(BaseModel):
    task_id: UUID
    outcome: Literal["carry", "reschedule", "drop"]
    date: DueDate | None = None


class AmountBody(BaseModel):
    tracker_id: UUID
    amount: Annotated[StrictInt, Field(ge=-AMOUNT_MAX, le=AMOUNT_MAX)]


class CloseBody(BaseModel):
    resolutions: Annotated[list[ResolutionBody], Field(max_length=100)] = []
    trackers: Annotated[list[AmountBody], Field(max_length=100)] = []
    summary: Annotated[str, Field(max_length=400)] | None = None


class RewardBody(BaseModel):
    level: Annotated[StrictInt, Field(ge=2, le=1000)]
    text: Annotated[str, Field(min_length=1, max_length=200)]
    area: Annotated[str, Field(max_length=100)] | None = None  # an area's id or name; null: a class's level
    # The class whose level unlocks it; null or left out: the one it had, else the current class.
    hero_class: game.HeroClass | None = None


class SettingsPatch(BaseModel):
    time_zone: DueZone | None = None
    daily_quest_count: Annotated[StrictInt, Field(ge=1, le=10)] | None = None
    settings: dict | None = None
    claim_reward: Annotated[str, Field(max_length=200)] | None = None
    # All the rewards, replacing the list; one with the same text, level and area (or class) as before keeps its claim.
    rewards: Annotated[list[RewardBody], Field(max_length=50)] | None = None
    # The page's day, for a claim: it's stamped on the reward and the game is settled up to it. Without
    # it the server's (the user's zone, else UTC, a day ahead in the evening west of UTC) is used.
    today: DueDate | None = None


@router.get("/api/game")
def get_game(user: CurrentUser, conn: Conn, today: DueDate | None = None) -> dict:
    # The Quest's own list, made on first use. Its id goes with the game, so a page whose /api/sync came
    # just before (without it) knows to ask again before a quest is added somewhere else.
    quest_list = lists.quest_list(conn, user["id"])
    try:
        day = game.today_for(conn, user["id"], today)
        return {**game.state(conn, user["id"], day), "quest_list": quest_list, "recap_weeks": recap.weeks(conn, user["id"], day)}
    except (game.GameError, game.NotFound, game.Conflict) as error:
        raise _refuse(error) from None


@router.get("/api/game/recap")
def get_recap(user: CurrentUser, conn: Conn, week: str | None = None, today: DueDate | None = None) -> dict:
    """The week in review: `week` (2026-W52), else the one `today` is in."""
    try:
        return recap.recap(conn, user["id"], game.today_for(conn, user["id"], today), week)
    except (game.GameError, game.NotFound, game.Conflict) as error:
        raise _refuse(error) from None


@router.put("/api/game/days/{day}/quests/{task_id}")
def add_quest(day: DueDate, task_id: UUID, user: CurrentUser, conn: Conn, body: QuestBody | None = None) -> dict:
    """The task becomes one of the day's quests. The day is the page's, so one sent late lands where it was meant."""
    task = task_for(conn, task_id, user)
    area = game.KEEP
    if body is not None and "area_id" in body.model_fields_set:
        area = str(body.area_id) if body.area_id else None
    try:
        return game.add_quest(conn, user["id"], day, task["id"], area)
    except (game.GameError, game.NotFound, game.Conflict) as error:
        raise _refuse(error) from None


@router.delete("/api/game/days/{day}/quests/{task_id}")
def remove_quest(day: DueDate, task_id: UUID, user: CurrentUser, conn: Conn) -> dict:
    try:
        return game.remove_quest(conn, user["id"], day, str(task_id))
    except (game.GameError, game.NotFound, game.Conflict) as error:
        raise _refuse(error) from None


@router.post("/api/game/days/{day}/close")
def close_day(day: DueDate, body: CloseBody, user: CurrentUser, conn: Conn) -> dict:
    """Every quest still open needs a resolution. Only a rescheduled one needs its task, whose due date moves."""
    for r in body.resolutions:
        if r.outcome == "reschedule":
            task_for(conn, r.task_id, user)
    try:
        game.today_for(conn, user["id"], day)  # a wrong clock mustn't close days that haven't come
        return game.close_and_move(conn, user["id"], day, [r.model_dump(mode="json") for r in body.resolutions], body.summary,
                                   [t.model_dump(mode="json") for t in body.trackers if t.amount])
    except (game.GameError, game.NotFound, game.Conflict) as error:
        raise _refuse(error) from None


@router.post("/api/areas", status_code=201)
def create_area(body: AreaBody, user: CurrentUser, conn: Conn) -> dict:
    try:
        return game.add_area(conn, user["id"], body.name, emoji=body.emoji, tone=body.tone)
    except (game.GameError, game.NotFound, game.Conflict) as error:
        raise _refuse(error) from None


@router.patch("/api/areas/{area_id}")
def change_area(area_id: UUID, body: AreaPatch, user: CurrentUser, conn: Conn) -> dict:
    try:
        return game.change_area(conn, user["id"], str(area_id), name=body.name, emoji=body.emoji, tone=body.tone,
                                archived=body.archived)
    except (game.GameError, game.NotFound, game.Conflict) as error:
        raise _refuse(error) from None


@router.post("/api/trackers", status_code=201)
def create_tracker(body: TrackerBody, user: CurrentUser, conn: Conn) -> dict:
    try:
        return game.add_tracker(conn, user["id"], body.name, **body.fields())
    except (game.GameError, game.NotFound, game.Conflict) as error:
        raise _refuse(error) from None


@router.patch("/api/trackers/{tracker_id}")
def change_tracker(tracker_id: UUID, body: TrackerPatch, user: CurrentUser, conn: Conn) -> dict:
    try:
        game.find_tracker(conn, user["id"], str(tracker_id))  # set_tracker would make one it doesn't find
        return game.set_tracker(conn, user["id"], str(tracker_id), new_name=body.name, archived=body.archived,
                                no_area="area_id" in body.model_fields_set and body.area_id is None, **body.fields())
    except (game.GameError, game.NotFound, game.Conflict) as error:
        raise _refuse(error) from None


@router.post("/api/bosses", status_code=201)
def start_boss(body: BossBody, user: CurrentUser, conn: Conn) -> dict:
    """A refusal leaves nothing behind: no new task, and no steps on one that was there."""
    steps = stored_checklist(body.steps)
    task, new_steps, made = None, None, None
    if body.task_id:
        task = task_for(conn, body.task_id, user)
        new_steps = steps if steps and not task["checklist"] else None
    elif body.title and body.list_id:
        require_role(conn, str(body.list_id), user)
    else:
        raise HTTPException(status_code=422, detail="A boss needs a task, or a title and a list for a new one")
    try:
        game.find_area(conn, user["id"], str(body.area_id))
        today = game.today_for(conn, user["id"], body.today)
        if task is None:
            try:
                task, _ = tasks.create_task(conn, str(uuid4()), str(body.list_id), body.title, user["id"], checklist=steps)
            except sqlite3.IntegrityError:  # the list was deleted since the role check
                raise HTTPException(status_code=404, detail="No such list") from None
            made = task["id"]
        boss = game.start_boss(conn, user["id"], {**task, "checklist": new_steps or task["checklist"]}, str(body.area_id), today,
                               time_limit_hours=body.time_limit_hours, difficulty=body.difficulty)
    except (game.GameError, game.NotFound, game.Conflict) as error:
        if made:
            tasks.delete_task(conn, made)
        raise _refuse(error) from None
    if new_steps is not None:
        tasks.update_task(conn, task["id"], user["id"], checklist=new_steps)
        boss = {**boss, "hp": len(new_steps), "max_hp": len(new_steps)}
    return boss


@router.delete("/api/bosses/{task_id}")
def retire_boss(task_id: UUID, user: CurrentUser, conn: Conn) -> dict:
    """The boss steps down; its task stays."""
    try:
        return game.retire_boss(conn, user["id"], str(task_id))
    except (game.GameError, game.NotFound, game.Conflict) as error:
        raise _refuse(error) from None


@router.post("/api/bosses/{task_id}/retake")
def retake_boss(task_id: UUID, body: RetakeBossBody, user: CurrentUser, conn: Conn) -> dict:
    """Reopens a completed task if needed and restarts its overdue boss."""
    try:
        return game.retake_boss(conn, user["id"], str(task_id), body.time_limit_hours)
    except (game.GameError, game.NotFound, game.Conflict) as error:
        raise _refuse(error) from None


@router.patch("/api/bosses/{task_id}/timer")
def change_boss_timer(task_id: UUID, body: BossTimerBody, user: CurrentUser, conn: Conn) -> dict:
    """Set the active boss's remaining time from now; null removes the timer."""
    try:
        return game.modify_boss_timer(conn, user["id"], str(task_id), body.time_limit_hours)
    except (game.GameError, game.NotFound, game.Conflict) as error:
        raise _refuse(error) from None


@router.patch("/api/bosses/{task_id}/difficulty")
def change_boss_difficulty(task_id: UUID, body: BossDifficultyBody, user: CurrentUser, conn: Conn) -> dict:
    try:
        return game.modify_boss_difficulty(conn, user["id"], str(task_id), body.difficulty)
    except (game.GameError, game.NotFound, game.Conflict) as error:
        raise _refuse(error) from None


@router.post("/api/encounters", status_code=201)
def create_encounter(body: EncounterBody, user: CurrentUser, conn: Conn) -> dict:
    """The user's own side quest, under the same daily limit as the ones an agent offers."""
    item = {**body.model_dump(mode="json", exclude={"day"}), "url": body.url.strip()}
    try:
        day = game.today_for(conn, user["id"], body.day)
        return game.offer_encounters(conn, user["id"], day, [item], link_needed=False)[0]
    except (game.GameError, game.NotFound, game.Conflict) as error:
        raise _refuse(error) from None


@router.post("/api/trackers/{tracker_id}/logs", status_code=201)
def log_tracker(tracker_id: UUID, body: LogBody, response: Response, user: CurrentUser, conn: Conn) -> dict:
    try:
        result = game.log_tracker(conn, user["id"], str(tracker_id), body.amount, body.day, str(body.id))
    except (game.GameError, game.NotFound, game.Conflict) as error:
        raise _refuse(error) from None
    response.status_code = 201 if result["created"] else 200
    return result


@router.patch("/api/encounters/{encounter_id}")
def patch_encounter(encounter_id: UUID, body: EncounterPatch, user: CurrentUser, conn: Conn) -> dict:
    feedback = body.feedback if "feedback" in body.model_fields_set else game.KEEP
    try:
        return game.update_encounter(conn, user["id"], str(encounter_id), body.state, feedback)
    except (game.GameError, game.NotFound, game.Conflict) as error:
        raise _refuse(error) from None


@router.patch("/api/game/settings")
def patch_settings(body: SettingsPatch, user: CurrentUser, conn: Conn) -> dict:
    try:
        settings = body.settings
        if body.claim_reward is not None or body.rewards is not None:
            if settings and "rewards" in settings:
                raise game.GameError("claim a reward in its own request, not with new rewards")
            listed = None if body.rewards is None else [r.model_dump() for r in body.rewards]
            settings = {**(settings or {}), "rewards": game.rewards_after(
                conn, user["id"], listed, body.claim_reward, body.today, (settings or {}).get("hero_class"))}
        return game.update_profile(conn, user["id"], time_zone=body.time_zone,
                                   daily_quest_count=body.daily_quest_count, settings=settings)
    except (game.GameError, game.NotFound, game.Conflict) as error:
        raise _refuse(error) from None
