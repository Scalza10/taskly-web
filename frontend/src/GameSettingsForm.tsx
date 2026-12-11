// How the game runs: quests a day, side quests a day, when the day's debrief is due and the weekdays the
// streak rests. Nudges, quiet hours and the season are for an agent, so they aren't here. It needs a
// connection.
import { useState, type FormEvent } from "react";
import type { Game, Weekday } from "./api";
import { Field, FormActions, Select } from "./QuestFields";
import { useGameCall } from "./useGameCall";

const DAYS: [Weekday, string][] = [
  ["mon", "Monday"], ["tue", "Tuesday"], ["wed", "Wednesday"], ["thu", "Thursday"], ["fri", "Friday"], ["sat", "Saturday"], ["sun", "Sunday"],
];
const numbers = (from: number, to: number): [string, string][] =>
  Array.from({ length: to - from + 1 }, (_, i) => [String(from + i), String(from + i)]);

export function GameSettingsForm({ game, onClose }: { game: Game; onClose: () => void }) {
  const [quests, setQuests] = useState(String(game.daily_quest_count));
  const [sides, setSides] = useState(String(game.settings.encounters_per_day));
  const [debrief, setDebrief] = useState(game.settings.debrief_at);
  const [rest, setRest] = useState(game.settings.rest_days);
  const server = useGameCall();

  async function save(event: FormEvent) {
    event.preventDefault();
    const settings = { encounters_per_day: Number(sides), debrief_at: debrief, rest_days: rest };
    if (await server.call("PATCH", "/api/game/settings", { daily_quest_count: Number(quests), settings })) onClose();
  }

  return (
    <form className="quest-form" aria-label="game settings" onSubmit={save}>
      <div className="fields">
        <Field label="Quests a day"><Select value={quests} options={numbers(1, 10)} onChange={setQuests} /></Field>
        <Field label="Side quests a day"><Select value={sides} options={numbers(0, 2)} onChange={setSides} /></Field>
        <Field label="Close the day at"><input type="time" value={debrief} onChange={(e) => setDebrief(e.target.value)} required /></Field>
      </div>
      <div>
        <h3 className="quest-subhead">Days off (the streak waits)</h3>
        <span className="weekdays" role="group" aria-label="days off">
          {DAYS.map(([day, name]) => (
            <button key={day} type="button" className="weekday" aria-pressed={rest.includes(day)} aria-label={name} title={name}
              onClick={() => setRest(rest.includes(day) ? rest.filter((d) => d !== day) : [...rest, day])}>{name[0]}</button>
          ))}
        </span>
      </div>
      <FormActions save="Save" ready={debrief !== ""} server={server} onCancel={onClose} />
    </form>
  );
}
