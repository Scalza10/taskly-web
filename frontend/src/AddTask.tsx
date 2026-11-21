// The add bar, on the List and Today screens. Once a title is typed, a section opens under it with
// the new task's due date (and repeat: the task rows' DuePicker), notes and checklist, one open at a
// time; it stays while anything is in it and closes as the task is added. Enter in the title adds
// it, as does Ctrl+Enter in the notes. defaultDay: the due date it gets unless another is picked
// (Today and the List's "Due today" add tasks due today, so they don't vanish as they're added).
// The device picks the task's id. The bar and the section stay at the top while the page scrolls.
import { CalendarDays, CalendarPlus, ListChecks, NotebookPen, NotebookText, Plus, Repeat } from "lucide-react";
import { useRef, useState, type FormEvent, type KeyboardEvent, type ReactNode } from "react";
import { deviceZone, dueOf, localDay } from "./due";
import { DuePicker } from "./DuePicker";
import { draftDue, draftOpen, emptyDraft, newTaskBody, type Draft } from "./draft";
import { NOTES_MAX } from "./notes";
import { describeRule } from "./repeat";
import { DraftSteps } from "./TaskChecklist";
import { useHeightVar } from "./useHeightVar";
import type { Enqueue } from "./useLocal";

type Panel = "due" | "notes" | "checklist" | null;
type Props = {
  listId: string | null; label: string; placeholder: string; defaultDay: string | null;
  now: Date; wide: boolean; enqueue: Enqueue; picker?: ReactNode;
};

export function AddTask({ listId, label, placeholder, defaultDay, now, wide, enqueue, picker }: Props) {
  const [draft, setDraft] = useState<Draft>(emptyDraft);
  const [panel, setPanel] = useState<Panel>(null);
  const titleInput = useRef<HTMLInputElement>(null);
  const pinned = useHeightVar("--stick-add"); // style.css, "Pinned"
  const change = (more: Partial<Draft>) => setDraft((d) => ({ ...d, ...more }));
  const toggle = (which: Panel) => setPanel(panel === which ? null : which);

  async function add(event?: FormEvent) {
    event?.preventDefault();
    if (!draft.title.trim() || !listId) return;
    const body = newTaskBody(draft, { id: crypto.randomUUID(), listId, defaultDay, zone: deviceZone() });
    await enqueue({ method: "POST", path: "/api/tasks", body });
    setDraft(emptyDraft());
    setPanel(null);
    titleInput.current?.focus();
  }

  function onNotesKeyDown(event: KeyboardEvent<HTMLTextAreaElement>) {
    if (event.key === "Enter" && (event.ctrlKey || event.metaKey)) {
      event.preventDefault();
      void add();
    }
    if (event.key === "Escape") setPanel(null);
  }

  const dueValue = draftDue(draft, defaultDay);
  const due = dueValue
    ? dueOf({ due_date: dueValue.date, due_time: dueValue.time, due_zone: dueValue.time ? deviceZone() : null, status: "new" }, now)
    : undefined;
  const repeats = dueValue?.repeat ? describeRule(dueValue.repeat) : undefined;
  const notes = draft.notes.trim() !== "";
  const steps = draft.steps.length;
  const name = draft.title.trim() || "the new task";

  return (
    <div className="add-form" ref={pinned}>
      <form className="add-bar" onSubmit={add} autoComplete="off">
        <input ref={titleInput} name="title" aria-label={label} value={draft.title} onChange={(e) => change({ title: e.target.value })}
          maxLength={500} placeholder={placeholder} />
        {picker}
        <button type="submit" className="primary add" aria-label={wide ? undefined : "Add"}>
          <Plus size={wide ? 18 : 20} strokeWidth={2.5} aria-hidden="true" />
          {wide && "Add"}
        </button>
      </form>
      {draftOpen(draft) && (
        <div className="add-extras" role="group" aria-label="due date, notes and checklist of the new task">
          <div className="add-chips">
            <button type="button" className={due ? `add-chip has due-${due.kind}` : "add-chip"} aria-expanded={panel === "due"}
              title={due ? (repeats ? `${due.full} · ${repeats}` : due.full) : undefined} onClick={() => toggle("due")}>
              {due ? <CalendarDays aria-hidden="true" /> : <CalendarPlus aria-hidden="true" />}
              {due ? due.label : "Due date"}
              {due && repeats && <Repeat aria-hidden="true" />}
            </button>
            <button type="button" className={notes ? "add-chip has" : "add-chip"} aria-expanded={panel === "notes"} onClick={() => toggle("notes")}>
              {notes ? <NotebookText aria-hidden="true" /> : <NotebookPen aria-hidden="true" />}
              Notes
            </button>
            <button type="button" className={steps ? "add-chip has" : "add-chip"} aria-expanded={panel === "checklist"}
              onClick={() => toggle("checklist")}>
              <ListChecks aria-hidden="true" />
              Checklist
              {steps > 0 && <span className="add-chip-count">{steps}</span>}
            </button>
          </div>
          {panel === "due" && (
            <DuePicker title={name} value={dueValue} today={localDay(now)} onCancel={() => setPanel(null)}
              onPick={(picked) => { change({ due: picked }); setPanel(null); }} />
          )}
          {panel === "notes" && (
            <textarea className="add-notes" aria-label="notes of the new task" value={draft.notes} onChange={(e) => change({ notes: e.target.value })}
              onKeyDown={onNotesKeyDown} maxLength={NOTES_MAX} rows={3} placeholder="Notes: links, details…" autoFocus />
          )}
          {panel === "checklist" && <DraftSteps steps={draft.steps} onChange={(next) => change({ steps: next })} />}
        </div>
      )}
    </div>
  );
}
