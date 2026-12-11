// Today's random encounters: at most two small, optional things (about 20 minutes, always with a link)
// that advance a goal or explore something new. Take one, mark it done, and say whether it was a good
// one (👍/👎; pressing the pressed one again takes it back). Every tap is queued, so it works offline.
// Links are http(s) only (questText.encounterHref); anything else shows as plain text.
import { ExternalLink } from "lucide-react";
import type { Encounter, GameArea } from "./api";
import { encounterChange } from "./gameView";
import { encounterHref } from "./questText";
import type { Enqueue } from "./useLocal";

type Props = { encounters: Encounter[]; areas: GameArea[]; enqueue: Enqueue };

const STATES: Partial<Record<Encounter["state"], string>> = { taken: "Taken", done: "Done", skipped: "Skipped", expired: "Expired" };

export function Encounters({ encounters, areas, enqueue }: Props) {
  return (
    <section className="card quest-card" aria-labelledby="quest-encounters">
      <div className="quest-card-head">
        <h2 id="quest-encounters">Encounters</h2>
      </div>
      <ul className="encounters">
        {encounters.map((e) => <EncounterRow key={e.id} encounter={e} area={areas.find((a) => a.id === e.area_id)} enqueue={enqueue} />)}
      </ul>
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
        {area && <span className="area-tag" title={area.name}>{area.emoji ? `${area.emoji} ` : ""}{area.name}</span>}
        {STATES[e.state] && <span className={`chip ${e.state === "done" ? "chip-done" : ""}`.trim()}>{STATES[e.state]}</span>}
      </div>
      {e.why && <p className="encounter-why">{e.why}</p>}
      <div className="encounter-actions">
        {e.state === "offered" && <button type="button" className="action" onClick={() => send({ state: "taken" })}>Take</button>}
        {e.state !== "done" && <button type="button" className="action" onClick={() => send({ state: "done" })}>Done</button>}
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
