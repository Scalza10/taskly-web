// The small pieces the Quest screen's forms share: a labelled field, a select, the area and list pickers,
// the existing tasks to pick from, a removal asked twice, and a form's buttons with what went wrong.
import { ChevronDown } from "lucide-react";
import { useState, type ReactNode } from "react";
import type { GameArea, TaskList } from "./api";
import type { Choice } from "./questEdit";
import { areaLabel } from "./questText";
import type { GameCall } from "./useGameCall";

export { areaLabel }; // it lives in questText.ts, which stays free of React; the forms still import it from here

export function Field({ label, children }: { label: string; children: ReactNode }) {
  return <label className="field"><span className="field-label">{label}</span>{children}</label>;
}

type SelectProps = { value: string; options: [value: string, label: string][]; onChange: (value: string) => void; label?: string; disabled?: boolean };

// label: for one that stands alone (in a Field the field's own label names it).
export function Select({ value, options, onChange, label, disabled }: SelectProps) {
  return (
    <span className="select">
      <select aria-label={label} value={value} disabled={disabled} onChange={(e) => onChange(e.target.value)}>
        {options.map(([option, text]) => <option key={option} value={option}>{text}</option>)}
      </select>
      <ChevronDown size={14} strokeWidth={2.5} aria-hidden="true" />
    </span>
  );
}

export function areaOptions(areas: GameArea[], none = "No area"): [string, string][] {
  return [["", none], ...areas.map((a): [string, string] => [a.id, areaLabel(a)])];
}

export function listOptions(lists: TaskList[]): [string, string][] {
  return lists.map((list) => [list.id, list.name]);
}

// Existing tasks: tapping one picks it.
type ChoicesProps = { choices: Choice[]; showList: boolean; verb: string; onPick: (choice: Choice) => void };

export function TaskChoices({ choices, showList, verb, onPick }: ChoicesProps) {
  if (choices.length === 0) return null;
  return (
    <div>
      <h3 className="quest-subhead">Or pick a task you have</h3>
      <ul className="choices">
        {choices.map((choice) => (
          <li key={choice.task.id}>
            <button type="button" className="choice" aria-label={`${verb} "${choice.task.title}"`} onClick={() => onPick(choice)}>
              <span className="choice-title">{choice.task.title}</span>
              {showList && <span className="list-tag">{choice.list.name}</span>}
            </button>
          </li>
        ))}
      </ul>
    </div>
  );
}

// "Remove", then "Remove it? Remove / Keep", in place (no confirm()).
export function AskTwice({ verb, question, busy, onYes }: { verb: string; question: string; busy: boolean; onYes: () => void }) {
  const [asking, setAsking] = useState(false);
  if (!asking) return <button type="button" className="text" onClick={() => setAsking(true)}>{verb}</button>;
  return (
    <span className="ask" role="group" aria-label={question}>
      <span>{question}</span>
      <button type="button" className="text" disabled={busy} onClick={onYes}>{verb}</button>
      <button type="button" className="text" onClick={() => setAsking(false)}>Keep</button>
    </span>
  );
}

type ActionsProps = { save: string; ready: boolean; server: GameCall; onSave?: () => void; onCancel: () => void; children?: ReactNode };

// onSave: where the form isn't a <form> (one holding the checklist's own can't be); else the button submits it.
export function FormActions({ save, ready, server, onSave, onCancel, children }: ActionsProps) {
  return (
    <>
      {server.error && <p className="error" role="alert">{server.error}</p>}
      <div className="form-actions">
        <button type={onSave ? "button" : "submit"} className="primary" disabled={!ready || server.busy} onClick={onSave}>
          {server.busy ? "Saving…" : save}
        </button>
        <button type="button" className="text" onClick={onCancel}>Cancel</button>
        {children}
      </div>
    </>
  );
}
