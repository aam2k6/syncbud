"use client";

import { useSyncExternalStore } from "react";
import { skinStyle, type Theme } from "./skin";

const QUERY = "(prefers-color-scheme: dark)";

function current(): Theme {
  const pinned = document.documentElement.dataset["theme"];
  if (pinned === "light" || pinned === "dark") return pinned;
  return window.matchMedia(QUERY).matches ? "dark" : "light";
}

function subscribe(onChange: () => void): () => void {
  const mq = window.matchMedia(QUERY);
  mq.addEventListener("change", onChange);
  const mo = new MutationObserver(onChange);
  mo.observe(document.documentElement, { attributes: true, attributeFilter: ["data-theme"] });
  return () => {
    mq.removeEventListener("change", onChange);
    mo.disconnect();
  };
}

/** The active theme: data-theme when pinned, else the system preference (D-040). */
export function useTheme(): Theme {
  return useSyncExternalStore(subscribe, current, () => "light");
}

/** A stable hue per hobby label until hobby schemas carry their own palette. */
export function hueFor(label: string): number {
  let h = 0;
  for (const ch of label) h = (h * 31 + ch.charCodeAt(0)) % 360;
  return h;
}

/** Skin custom properties for a hobby in the active theme (FR-UI-5). */
export function useSkin(label: string | null): Record<string, string> | undefined {
  const theme = useTheme();
  return label ? skinStyle(hueFor(label), theme) : undefined;
}
