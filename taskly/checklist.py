"""A task's checklist: items ({id, text, done}) ticked off one by one. Ticking moves the task's status
the way the board would: the first tick on a new task starts it, the last one finishes it, and
unticking a complete checklist reopens a finished task. Adding, renaming or removing items never
moves it, and a task finished by hand keeps its items as they are.

The page's checklist.ts does the same, so it shows the status offline, and both are tested on
frontend/src/checklist.cases.json."""

import json


def _complete(items: list[dict]) -> bool:
    return bool(items) and all(item["done"] for item in items)


def _ticked(items: list[dict]) -> int:
    return sum(1 for item in items if item["done"])


def status_after_check(before: list[dict], after: list[dict], status: str) -> str | None:
    """The status a task takes when one of its items is ticked or unticked (before → after), or None
    if it stays as it is."""
    if not _complete(before) and _complete(after) and status != "done":
        return "done"
    if _complete(before) and not _complete(after) and status == "done":
        return "progress" if _ticked(after) else "new"
    if status == "new" and _ticked(after) > _ticked(before):
        return "progress"
    return None


def fresh(items: list[dict]) -> list[dict]:
    """The same items, none ticked: a repeating task's next one."""
    return [{**item, "done": False} for item in items]


def dump(items: list[dict]) -> str | None:
    """As stored: JSON, or NULL for no items (never '[]')."""
    return json.dumps([{"id": item["id"], "text": item["text"], "done": bool(item["done"])} for item in items]) if items else None


def load(text: str | None) -> list[dict]:
    return json.loads(text) if text else []
