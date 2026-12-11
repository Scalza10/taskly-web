// Today's side quests (encounters, to the server and the agents): at most two small, optional things that
// advance a goal or explore something new, offered by an agent, always with a link, or your own
// (EncounterForm.tsx). Take one, mark it done or skip it, and say whether it was a good one (👍/👎; pressing
// the pressed one again takes it back). Every tap is queued, so it works offline; a new one needs a
// connection. Links are http(s) only (questText.encounterHref); anything else shows as plain text.
import { ExternalLink, Plus } from "lucide-react";
import { useState } from "react";
import type { Encounter, Game, GameArea } from "./api";
import { Empty } from "./Chrome";
import { EncounterForm } from "./EncounterForm";
import { encounterChange } from "./gameView";
import { areaLabel } from "./QuestFields";
import { encounterHref } from "./questText";
import type { Enqueue } from "./useLocal";

type Props = { game: Game; online: boolean; enqueue: Enqueue };

const STATES: Partial<Record<Encounter["state"], string>> = { taken: "Taken", done: "Done", skipped: "Skipped", expired: "Expired" };

export function Encounters({ game, online, enqueue }: Props) {
  const [adding, setAdding] = useState(false);
  const { encounters, areas } = game;
  const room = encounters.length < game.settings.encounters_per_day;
  if (encounters.length === 0 && !room) return null; // none a day, by the settings
  return (
    <section className="card quest-card" aria-labelledby="quest-encounters">
      <div className="quest-card-head">
        <h2 id="quest-encounters">Side quests</h2>
        {room && !adding && (
          <button type="button" className="action" disabled={!online} title={online ? undefined : "Needs a connection"} onClick={() => setAdding(true)}>
            <Plus size={15} aria-hidden="true" /> Add
          </button>
        )}
      </div>
      {encounters.length > 0 && (
        <ul className="encounters">
          {encounters.map((e) => <EncounterRow key={e.id} encounter={e} area={areas.find((a) => a.id === e.area_id)} enqueue={enqueue} />)}
        </ul>
      )}
      {adding && room && <EncounterForm game={game} onClose={() => setAdding(false)} />}
      {encounters.length === 0 && !adding && <Empty>Something small and optional, half an hour at most. Doing one earns XP.</Empty>}
    </section>
  );
}

function EncounterRow({ encounter: e, area, enqueue }: { encounter: Encounter; area: GameArea | undefined; enqueue: Enqueue }) {
  const href = encounterHref(e.url);
  const send = (change: Parameters<typeof encounterChange>[1]) => void enqueue(encounterChange(e.id, change));
  const rate = (feedback: 1 | -1) => send({ feedback: e.feedback === feedback ? null : feedback });
  return (
    <li className={`encounter ${e.state}`}>
      <div className="encounter-head">
        {href ? (
          <a className="encounter-title" href={href} target="_blank" rel="noopener noreferrer">
            {e.title} <ExternalLink size={13} aria-hidden="true" />
          </a>
        ) : (
          <span className="encounter-title">{e.title}</span>
        )}
      </div>
      <div className="quest-meta">
        <span className="chip">{e.kind === "advance" ? "Advance" : "Explore"}</span>
        <span className="chip">~{e.minutes} min</span>
        {area && <span className="area-tag" title={area.name}>{areaLabel(area)}</span>}
        {STATES[e.state] && <span className={`chip ${e.state === "done" ? "chip-done" : ""}`.trim()}>{STATES[e.state]}</span>}
      </div>
      {e.why && <p className="encounter-why">{e.why}</p>}
      <div className="encounter-actions">
        {e.state === "offered" && <button type="button" className="action" onClick={() => send({ state: "taken" })}>Take</button>}
        {e.state !== "done" && <button type="button" className="action" onClick={() => send({ state: "done" })}>Done</button>}
        {(e.state === "offered" || e.state === "taken") && <button type="button" className="text" onClick={() => send({ state: "skipped" })}>Skip</button>}
        <span className="feedback">
          <button type="button" className="feedback-button" aria-pressed={e.feedback === 1} aria-label="a good one" title="A good one"
                  onClick={() => rate(1)}>👍</button>
          <button type="button" className="feedback-button" aria-pressed={e.feedback === -1} aria-label="not for me" title="Not for me"
                  onClick={() => rate(-1)}>👎</button>
        </span>
      </div>
    </li>
  );
}
