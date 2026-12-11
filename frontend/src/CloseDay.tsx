// Closing the day, the evening's debrief: what happens to each quest still open (tomorrow, another day, or
// dropped; the task itself always stays), how much of each "at most" tracker the day took, and a line
// about it. A closed day can't be opened again, so the form says so. It needs a connection.
import { useState, type FormEvent } from "react";
import type { Game, Task } from "./api";
import { addDays } from "./due";
import { closeBody, defaultFate, toReport, undecided, type Fate } from "./questEdit";
import { Field, FormActions } from "./QuestFields";
import { howMuch, trackerSoFar } from "./questText";
import { useGameCall } from "./useGameCall";

type Props = { game: Game; tasks: Map<string, Task>; onClose: () => void };

const FATES: [Fate["outcome"], string][] = [["carry", "Tomorrow"], ["reschedule", "Another day"], ["drop", "Drop"]];

export function CloseDay({ game, tasks, onClose }: Props) {
  const { day } = game.day;
  const [fates, setFates] = useState<Record<string, Fate>>({});
  const [amounts, setAmounts] = useState<Record<string, string>>({});
  const [summary, setSummary] = useState("");
  const server = useGameCall();
  const open = undecided(game);
  const fateOf = (id: string) => fates[id] ?? defaultFate(day);
  const decide = (id: string, change: Partial<Fate>) => setFates({ ...fates, [id]: { ...fateOf(id), ...change } });
  const ready = open.every(({ task_id }) => fateOf(task_id).outcome !== "reschedule" || fateOf(task_id).date !== "");

  async function close(event: FormEvent) {
    event.preventDefault();
    if (await server.call("POST", `/api/game/days/${day}/close`, closeBody(game, fates, amounts, summary))) onClose();
  }

  return (
    <form className="quest-form" aria-label="close the day" onSubmit={close} autoComplete="off">
      {open.length > 0 && (
        <ul className="fates">
          {open.map(({ task_id, title }) => {
            const fate = fateOf(task_id);
            // Moving it to a day changes the task, so not for one on a list that's no longer yours.
            const offered = FATES.filter(([outcome]) => outcome !== "reschedule" || tasks.has(task_id));
            return (
              <li key={task_id} className="fate">
                <span className="fate-title">{title}</span>
                <span className="fate-choices" role="group" aria-label={`what happens to "${title}"`}>
                  {offered.map(([outcome, label]) => (
                    <button key={outcome} type="button" className="toggle" aria-pressed={fate.outcome === outcome}
                      onClick={() => decide(task_id, { outcome })}>{label}</button>
                  ))}
                  {fate.outcome === "reschedule" && (
                    <input type="date" aria-label={`new day of "${title}"`} value={fate.date} min={addDays(day, 1)} required
                      onChange={(e) => decide(task_id, { date: e.target.value })} />
                  )}
                </span>
              </li>
            );
          })}
        </ul>
      )}
      {toReport(game).map((t) => (
        <Field key={t.id} label={`${t.name}: ${howMuch(t.unit)} to add? (${trackerSoFar(t)})`}>
          <input type="number" inputMode="numeric" min={0} max={100000} step={1} placeholder="0" value={amounts[t.id] ?? ""}
            onChange={(e) => setAmounts({ ...amounts, [t.id]: e.target.value })} />
        </Field>
      ))}
      <Field label="A line about the day (optional)">
        <textarea rows={2} maxLength={400} value={summary} onChange={(e) => setSummary(e.target.value)} />
      </Field>
      <p className="hint">A closed day stays closed. Dropping a quest keeps its task.</p>
      <FormActions save="Close the day" ready={ready} server={server} onCancel={onClose} />
    </form>
  );
}
