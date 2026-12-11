// A task's checklist: the bar (how much is ticked, on the List, Today and the Board), the editor, a
// row under a task on the List and Today like the notes, and the Board's dialog, which a click on a
// card opens with the same editor. In the editor: tick a step (which can move the task, see
// checklist.ts), click a step to rename it (Enter or leaving the field saves, Escape cancels), × removes
// it, and the field at the bottom adds one (Enter adds and stays, for typing several in a row; it takes
// the focus only while there are no steps, so opening a checklist to tick doesn't pop up a phone's keyboard).
import { Check, X } from "lucide-react";
import { useEffect, useRef, useState, type FormEvent, type KeyboardEvent } from "react";
import type { ChecklistItem, Task } from "./api";
import { CHECKLIST_MAX, ITEM_MAX, progress } from "./checklist";
import type { DraftStep } from "./draft";
import { checkChange, stage } from "./stages";
import { NotesText } from "./TaskNotes";
import type { Enqueue } from "./useLocal";

// A bar and "value/max": a checklist's steps ticked (ProgressBar) or a boss's HP (BossCard, class hp).
export function Meter({ value, max, label, className = "" }: { value: number; max: number; label: string; className?: string }) {
  const percent = max > 0 ? Math.min(100, Math.max(0, Math.round((value / max) * 100))) : 0;
  return (
    <span className={["progress", percent === 100 && "full", className].filter(Boolean).join(" ")}>
      <span className="progress-track" role="progressbar" aria-valuemin={0} aria-valuemax={max} aria-valuenow={value}
            aria-label={label}>
        <span className="progress-fill" style={{ width: `${percent}%` }} />
      </span>
      <span className="progress-count">{value}/{max}</span>
    </span>
  );
}

export function ProgressBar({ items, className = "" }: { items: ChecklistItem[]; className?: string }) {
  const { done, total } = progress(items);
  return <Meter value={done} max={total} label={`${done} of ${total} steps done`} className={className} />;
}

type Props = { task: Task; title: string; enqueue: Enqueue; onClose: () => void };

export function ChecklistEditor({ task, title, enqueue, onClose }: Props) {
  // The steps as this editor last sent them. Changes queued here but not yet back in task.checklist
  // would otherwise be lost by the next edit, which sends the whole list: so the task's list is taken
  // only when nothing from here is on its way (another device's change, after a sync).
  const [items, setItems] = useState(task.checklist);
  const sending = useRef(0);
  const [renaming, setRenaming] = useState<string | null>(null);
  const [adding, setAdding] = useState("");
  const cancelled = useRef(false);
  const path = `/api/tasks/${task.id}`;

  useEffect(() => {
    if (sending.current === 0) setItems(task.checklist);
  }, [task.checklist]);

  async function send(change: Parameters<Enqueue>[0], next: ChecklistItem[]) {
    setItems(next);
    sending.current += 1;
    try {
      await enqueue(change);
    } finally {
      sending.current -= 1;
    }
  }

  const edit = (next: ChecklistItem[]) => void send({ method: "PATCH", path, body: { checklist: next } }, next);
  const tick = (item: ChecklistItem) =>
    void send(checkChange({ ...task, checklist: items }, item.id, !item.done),
      items.map((i) => (i.id === item.id ? { ...i, done: !i.done } : i)));

  function add(event: FormEvent) {
    event.preventDefault();
    const text = adding.trim();
    if (!text || items.length >= CHECKLIST_MAX) return;
    setAdding("");
    edit([...items, { id: crypto.randomUUID(), text, done: false }]);
  }

  function rename(item: ChecklistItem, text: string) {
    setRenaming(null);
    if (cancelled.current) {
      cancelled.current = false;
      return;
    }
    const trimmed = text.trim();
    if (trimmed && trimmed !== item.text) edit(items.map((i) => (i.id === item.id ? { ...i, text: trimmed } : i)));
  }

  function onRenameKey(event: KeyboardEvent<HTMLInputElement>) {
    if (event.key === "Enter") event.currentTarget.blur();
    if (event.key === "Escape") {
      event.stopPropagation(); // Escape here cancels the rename, not the editor
      event.preventDefault(); // nor the Board's dialog
      cancelled.current = true;
      event.currentTarget.blur();
    }
  }

  return (
    <div className="checklist-editor" role="group" aria-label={`checklist of "${title}"`}
         onKeyDown={(e) => e.key === "Escape" && onClose()}>
      {items.length > 0 && <ProgressBar items={items} />}
      {items.length > 0 && (
        <ul className="checklist-items">
          {items.map((item) => (
            <li key={item.id} className={item.done ? "step done" : "step"}>
              <button type="button" className="check" role="checkbox" aria-checked={item.done} aria-label={`done: ${item.text}`}
                      onClick={() => tick(item)}>
                {item.done && <Check size={12} strokeWidth={3.5} aria-hidden="true" />}
              </button>
              {renaming === item.id ? (
                <input className="step-text" aria-label="step" defaultValue={item.text} maxLength={ITEM_MAX} autoFocus
                       onKeyDown={onRenameKey} onBlur={(e) => rename(item, e.currentTarget.value)} />
              ) : (
                <span className="step-text" onClick={() => setRenaming(item.id)}>{item.text}</span>
              )}
              <button type="button" className="delete" aria-label={`remove step "${item.text}"`}
                      onClick={() => edit(items.filter((i) => i.id !== item.id))}>
                <X size={16} aria-hidden="true" />
              </button>
            </li>
          ))}
        </ul>
      )}
      {items.length < CHECKLIST_MAX && (
        <form className="step-add" onSubmit={add}>
          <input aria-label="new step" placeholder={items.length ? "Add a step…" : "First step…"} value={adding}
                 onChange={(e) => setAdding(e.target.value)} maxLength={ITEM_MAX} autoFocus={task.checklist.length === 0} />
          <button type="submit" className="primary" disabled={!adding.trim()}>Add</button>
        </form>
      )}
      <div className="notes-actions">
        <button type="button" className="text" onClick={onClose}>Close</button>
        {items.length > 0 && <button type="button" className="text" onClick={() => edit([])}>Remove checklist</button>}
      </div>
    </div>
  );
}

