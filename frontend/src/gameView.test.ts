import { expect, test } from "vitest";
import type { Boss, DayQuest, Game, Snapshot, Task, Tracker } from "./api";
import type { QueuedChange } from "./store";
import { applyGameQueue, encounterChange, needsZone, trackerLog } from "./gameView";

const at = "2026-12-10T12:00:00.000Z";

function task(id: string, extra: Partial<Task> = {}): Task {
  return { id, list_id: "L", title: id, status: "new", done: false, due_date: null, due_time: null, due_zone: null, notes: null, repeat: null, starred: false, checklist: [], created_by: "tom", done_by: null, created_at: at, updated_at: at, ...extra };
}
const view = (...tasks: Task[]): Snapshot => ({ me: "maria", lists: [{ id: "L", name: "L", owner: "maria", role: "owner", members: ["maria"], tasks }] });

const tracker = (extra: Partial<Tracker> = {}): Tracker => ({
  id: "t1", name: "Pages", area: null, unit: "pages", direction: "at_least", target: 3, period: "day", week_days: 5,
  archived: false, today_total: 2, week_total: 6, week_met: false, day_hit: false, ...extra,
});
const quest = (id: number, task_id: string, extra: Partial<DayQuest> = {}): DayQuest => ({
  id, task_id, title: task_id, area_id: null, kind: "quest", outcome: null, done_by: null, carried_from: null, status: "new", list_id: "L", ...extra,
});
const boss: Boss = { id: "b1", task_id: "bt", title: "Taxes", area_id: "a", status: "active", hp: 3, max_hp: 3, started_on: "2026-12-01", ended_at: null };

// 2026-12-10 is a Thursday: ISO week 2026-W50 runs 12-07..12-13.
function game(extra: Partial<Game> = {}): Game {
  return {
    today: "2026-12-10",
    day: { id: 1, day: "2026-12-10", verdict: "open", cleared: false, closed: false, closed_by: null, summary: null, quests: [] },
    bosses: [], trackers: [tracker()], encounters: [],
    ...extra,
  } as unknown as Game;
}
const q = (path: string, body: unknown, method: QueuedChange["method"] = "POST"): QueuedChange => ({ method, path, body, queuedAt: at });

test("trackerLog and encounterChange build queue changes", () => {
  const log = trackerLog("t1", 1, new Date(2026, 11, 10, 9));
  expect(log).toMatchObject({ method: "POST", path: "/api/trackers/t1/logs", body: { amount: 1, day: "2026-12-10" } });
  expect((log.body as { id: string }).id).toMatch(/^[0-9a-f-]{36}$/);
  expect(encounterChange("e1", { feedback: 1 })).toEqual({ method: "PATCH", path: "/api/encounters/e1", body: { feedback: 1 } });
});

test("a queued +1 shows in the totals", () => {
  const g = game();
  const before = JSON.stringify(g);
  const out = applyGameQueue(g, [
    q("/api/trackers/t1/logs", { id: "a", amount: 1, day: "2026-12-10" }),
    q("/api/trackers/t1/logs", { id: "b", amount: 2, day: "2026-12-08" }), // same week, not today
    q("/api/trackers/t1/logs", { id: "c", amount: 5, day: "2026-12-01" }), // another week
  ], view());
  expect(out.trackers[0]).toMatchObject({ today_total: 3, week_total: 9, day_hit: true });
  expect(JSON.stringify(g)).toBe(before);
  expect(applyGameQueue(g, [q("/api/trackers/t1/logs", { id: "a", amount: -9, day: "2026-12-10" })], view()).trackers[0])
    .toMatchObject({ today_total: 0, week_total: 0 });
});

test("at_most is hit only once the user closed today", () => {
  const t = tracker({ direction: "at_most", target: 3, today_total: 2, day_hit: false });
  const log = q("/api/trackers/t1/logs", { id: "a", amount: 1, day: "2026-12-10" });
  expect(applyGameQueue(game({ trackers: [t] }), [log], view()).trackers[0].day_hit).toBe(false);
  const closed = game({ trackers: [t] });
  closed.day.closed = true; closed.day.closed_by = "user";
  expect(applyGameQueue(closed, [log], view()).trackers[0].day_hit).toBe(true);
});

