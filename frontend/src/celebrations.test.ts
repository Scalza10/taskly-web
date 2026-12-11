import { expect, test } from "vitest";
import type { Boss, DayQuest, Game } from "./api";
import { addSeen, bossFellToday, CELEBRATION_MS, celebrationFor, parseSeen } from "./celebrations";

const trophy = (id: string, ended_at: string, max_hp = 3): Boss => ({
  id, task_id: null, title: id, area_id: "a", status: "defeated", hp: 0, max_hp, started_on: "2026-12-01", ended_at,
});
const quest = (area_id: string | null, extra: Partial<DayQuest> = {}): DayQuest => ({
  id: 1, task_id: "t", title: "t", area_id, kind: "quest", outcome: "done", done_by: 1, carried_from: null, status: "done", list_id: "L", ...extra,
});

// 2026-12-10. The server's pose is idle unless a test says otherwise.
function game(extra: { cleared?: boolean; closed?: boolean; pose?: Game["knight"]["pose"]; trophies?: Boss[]; quests?: DayQuest[]; bosses?: Boss[] } = {}): Game {
  return {
    today: "2026-12-10",
    settings: { debrief_at: "20:00" },
    day: {
      id: 1, day: "2026-12-10", verdict: extra.cleared ? "cleared" : "open", cleared: !!extra.cleared, closed: !!extra.closed,
      closed_by: extra.closed ? "user" : null, summary: null, quests: extra.quests ?? [],
    },
    trophies: extra.trophies ?? [],
    bosses: extra.bosses ?? [],
    knight: { armor: "leather", props: [], pose: extra.pose ?? "idle" }, // as an older copy has it: no chapter, fire or celebrate
  } as unknown as Game;
}
// A moment on 2026-12-10 by the device's clock, as the server writes it (UTC).
const todayAt = (hour: number) => new Date(2026, 11, 10, hour).toISOString();

test("nothing to celebrate on an open day or one closed without clearing it", () => {
  expect(celebrationFor(game(), [])).toBeNull();
  expect(celebrationFor(game({ closed: true, pose: "rest" }), [])).toBeNull();
});

test("a cleared day, once, with the XP it pays", () => {
  const cleared = game({ cleared: true, pose: "victory", quests: [quest("work"), quest("home"), quest("work"), quest("gym", { kind: "bonus" })] });
  expect(celebrationFor(cleared, [])).toEqual({ kind: "day", event: "day:2026-12-10", settles: ["day:2026-12-10"], xp: 20 });
  expect(celebrationFor(cleared, ["day:2026-12-10"])).toBeNull();
  // Yesterday's doesn't count for today.
  expect(celebrationFor(cleared, ["day:2026-12-09"])?.event).toBe("day:2026-12-10");
});

test("a day cleared on this device, before the server says so, counts too, and so does a closed one", () => {
  expect(celebrationFor(game({ cleared: true }), [])).toMatchObject({ kind: "day", xp: 10 });
  expect(celebrationFor(game({ cleared: true, closed: true, pose: "victory" }), [])).toMatchObject({ kind: "day" });
});

test("a boss that fell today, once, with its XP", () => {
  const g = game({ pose: "victory", trophies: [trophy("b2", todayAt(11), 4), trophy("b1", "2026-12-01T10:00:00Z")] });
  expect(celebrationFor(g, [])).toEqual({ kind: "boss", event: "boss:b2", settles: ["boss:b2"], xp: 40 });
  expect(celebrationFor(g, ["boss:b2"])).toBeNull();
});

