import { afterEach, beforeEach, expect, test, vi } from "vitest";
import type { Boss, DayQuest, Game } from "./api";
import { questChange, questMarks } from "./questMarks";

// 10 am on December 10 in Florida, where this device is.
const now = new Date("2026-12-10T15:00:00Z");
beforeEach(() => vi.stubEnv("TZ", "America/New_York"));
afterEach(() => vi.unstubAllEnvs());

const quest = (task_id: string | null, extra: Partial<DayQuest> = {}): DayQuest => ({
  id: 1, task_id, title: "x", area_id: null, kind: "quest", outcome: null, done_by: null, carried_from: null, status: "new", list_id: "L", ...extra,
});
const boss = (task_id: string, status: Boss["status"] = "active"): Boss =>
  ({ id: task_id, task_id, title: "x", area_id: "a", status, hp: 1, max_hp: 1, started_on: "2026-12-01", ended_at: null });
const game = (quests: DayQuest[], extra: Partial<Game["day"]> = {}, bosses: Boss[] = []): Game => ({
  today: "2026-12-10", bosses,
  day: { id: 1, day: "2026-12-10", verdict: "open", cleared: false, closed: false, closed_by: null, summary: null, quests, ...extra },
} as unknown as Game);

test("open and done quests are marked, in the day's order; decided ones aren't", () => {
  const marks = questMarks(game([quest("b"), quest("a", { outcome: "done" }), quest("c", { outcome: "dropped" }), quest(null)]), now);
  expect([...marks.quests]).toEqual([["b", "open"], ["a", "done"]]);
  expect(marks.day).toBe("2026-12-10");
});

test("active bosses are marked", () => {
  expect([...questMarks(game([], {}, [boss("t1"), boss("t2", "defeated")]), now).bosses]).toEqual(["t1"]);
});

test("a closed day can't be changed", () => {
  expect(questMarks(game([quest("a")], { closed: true }), now).day).toBeNull();
});

test("yesterday's copy marks no quests and changes nothing until today's arrives; its bosses stay", () => {
  const marks = questMarks(game([quest("a")], {}, [boss("t1")]), new Date("2026-12-11T15:00:00Z"));
  expect([...marks.quests]).toEqual([]);
  expect(marks.day).toBeNull();
  expect([...marks.bosses]).toEqual(["t1"]);
});

test("without a game nothing is marked", () => {
  const marks = questMarks(undefined, now);
  expect([marks.quests.size, marks.bosses.size, marks.day]).toEqual([0, 0, null]);
});

test("questChange adds with PUT and takes off with DELETE, on the day given", () => {
  expect(questChange("2026-12-10", "t1", true)).toEqual({ method: "PUT", path: "/api/game/days/2026-12-10/quests/t1" });
  expect(questChange("2026-12-10", "t1", false)).toEqual({ method: "DELETE", path: "/api/game/days/2026-12-10/quests/t1" });
});

test("a quest's area goes in the change only when it's given", () => {
  expect(questChange("2026-12-10", "t", true)).toEqual({ method: "PUT", path: "/api/game/days/2026-12-10/quests/t" });
  expect(questChange("2026-12-10", "t", true, null)).toMatchObject({ method: "PUT", body: { area_id: null } });
  expect(questChange("2026-12-10", "t", true, "a")).toMatchObject({ body: { area_id: "a" } });
  expect(questChange("2026-12-10", "t", false, "a")).toEqual({ method: "DELETE", path: "/api/game/days/2026-12-10/quests/t" });
});
