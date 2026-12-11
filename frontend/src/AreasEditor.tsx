// The areas of your life the game counts by: new ones (the usual ones are a tap away), a new name or
// emoji, or gone. One removed keeps its XP and comes back with it if it's made again. Each change goes
// to the server at once, so it needs a connection.
import { useState, type FormEvent } from "react";
import type { GameArea } from "./api";
import { presetsLeft } from "./questEdit";
import { areaLabel, AskTwice } from "./QuestFields";
import { useGameCall, type GameCall } from "./useGameCall";

export function NewArea({ areas, server }: { areas: GameArea[]; server: GameCall }) {
  const [emoji, setEmoji] = useState("");
  const [name, setName] = useState("");
  const create = (body: { name: string; emoji: string }) => server.call("POST", "/api/areas", body);

  async function add(event: FormEvent) {
    event.preventDefault();
    if (name.trim() && (await create({ name: name.trim(), emoji: emoji.trim() }))) {
      setName("");
      setEmoji("");
    }
  }

  return (
    <>
      <div className="presets" role="group" aria-label="areas to add">
        {presetsLeft(areas).map((preset) => (
          <button key={preset.name} type="button" className="add-chip" disabled={server.busy} aria-label={`add the area ${preset.name}`}
            onClick={() => void create(preset)}>+ {areaLabel(preset)}</button>
        ))}
      </div>
      <form className="area-edit" onSubmit={add} autoComplete="off">
        <input className="emoji" aria-label="the new area's emoji (optional)" placeholder="🙂" value={emoji} maxLength={16}
          onChange={(e) => setEmoji(e.target.value)} />
        <input aria-label="the new area's name" placeholder="Another area" value={name} maxLength={40} onChange={(e) => setName(e.target.value)} />
        <button type="submit" className="primary" disabled={!name.trim() || server.busy}>Add</button>
      </form>
      {server.error && <p className="error" role="alert">{server.error}</p>}
    </>
  );
}

export function AreasEditor({ areas, onClose }: { areas: GameArea[]; onClose: () => void }) {
  const server = useGameCall();
  return (
    <div className="quest-form" role="group" aria-label="areas">
      {areas.map((area) => <AreaEdit key={area.id} area={area} server={server} />)}
      <NewArea areas={areas} server={server} />
      <div className="form-actions"><button type="button" className="text" onClick={onClose}>Done</button></div>
    </div>
  );
}

function AreaEdit({ area, server }: { area: GameArea; server: GameCall }) {
  const [emoji, setEmoji] = useState(area.emoji);
  const [name, setName] = useState(area.name);
  const path = `/api/areas/${area.id}`;
  const changed = (name.trim() !== "" && name.trim() !== area.name) || emoji.trim() !== area.emoji;

  function save(event: FormEvent) {
    event.preventDefault();
    if (changed) void server.call("PATCH", path, { name: name.trim() || area.name, emoji: emoji.trim() });
  }

  return (
    <form className="area-edit" onSubmit={save} autoComplete="off">
      <input className="emoji" aria-label={`emoji of ${area.name}`} value={emoji} maxLength={16} onChange={(e) => setEmoji(e.target.value)} />
      <input aria-label={`name of ${area.name}`} value={name} maxLength={40} onChange={(e) => setName(e.target.value)} />
      {changed ? (
        <button type="submit" className="primary" disabled={server.busy}>Save</button>
      ) : (
        <AskTwice verb="Remove" question={`Remove ${area.name}?`} busy={server.busy}
          onYes={() => void server.call("PATCH", path, { archived: true })} />
      )}
    </form>
  );
}
