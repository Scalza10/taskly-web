// A task's checklist: steps ticked off one by one. Ticking moves the task as the server does
// (taskly/checklist.py; both are tested on checklist.cases.json): the first tick on a new task starts
// it, the last one finishes it, and unticking a complete checklist reopens a finished task. Adding,
// renaming or removing steps never moves it, and a task finished by hand keeps its steps as they are.
import type { ChecklistItem, Status } from "./api";

export const ITEM_MAX = 200; // characters in a step, as the server allows
export const CHECKLIST_MAX = 50; // steps in a checklist

const complete = (items: ChecklistItem[]) => items.length > 0 && items.every((item) => item.done);
const ticked = (items: ChecklistItem[]) => items.filter((item) => item.done).length;

// The status a task takes when one of its steps is ticked or unticked (before → after); undefined if it stays.
export function statusAfterCheck(before: ChecklistItem[], after: ChecklistItem[], status: Status): Status | undefined {
  if (!complete(before) && complete(after) && status !== "done") return "done";
  if (complete(before) && !complete(after) && status === "done") return ticked(after) ? "progress" : "new";
  if (status === "new" && ticked(after) > ticked(before)) return "progress";
  return undefined;
}

// The checklist with one step ticked or unticked; undefined if the step isn't there (any more).
export function checked(items: ChecklistItem[], id: string, done: boolean): ChecklistItem[] | undefined {
  if (!items.some((item) => item.id === id)) return undefined;
  return items.map((item) => (item.id === id ? { ...item, done } : item));
}

// The same steps, none ticked: a repeating task's next one.
export function fresh(items: ChecklistItem[]): ChecklistItem[] {
  return items.map((item) => ({ ...item, done: false }));
}

// What the bar shows: 2 of 5, 40%.
export function progress(items: ChecklistItem[]): { done: number; total: number; percent: number } {
  const done = ticked(items);
  return { done, total: items.length, percent: items.length ? Math.round((done / items.length) * 100) : 0 };
}
