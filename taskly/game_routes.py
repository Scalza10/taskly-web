"""The quest layer's endpoints for the page: GET /api/game, the day's quests, tracker logs, encounters and settings.

PUT and DELETE /api/game/days/{day}/quests/{task_id}, POST /api/trackers/{id}/logs and
PATCH /api/encounters/{id} are queued by the page while offline and replayed later, so a change that can't be applied answers 404, 409 or 422, never a 5xx."""

from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, HTTPException, Response
from pydantic import BaseModel, Field, StrictInt, field_validator

from . import game
from .auth import CurrentUser
from .deps import Conn
from .routes import DueDate, DueZone, task_for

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


class SettingsPatch(BaseModel):
    time_zone: DueZone | None = None
    daily_quest_count: Annotated[StrictInt, Field(ge=1, le=10)] | None = None
    settings: dict | None = None
    claim_reward: Annotated[str, Field(max_length=200)] | None = None
    # The page's day, for a claim: it's stamped on the reward and the game is settled up to it. Without
    # it the server's (the user's zone, else UTC, a day ahead in the evening west of UTC) is used.
    today: DueDate | None = None


@router.get("/api/game")
def get_game(user: CurrentUser, conn: Conn, today: DueDate | None = None) -> dict:
    try:
        return game.state(conn, user["id"], game.today_for(conn, user["id"], today))
    except (game.GameError, game.NotFound, game.Conflict) as error:
        raise _refuse(error) from None


@router.put("/api/game/days/{day}/quests/{task_id}")
def add_quest(day: DueDate, task_id: UUID, user: CurrentUser, conn: Conn) -> dict:
    """The task becomes one of the day's quests. The day is the page's, so one sent late lands where it was meant."""
    task = task_for(conn, task_id, user)
    try:
        return game.add_quest(conn, user["id"], day, task["id"])
    except (game.GameError, game.NotFound, game.Conflict) as error:
        raise _refuse(error) from None


@router.delete("/api/game/days/{day}/quests/{task_id}")
def remove_quest(day: DueDate, task_id: UUID, user: CurrentUser, conn: Conn) -> dict:
    try:
        return game.remove_quest(conn, user["id"], day, str(task_id))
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
        if body.claim_reward is not None:
            if settings and "rewards" in settings:
                raise game.GameError("claim a reward in its own request, not with new rewards")
            settings = {**(settings or {}), "rewards": game.rewards_after(conn, user["id"], None, body.claim_reward,
                                                                          body.today)}
        return game.update_profile(conn, user["id"], time_zone=body.time_zone,
                                   daily_quest_count=body.daily_quest_count, settings=settings)
    except (game.GameError, game.NotFound, game.Conflict) as error:
        raise _refuse(error) from None
