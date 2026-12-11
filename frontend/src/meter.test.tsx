import { renderToStaticMarkup } from "react-dom/server";
import { expect, test } from "vitest";
import { Meter, ProgressBar } from "./TaskChecklist";

const items = [true, true, false, false, false].map((done, i) => ({ id: `s${i}`, text: `step ${i}`, done }));

test("a checklist's bar says 2/5 and what that means", () => {
  const html = renderToStaticMarkup(<ProgressBar items={items} />);
  expect(html).toContain(">2/5<");
  expect(html).toContain('aria-label="2 of 5 steps done"');
  expect(html).toContain('role="progressbar"');
  expect(html).toContain('aria-valuenow="2"');
  expect(html).toContain('aria-valuemax="5"');
  expect(html).toContain("width:40%");
  expect(html).not.toContain(" full");
});

test("a full checklist's bar is marked full", () => {
  const html = renderToStaticMarkup(<ProgressBar items={items.map((i) => ({ ...i, done: true }))} />);
  expect(html).toContain('class="progress full"');
  expect(html).toContain(">5/5<");
});

test("the meter takes any numbers, a label and a class", () => {
  const html = renderToStaticMarkup(<Meter value={3} max={4} label="HP 3/4" className="hp" />);
  expect(html).toContain('class="progress hp"');
  expect(html).toContain('aria-label="HP 3/4"');
  expect(html).toContain('aria-valuenow="3"');
  expect(html).toContain('aria-valuemax="4"');
  expect(html).toContain("width:75%");
  expect(html).toContain(">3/4<");
});

test("an empty meter draws nothing filled and never divides by zero", () => {
  const html = renderToStaticMarkup(<Meter value={0} max={0} label="HP 0/0" />);
  expect(html).toContain("width:0%");
});
