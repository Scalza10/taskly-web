import { expect, test } from "vitest";
import { draftOpen, emptyDraft, newTaskBody, type Draft } from "./draft";

const where = { id: "t1", listId: "l1", defaultDay: null, zone: "America/New_York" };
const draft = (more: Partial<Draft>): Draft => ({ ...emptyDraft(), title: "Call the vet", ...more });

test("a title alone is sent as before, trimmed", () => {
  expect(newTaskBody(draft({ title: "  Call the vet " }), where)).toEqual({ id: "t1", list_id: "l1", title: "Call the vet" });
});

test("the screen's day is the due date unless one is picked or removed", () => {
  const today = { ...where, defaultDay: "2026-11-21" };
  expect(newTaskBody(draft({}), today)).toMatchObject({ due_date: "2026-11-21" });
  expect(newTaskBody(draft({ due: { date: "2026-11-25", time: null, repeat: null } }), today)).toMatchObject({ due_date: "2026-11-25" });
  expect(newTaskBody(draft({ due: null }), today)).not.toHaveProperty("due_date");
});

test("a time comes with this device's zone, and a repeat with its date", () => {
  const body = newTaskBody(draft({ due: { date: "2026-11-25", time: "09:30", repeat: "FREQ=WEEKLY;BYDAY=WE" } }), where);
  expect(body).toMatchObject({ due_date: "2026-11-25", due_time: "09:30", due_zone: "America/New_York", repeat: "FREQ=WEEKLY;BYDAY=WE" });
  const dateOnly = newTaskBody(draft({ due: { date: "2026-11-25", time: null, repeat: null } }), where);
  expect(dateOnly).not.toHaveProperty("due_time");
  expect(dateOnly).not.toHaveProperty("due_zone");
  expect(dateOnly).not.toHaveProperty("repeat");
});

test("notes are trimmed, and blank ones left out", () => {
  expect(newTaskBody(draft({ notes: "  ask for Sam\n" }), where)).toMatchObject({ notes: "ask for Sam" });
  expect(newTaskBody(draft({ notes: " \n " }), where)).not.toHaveProperty("notes");
});

test("steps become an unticked checklist", () => {
  const body = newTaskBody(draft({ steps: [{ id: "s1", text: "Find the card" }, { id: "s2", text: "Ring" }] }), where);
  expect(body.checklist).toEqual([{ id: "s1", text: "Find the card", done: false }, { id: "s2", text: "Ring", done: false }]);
});

test("the section stays open while anything is in it", () => {
  expect(draftOpen(emptyDraft())).toBe(false);
  expect(draftOpen({ ...emptyDraft(), title: "  " })).toBe(false);
  expect(draftOpen({ ...emptyDraft(), title: "x" })).toBe(true);
  expect(draftOpen({ ...emptyDraft(), notes: "kept" })).toBe(true);
  expect(draftOpen({ ...emptyDraft(), steps: [{ id: "s", text: "a" }] })).toBe(true);
  expect(draftOpen({ ...emptyDraft(), due: null })).toBe(true);
});
