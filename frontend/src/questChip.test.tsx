import { renderToStaticMarkup } from "react-dom/server";
import { expect, test } from "vitest";
import type { Task } from "./api";
import { QuestChip } from "./QuestChip";
import type { QuestMarks } from "./questMarks";

const task = (extra: Partial<Task> = {}) => ({ id: "t1", title: "Taxes", status: "new", ...extra }) as Task;
const marks = (extra: Partial<QuestMarks> = {}): QuestMarks => ({ quests: new Map(), bosses: new Set(), day: "2026-12-10", ...extra });
const draw = (t: Task, m: QuestMarks) => renderToStaticMarkup(<QuestChip task={t} name="Taxes (Home)" marks={m} enqueue={async () => {}} />);

test("an open task offers to become one of today's quests", () => {
  const html = draw(task(), marks());
  expect(html).toContain('aria-label="add &quot;Taxes (Home)&quot; to today&#x27;s quests"');
  expect(html).toContain('aria-pressed="false"');
  expect(html).not.toContain(">Quest<");
});

test("a quest says so and can be taken off", () => {
  const html = draw(task(), marks({ quests: new Map([["t1", "open"]]) }));
  expect(html).toContain("Quest");
  expect(html).toContain('aria-pressed="true"');
  expect(html).toContain('aria-label="take &quot;Taxes (Home)&quot; off today&#x27;s quests"');
});

test("a done quest, or one on a closed day, is only marked", () => {
  const done = draw(task({ status: "done" }), marks({ quests: new Map([["t1", "done"]]) }));
  const closed = draw(task(), marks({ quests: new Map([["t1", "open"]]), day: null }));
  for (const html of [done, closed]) {
    expect(html).toContain("Quest");
    expect(html).not.toContain("<button");
  }
});

test("a boss is marked, and can be a quest too", () => {
  const html = draw(task(), marks({ bosses: new Set(["t1"]), quests: new Map([["t1", "open"]]) }));
  expect(html).toContain("Boss");
  expect(html).toContain("Quest");
});

test("nothing shows on a finished plain task, or when the day can't change", () => {
  expect(draw(task({ status: "done" }), marks())).toBe("");
  expect(draw(task(), marks({ day: null }))).toBe("");
});
