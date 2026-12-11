// A new tracker, or a change to one (or its removal: what was logged stays, and making one with the same
// name brings it back). It needs a connection.
import { useState, type FormEvent } from "react";
import type { GameArea, Tracker } from "./api";
import { trackerAreaId, wholeNumber } from "./questEdit";
import { areaOptions, AskTwice, Field, FormActions, Select } from "./QuestFields";
import { useGameCall } from "./useGameCall";

type Props = { tracker?: Tracker; areas: GameArea[]; onClose: () => void };
type Unit = Tracker["unit"];
type Direction = Tracker["direction"];
type Period = Tracker["period"];

const UNITS: [Unit, string][] = [["count", "Times"], ["minutes", "Minutes"], ["reps", "Reps"], ["pages", "Pages"], ["yesno", "Yes or no"]];
const DIRECTIONS: [Direction, string][] = [["at_least", "At least"], ["at_most", "At most"]];
const PERIODS: [Period, string][] = [["day", "Day"], ["week", "Week"]];
const WEEK_DAYS = ["1", "2", "3", "4", "5", "6", "7"].map((n): [string, string] => [n, n]);

export function TrackerForm({ tracker, areas, onClose }: Props) {
  const [name, setName] = useState(tracker?.name ?? "");
  const [unit, setUnit] = useState<Unit>(tracker?.unit ?? "count");
  const [direction, setDirection] = useState<Direction>(tracker?.direction ?? "at_least");
  const [target, setTarget] = useState(String(tracker?.target ?? 1));
  const [period, setPeriod] = useState<Period>(tracker?.period ?? "day");
  const [weekDays, setWeekDays] = useState(String(tracker?.week_days ?? 5));
  const [area, setArea] = useState(tracker ? trackerAreaId(tracker, areas) : "");
  const server = useGameCall();
  const yesno = unit === "yesno"; // always "at least once"
  const goal = yesno ? 1 : wholeNumber(target);
  const path = tracker ? `/api/trackers/${tracker.id}` : "/api/trackers";

  async function save(event: FormEvent) {
    event.preventDefault();
    const body = {
      name: name.trim(), unit, direction: yesno ? "at_least" : direction, target: goal, period, area_id: area || null,
      ...(period === "day" && { week_days: Number(weekDays) }),
    };
    if (await server.call(tracker ? "PATCH" : "POST", path, body)) onClose();
  }

  async function remove() {
    if (await server.call("PATCH", path, { archived: true })) onClose();
  }

  return (
    <form className="quest-form" aria-label={tracker ? `change ${tracker.name}` : "new tracker"} onSubmit={save} autoComplete="off">
      <Field label="Habit">
        <input value={name} onChange={(e) => setName(e.target.value)} maxLength={60} placeholder="Reading, walking, phone time…" required autoFocus={!tracker} />
      </Field>
      <div className="fields">
        <Field label="Counted in"><Select value={unit} options={UNITS} onChange={(v) => setUnit(v as Unit)} /></Field>
        {!yesno && <Field label="Goal"><Select value={direction} options={DIRECTIONS} onChange={(v) => setDirection(v as Direction)} /></Field>}
        {!yesno && (
          <Field label="How much">
            <input type="number" inputMode="numeric" min={1} max={100000} step={1} value={target} onChange={(e) => setTarget(e.target.value)} required />
          </Field>
        )}
        <Field label="Every"><Select value={period} options={PERIODS} onChange={(v) => setPeriod(v as Period)} /></Field>
        {period === "day" && <Field label="Days a week"><Select value={weekDays} options={WEEK_DAYS} onChange={setWeekDays} /></Field>}
        {areas.length > 0 && <Field label="Counts for"><Select value={area} options={areaOptions(areas)} onChange={setArea} /></Field>}
      </div>
      <FormActions save={tracker ? "Save" : "Add tracker"} ready={!!name.trim() && !!goal} server={server} onCancel={onClose}>
        {tracker && <AskTwice verb="Remove" question={`Remove "${tracker.name}"?`} busy={server.busy} onYes={() => void remove()} />}
      </FormActions>
    </form>
  );
}
