import { expect, test } from "vitest";
import type { Tracker } from "./api";
import { afterDebrief, encounterHref, levelLine, trackerGoal, trackerSoFar, dayVerdictText, verdictText } from "./questText";

test("an encounter's link is only ever http or https", () => {
  expect(encounterHref("https://example.com/read?x=1")).toBe("https://example.com/read?x=1");
  expect(encounterHref("http://example.com")).toBe("http://example.com");
  expect(encounterHref("HTTPS://Example.com/")).toBe("HTTPS://Example.com/");
  expect(encounterHref("javascript:alert(1)")).toBeUndefined();
  expect(encounterHref("JavaScript:alert(1)")).toBeUndefined();
  expect(encounterHref("ftp://example.com/file")).toBeUndefined();
  expect(encounterHref("data:text/html,hi")).toBeUndefined();
  expect(encounterHref("https://")).toBeUndefined();
  expect(encounterHref("")).toBeUndefined();
  expect(encounterHref(" javascript:https://x")).toBeUndefined();
});

test("the day's verdict in words, never a count", () => {
  expect(verdictText("cleared")).toBe("Cleared ✅");
  expect(verdictText("open")).toBe("In progress");
  expect(verdictText("rested")).toBe("Rested 🔥");
});

test("a day is Cleared only once the server cleared it; all done before that is All done", () => {
  expect(dayVerdictText({ verdict: "cleared", cleared: true })).toBe("Cleared ✅");
  expect(dayVerdictText({ verdict: "cleared", cleared: false })).toBe("All done");
  expect(dayVerdictText({ verdict: "open", cleared: false })).toBe("In progress");
  expect(dayVerdictText({ verdict: "rested", cleared: false })).toBe("Rested 🔥");
});

test("a level in Roman numerals", () => {
  expect(levelLine(3, "III")).toBe("Level III");
  expect(levelLine(14, "XIV")).toBe("Level XIV");
  expect(levelLine(1, "")).toBe("Level 1"); // no numeral given: the number
});

const tracker = (extra: Partial<Tracker> = {}): Tracker => ({
  id: "t1", name: "Reading", area: null, unit: "pages", direction: "at_least", target: 10, period: "day", week_days: null,
  archived: false, today_total: 4, week_total: 22, week_met: false, day_hit: false, ...extra,
});

test("a tracker's goal in words", () => {
  expect(trackerGoal(tracker())).toBe("At least 10 pages a day");
  expect(trackerGoal(tracker({ week_days: 5 }))).toBe("At least 10 pages a day, 5 days a week");
  expect(trackerGoal(tracker({ unit: "minutes", direction: "at_most", target: 30 }))).toBe("At most 30 min a day");
  expect(trackerGoal(tracker({ unit: "count", target: 3, period: "week" }))).toBe("At least 3 a week");
  expect(trackerGoal(tracker({ unit: "reps", target: 1 }))).toBe("At least 1 rep a day");
  expect(trackerGoal(tracker({ unit: "yesno", target: 1, week_days: 4 }))).toBe("At least 1 a day, 4 days a week");
});

test("what a tracker has so far: today's for a day, the week's for a week", () => {
  expect(trackerSoFar(tracker())).toBe("4 pages today");
  expect(trackerSoFar(tracker({ today_total: 1 }))).toBe("1 page today");
  expect(trackerSoFar(tracker({ period: "week", unit: "minutes" }))).toBe("22 min this week");
  expect(trackerSoFar(tracker({ unit: "count", today_total: 0 }))).toBe("0 today");
});

test("after the debrief: from debrief_at on, by the device's clock", () => {
  expect(afterDebrief(new Date(2026, 11, 10, 19, 59), "20:00")).toBe(false);
  expect(afterDebrief(new Date(2026, 11, 10, 20, 0), "20:00")).toBe(true);
  expect(afterDebrief(new Date(2026, 11, 10, 23, 5), "20:00")).toBe(true);
  expect(afterDebrief(new Date(2026, 11, 10, 9, 0), "08:30")).toBe(true);
  expect(afterDebrief(new Date(2026, 11, 10, 8, 29), "08:30")).toBe(false);
});