test("queued encounter changes apply state and feedback", () => {
  const e = { id: "e1", state: "offered", feedback: null } as Game["encounters"][number];
  const g = game({ encounters: [e, { ...e, id: "e2" }] });
  const out = applyGameQueue(g, [q("/api/encounters/e1", { state: "taken" }, "PATCH"), q("/api/encounters/e1", { feedback: 1 }, "PATCH")], view());
  expect(out.encounters[0]).toMatchObject({ state: "taken", feedback: 1 });
  expect(out.encounters[1]).toMatchObject({ state: "offered", feedback: null });
  expect(e.state).toBe("offered");
});

test("a quest ticked offline on Today shows done and clears the day", () => {
  const g = game();
  g.day.quests = [quest(1, "x"), quest(2, "y", { outcome: "done", status: "done" })];
  const out = applyGameQueue(g, [], view(task("x", { status: "done", done: true }), task("y", { status: "done", done: true })));
  expect(out.day.quests[0]).toMatchObject({ outcome: "done", status: "done" });
  expect(out.day).toMatchObject({ verdict: "cleared", cleared: true });
  expect(g.day.quests[0].outcome).toBeNull();
  // a day the server cleared stays cleared
  const cleared = game();
  cleared.day.cleared = true; cleared.day.verdict = "cleared";
  cleared.day.quests = [quest(1, "x", { outcome: "done", status: "done" })];
  expect(applyGameQueue(cleared, [], view(task("x"))).day.cleared).toBe(true);
});

test("a boss's HP follows ticks in the view", () => {
  const items = [{ id: "1", text: "a", done: true }, { id: "2", text: "b", done: false }, { id: "3", text: "c", done: false }, { id: "4", text: "d", done: false }];
  const g = game({ bosses: [boss, { ...boss, id: "b2", task_id: "none" }] });
  const out = applyGameQueue(g, [], view(task("bt", { checklist: items })));
  expect(out.bosses[0]).toMatchObject({ hp: 3, max_hp: 4 });
  expect(out.bosses[1]).toMatchObject({ hp: 3, max_hp: 3 });
});

test("the page sets the game's time zone only when it has none, and only once", () => {
  expect(needsZone(game({ time_zone: null }), "online", false)).toBe(true);
  expect(needsZone(game({ time_zone: "Europe/Madrid" }), "online", false)).toBe(false); // set already: never changed
  expect(needsZone(game({ time_zone: null }), "online", true)).toBe(false); // sent once this page load
  expect(needsZone(game({ time_zone: null }), "offline", false)).toBe(false);
  expect(needsZone(game({ time_zone: null }), "trouble", false)).toBe(false);
  expect(needsZone(undefined, "online", false)).toBe(false); // no game copy yet
});

test("an undo made after midnight takes back the +1 on its own day", () => {
  const plus = new Date(2026, 11, 10, 23, 59, 58);
  expect(trackerLog("t1", -1, plus).body).toMatchObject({ amount: -1, day: "2026-12-10" });
});

const put = (id: string, day = "2026-12-10") => q(`/api/game/days/${day}/quests/${id}`, undefined, "PUT");
const off = (id: string, day = "2026-12-10") => q(`/api/game/days/${day}/quests/${id}`, undefined, "DELETE");
const titles = (g: Game) => g.day.quests.map((x) => x.title);

test("a quest added offline shows at once, once, and follows its task", () => {
  const out = applyGameQueue(game(), [put("x"), put("x")], view(task("x")));
  expect(out.day.quests).toHaveLength(1);
  expect(out.day.quests[0]).toMatchObject({ task_id: "x", title: "x", kind: "quest", outcome: null, status: "new", list_id: "L" });
  expect(out.day.verdict).toBe("open");
  expect(applyGameQueue(game(), [put("x")], view(task("x", { status: "done", done: true }))).day.cleared).toBe(true);
});

