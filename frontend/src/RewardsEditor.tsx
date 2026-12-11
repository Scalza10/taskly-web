// Your own rewards: a treat at a level, the hero's or an area's. The server takes the whole list each time
// (questEdit.rewardsBody) and keeps the claims of the ones that stay. It needs a connection.
import { X } from "lucide-react";
import { useState, type FormEvent } from "react";
import type { Game } from "./api";
import { rewardsBody, wholeNumber } from "./questEdit";
import { areaOptions, Field, Select } from "./QuestFields";
import { useGameCall } from "./useGameCall";

const PATH = "/api/game/settings";

export function RewardsEditor({ game, onClose }: { game: Game; onClose: () => void }) {
  const [text, setText] = useState("");
  const [level, setLevel] = useState(String(game.hero.level + 1));
  const [area, setArea] = useState("");
  const server = useGameCall();
  const at = wholeNumber(level);

  async function add(event: FormEvent) {
    event.preventDefault();
    if (!at) return;
    const reward = { level: at, area: area || null, text: text.trim() };
    if (await server.call("PATCH", PATH, rewardsBody(game.rewards, { add: reward }))) setText("");
  }

  return (
    <form className="quest-form" aria-label="rewards" onSubmit={add} autoComplete="off">
      {game.rewards.length > 0 && (
        <ul className="choices">
          {game.rewards.map((r) => (
            <li key={r.id} className="picked">
              <span className="choice-title">{r.text}</span>
              <button type="button" className="delete" aria-label={`remove the reward "${r.text}"`} disabled={server.busy}
                onClick={() => void server.call("PATCH", PATH, rewardsBody(game.rewards, { remove: r.id }))}>
                <X aria-hidden="true" />
              </button>
            </li>
          ))}
        </ul>
      )}
      <Field label="New reward">
        <input value={text} onChange={(e) => setText(e.target.value)} maxLength={200} placeholder="A treat worth waiting for" />
      </Field>
      <div className="fields">
        <Field label="At level">
          <input type="number" inputMode="numeric" min={2} max={1000} step={1} value={level} onChange={(e) => setLevel(e.target.value)} />
        </Field>
        {game.areas.length > 0 && <Field label="Level of"><Select value={area} options={areaOptions(game.areas, "The hero")} onChange={setArea} /></Field>}
      </div>
      {server.error && <p className="error" role="alert">{server.error}</p>}
      <div className="form-actions">
        <button type="submit" className="primary" disabled={!text.trim() || !at || at < 2 || server.busy}>Add reward</button>
        <button type="button" className="text" onClick={onClose}>Done</button>
      </div>
    </form>
  );
}
