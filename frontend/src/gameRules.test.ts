import { expect, test } from "vitest";
import cases from "./game.cases.json";
import {
  armorTier,
  type BossDifficulty,
  bossXp,
  chapter,
  compound,
  compoundLabel,
  dayAwards,
  dayVerdict,
  fireSize,
  type HeroClass,
  isoWeek,
  levelFor,
  props,
  roman,
  streak,
  trackerDayHit,
  trackerWeekMet,
} from "./gameRules";

// The server's cases (tests/test_game_rules.py runs them too): the page works out offline what the server will.
test.each(cases.level)("level: $name", ({ in: xp, out }) => {
  expect(levelFor(xp)).toEqual(out);
});

test.each(cases.roman)("roman: $name", ({ in: n, out }) => {
  expect(roman(n)).toBe(out);
});

test.each(cases.compound)("compound: $name", ({ in: n, out }) => {
  expect(compoundLabel(n)).toBe(out);
  expect(Math.abs(compound(n) - 1.01 ** n)).toBeLessThan(1e-9);
});

test.each(cases.verdict)("verdict: $name", ({ in: quests, out }) => {
  expect(dayVerdict(quests)).toBe(out);
});

test.each(cases.awards)("awards: $name", ({ in: i, out }) => {
  expect(dayAwards(i.day_id, i.done_areas)).toEqual(out);
});

test.each(cases.boss_xp)("boss xp: $name", ({ in: { steps, difficulty }, out }) => {
  expect(bossXp(steps, difficulty as BossDifficulty)).toBe(out);
});

test.each(cases.iso_week)("iso week: $name", ({ in: day, out }) => {
  expect(isoWeek(day)).toBe(out);
});

test.each(cases.tracker_day)("tracker day: $name", ({ in: i, out }) => {
  expect(trackerDayHit(i.direction, i.target, i.total, i.closed)).toBe(out);
});

test.each(cases.tracker_week)("tracker week: $name", ({ in: i, out }) => {
  expect(trackerWeekMet(i.tracker, i.days)).toBe(out);
});

test.each(cases.streak)("streak: $name", ({ in: i, out }) => {
  expect(streak(i.days, i.today, i.rest)).toEqual(out);
});

test.each(cases.armor)("armor: $name", ({ in: level, out }) => {
  expect(armorTier(level)).toBe(out);
});

test.each(cases.props)("props: $name", ({ in: level, out }) => {
  expect(props(level)).toEqual(out);
});

test.each(cases.chapter)("chapter: $name", ({ in: level, out }) => {
  expect(chapter(level)).toBe(out);
});

test.each(cases.class_chapter)("class chapter: $name", ({ in: { level, hero_class }, out }) => {
  expect(chapter(level, hero_class as HeroClass)).toBe(out);
});

test.each(cases.class_props)("class props: $name", ({ in: { level, hero_class }, out }) => {
  expect(props(level, hero_class as HeroClass)).toEqual(out);
});

test("a class the page doesn't know has the knight's words", () => {
  expect(chapter(5, "bard" as HeroClass)).toBe("Made camp");
  expect(props(5, "bard" as HeroClass)).toEqual(["tent"]);
});

test.each(cases.fire)("fire: $name", ({ in: i, out }) => {
  expect(fireSize(i.level, i.streak, i.best, i.boss_today)).toBe(out);
});
