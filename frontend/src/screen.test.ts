import { afterEach, beforeEach, expect, test, vi } from "vitest";
import { SCREENS, savedScreen, saveScreen } from "./screen";

beforeEach(() => {
  const kept = new Map<string, string>();
  vi.stubGlobal("localStorage", {
    getItem: (key: string) => kept.get(key) ?? null,
    setItem: (key: string, value: string) => void kept.set(key, value),
  });
});

afterEach(() => {
  vi.unstubAllGlobals();
});

test("five tabs, the Quest last", () => {
  expect(SCREENS.map((s) => s.screen)).toEqual(["today", "list", "board", "focus", "quest"]);
  expect(SCREENS.at(-1)).toEqual({ screen: "quest", label: "Quest" });
});

test("the Quest screen is remembered like the others", () => {
  saveScreen("quest");
  expect(savedScreen()).toBe("quest");
});

test("a new device, or a screen that isn't one, starts on List", () => {
  expect(savedScreen()).toBe("list");
  localStorage.setItem("taskly.screen", "castle");
  expect(savedScreen()).toBe("list");
});