// A new task's steps, in the add bar's section (AddTask.tsx): nothing is sent until the task is added,
// so no ticks; × removes a step, the field adds one (Enter adds and stays, for typing several in a row).
// Also a new boss's (BossForm.tsx). focus: whether the field takes the focus as it opens.
type DraftProps = { steps: DraftStep[]; onChange: (steps: DraftStep[]) => void; label?: string; focus?: boolean };

export function DraftSteps({ steps, onChange, label = "checklist of the new task", focus = true }: DraftProps) {
  const [adding, setAdding] = useState("");

  function add(event: FormEvent) {
    event.preventDefault();
    const text = adding.trim();
    if (!text || steps.length >= CHECKLIST_MAX) return;
    setAdding("");
    onChange([...steps, { id: crypto.randomUUID(), text }]);
  }

  return (
    <div className="checklist-editor" role="group" aria-label={label}>
      {steps.length > 0 && (
        <ul className="checklist-items">
          {steps.map((step) => (
            <li key={step.id} className="step">
              <span className="step-bullet" aria-hidden="true" />
              <span className="step-text">{step.text}</span>
              <button type="button" className="delete" aria-label={`remove step "${step.text}"`}
                      onClick={() => onChange(steps.filter((s) => s.id !== step.id))}>
                <X size={16} aria-hidden="true" />
              </button>
            </li>
          ))}
        </ul>
      )}
      {steps.length < CHECKLIST_MAX && (
        <form className="step-add" onSubmit={add}>
          <input aria-label="new step" placeholder={steps.length ? "Add a step…" : "First step…"} value={adding}
                 onChange={(e) => setAdding(e.target.value)} maxLength={ITEM_MAX} autoFocus={focus} />
          <button type="submit" className="primary" disabled={!adding.trim()}>Add step</button>
        </form>
      )}
    </div>
  );
}

// The Board's: a card's title, stage and notes, and its checklist to tick and edit. Escape, Close, ×
// or a click outside closes it.
export function ChecklistDialog({ task, enqueue, onClose }: { task: Task; enqueue: Enqueue; onClose: () => void }) {
  const dialog = useRef<HTMLDialogElement>(null);
  const heading = `dialog-title-${task.id}`;

  useEffect(() => {
    const shown = dialog.current;
    shown?.showModal();
    return () => shown?.close();
  }, []);

  return (
    <dialog
      ref={dialog}
      className="checklist-dialog"
      aria-labelledby={heading}
      onCancel={(e) => {
        e.preventDefault(); // closed by unmounting, so React and the dialog agree
        onClose();
      }}
      onClick={(e) => e.target === e.currentTarget && onClose()} // the backdrop
    >
      <div className="dialog-body">
        <div className="dialog-head">
          <h2 id={heading}>{task.title}</h2>
          <button type="button" className="delete" aria-label="close" onClick={onClose}>
            <X size={18} aria-hidden="true" />
          </button>
        </div>
        <span className={`chip chip-${task.status}`}>{stage(task.status).label}</span>
        {task.notes && <p className="card-notes"><NotesText text={task.notes} /></p>}
        <ChecklistEditor task={task} title={task.title} enqueue={enqueue} onClose={onClose} />
      </div>
    </dialog>
  );
}
