"""/mcp: Taskly's tools for an AI agent (Claude, Gemini), as the user who connected it.

The MCP Python SDK speaks the protocol (Streamable HTTP, stateless, JSON answers). Its own auth
isn't used: Guard checks the bearer token from oauth_routes and puts the user in a context variable,
and every tool works with the same queries and the same rights as the page. Tool errors come back
as tool results (isError), never as HTTP errors.

Agents keep a copy of these tool names and arguments: add optional arguments, don't rename or drop.

The SDK hands a tool its defaults for arguments left out and can't tell them from an explicit null,
and some clients send null for every optional argument. So for agents a missing or null argument
leaves a field alone and "" clears it (update_task's notes and due_date), unlike the API, where a
PATCH's null removes. Rules on arguments belong in their types: a pydantic ValidationError raised
in a tool's body reaches the agent as "Error executing tool", without its text."""

import contextvars
import sqlite3
from contextlib import asynccontextmanager, closing
from typing import Annotated, Literal
from uuid import UUID, uuid4

import anyio
from mcp.server import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.server.transport_security import TransportSecuritySettings
from mcp.types import ToolAnnotations
from pydantic import AfterValidator, BaseModel, Field, StrictInt, StringConstraints, WithJsonSchema
from starlette.datastructures import MutableHeaders
from starlette.requests import Request
from starlette.responses import JSONResponse

from . import auth, db, game, lists, mcp_app, oauth, oauth_routes, recap, skill_library, snapshot, tasks
from .routes import (CHECKLIST_MAX, DueDate, DueRepeat, DueTime, DueZone, ItemText, ListName, Notes, Repeat, Title,
                     calendar_day, due_problem)
from .settings import Settings

INSTRUCTIONS = """Taskly holds the user's to-do lists, some shared with other people.
Call list_lists first to see the lists. Task ids come from list_tasks.
To close (finish, tick off) a task, call complete_task; done=false opens it again.
A task's status is new, progress (in progress, being worked on) or done; set_task_status moves it.
A task can have notes (plain text: links, details) and a due date (YYYY-MM-DD), optionally with a
time (HH:MM, 24-hour) in the IANA time zone it is in, like America/New_York: the user's own, so ask
them if you don't know it. add_tasks sets them on new tasks (its tasks argument).
update_task changes a task's title, notes, due date, repeat, star or checklist; leave out what stays, "" removes one.
A starred task (starred=true; the user's flag for what matters most, shared with the list) sorts
above all other open tasks.
A task with a due date can repeat: repeat is an iCalendar RRULE, like FREQ=WEEKLY;BYDAY=MO (every Monday),
FREQ=WEEKLY;INTERVAL=2;BYDAY=MO,TH or FREQ=MONTHLY;BYMONTHDAY=1; FROM=DONE counts from the day it's
finished instead of the schedule (FREQ=DAILY;INTERVAL=3;FROM=DONE: 3 days after it's done). Finishing a
repeating task adds the next one on its next day (complete_task and set_task_status answer with it as
next; give them today, the user's date, as days are counted from it), and the repeat moves to it.
repeat="" stops it; deleting the task ends the series.
A task can have a checklist: steps ticked off one by one, like the chapters of "Study for the test"
(add_tasks' checklist sets them, update_task's replaces them, keeping ticks of steps with the same text).
check_item ticks or unticks one; that moves the task as the page does: the first tick on a new task
starts it (progress), the last one finishes it (done), and unticking a finished task's complete
checklist opens it again. Editing the steps never changes the status.
delete_task removes one for everyone on its list, for good; clear_done removes a list's finished
tasks, delete_list a whole list, also for everyone and for good. Only a list's owner renames
(rename_list) or deletes it. Each user has a list named Quests (kind "quests"), where new quests go;
it can't be renamed or deleted.
Lists can be named by id or by name.
Taskly is also a game, the Quest: each day the user plans quests, which are ordinary tasks, and closes
the day in the evening. The daily loop: in the morning call get_game, then plan_day to choose the day's
quests (add by task_id, or by title to make the task: in the Quests list unless list names another, due
on the day planned; area names the area it counts for);
in the evening call close_day, naming what happened to each quest left open: carry (to tomorrow),
reschedule (to a date, which moves the task's due date) or drop. Finish quests with complete_task as
usual. XP comes only from closures: a cleared day, a defeated boss, a tracker's weekly target met, an
encounter done. A finished quest or an ordinary task earns none; bonus quests give no XP.
On Sundays, or when asked about the week, get_recap tells and shows it. Always pass today, the user's date, to these tools. An area has at most
one active boss, whose checklist is its HP and whose difficulty scales XP (easy 0.5x, medium 1x, hard 1.5x, rounded up). Encounters are small offers for the day and carry a link.
Change the game's settings only after the user approves. Store only quest titles, links and game data
here; never copy text from the user's private notes.
Taskly has skills, instructions for running the Quest and for getting unstuck: read_skill reads one. Before a
morning brief, planning or closing a day, or when the user is stuck on or avoiding something, read the one
that fits, unless you have already loaded it as a skill."""

GAME_TODAY_HELP = ("The user's date today, YYYY-MM-DD. Leave it out for today in the game's time zone (set with "
                   "update_game_settings), else UTC's.")

REPEAT_HELP = ("How it repeats from its due date, an iCalendar RRULE: FREQ=DAILY, WEEKLY, MONTHLY or YEARLY, with "
               "INTERVAL, BYDAY (weekly: MO,TH), BYMONTHDAY (monthly, yearly) and BYMONTH (yearly); parts left out "
               "are the due date's. FROM=DONE counts from the day it's finished instead. Needs a due date.")

TODAY_HELP = ("The user's date today, YYYY-MM-DD: when this finishes a repeating task, the next one's day is "
              "counted from it. Leave out for the day in the task's time zone, else UTC's.")

DUE_ZONE_HINT = ('due_zone is the IANA time zone the time is in, like "America/New_York": the user\'s own, so ask '
                 "them if you don't know it. Or leave out the time and zone for the day alone.")

CHECKLIST_HELP = ("The steps of its checklist, in order, one text each (at most 50); ticked off one by one with "
                  "check_item.")

