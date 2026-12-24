"use client";

// MOCK hobby profile for the M0 shells, kept in localStorage. In M2 this is replaced by
// /v1/me/hobbies (FR-PROF, FR-INT-5); the shape mirrors the UserHobby schema where it can.
import { createContext, useContext, useMemo, useSyncExternalStore, type ReactNode } from "react";

export const PROFILE_CAP = 10; // FR-PROF-3
export const ONBOARDING_CAP = 5; // SRS 4.2, ADR-000

export type HobbyStatus = "resolving" | "ready" | "thin_sources" | "not_found";

export interface MockHobby {
  id: string;
  /** Wikidata QID for seed and search picks (D-067): one hobby per item. */
  qid?: string;
  label: string;
  /** L0..L3 labels, e.g. ["Games", "Among Us", "Ranked play"]. */
  path: string[];
  status: HobbyStatus;
  source: "onboarding" | "drawer" | "switcher";
  /** Onboarding category id (games, sports, ...): the card's icon and learning hint. */
  category?: string;
  /** One line from Wikidata for seed and search picks; absent for free text. */
  description?: string;
}

type AddResult = { ok: true } | { ok: false; reason: string };

interface ProfileApi {
  hobbies: MockHobby[];
  add: (h: Omit<MockHobby, "id">, cap?: number) => AddResult;
  remove: (id: string, purgeHistory: boolean) => void;
  move: (from: number, to: number) => void;
  deepen: (id: string, part: string) => void;
}

export function addHobby(
  list: MockHobby[],
  h: Omit<MockHobby, "id">,
  cap: number,
  id: string,
): { ok: true; list: MockHobby[] } | { ok: false; reason: string } {
  if (list.length >= cap) return { ok: false, reason: `You can have at most ${cap} hobbies here.` };
  if (list.some((x) => (h.qid && x.qid === h.qid) || x.label.toLowerCase() === h.label.toLowerCase()))
    return { ok: false, reason: `${h.label} is already in your hobbies.` };
  return { ok: true, list: [...list, { ...h, id }] };
}

export function moveHobby(list: MockHobby[], from: number, to: number): MockHobby[] {
  if (from === to || from < 0 || to < 0 || from >= list.length || to >= list.length) return list;
  const next = [...list];
  const [item] = next.splice(from, 1);
  if (item) next.splice(to, 0, item);
  return next;
}

// ---- a tiny external store (useSyncExternalStore keeps SSR and hydration consistent) ----
const KEY = "syncbud.mockProfile";
const EMPTY: MockHobby[] = [];
let current: MockHobby[] | null = null;
const listeners = new Set<() => void>();

function snapshot(): MockHobby[] {
  if (current === null) {
    try {
      current = JSON.parse(window.localStorage.getItem(KEY) ?? "[]") as MockHobby[];
    } catch {
      current = [];
    }
  }
  return current;
}

function commit(next: MockHobby[]) {
  current = next;
  window.localStorage.setItem(KEY, JSON.stringify(next));
  listeners.forEach((l) => l());
}

/** Forget the in-memory copy (tests, and sign-out from M2); the next read reloads storage. */
export function resetProfileCache() {
  current = null;
  listeners.forEach((l) => l());
}

function subscribe(l: () => void) {
  listeners.add(l);
  return () => listeners.delete(l);
}

const api: Omit<ProfileApi, "hobbies"> = {
  add(h, cap = PROFILE_CAP) {
    const res = addHobby(snapshot(), h, cap, crypto.randomUUID());
    if (!res.ok) return res;
    commit(res.list);
    return { ok: true };
  },
  // FR-PROF-5: the purge itself is server-side from M2; the shell only offers the choice.
  remove(id) {
    commit(snapshot().filter((h) => h.id !== id));
  },
  move(from, to) {
    commit(moveHobby(snapshot(), from, to));
  },
  deepen(id, part) {
    commit(snapshot().map((h) => (h.id === id ? { ...h, path: [...h.path.slice(0, 2), part] } : h)));
  },
};

const ProfileContext = createContext<ProfileApi | null>(null);

export function ProfileProvider({ children }: { children: ReactNode }) {
  const hobbies = useSyncExternalStore(subscribe, snapshot, () => EMPTY);
  const value = useMemo(() => ({ hobbies, ...api }), [hobbies]);
  return <ProfileContext.Provider value={value}>{children}</ProfileContext.Provider>;
}

export function useProfile() {
  const ctx = useContext(ProfileContext);
  if (!ctx) throw new Error("useProfile outside ProfileProvider");
  return ctx;
}
