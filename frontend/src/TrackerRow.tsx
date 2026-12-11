// A tracker: its goal, what's logged so far in its period, and +1, or a field for any amount where it's
// counted in minutes, reps or pages (queued, so both work offline). After either, Undo takes
// it back for 5 seconds. An "at most" tracker (minutes on Reels, say) is reported when the day closes
// (CloseDay.tsx), so from debrief_at until then it shows that instead. The pencil opens TrackerForm.tsx.
import { Check, Pencil, Plus, Undo2 } from "lucide-react";
import { useEffect, useState, type FormEvent } from "react";
import type { GameArea, Tracker } from "./api";
import { trackerLog } from "./gameView";
import { wholeNumber } from "./questEdit";
import { afterDebrief, howMuch, trackerGoal, trackerSoFar } from "./questText";
import { TrackerForm } from "./TrackerForm";
import type { Enqueue } from "./useLocal";

const UNDO_MS = 5000;

type Props = { tracker: Tracker; areas: GameArea[]; debriefAt: string; dayClosed: boolean; now: Date; online: boolean; enqueue: Enqueue };

export function TrackerRow({ tracker, areas, debriefAt, dayClosed, now, online, enqueue }: Props) {
  const [last, setLast] = useState<{ at: number; amount: number } | null>(null); // the last log, while Undo shows
  const [typed, setTyped] = useState("");
  const [editing, setEditing] = useState(false);

  useEffect(() => {
    if (!last) return;
    const timer = window.setTimeout(() => setLast(null), UNDO_MS);
    return () => window.clearTimeout(timer);
  }, [last]);

  function add(amount: number) {
    const at = new Date();
    void enqueue(trackerLog(tracker.id, amount, at));
    setLast({ at: at.getTime(), amount });
  }

  function addTyped(event: FormEvent) {
    event.preventDefault();
    const amount = wholeNumber(typed);
    if (!amount) return;
    add(amount);
    setTyped("");
  }

  function undo() {
    if (!last) return;
    setLast(null);
    void enqueue(trackerLog(tracker.id, -last.amount, new Date(last.at))); // on the log's day, even just past midnight
  }

  if (editing) {
    return <li className="tracker-row"><TrackerForm tracker={tracker} areas={areas} onClose={() => setEditing(false)} /></li>;
  }

  const met = tracker.period === "week" ? tracker.week_met : tracker.day_hit;
  const debrief = tracker.direction === "at_most" && !dayClosed && afterDebrief(now, debriefAt);
  const byAmount = tracker.unit !== "count" && tracker.unit !== "yesno";
  return (
    <li className="tracker-row">
      <div className="tracker-text">
        <span className="tracker-name">
          {tracker.name}
          {met && <Check className="tracker-met" size={15} strokeWidth={3} aria-label="goal met" />}
        </span>
        <span className="tracker-goal">{trackerSoFar(tracker)} · {trackerGoal(tracker)}</span>
      </div>
      {debrief ? (
        <span className="tracker-debrief">add it when you close the day</span>
      ) : (
        <span className="tracker-actions">
          {last && (
            <button type="button" className="text" onClick={undo} aria-label={`undo +${last.amount} on ${tracker.name}`}>
              <Undo2 size={14} aria-hidden="true" /> Undo
            </button>
          )}
          {byAmount ? (
            <form className="tracker-log" onSubmit={addTyped} autoComplete="off">
              <input type="number" inputMode="numeric" min={1} max={100000} step={1} placeholder="0" value={typed}
                aria-label={`${howMuch(tracker.unit)} on ${tracker.name}`} onChange={(e) => setTyped(e.target.value)} />
              <button type="submit" className="action plus-one" disabled={!wholeNumber(typed)} aria-label={`add to ${tracker.name}`}>
                <Plus size={15} aria-hidden="true" />
              </button>
            </form>
          ) : (
            <button type="button" className="action plus-one" onClick={() => add(1)} aria-label={`+1 on ${tracker.name}`}>
              <Plus size={15} aria-hidden="true" />1
            </button>
          )}
        </span>
      )}
      {online && (
        <button type="button" className="delete" aria-label={`change ${tracker.name}`} title="Change" onClick={() => setEditing(true)}>
          <Pencil aria-hidden="true" />
        </button>
      )}
    </li>
  );
}