# A due date, or "" for none (update_task): checked like the API's DueDate when it isn't empty.
DueDateOrEmpty = Annotated[str, StringConstraints(pattern=r"^([0-9]{4}-[0-9]{2}-[0-9]{2})?$"),
                           AfterValidator(lambda text: calendar_day(text) if text else text)]


class NewTask(DueRepeat):
    """A task to add, with more than a title."""
    title: Annotated[Title, Field(description="The task's title.")]
    notes: Annotated[Notes | None, Field(description="Notes: plain text, links, details.")] = None
    due_date: Annotated[DueDate | None, Field(description="The day it's due, YYYY-MM-DD.")] = None
    due_time: Annotated[DueTime | None, Field(description="A time that day, HH:MM (24-hour); needs due_zone.")] = None
    due_zone: Annotated[DueZone | None, Field(
        description='The IANA time zone of due_time, like "America/New_York" (the user\'s).')] = None
    repeat: Annotated[Repeat | None, Field(description=REPEAT_HELP)] = None
    starred: Annotated[bool | None, Field(description="true stars it: it sorts above the other open tasks.")] = None
    checklist: Annotated[list[ItemText] | None, Field(max_length=CHECKLIST_MAX, description=CHECKLIST_HELP)] = None


# Spelled out in the tool's schema rather than as a $ref, which some clients don't follow.
NewTaskItem = Annotated[NewTask, WithJsonSchema(NewTask.model_json_schema())]

class QuestItem(BaseModel):
    """A quest to add to a day: an existing task by task_id, or a new one by title and list."""
    task_id: Annotated[str | None, Field(description="An existing task's id, from list_tasks.")] = None
    title: Annotated[Title | None, Field(description="The title of a new task to make, due on the day planned.")] = None
    area: Annotated[str | None, Field(description="The area's name or id the quest counts for. Leave out for none.")] = None
    list: Annotated[str | None, Field(description="With title: the name or id of the list for the new task. Leave out for the Quests list.")] = None


class Resolution(BaseModel):
    """What happens to a quest left open when a day closes."""
    task_id: Annotated[str, Field(description="The quest's task id.")]
    outcome: Annotated[Literal["carry", "reschedule", "drop"], Field(
        description="carry (to the next day), reschedule (to date, which becomes its due date) or drop.")]
    date: Annotated[DueDate | None, Field(description="With reschedule: the new day, YYYY-MM-DD.")] = None


class TrackerAmount(BaseModel):
    """An amount to add to a tracker for the day being closed."""
    tracker: Annotated[str, Field(description="The tracker's name or id.")]
    amount: Annotated[int, Field(description="How much to add, in the tracker's unit.")]


class EncounterItem(BaseModel):
    """A small offer for the day: a web link to read, watch or try."""
    title: Annotated[str, Field(min_length=1, max_length=200, description="What it is, in a few words.")]
    url: Annotated[str, Field(pattern=r"^https?://\S+$", max_length=2000, description="A web link, http or https.")]
    kind: Annotated[Literal["advance", "explore"], Field(
        description="advance (moves an area forward) or explore (something new).")]
    area: Annotated[str | None, Field(description="The area's name or id it belongs to. Leave out for none.")] = None
    minutes: Annotated[int, Field(ge=1, le=30, description="About how long it takes, 1 to 30.")] = 20
    why: Annotated[str | None, Field(max_length=300, description="One line on why it is offered.")] = None


# Spelled out in the tool's schema rather than as a $ref, which some clients don't follow.
EncounterItemSchema = Annotated[EncounterItem, WithJsonSchema(EncounterItem.model_json_schema())]
QuestItemSchema = Annotated[QuestItem, WithJsonSchema(QuestItem.model_json_schema())]
ResolutionSchema = Annotated[Resolution, WithJsonSchema(Resolution.model_json_schema())]
TrackerAmountSchema = Annotated[TrackerAmount, WithJsonSchema(TrackerAmount.model_json_schema())]


class QuietHours(BaseModel):
    """The hours the game stays quiet."""
    start: Annotated[DueTime, Field(description="HH:MM, 24-hour, when quiet starts.")]
    end: Annotated[DueTime, Field(description="HH:MM, 24-hour, when quiet ends.")]


class Season(BaseModel):
    """A named stretch with a theme."""
    name: Annotated[str, Field(max_length=60, description="The season's name.")]
    theme: Annotated[str, Field(max_length=200, description="Its theme, in a line.")]


class RewardItem(BaseModel):
    """A real-life treat the user set for reaching a level."""
    level: Annotated[int, Field(ge=2, description="The level (the class's, or the area's) that unlocks it.")]
    area: Annotated[str | None, Field(description="The area's name; leave out for a class's level.")] = None
    hero_class: Annotated[game.HeroClass | None, Field(description=(
        "The class whose level unlocks it. Leave out to keep the class it had; a new one gets the current "
        "class's. Not with an area."))] = None
    text: Annotated[str, Field(min_length=1, max_length=200, description="The treat, in a few words.")]


QuietHoursSchema = Annotated[QuietHours, WithJsonSchema(QuietHours.model_json_schema())]
SeasonSchema = Annotated[Season, WithJsonSchema(Season.model_json_schema())]
RewardItemSchema = Annotated[RewardItem, WithJsonSchema(RewardItem.model_json_schema())]


def _game_call(fn, *args, **kwargs):
    """fn's answer; the game's refusals become ToolErrors."""
    try:
        return fn(*args, **kwargs)
    except (game.GameError, game.NotFound, game.Conflict) as error:
        raise ToolError(str(error)) from None


_user: contextvars.ContextVar[dict] = contextvars.ContextVar("taskly_mcp_user")

READ = ToolAnnotations(readOnlyHint=True, openWorldHint=False)
WRITE = ToolAnnotations(readOnlyHint=False, destructiveHint=False, openWorldHint=False)
# Deletes for everyone, for good: clients ask the user first.
DESTRUCTIVE = ToolAnnotations(readOnlyHint=False, destructiveHint=True, idempotentHint=False, openWorldHint=False)


