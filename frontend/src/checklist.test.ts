import { expect, test } from "vitest";
import cases from "./checklist.cases.json";
import { checked, fresh, progress, statusAfterCheck } from "./checklist";
import type { Status } from "./api";

const items = (ticks: boolean[]) => ticks.map((done, i) => ({ id: `${i}`, text: `Chapter ${i}`, done }));

// The server's cases (tests/test_checklist.py runs them too): the page shows offline the status the server sets.
test.each(cases)("$why", ({ before, after, status, next }) => {
  expect(statusAfterCheck(items(before), items(after), status as Status)).toBe(next ?? undefined);
});

test("ticking one step; a step that's gone", () => {
  expect(checked(items([false, false]), "1", true)).toEqual(items([false, true]));
  expect(checked(items([false]), "9", true)).toBeUndefined();
});

test("a repeating task's next one starts with nothing ticked", () => {
  expect(fresh(items([true, false, true]))).toEqual(items([false, false, false]));
});

test("what the bar shows", () => {
  expect(progress([])).toEqual({ done: 0, total: 0, percent: 0 });
  expect(progress(items([true, false, false]))).toEqual({ done: 1, total: 3, percent: 33 });
  expect(progress(items([true, true]))).toEqual({ done: 2, total: 2, percent: 100 });
});