test("a boss and the day at once: only the boss, and the day's is settled with it", () => {
  const g = game({ cleared: true, pose: "victory", trophies: [trophy("b2", todayAt(11))] });
  const both = celebrationFor(g, []);
  expect(both).toMatchObject({ kind: "boss", event: "boss:b2", settles: ["boss:b2", "day:2026-12-10"] });
  expect(celebrationFor(g, both!.settles)).toBeNull();
  // The day celebrated in the morning, the boss later, and the other way round.
  expect(celebrationFor(g, ["day:2026-12-10"])).toMatchObject({ kind: "boss", settles: ["boss:b2"] });
  expect(celebrationFor(g, ["boss:b2"])).toMatchObject({ kind: "day", settles: ["day:2026-12-10"] });
});

test("a boss that falls here, with the day in the same tick: the boss at once, and the day never", () => {
  const active: Boss = { ...trophy("b5", ""), status: "active", ended_at: null, max_hp: 2 };
  expect(celebrationFor(game({ bosses: [active] }), [])).toBeNull();
  const g = game({ cleared: true, bosses: [{ ...active, fell: true }] });
  const won = celebrationFor(g, []);
  expect(won).toEqual({ kind: "boss", event: "boss:b5", settles: ["boss:b5", "day:2026-12-10"], xp: 30 });
  expect(bossFellToday(g)).toBe(true);
  // The server's answer names the same boss as a trophy: nothing plays again.
  expect(celebrationFor(game({ cleared: true, pose: "victory", trophies: [trophy("b5", todayAt(11))] }), won!.settles)).toBeNull();
});

test("two bosses: each one", () => {
  const g = game({ pose: "victory", trophies: [trophy("b3", todayAt(12)), trophy("b2", todayAt(11))] });
  expect(celebrationFor(g, [])?.event).toBe("boss:b3");
  expect(celebrationFor(g, ["boss:b3"])?.event).toBe("boss:b2");
});

test("old trophies alone are nothing new", () => {
  const old = trophy("b1", "2026-12-01T10:00:00Z");
  expect(celebrationFor(game({ trophies: [old] }), [])).toBeNull();
  expect(celebrationFor(game({ cleared: true, pose: "victory", trophies: [old] }), [])).toMatchObject({ kind: "day" });
  expect(celebrationFor(game({ cleared: true, pose: "victory", trophies: [old] }), ["day:2026-12-10"])).toBeNull();
});

test("the server's victory with no trophy dated today names its latest trophy", () => {
  // The server counts a boss by its own day; the device's clock can read the moment as another date.
  const g = game({ pose: "victory", trophies: [trophy("b3", "2026-12-09T23:30:00Z"), trophy("b1", "2026-12-01T10:00:00Z")] });
  expect(celebrationFor(g, [])?.event).toBe("boss:b3");
  expect(celebrationFor(game({ pose: "victory" }), [])).toBeNull(); // nothing to name
});

test("whether a boss fell today, seen or not: the fire stays big", () => {
  expect(bossFellToday(game({ pose: "victory", trophies: [trophy("b2", todayAt(11))] }))).toBe(true);
  expect(bossFellToday(game({ cleared: true, pose: "victory", trophies: [trophy("b1", "2026-12-01T10:00:00Z")] }))).toBe(false);
  expect(bossFellToday(game())).toBe(false);
});

test("how long each takes", () => {
  expect(CELEBRATION_MS).toEqual({ day: 2500, boss: 4200 });
});

test("the seen events: parsed defensively, added once, kept short", () => {
  expect(parseSeen(null)).toEqual([]);
  expect(parseSeen("not json")).toEqual([]);
  expect(parseSeen('{"a":1}')).toEqual([]);
  expect(parseSeen('["day:2026-12-10", 3, "boss:b1"]')).toEqual(["day:2026-12-10", "boss:b1"]);
  expect(addSeen(["a"], ["a"])).toEqual(["a"]);
  expect(addSeen(["a"], ["b", "a", "c"])).toEqual(["a", "b", "c"]);
  const kept = addSeen(Array.from({ length: 60 }, (_, i) => `day:${i}`), ["new"]);
  expect(kept.length).toBe(50);
  expect(kept.at(-1)).toBe("new");
});