def _my_lists(conn: sqlite3.Connection, user_id: int) -> list[sqlite3.Row]:
    return conn.execute(
        """SELECT l.id, l.name FROM lists l JOIN list_members m ON m.list_id = l.id
           WHERE m.user_id = ? ORDER BY l.name COLLATE NOCASE, l.id""",
        (user_id,),
    ).fetchall()


def find_list(conn: sqlite3.Connection, user_id: int, ref: str) -> str:
    """The id of the user's list named by ref: its id, or its name (any case)."""
    ref = ref.strip()
    mine = _my_lists(conn, user_id)
    for row in mine:
        if row["id"] == ref.lower():
            return row["id"]
    named = [row for row in mine if row["name"].casefold() == ref.casefold()]
    if len(named) == 1:
        return named[0]["id"]
    if named:
        ids = ", ".join(row["id"] for row in named)
        raise ToolError(f'{len(named)} lists are called "{ref}". Name one by its id: {ids}')
    if not mine:
        raise ToolError("You have no lists yet. create_list makes one.")
    names = ", ".join(f'"{row["name"]}"' for row in mine)
    raise ToolError(f'You have no list called "{ref}". Your lists: {names}')


def _owned_list(conn: sqlite3.Connection, user_id: int, ref: str) -> str:
    """The id of the user's list named by ref, if they own it; else a ToolError."""
    list_id = find_list(conn, user_id, ref)
    if lists.role(conn, list_id, user_id) != "owner":
        owner = snapshot.list_view(conn, list_id, user_id)["owner"]
        raise ToolError("Only the list's owner can do that" + (f" (it's {owner}'s)." if owner else "."))
    return list_id


def _task(task: dict) -> dict:
    """A task as the agent sees it: list_id is implied by where it is."""
    return {key: task[key] for key in ("id", "title", "notes", "status", "done", "due_date", "due_time", "due_zone",
                                       "repeat", "starred", "checklist", "created_by", "done_by", "created_at")}


def _items(texts: list[str], old: list[dict] = ()) -> list[dict]:
    """Checklist items for an agent's texts. A text that an old item has (any case) keeps that item's
    id and tick, so rewriting the list doesn't untick what's done; the others are new and unticked."""
    unused = list(old)
    items = []
    for text in texts:
        same = next((item for item in unused if item["text"].casefold() == text.casefold()), None)
        if same is not None:
            unused.remove(same)
            items.append({**same, "text": text})
        else:
            items.append({"id": str(uuid4()), "text": text, "done": False})
    return items


def _add(conn: sqlite3.Connection, list_id: str, user_id: int, title: str, notes: str | None = None,
         due_date: str | None = None, due_time: str | None = None, due_zone: str | None = None,
         repeat: str | None = None, starred: bool | None = None, checklist: list[str] | None = None) -> dict:
    """A new task (out here: add_tasks' argument "tasks" hides the module)."""
    task, _ = tasks.create_task(conn, str(uuid4()), list_id, title, user_id, due_date, due_time, due_zone, notes, repeat,
                                bool(starred), _items(checklist or []))
    return task


def _status_change(conn: sqlite3.Connection, task_id: str, user_id: int, today: str | None, **change) -> dict:
    """The task after a change of status (or a tick, which can make one), with next: the task it made,
    if that finished a repeating one (counted from today, the user's date, if the agent gave it)."""
    next_id = str(uuid4())
    try:
        task = tasks.update_task(conn, task_id, user_id, next_id=next_id, finished_on=today, **change)
    except tasks.NoItem:  # removed since check_item found it
        raise ToolError("That checklist item is gone. See the task's checklist in list_tasks.") from None
    if task is None:  # deleted since _my_task
        raise ToolError("No such task. Task ids come from list_tasks.")
    made = tasks.get_task(conn, next_id)
    return {**_task(task), "next": _task(made)} if made else _task(task)


def _my_task(conn: sqlite3.Connection, user_id: int, task_id: str) -> dict:
    """The task, if it is in one of the user's lists; else a ToolError, the same for both cases."""
    try:
        task = tasks.get_task(conn, str(UUID(task_id)))
    except ValueError:
        task = None
    if task is None or lists.role(conn, task["list_id"], user_id) is None:
        raise ToolError("No such task. Task ids come from list_tasks.")
    return task