test("an unplanned day doesn't clear here, as on the server, until a quest is added to it", () => {
  const done = view(task("x", { status: "done", done: true }));
  const g = game();
  g.day.planned = false;
  g.day.quests = [quest(1, "x", { carried_from: 9 })]; // carried over from yesterday
  expect(applyGameQueue(g, [], done).day).toMatchObject({ verdict: "cleared", cleared: false });
  expect(applyGameQueue(g, [q("/api/game/days/2026-12-10/quests/x", undefined, "PUT")], done).day.cleared).toBe(true);
  g.day.planned = true;
  expect(applyGameQueue(g, [], done).day.cleared).toBe(true);
});

test("a boss whose task is done has fallen, before the server says so", () => {
  const g = game({ bosses: [boss, { ...boss, id: "b2", task_id: "other" }] });
  const out = applyGameQueue(g, [], view(task("bt", { status: "done", done: true }), task("other")));
  expect(out.bosses.map((b) => !!b.fell)).toEqual([true, false]);
});

test("on a cleared day an added quest is a bonus and the day stays cleared", () => {
  const g = game();
  g.day.cleared = true; g.day.verdict = "cleared";
  g.day.quests = [quest(1, "y", { outcome: "done", status: "done" })];
  const out = applyGameQueue(g, [put("x")], view(task("x"), task("y", { status: "done", done: true })));
  expect(out.day.quests[1].kind).toBe("bonus");
  expect(out.day.verdict).toBe("cleared");
});

test("a quest taken off offline leaves the day; a done one stays, as on the server", () => {
  const g = game();
  g.day.quests = [quest(1, "x"), quest(2, "y", { outcome: "done", status: "done" })];
  const out = applyGameQueue(g, [off("x"), off("y")], view(task("x"), task("y", { status: "done", done: true })));
  expect(titles(out)).toEqual(["y"]);
  expect(out.day.cleared).toBe(true);
  expect(titles(applyGameQueue(g, [off("x"), put("x")], view(task("x"), task("y"))))).toEqual(["y", "x"]);
});

test("quest changes for another day, a closed day or an unknown task show nothing", () => {
  expect(titles(applyGameQueue(game(), [put("x", "2026-12-09"), put("gone")], view(task("x"))))).toEqual([]);
  const closed = game();
  closed.day.closed = true; closed.day.quests = [quest(1, "y")];
  expect(titles(applyGameQueue(closed, [put("x"), off("y")], view(task("x"), task("y"))))).toEqual(["y"]);
});

test("deleting a quest's task offline takes it off the day, unless it was finished first", () => {
  const del = (id: string) => q(`/api/tasks/${id}`, undefined, "DELETE");
  const g = game();
  g.day.quests = [quest(1, "x"), quest(2, "y", { outcome: "done", status: "done" })];
  expect(titles(applyGameQueue(g, [del("x")], view(task("y", { status: "done", done: true }))))).toEqual(["y"]);
  const finished = applyGameQueue(g, [q("/api/tasks/x", { status: "done" }, "PATCH"), del("x")], view(task("y")));
  expect(finished.day.quests[0]).toMatchObject({ title: "x", outcome: "done" });
});

test("a queued quest shows its area, and one there changes it unless the day has cleared", () => {
  const path = "/api/game/days/2026-12-10/quests/x";
  const areas = (g: Game, ...bodies: (object | undefined)[]) =>
    applyGameQueue(g, bodies.map((body) => q(path, body, "PUT")), view(task("x"))).day.quests.map((x) => x.area_id);
  expect(areas(game(), { area_id: "a" })).toEqual(["a"]);
  expect(areas(game(), undefined)).toEqual([null]);
  expect(areas(game(), { area_id: "a" }, undefined)).toEqual(["a"]);
  expect(areas(game(), { area_id: "a" }, { area_id: null })).toEqual([null]);
  const cleared = game();
  cleared.day.cleared = true;
  cleared.day.quests = [quest(1, "x", { area_id: "b" })];
  expect(areas(cleared, { area_id: "a" })).toEqual(["b"]);
});
