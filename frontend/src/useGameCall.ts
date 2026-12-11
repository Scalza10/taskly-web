// The Quest's changes that need a connection (an area, a tracker, a boss, closing the day…): sends what is
// still queued first, so the server decides on what the screen shows, then the change, then syncs to bring
// the game back. call answers undefined when it failed, with why in error, for the form to show.
import { useState } from "react";
import { api, ApiError } from "./api";
import { store, sync } from "./device";

export type GameCall = { busy: boolean; error: string; call: <T = unknown>(method: string, path: string, body?: unknown) => Promise<T | undefined> };

export function useGameCall(): GameCall {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  async function call<T>(method: string, path: string, body?: unknown): Promise<T | undefined> {
    setBusy(true);
    setError("");
    try {
      if ((await store.queue()).length > 0) await sync.request();
      const result = await api<T>(method, path, body);
      await sync.request();
      return result;
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "Couldn't reach the server. Try again when you're online.");
      void sync.request(); // a refusal usually means this copy is old; a 401 logs out
      return undefined;
    } finally {
      setBusy(false);
    }
  }

  return { busy, error, call };
}