def build(settings: Settings) -> MCPServer:
    """The server and its tools, on settings' database."""
    server = MCPServer("Taskly", instructions=INSTRUCTIONS, extensions=[skill_library.SkillsExtension()])

    def connection():
        return closing(db.connect(settings.db_path))

    @server.tool(annotations=READ, description=(
        "Read one of Taskly's skills: instructions to follow for a kind of request. Read it before answering one it "
        "fits. The skills:\n" + skill_library.catalog()))
    def read_skill(
        name: Annotated[str, Field(description="The skill's name.")],
        file: Annotated[str | None, Field(description=(
            "Another file of the skill, by the path its instructions give. Leave out for the instructions."))] = None,
    ) -> dict:
        try:
            return {"name": name, "file": file or skill_library.MAIN, "text": skill_library.read(name, file)}
        except ValueError as error:
            raise ToolError(str(error)) from None

    @server.tool(annotations=READ)
    def list_lists() -> dict:
        """The user's lists: id, name, owner, the user's role, members, and how many tasks are open
        (not done, in progress included), in progress, and done."""
        user = _user.get()
        with connection() as conn:
            found = []
            for row in _my_lists(conn, user["id"]):
                open_, in_progress, done = conn.execute(
                    """SELECT COUNT(*) FILTER (WHERE status != 'done'), COUNT(*) FILTER (WHERE status = 'progress'),
                              COUNT(*) FILTER (WHERE status = 'done') FROM tasks WHERE list_id = ?""",
                    (row["id"],),
                ).fetchone()
                found.append({**snapshot.list_view(conn, row["id"], user["id"]),
                              "open": open_, "in_progress": in_progress, "done": done})
        return {"lists": found}

    @server.tool(annotations=READ)
    def list_tasks(
        list: Annotated[str | None, Field(description="A list's name or id. Leave out for every list.")] = None,
        include_done: Annotated[bool, Field(description="Also return finished tasks.")] = False,
    ) -> dict:
        """The open tasks (new or in progress) of one list, or of every list: starred first, then
        soonest due first, then the ones without a due date, oldest first.
        include_done adds the finished ones after them."""
        user = _user.get()
        with connection() as conn:
            ids = [find_list(conn, user["id"], list)] if list is not None else [r["id"] for r in _my_lists(conn, user["id"])]
            found = []
            for list_id in ids:
                view = snapshot.list_view(conn, list_id, user["id"])
                rows = [_task(t) for t in tasks.list_tasks(conn, list_id) if include_done or not t["done"]]
                found.append({"id": view["id"], "name": view["name"], "tasks": rows})
        return {"lists": found}

    @server.tool(annotations=WRITE)
    def create_list(name: Annotated[ListName, Field(description="The new list's name.")]) -> dict:
        """Create a list owned by the user. Add tasks to it with add_tasks."""
        user = _user.get()
        with connection() as conn:
            list_id = lists.create_list(conn, name, user["id"])
            return snapshot.list_view(conn, list_id, user["id"])

    @server.tool(annotations=WRITE)
    def add_tasks(
        list: Annotated[str, Field(description="The list's name or id.")],
        titles: Annotated[list[Title] | None, Field(max_length=50, description="One title per task.")] = None,
        tasks: Annotated[list[NewTaskItem] | None, Field(max_length=50, description=(
            "Tasks with notes, a due date, a repeat, a star or a checklist, each {title, notes?, due_date?, due_time?, "
            "due_zone?, repeat?, starred?, checklist?}; added after the titles."))] = None,
    ) -> dict:
        """Add tasks to a list: titles for plain ones, tasks for ones with notes, a due date, a repeat, a
        star or a checklist, up to 50 in all. Returns the new tasks with their ids."""
        user = _user.get()
        items = [{"title": title} for title in titles or []] + [item.model_dump() for item in tasks or []]
        if not items:
            raise ToolError("Give titles, or tasks with notes or due dates.")
        if len(items) > 50:
            raise ToolError(f"At most 50 tasks at a time, not {len(items)}.")
        with connection() as conn:
            list_id = find_list(conn, user["id"], list)
            added = [_task(_add(conn, list_id, user["id"], **item)) for item in items]
            view = snapshot.list_view(conn, list_id, user["id"])
        return {"list": {"id": view["id"], "name": view["name"]}, "added": added}

    @server.tool(annotations=ToolAnnotations(readOnlyHint=False, destructiveHint=False, idempotentHint=True,
                                             openWorldHint=False))
    def complete_task(
        task_id: Annotated[str, Field(description="The task's id, from list_tasks.")],
        done: Annotated[bool, Field(description="false opens a finished task again.")] = True,
        today: Annotated[DueDate | None, Field(description=TODAY_HELP)] = None,
    ) -> dict:
        """Close (finish) a task, or open it again with done=false (a task in progress stays in progress).
        Finishing a repeating task adds the next one, answered as next."""
        user = _user.get()
        with connection() as conn:
            task = _my_task(conn, user["id"], task_id)
            return _status_change(conn, task["id"], user["id"], today, done=done)

    @server.tool(annotations=ToolAnnotations(readOnlyHint=False, destructiveHint=False, idempotentHint=True,
                                             openWorldHint=False))
    def set_task_status(
        task_id: Annotated[str, Field(description="The task's id, from list_tasks.")],
        status: Annotated[Literal["new", "progress", "done"], Field(
            description="new, progress (in progress, being worked on) or done; done is the same as complete_task.")],
        today: Annotated[DueDate | None, Field(description=TODAY_HELP)] = None,
    ) -> dict:
        """Move a task to new, in progress or done, as on the page's board. Done on a repeating task adds
        the next one, answered as next."""
        user = _user.get()
        with connection() as conn:
            task = _my_task(conn, user["id"], task_id)
            return _status_change(conn, task["id"], user["id"], today, status=status)

    @server.tool(annotations=ToolAnnotations(readOnlyHint=False, destructiveHint=False, idempotentHint=True,
                                             openWorldHint=False))
    def update_task(
        task_id: Annotated[str, Field(description="The task's id, from list_tasks.")],
        title: Annotated[Title | None, Field(description="The task's new title. Leave out to keep it.")] = None,
        notes: Annotated[Notes | None, Field(description=(
            'The task\'s notes (plain text: links, details), replacing what is there; "" removes them. '
            "Leave out to keep them."))] = None,
        due_date: Annotated[DueDateOrEmpty | None, Field(description=(
            'The day it\'s due, YYYY-MM-DD, replacing the due date and its time; "" removes it, and its repeat. '
            "A repeat set from the old date moves with it. Leave out to keep it."))] = None,
        due_time: Annotated[DueTime | None, Field(description="With due_date: a time that day, HH:MM (24-hour); needs due_zone.")] = None,
        due_zone: Annotated[DueZone | None, Field(
            description='With due_time: the IANA time zone it is in, like "America/New_York" (the user\'s).')] = None,
        repeat: Annotated[Repeat | None, Field(description=REPEAT_HELP + ' "" stops it. Leave out to keep it.')] = None,
        starred: Annotated[bool | None, Field(description=(
            "true stars it (it sorts above the other open tasks), false removes the star. Leave out to keep it."))] = None,
        checklist: Annotated[list[ItemText] | None, Field(max_length=CHECKLIST_MAX, description=(
            "The checklist's steps, in order, replacing them: a step with the same text as one there keeps its tick; "
            "[] removes the checklist. Leave out to keep it. To tick one, use check_item."))] = None,
    ) -> dict:
        """Change a task's title, notes, due date, repeat, star or checklist; what's left out stays. Its status
        stays as it is."""
        given = {"title": title, "notes": notes, "due_date": due_date, "due_time": due_time, "due_zone": due_zone,
                 "repeat": repeat, "starred": starred, "checklist": checklist}
        sent = {name for name, value in given.items() if value is not None}
        if not sent:
            raise ToolError("Nothing to change: give title, notes, due_date, repeat, starred or checklist.")
        problem = due_problem(sent, due_date or None, due_time, due_zone)
        if problem:
            raise ToolError(f"{problem}. {DUE_ZONE_HINT}")
        user = _user.get()
        with connection() as conn:
            task = _my_task(conn, user["id"], task_id)
            try:
                updated = tasks.update_task(conn, task["id"], user["id"], title=title,
                                            notes=tasks.KEEP if notes is None else notes,
                                            due_date=tasks.KEEP if due_date is None else due_date or None,
                                            due_time=due_time, due_zone=due_zone,
                                            repeat=tasks.KEEP if repeat is None else repeat, starred=starred,
                                            checklist=tasks.KEEP if checklist is None else _items(checklist, task["checklist"]))
            except tasks.NoDueDate:
                raise ToolError("A repeat needs a due date, the first day it's due: give due_date too.") from None
            if updated is None:  # deleted since _my_task
                raise ToolError("No such task. Task ids come from list_tasks.")
            return _task(updated)

    @server.tool(annotations=ToolAnnotations(readOnlyHint=False, destructiveHint=False, idempotentHint=True,
                                             openWorldHint=False))
    def check_item(
        task_id: Annotated[str, Field(description="The task's id, from list_tasks.")],
        item: Annotated[str, Field(description="The checklist step: its id, or its text (any case).")],
        done: Annotated[bool, Field(description="false unticks it.")] = True,
        today: Annotated[DueDate | None, Field(description=TODAY_HELP)] = None,
    ) -> dict:
        """Tick (or untick) one step of a task's checklist. The first tick on a new task starts it, the last
        one finishes it (a repeating task then adds the next one, answered as next), and unticking a finished
        task's complete checklist opens it again."""
        user = _user.get()
        with connection() as conn:
            task = _my_task(conn, user["id"], task_id)
            steps = task["checklist"]
            if not steps:
                raise ToolError("That task has no checklist. update_task's checklist gives it one.")
            ref = item.strip()
            found = [step for step in steps if step["id"] == ref.lower()] or \
                    [step for step in steps if step["text"].casefold() == ref.casefold()]
            if len(found) > 1:
                ids = ", ".join(step["id"] for step in found)
                raise ToolError(f'{len(found)} steps say "{ref}". Name one by its id: {ids}')
            if not found:
                texts = ", ".join(f'"{step["text"]}"' for step in steps)
                raise ToolError(f'The checklist has no step "{ref}". Its steps: {texts}')
            return _status_change(conn, task["id"], user["id"], today, check=(found[0]["id"], done))

    @server.tool(annotations=DESTRUCTIVE)
    def delete_task(task_id: Annotated[str, Field(description="The task's id, from list_tasks.")]) -> dict:
        """Delete a task for everyone on its list. There is no undo; to finish a task, use complete_task."""
        user = _user.get()
        with connection() as conn:
            task = _my_task(conn, user["id"], task_id)
            tasks.delete_task(conn, task["id"])
            return {"deleted": _task(task)}

    @server.tool(annotations=ToolAnnotations(readOnlyHint=False, destructiveHint=False, idempotentHint=True,
                                             openWorldHint=False))
    def rename_list(
        list: Annotated[str, Field(description="The list's name or id.")],
        name: Annotated[ListName, Field(description="The list's new name.")],
    ) -> dict:
        """Rename a list. Only its owner can."""
        user = _user.get()
        with connection() as conn:
            list_id = _owned_list(conn, user["id"], list)
            if lists.is_quest_list(conn, list_id):
                raise ToolError("The Quests list keeps its name.")
            if not lists.rename_list(conn, list_id, name):  # deleted since _owned_list
                raise ToolError("No such list.")
            return snapshot.list_view(conn, list_id, user["id"])

    @server.tool(annotations=DESTRUCTIVE)
    def clear_done(list: Annotated[str, Field(description="The list's name or id.")]) -> dict:
        """Delete a list's finished tasks, for everyone on the list, like the page's "Clear done". There
        is no undo. Returns the tasks deleted (none is fine)."""
        user = _user.get()
        with connection() as conn:
            list_id = find_list(conn, user["id"], list)
            deleted = tasks.delete_done(conn, list_id)
            view = snapshot.list_view(conn, list_id, user["id"])
        return {"list": {"id": view["id"], "name": view["name"]}, "deleted": [_task(task) for task in deleted]}

    @server.tool(annotations=DESTRUCTIVE)
    def delete_list(list: Annotated[str, Field(description="The list's name or id.")]) -> dict:
        """Delete a list and all its tasks, for everyone on it. Only its owner can. There is no undo:
        check with the user first."""
        user = _user.get()
        with connection() as conn:
            list_id = _owned_list(conn, user["id"], list)
            if lists.is_quest_list(conn, list_id):
                raise ToolError("The Quests list can't be deleted.")
            view = snapshot.list_view(conn, list_id, user["id"])
            count = conn.execute("SELECT COUNT(*) FROM tasks WHERE list_id = ?", (list_id,)).fetchone()[0]
            lists.delete_list(conn, list_id)
        return {"deleted": {"id": view["id"], "name": view["name"], "members": view["members"], "tasks": count}}

    @server.resource(mcp_app.KNIGHT_URI, name="knight", title="Your hero", mime_type=mcp_app.KNIGHT_MIME,
                     meta=mcp_app.KNIGHT_META)
    def knight_view() -> str:
        return mcp_app.knight_html(settings.static_dir)

    @server.tool(annotations=READ, meta=mcp_app.CARD_TOOL_META)
    def get_game(today: Annotated[DueDate | None, Field(description=GAME_TODAY_HELP)] = None) -> dict:
        """The user's Quest today: hero level and XP (the current class's; `classes` has every class's), the
        streak, today's quests and their verdict, areas, trackers, active bosses, encounters and rewards.
        Call it first, then plan_day.
        Apps that can show it draw a card beside this answer (plan_day's and close_day's too) with the hero
        (a knight, or the class they chose), the level, the verdict, the day's quests and the bosses: there
        don't list those again, say only what helps. Where no card shows, like a terminal, list them."""
        user = _user.get()
        with connection() as conn:
            lists.quest_list(conn, user["id"])  # the Quest's own list, made on first use
            return _game_call(lambda: game.state(conn, user["id"], game.today_for(conn, user["id"], today)))

    @server.tool(annotations=READ, meta=mcp_app.CARD_TOOL_META)
    def get_recap(
        week: Annotated[str | None, Field(description="An ISO week like 2026-W52. Leave out for the week of today.")] = None,
        today: Annotated[DueDate | None, Field(description=GAME_TODAY_HELP)] = None,
    ) -> dict:
        """The user's week in review, Monday to Sunday: each day's quests and whether it was cleared, XP by area,
        the bosses that fell, the trackers, the hero's level before and after, and a suggested daily_quest_count
        (now is today's; set it with update_game_settings only if the user says yes). For the Sunday check-in, or
        when they ask how their week went. Apps that can show it draw the week as a card beside this answer: there
        don't list it all again, say what stands out."""
        user = _user.get()
        with connection() as conn:
            return _game_call(lambda: recap.recap(conn, user["id"], game.today_for(conn, user["id"], today), week or None))

    @server.tool(annotations=WRITE, meta=mcp_app.CARD_TOOL_META)
    def plan_day(
        add: Annotated[list[QuestItemSchema] | None, Field(max_length=50, description=(
            "Quests to add, each {task_id} for an existing task or {title, list} for a new one, with area? "
            "(its name or id) for the area it counts for."))] = None,
        remove: Annotated[list[str] | None, Field(max_length=50, description=(
            "Task ids to take off the day. The task itself stays."))] = None,
        day: Annotated[DueDate | None, Field(description="The day to plan, YYYY-MM-DD. Leave out for today.")] = None,
        today: Annotated[DueDate | None, Field(description=GAME_TODAY_HELP)] = None,
    ) -> dict:
        """Choose the day's quests: add tasks (or make new ones) and remove some. A closed day can't change.
        The user also picks quests on the page: count the ones get_game shows before offering more.
        Returns the day with its quests; card is what the app's card draws besides them."""
        user = _user.get()
        with connection() as conn:
            def run():
                now = game.today_for(conn, user["id"], today)
                the_day = day or now
                if (add or remove) and game.day_of(conn, user["id"], the_day)["closed"]:
                    raise ToolError(f"{the_day} is closed; its quests can't change")
                items = []
                for item in add or []:
                    if item.task_id:
                        entry = {"task_id": _my_task(conn, user["id"], item.task_id)["id"]}
                    elif item.title:
                        where = find_list(conn, user["id"], item.list) if item.list else lists.quest_list(conn, user["id"])
                        entry = {"new": (where, item.title)}
                    else:
                        raise ToolError("Each quest to add needs a task_id or a title.")
                    if item.area:
                        entry["area_id"] = game.find_area(conn, user["id"], item.area)["id"]
                    items.append(entry)
                made = []  # created last, so a refusal above leaves nothing behind
                try:
                    for entry in items:
                        if "new" in entry:
                            list_id, title = entry.pop("new")
                            # Due on its day, so it shows on that day's calendar too (Google Calendar).
                            entry["task_id"] = _add(conn, list_id, user["id"], title, due_date=the_day)["id"]
                            made.append(entry["task_id"])
                    planned = game.plan(conn, user["id"], the_day, items, remove or [])
                except BaseException:
                    for task_id in made:
                        tasks.delete_task(conn, task_id)
                    raise
                return {**planned, "card": game.card(conn, user["id"], planned, now)}
            return _game_call(run)

    @server.tool(annotations=ToolAnnotations(readOnlyHint=False, destructiveHint=False, idempotentHint=True,
                                             openWorldHint=False), meta=mcp_app.CARD_TOOL_META)
    def close_day(
        resolutions: Annotated[list[ResolutionSchema] | None, Field(max_length=50, description=(
            "What happens to each quest still open, {task_id, outcome: carry|reschedule|drop, date?}; "
            "reschedule needs a date."))] = None,
        summary: Annotated[str | None, Field(max_length=400, description="A line about the day. Optional.")] = None,
        trackers: Annotated[list[TrackerAmountSchema] | None, Field(max_length=50, description=(
            "Amounts to log for the day on trackers, {tracker, amount}."))] = None,
        day: Annotated[DueDate | None, Field(description="The day to close, YYYY-MM-DD. Leave out for today.")] = None,
        today: Annotated[DueDate | None, Field(description=GAME_TODAY_HELP)] = None,
    ) -> dict:
        """Close the day: every quest still open needs a resolution (carry, reschedule or drop), else the
        error lists them. Closing a closed day only updates its summary. Returns the day and the XP it earned;
        card is what the app's card draws besides the day."""
        user = _user.get()
        moved = [r for r in resolutions or [] if r.outcome == "reschedule"]
        for r in moved:
            if not r.date:
                raise ToolError("reschedule needs a date, YYYY-MM-DD.")
        with connection() as conn:
            def run():
                now = game.today_for(conn, user["id"], today)
                the_day = day or now
                for r in moved:
                    _my_task(conn, user["id"], r.task_id)
                amounts = [{"tracker_id": game.find_tracker(conn, user["id"], t.tracker)["id"], "amount": t.amount}
                           for t in trackers or []]
                result = game.close_and_move(conn, user["id"], the_day, [r.model_dump() for r in resolutions or []],
                                             summary, amounts)
                return {**result, "card": game.card(conn, user["id"], result, now)}
            return _game_call(run)

    @server.tool(annotations=WRITE)
    def log_tracker(
        tracker: Annotated[str, Field(description="The tracker's name or id.")],
        amount: Annotated[int, Field(description="How much to add, in the tracker's unit. Default 1.")] = 1,
        id: Annotated[str | None, Field(max_length=100, description=(
            "A key for this log: sending the same one again logs nothing twice. Optional."))] = None,
        today: Annotated[DueDate | None, Field(description=GAME_TODAY_HELP)] = None,
    ) -> dict:
        """Add an amount to a tracker for today. Returns whether it was logged, the day's and the week's
        totals, and the XP earned (a week's target met)."""
        user = _user.get()
        with connection() as conn:
            def run():
                found = game.find_tracker(conn, user["id"], tracker)
                return game.log_tracker(conn, user["id"], found["id"], amount,
                                        game.today_for(conn, user["id"], today), id)
            return _game_call(run)

    @server.tool(annotations=WRITE)
    def offer_encounters(
        encounters: Annotated[list[EncounterItemSchema], Field(max_length=2, description=(
            "Up to 2 offers, each {title, url, kind: advance|explore, area?, minutes? (1-30, default 20), why?}."))],
        today: Annotated[DueDate | None, Field(description=GAME_TODAY_HELP)] = None,
    ) -> dict:
        """Offer the user small encounters for today, each a web link. At most 2 a day in all. Store only
        titles and links, never text from the user's private notes. Returns the encounters made."""
        user = _user.get()
        with connection() as conn:
            def run():
                items = [{"title": e.title, "url": e.url, "kind": e.kind, "minutes": e.minutes, "why": e.why,
                          "area_id": e.area} for e in encounters]
                for item in items:  # resolve names here; the game takes ids
                    if item["area_id"]:
                        item["area_id"] = game.find_area(conn, user["id"], item["area_id"])["id"]
                return {"encounters": game.offer_encounters(conn, user["id"],
                                                            game.today_for(conn, user["id"], today), items)}
            return _game_call(run)

    @server.tool(annotations=WRITE)
    def update_encounter(
        encounter_id: Annotated[str, Field(description="The encounter's id, from get_game.")],
        state: Annotated[Literal["taken", "done", "skipped"] | None, Field(description=(
            "taken (started), done (earns XP, once) or skipped. Leave out to keep."))] = None,
        feedback: Annotated[Literal["up", "down", ""] | None, Field(description=(
            "The user's verdict: up or down; \"\" clears it. Leave out to keep."))] = None,
    ) -> dict:
        """Move an encounter along or record the user's feedback. Returns the encounter and the XP earned."""
        user = _user.get()
        with connection() as conn:
            kept = game.KEEP if feedback is None else {"up": 1, "down": -1, "": None}[feedback]
            return _game_call(game.update_encounter, conn, user["id"], encounter_id, state, kept)

    @server.tool(annotations=WRITE)
    def start_boss(
        task_id: Annotated[str, Field(description="The task that becomes the boss, from list_tasks.")],
        area: Annotated[str, Field(description="The area's name or id the boss belongs to.")],
        difficulty: Annotated[Literal["easy", "medium", "hard"] | None, Field(description=(
            "XP difficulty: easy gives 0.5x, medium 1x, hard 1.5x. Rounded up. Defaults to medium."))] = None,
        steps: Annotated[list[ItemText] | None, Field(max_length=CHECKLIST_MAX, description=(
            "Its steps, one text each, used only when the task has no checklist yet; ignored when it has "
            "one. Each step is a point of the boss's health."))] = None,
        time_limit_hours: Annotated[StrictInt | None, Field(ge=1, le=8760, description=(
            "Optional whole-hour time limit, from 1 hour to 1 year. The timer starts now; if it expires, the boss becomes overdue "
            "and its task stays open."))] = None,
        retire: Annotated[bool, Field(description="true retires the task's active boss instead of starting one.")] = False,
        today: Annotated[DueDate | None, Field(description=GAME_TODAY_HELP)] = None,
    ) -> dict:
        """Make a task the area's boss: its checklist is its health, and ticking steps hurts it. Difficulty
        sets its XP multiplier: easy 0.5x, medium 1x, hard 1.5x, rounded up. An area has one active boss;
        a repeating or finished task can't be one. Optionally set a time limit in whole hours; if it expires,
        the boss becomes overdue and its task stays open.
        Returns the boss."""
        user = _user.get()
        with connection() as conn:
            def run():
                task = _my_task(conn, user["id"], task_id)
                found = game.find_area(conn, user["id"], area)
                if retire:
                    return game.retire_boss(conn, user["id"], task["id"])
                new_steps = None
                if steps and not task["checklist"]:
                    new_steps = _items(steps, [])
                    task = {**task, "checklist": new_steps}  # so the game checks it, before anything is written
                boss = game.start_boss(conn, user["id"], task, found["id"], game.today_for(conn, user["id"], today),
                                       time_limit_hours=time_limit_hours, difficulty=difficulty or "medium")
                if new_steps is not None:
                    if tasks.update_task(conn, task["id"], user["id"], checklist=new_steps) is None:
                        raise ToolError("No such task. Task ids come from list_tasks.")
                    boss = game.boss_view(conn, conn.execute("SELECT * FROM bosses WHERE id = ?", (boss["id"],)).fetchone())
                return boss
            return _game_call(run)

    @server.tool(annotations=WRITE)
    def set_area(
        name: Annotated[str, Field(description="The area's name or id. A new name makes a new area.")],
        emoji: Annotated[str | None, Field(max_length=16, description="Its emoji. Leave out to keep.")] = None,
        tone: Annotated[str | None, Field(description=(
            "How the user wants it spoken about, in a line. \"\" clears it. Leave out to keep."))] = None,
        new_name: Annotated[str | None, Field(description="Renames the area. Leave out to keep.")] = None,
        archived: Annotated[bool | None, Field(description="true archives it, false restores it.")] = None,
    ) -> dict:
        """Make an area of the user's life (like Health or Work), or change one. Returns the area."""
        user = _user.get()
        with connection() as conn:
            return _game_call(game.set_area, conn, user["id"], name, emoji=emoji, tone=tone, new_name=new_name,
                              archived=archived)

    @server.tool(annotations=WRITE)
    def set_tracker(
        name: Annotated[str, Field(description="The tracker's name or id. A new name makes a new tracker.")],
        area: Annotated[str | None, Field(description="The area's name or id it counts for. Leave out to keep.")] = None,
        unit: Annotated[Literal["count", "minutes", "reps", "pages", "yesno"] | None, Field(
            description="What it counts. A new tracker needs it.")] = None,
        direction: Annotated[Literal["at_least", "at_most"] | None, Field(
            description="at_least (reach the target) or at_most (stay under it). A new tracker needs it.")] = None,
        target: Annotated[int | None, Field(ge=1, le=100000, description=(
            "The amount to meet each period. A new tracker needs it."))] = None,
        period: Annotated[Literal["day", "week"] | None, Field(
            description="The period the target is for. A new tracker needs it.")] = None,
        week_days: Annotated[int | None, Field(ge=1, le=7, description=(
            "With a weekly period: on how many days of the week the target is met. Leave out to keep."))] = None,
        new_name: Annotated[str | None, Field(description="Renames the tracker. Leave out to keep.")] = None,
        archived: Annotated[bool | None, Field(description="true archives it, false restores it.")] = None,
    ) -> dict:
        """Make a habit tracker, or change one. Leave out what stays. Returns the tracker."""
        user = _user.get()
        with connection() as conn:
            return _game_call(game.set_tracker, conn, user["id"], name, area=area, unit=unit, direction=direction,
                              target=target, period=period, week_days=week_days, new_name=new_name,
                              archived=archived)

    @server.tool(annotations=WRITE)
    def update_game_settings(
        time_zone: Annotated[DueZone | None, Field(description=(
            'The user\'s IANA time zone, like "America/New_York". Leave out to keep.'))] = None,
        daily_quest_count: Annotated[int | None, Field(ge=1, le=10, description=(
            "How many quests a day to plan, 1 to 10. Leave out to keep."))] = None,
        nudges: Annotated[Literal["off", "light", "normal", "eager"] | None, Field(
            description="How often to nudge. Leave out to keep.")] = None,
        quiet_hours: Annotated[QuietHoursSchema | Literal[""] | None, Field(description=(
            "{start, end} as HH:MM. \"\" clears it. Leave out to keep."))] = None,
        season: Annotated[SeasonSchema | Literal[""] | None, Field(description=(
            "{name, theme}. \"\" clears it. Leave out to keep."))] = None,
        rest_days: Annotated[list[Literal["mon", "tue", "wed", "thu", "fri", "sat", "sun"]] | None, Field(
            description="Weekdays the streak rests. [] for none. Leave out to keep.")] = None,
        encounters_per_day: Annotated[int | None, Field(ge=0, le=2, description=(
            "How many encounters a day, 0 to 2. Leave out to keep."))] = None,
        debrief_at: Annotated[DueTime | None, Field(description=(
            "HH:MM, 24-hour, when the day's debrief is due. Leave out to keep."))] = None,
        hero_class: Annotated[game.HeroClass | None, Field(description=(
            "The hero's class: the character and the scene the user sees. Each class has its own XP and level. "
            "Leave out to keep."))] = None,
        rewards: Annotated[list[RewardItemSchema] | None, Field(max_length=50, description=(
            "Replaces ALL the rewards, each {level (2 or more), area? or hero_class?, text}. A reward with the "
            "same text, level and area (or class) as an old one keeps its claim. [] removes them all. "
            "Leave out to keep."))] = None,
        claim_reward: Annotated[str | None, Field(description=(
            "A reward's id or text: marks it claimed today. It must be unlocked. When two rewards share a "
            "text, its id says which."))] = None,
        today: Annotated[DueDate | None, Field(description=GAME_TODAY_HELP)] = None,
    ) -> dict:
        """Call only after the user approved the change. Changes the game's settings; leave out what stays.
        Returns {time_zone, daily_quest_count, settings}."""
        user = _user.get()
        with connection() as conn:
            def run():
                patch = {key: value for key, value in (
                    ("nudges", nudges), ("rest_days", rest_days), ("encounters_per_day", encounters_per_day),
                    ("debrief_at", debrief_at), ("hero_class", hero_class)) if value is not None}
                for key, value in (("quiet_hours", quiet_hours), ("season", season)):
                    if value is not None:
                        patch[key] = value.model_dump() if value != "" else None
                if rewards is not None or claim_reward is not None:
                    patch["rewards"] = game.rewards_after(
                        conn, user["id"], None if rewards is None else [r.model_dump() for r in rewards], claim_reward,
                        today, hero_class)
                result = game.update_profile(conn, user["id"], time_zone=time_zone,
                                             daily_quest_count=daily_quest_count, settings=patch or None)
                return result
            return _game_call(run)

    return server


