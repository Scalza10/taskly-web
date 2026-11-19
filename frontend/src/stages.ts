// A task's stage (its status) as the screens show it: the List's chip, the Board's columns and
// buttons, the List's headline and the Focus screen's "Working on".
import type { Status, Task } from "./api";
import { checked, statusAfterCheck } from "./checklist";
import { dayIn, localDay } from "./due";
import type { TaskChange } from "./store";

// back: the stage a task can be sent back to (In progress → New, if it was started too soon).
export const STAGES: { status: Status; label: string; action: string; next: Status; back?: Status }[] = [
  { status: "new", label: "New", action: "Start", next: "progress" },
  { status: "progress", label: "In progress", action: "Finish", next: "done", back: "new" },
  { status: "done", label: "Done", action: "Reopen", next: "new" },
];

export function stage(status: Status) {
  return STAGES.find((s) => s.status === status)!;
}

// The change that moves a task to a stage (the List's round box, the Board's buttons, a card dropped
// on a column); none if it's there already. Finishing a repeating task names the next one, made
// here so this device's copy and the server's agree, and the day it was finished: in the task's
// time zone if it has a time, as its date and rule are.
export function statusChange(task: Task, status: Status, now = new Date()): TaskChange | undefined {
  if (task.status === status) return undefined;
  const body = { status, ...(status === "done" ? finishing(task, now) : {}) };
  return { method: "PATCH", path: `/api/tasks/${task.id}`, body };
}

// The change that ticks (or unticks) one step of a task's checklist. A tick that finishes a repeating
// task (the last one, as statusAfterCheck says) names the next one, like statusChange.
export function checkChange(task: Task, itemId: string, done: boolean, now = new Date()): TaskChange {
  const after = checked(task.checklist, itemId, done);
  const finishes = after !== undefined && statusAfterCheck(task.checklist, after, task.status) === "done";
  const body = { check: { id: itemId, done }, ...(finishes ? finishing(task, now) : {}) };
  return { method: "PATCH", path: `/api/tasks/${task.id}`, body };
}

// What finishing a task adds: for a repeating one, the next one's id and the day it was finished.
function finishing(task: Task, now: Date): { next_id?: string; finished_on?: string } {
  if (!task.repeat) return {};
  return {
    next_id: crypto.randomUUID(),
    finished_on: task.due_time && task.due_zone ? dayIn(task.due_zone, now) : localDay(now),
  };
}

const WORDS = ["", "One", "Two", "Three", "Four", "Five", "Six", "Seven", "Eight", "Nine"];

// "All clear.", "One thing to tend to.", "Four things to tend to.", "12 things to tend to."
export function headline(tasks: Task[]): string {
  const open = tasks.filter((task) => task.status !== "done").length;
  if (open === 0) return "All clear.";
  if (open === 1) return "One thing to tend to.";
  return `${WORDS[open] ?? open} things to tend to.`;
}

// The Today screen's: "All clear today.", "One thing for today.", "Four things for today.".
export function todayHeadline(open: number): string {
  if (open === 0) return "All clear today.";
  if (open === 1) return "One thing for today.";
  return `${WORDS[open] ?? open} things for today.`;
}

// The first task in progress, else the first new one.
export function workingOn(tasks: Task[]): Task | undefined {
  return tasks.find((task) => task.status === "progress") ?? tasks.find((task) => task.status === "new");
}

// The Focus screen's task: the one picked, if it's open in these tasks; else the one working on.
export function focusTask(tasks: Task[], picked: string | null): Task | undefined {
  return tasks.find((task) => task.id === picked && task.status !== "done") ?? workingOn(tasks);
}
