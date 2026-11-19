import json
from pathlib import Path

import pytest

from taskly import checklist

# The same cases test frontend/src/checklist.ts, so the page shows offline the status the server sets.
CASES = json.loads((Path(__file__).parents[1] / "frontend" / "src" / "checklist.cases.json").read_text(encoding="utf-8"))


def items(ticks: list[bool]) -> list[dict]:
    return [{"id": str(n), "text": f"Chapter {n}", "done": done} for n, done in enumerate(ticks)]


@pytest.mark.parametrize("case", CASES, ids=[case["why"] for case in CASES])
def test_status_after_check(case):
    assert checklist.status_after_check(items(case["before"]), items(case["after"]), case["status"]) == case["next"]


def test_fresh_unticks_everything_and_keeps_the_rest():
    assert checklist.fresh(items([True, False])) == items([False, False])


def test_none_is_stored_as_null():
    assert checklist.dump([]) is None
    assert checklist.load(None) == []
    assert checklist.load(checklist.dump(items([True]))) == items([True])
