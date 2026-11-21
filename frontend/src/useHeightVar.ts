// The pinned stack at the top (header, the List's row, the add bar) is plain `position: sticky`;
// each layer sits under the ones above it, so it needs their heights, which change with the layout
// (phone or desktop, a wrapping row, the new task's notes field). The ref this returns keeps its
// element's height in a CSS variable on <html> (e.g. --stick-top: 88px) while the element is on
// screen, and removes it when the element goes, so a screen without that layer counts it as 0.
import { useCallback } from "react";

export function useHeightVar(name: string): (element: HTMLElement | null) => (() => void) | undefined {
  return useCallback((element: HTMLElement | null) => {
    if (!element) return undefined;
    const root = document.documentElement.style;
    const measure = () => root.setProperty(name, `${element.getBoundingClientRect().height}px`);
    measure();
    const observer = typeof ResizeObserver === "undefined" ? null : new ResizeObserver(measure);
    observer?.observe(element);
    return () => {
      observer?.disconnect();
      root.removeProperty(name);
    };
  }, [name]);
}
