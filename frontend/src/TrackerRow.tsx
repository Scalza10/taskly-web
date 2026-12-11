// A tracker: its goal, what's logged so far in its period, and +1 (queued, so it works offline). After a
// +1, Undo takes it back (a -1) for 5 seconds. An "at most" tracker (minutes on Reels, say) is reported in
// the evening debrief instead, so from debrief_at on it shows that rather than +1.
import { Check, Plus, Undo2 } from "lucide-react";
import { useEffect, useState } from "react";
import type { Tracker } from "./api";
import { trackerLog } from "./gameView";
import { afterDebrief, trackerGoal, trackerSoFar } from "./questText";
import type { Enqueue } from "./useLocal";

const UNDO_MS = 5000;

type Props = { tracker: Tracker; debriefAt: string; now: Date; enqueue: Enqueue };

export function TrackerRow({ tracker, debriefAt, now, enqueue }: Props) {
  const [undoable, setUndoable] = useState(0); // when the last +1 was made, while Undo shows; 0 when not

  useEffect(() => {
    if (!undoable) return;
    const timer = window.setTimeout(() => setUndoable(0), UNDO_MS);
    return () => window.clearTimeout(timer);
  }, [undoable]);

  function add() {
    const at = new Date();
    void enqueue(trackerLog(tracker.id, 1, at));
    setUndoable(at.getTime());
  }

  function undo() {
    setUndoable(0);
    void enqueue(trackerLog(tracker.id, -1, new Date(undoable))); // on the +1's day, even just past midnight
  }

  const met = tracker.period === "week" ? tracker.week_met : tracker.day_hit;
  const debrief = tracker.direction === "at_most" && afterDebrief(now, debriefAt);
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
        <span className="tracker-debrief">report in the debrief</span>
      ) : (
        <span className="tracker-actions">
          {undoable > 0 && (
            <button type="button" className="text" onClick={undo} aria-label={`undo +1 on ${tracker.name}`}>
              <Undo2 size={14} aria-hidden="true" /> Undo
            </button>
          )}
          <button type="button" className="action plus-one" onClick={add} aria-label={`+1 on ${tracker.name}`}>
            <Plus size={15} aria-hidden="true" />1
          </button>
        </span>
      )}
    </li>
  );
}
