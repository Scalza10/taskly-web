// A side quest of your own for today: something small (30 minutes at most), with a link or without. It
// needs a connection.
import { useState, type FormEvent } from "react";
import type { Encounter, Game } from "./api";
import { wholeNumber } from "./questEdit";
import { areaOptions, Field, FormActions, Select } from "./QuestFields";
import { encounterHref } from "./questText";
import { useGameCall } from "./useGameCall";

type Kind = Encounter["kind"];
const KINDS: [Kind, string][] = [["explore", "Explore something"], ["advance", "Advance a goal"]];

export function EncounterForm({ game, onClose }: { game: Game; onClose: () => void }) {
  const [title, setTitle] = useState("");
  const [url, setUrl] = useState("");
  const [minutes, setMinutes] = useState("20");
  const [kind, setKind] = useState<Kind>("explore");
  const [area, setArea] = useState("");
  const server = useGameCall();
  const time = wholeNumber(minutes);
  const link = url.trim();
  const badLink = link !== "" && !encounterHref(link);

  async function save(event: FormEvent) {
    event.preventDefault();
    const body = { title: title.trim(), url: link, minutes: time, kind, area_id: area || null, day: game.today };
    if (await server.call("POST", "/api/encounters", body)) onClose();
  }

  return (
    <form className="quest-form" aria-label="new side quest" onSubmit={save} autoComplete="off">
      <Field label="Side quest">
        <input value={title} onChange={(e) => setTitle(e.target.value)} maxLength={200} placeholder="A walk, that talk you saved…" required autoFocus />
      </Field>
      <Field label="Link (optional)">
        <input type="url" inputMode="url" value={url} onChange={(e) => setUrl(e.target.value)} maxLength={2000} placeholder="https://" />
      </Field>
      {badLink && <p className="hint">A link starts with https:// or http://.</p>}
      <div className="fields">
        <Field label="Minutes">
          <input type="number" inputMode="numeric" min={1} max={30} step={1} value={minutes} onChange={(e) => setMinutes(e.target.value)} required />
        </Field>
        <Field label="It's to"><Select value={kind} options={KINDS} onChange={(v) => setKind(v as Kind)} /></Field>
        {game.areas.length > 0 && <Field label="Counts for"><Select value={area} options={areaOptions(game.areas)} onChange={setArea} /></Field>}
      </div>
      <FormActions save="Add side quest" ready={!!title.trim() && !!time && time <= 30 && !badLink} server={server} onCancel={onClose} />
    </form>
  );
}
