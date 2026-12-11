import { expect, test } from "vitest";
import type { Boss, Game } from "./api";
import { addSeen, captionFor, parseSeen, poseFor } from "./knightPose";

const trophy = (id: string, ended_at: string): Boss => ({
  id, task_id: null, title: id, area_id: "a", status: "defeated", hp: 0, max_hp: 3, started_on: "2026-12-01", ended_at,
});

// 2026-12-10, debrief at 20:00. The knight's pose from the server is idle unless a test says otherwise.
function game(extra: { cleared?: boolean; closed?: boolean; pose?: Game["knight"]["pose"]; trophies?: Boss[] } = {}): Game {
  return {
    today: "2026-12-10",
    settings: { debrief_at: "20:00" },
    day: {
      id: 1, day: "2026-12-10", verdict: extra.cleared ? "cleared" : "open", cleared: !!extra.cleared, closed: !!extra.closed,
      closed_by: extra.closed ? "user" : null, summary: null, quests: [],
    },
    trophies: extra.trophies ?? [],
    knight: { armor: "leather", props: [], pose: extra.pose ?? "idle" },
  } as unknown as Game;
}
const morning = new Date(2026, 11, 10, 9, 30);
const evening = new Date(2026, 11, 10, 20, 0);
const lateAfternoon = new Date(2026, 11, 10, 19, 59);
// A moment on 2026-12-10 by the device's clock, as the server writes it (UTC).
const todayAt = (hour: number) => new Date(2026, 11, 10, hour).toISOString();

test("idle in the morning of an open day", () => {
  expect(poseFor(game(), morning, [])).toEqual({ pose: "idle" });
  expect(poseFor(game(), lateAfternoon, [])).toEqual({ pose: "idle" });
});

test("rest from debrief_at on, even when the day isn't cleared", () => {
  expect(poseFor(game(), evening, [])).toEqual({ pose: "rest" });
  expect(poseFor(game(), new Date(2026, 11, 10, 23, 59), [])).toEqual({ pose: "rest" });
});

test("rest once the day is closed, whatever the time", () => {
  expect(poseFor(game({ closed: true }), morning, [])).toEqual({ pose: "rest" });
  expect(poseFor(game({ closed: true, pose: "rest" }), morning, [])).toEqual({ pose: "rest" });
});

test("victory once for a cleared day, then the time's own pose", () => {
  const cleared = game({ cleared: true, pose: "victory" });
  expect(poseFor(cleared, morning, [])).toEqual({ pose: "victory", event: "day:2026-12-10" });
  expect(poseFor(cleared, morning, ["day:2026-12-10"])).toEqual({ pose: "idle" });
  expect(poseFor(cleared, evening, ["day:2026-12-10"])).toEqual({ pose: "rest" });
  // Yesterday's victory doesn't count for today.
  expect(poseFor(cleared, morning, ["day:2026-12-09"])).toEqual({ pose: "victory", event: "day:2026-12-10" });
});

test("a day cleared on this device, before the server says so, is a victory too", () => {
  expect(poseFor(game({ cleared: true }), morning, [])).toEqual({ pose: "victory", event: "day:2026-12-10" });
});

test("victory once for a boss defeated today", () => {
  const g = game({ pose: "victory", trophies: [trophy("b2", todayAt(11)), trophy("b1", "2026-12-01T10:00:00Z")] });
  expect(poseFor(g, morning, [])).toEqual({ pose: "victory", event: "boss:b2" });
  expect(poseFor(g, morning, ["boss:b2"])).toEqual({ pose: "idle" });
  expect(poseFor(g, evening, ["boss:b2"])).toEqual({ pose: "rest" });
});

test("a cleared day and a boss: each plays once, the day first", () => {
  const g = game({ cleared: true, pose: "victory", trophies: [trophy("b2", todayAt(11))] });
  expect(poseFor(g, morning, [])).toEqual({ pose: "victory", event: "day:2026-12-10" });
  expect(poseFor(g, morning, ["day:2026-12-10"])).toEqual({ pose: "victory", event: "boss:b2" });
  expect(poseFor(g, morning, ["day:2026-12-10", "boss:b2"])).toEqual({ pose: "idle" });
});

test("an unseen victory comes before the evening's or a closed day's rest", () => {
  const g = game({ cleared: true, closed: true, pose: "victory" });
  expect(poseFor(g, evening, [])).toEqual({ pose: "victory", event: "day:2026-12-10" });
  expect(poseFor(g, morning, [])).toEqual({ pose: "victory", event: "day:2026-12-10" });
  expect(poseFor(g, evening, ["day:2026-12-10"])).toEqual({ pose: "rest" });
});

test("the server's victory for a cleared day with only old trophies is the day alone", () => {
  const g = game({ cleared: true, pose: "victory", trophies: [trophy("b1", "2026-12-01T10:00:00Z")] });
  expect(poseFor(g, morning, [])).toEqual({ pose: "victory", event: "day:2026-12-10" });
  expect(poseFor(g, morning, ["day:2026-12-10"])).toEqual({ pose: "idle" });
});

test("old trophies alone are no victory", () => {
  expect(poseFor(game({ trophies: [trophy("b1", "2026-12-01T10:00:00Z")] }), morning, [])).toEqual({ pose: "idle" });
});

test("the server's victory with no trophy dated today names its latest trophy", () => {
  // The server counts a boss by its own day; the device's clock can read the moment as another date.
  const g = game({ pose: "victory", trophies: [trophy("b3", "2026-12-09T23:30:00Z"), trophy("b1", "2026-12-01T10:00:00Z")] });
  expect(poseFor(g, morning, [])).toEqual({ pose: "victory", event: "boss:b3" });
  expect(poseFor(game({ pose: "victory" }), morning, [])).toEqual({ pose: "idle" }); // nothing to name
});

test("the seen events: parsed defensively, added once, kept short", () => {
  expect(parseSeen(null)).toEqual([]);
  expect(parseSeen("not json")).toEqual([]);
  expect(parseSeen('{"a":1}')).toEqual([]);
  expect(parseSeen('["day:2026-12-10", 3, "boss:b1"]')).toEqual(["day:2026-12-10", "boss:b1"]);
  expect(addSeen(["a"], "a")).toEqual(["a"]);
  expect(addSeen(["a"], "b")).toEqual(["a", "b"]);
  const many = Array.from({ length: 60 }, (_, i) => `day:${i}`);
  const kept = addSeen(many, "new");
  expect(kept.length).toBeLessThanOrEqual(50);
  expect(kept.at(-1)).toBe("new");
});

test("calm captions", () => {
  expect(captionFor("victory")).toBe("Victory!");
  expect(captionFor("rest")).toBe("Resting at the campfire");
  expect(captionFor("idle")).toBe("On the road");
});
