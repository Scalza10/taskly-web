// The device's copy for React: reloads after every sync pass and every local change,
// and asks for a sync on page open, after changes, when back online, when visible, and every 30 s.
// After a sync pass, if the game has no time zone yet, it tells the server the device's (once per page
// load, straight through api.ts, errors ignored): the server's "today" is then the user's, not UTC's.
import { useCallback, useEffect, useState } from "react";
import { api } from "./api";
import { store, sync } from "./device";
import { deviceZone } from "./due";
import { needsZone } from "./gameView";
import type { QueuedChange, StoredGame, StoredSnapshot, TaskChange } from "./store";
import type { SyncState } from "./sync";

export type Local = { stored: StoredSnapshot | undefined; game: StoredGame | undefined; queue: QueuedChange[]; sync: SyncState };
export type Enqueue = (change: TaskChange) => Promise<void>;

const EVERY = 30_000;

let zoneSent = false; // once per page load, whatever the answer

export function useLocal(): { local: Local | null; enqueue: Enqueue } {
  const [local, setLocal] = useState<Local | null>(null);

  const reload = useCallback(async () => {
    const [stored, queue, game] = await Promise.all([store.snapshot(), store.queue(), store.game()]);
    // Another person's game is dropped, as prepareForUser does for the snapshot.
    const mine = game && stored && game.me.toLowerCase() === stored.data.me.toLowerCase() ? game : undefined;
    setLocal({ stored, game: mine, queue, sync: { ...sync.state, notes: [...sync.state.notes] } });
    return mine;
  }, []);

  useEffect(() => {
    const unsubscribe = sync.subscribe(() => void reload().then((game) => {
      if (!needsZone(game?.data, sync.state.connection, zoneSent)) return;
      zoneSent = true;
      api("PATCH", "/api/game/settings", { time_zone: deviceZone() }).catch(() => {}); // the next sync brings it
    }));
    const poke = () => {
      if (document.visibilityState === "visible") void sync.request();
    };
    void reload().then(() => sync.request());
    window.addEventListener("online", poke);
    window.addEventListener("offline", poke);
    document.addEventListener("visibilitychange", poke);
    const timer = window.setInterval(poke, EVERY);
    return () => {
      unsubscribe();
      window.removeEventListener("online", poke);
      window.removeEventListener("offline", poke);
      document.removeEventListener("visibilitychange", poke);
      window.clearInterval(timer);
    };
  }, [reload]);

  const enqueue = useCallback<Enqueue>(async (change) => {
    await store.enqueue({ ...change, queuedAt: new Date().toISOString() });
    await reload();
    void sync.request();
  }, [reload]);

  return { local, enqueue };
}