@asynccontextmanager
async def running(server: MCPServer):
    """The app's lifespan. A session manager runs only once, so each start makes a new one
    (tests start one app several times)."""
    server.streamable_http_app(
        stateless_http=True,
        json_response=True,
        # Guard checks Origin; the SDK's Host check only knows localhost.
        transport_security=TransportSecuritySettings(enable_dns_rebinding_protection=False),
    )
    async with server.session_manager.run():
        yield


class Guard:
    """ASGI app at /mcp: refuses a foreign Origin, needs a bearer token for this resource, then hands
    the request to the SDK with the token's user in _user."""

    def __init__(self, server: MCPServer, settings: Settings):
        self.server = server
        self.settings = settings

    def _token_user(self, token: str, resource: str) -> dict | None:
        with closing(db.connect(self.settings.db_path)) as conn:
            return oauth.token_user(conn, token, resource)

    async def __call__(self, scope, receive, send):
        request = Request(scope)
        no_store = {"Cache-Control": "no-store"}
        if not auth._same_origin(request):
            await JSONResponse({"detail": "Cross-site request refused"}, 403, headers=no_store)(scope, receive, send)
            return
        kind, _, token = request.headers.get("authorization", "").partition(" ")
        token = token.strip() if kind.lower() == "bearer" else ""
        user = await anyio.to_thread.run_sync(self._token_user, token, oauth_routes.mcp_url(request)) if token else None
        if user is None:
            metadata = oauth_routes.site(request) + "/.well-known/oauth-protected-resource/mcp"
            challenge = f'Bearer resource_metadata="{metadata}", scope="{oauth.SCOPE}"'
            if token:
                challenge += ', error="invalid_token", error_description="The token is wrong or expired"'
            body = {"error": "invalid_token" if token else "unauthorized", "error_description": "Connect Taskly again"}
            await JSONResponse(body, 401, headers={**no_store, "WWW-Authenticate": challenge})(scope, receive, send)
            return

        async def send_no_store(message):
            if message["type"] == "http.response.start":
                MutableHeaders(scope=message)["Cache-Control"] = "no-store"
            await send(message)

        reset = _user.set(user)
        try:
            await self.server.session_manager.handle_request(scope, receive, send_no_store)
        finally:
            _user.reset(reset)
