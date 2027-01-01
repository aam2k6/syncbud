"use client";

// The learner's hobby profile, kept on the server (/v1/me/hobbies; FR-PROF, FR-INT-5, D-072).
// Changes show at once and are then confirmed by the server; a refused change is undone and
// its reason returned. Statuses follow the profiler's `hobby_status` events.
import type { UserHobbyType } from "@syncbud/schemas";
import { EventType } from "@ag-ui/core";
import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { ApiError, createHobby, deleteHobby, getHobbies, goDeeper, sendPairwise } from "./api";
import { categoryLabel } from "./category-labels";
import { useSession } from "./session";
import { useSessionStream } from "./stream";

export const PROFILE_CAP = 10; // FR-PROF-3
export const ONBOARDING_CAP = 5; // SRS 4.2, ADR-000
const POLL_MS = 5000; // while a hobby resolves and the stream is down

export type HobbyStatus = "resolving" | "ready" | "thin_sources" | "not_found";

export interface Hobby {
  id: string;
  /** Wikidata QID for seed and search picks (D-067): one hobby per item. */
  qid?: string;
  label: string;
  /** Category label, then the L1..L3 labels, e.g. ["Games", "Among Us", "Ranked play"]. */
  path: string[];
  status: HobbyStatus;
  source: "onboarding" | "drawer" | "switcher";
  /** Onboarding category id (games, sports, ...): the card's icon and learning hint. */
  category?: string;
  /** One line from Wikidata for seed and search picks; absent for free text. */
  description?: string;
  /** The L1 node, once linked: its children are the "favourite part" chips (FR-HOB-4). */
  nodeId?: string;
}

export interface Part {
  node_id: string;
  label: string;
}

export type AddResult = { ok: true } | { ok: false; reason: string };
type NewHobby = Omit<Hobby, "id" | "status" | "path" | "nodeId"> & { category: string; source: "onboarding" | "drawer" };

interface ProfileApi {
  hobbies: Hobby[];
  /** True once the server's list has arrived. */
  loaded: boolean;
  add: (h: NewHobby, cap?: number) => Promise<AddResult>;
  remove: (id: string, purgeHistory: boolean) => Promise<void>;
  move: (from: number, to: number) => void;
  deepen: (id: string, part: Part) => Promise<void>;
  /** A versus round (FR-INT-8): the server refits the weights. */
  choose: (winner: string, loser: string) => void;
}

const sameName = (a: { label: string }, b: { label: string }) => a.label.toLowerCase() === b.label.toLowerCase();

/** The same hobby: the same item when both are known (two things can share a name), else the
 * same name. */
export const sameHobby = (a: { qid?: string; label: string }, b: { qid?: string; label: string }) =>
  a.qid && b.qid ? a.qid === b.qid : sameName(a, b);

/** Local checks before asking the server (cap, the same item or name twice). */
export function canAdd(list: Hobby[], h: { qid?: string; label: string }, cap: number): AddResult {
  if (list.length >= cap) return { ok: false, reason: `You can have at most ${cap} hobbies here.` };
  if (list.some((x) => sameHobby(x, h)))
    return { ok: false, reason: `${h.label} is already in your hobbies.` };
  return { ok: true };
}

export function moveHobby(list: Hobby[], from: number, to: number): Hobby[] {
  if (from === to || from < 0 || to < 0 || from >= list.length || to >= list.length) return list;
  const next = [...list];
  const [item] = next.splice(from, 1);
  if (item) next.splice(to, 0, item);
  return next;
}

/** A server row as the UI shows it. */
export function fromServer(h: UserHobbyType, known?: Hobby): Hobby {
  const labels = h.labels ?? [];
  const category = h.category ?? known?.category;
  const label = labels[0] ?? h.label;
  return {
    id: h.id,
    qid: h.qid ?? known?.qid,
    label,
    path: [categoryLabel(category), ...(labels.length ? labels : [label])],
    status: h.status,
    source: h.source,
    category,
    description: h.description ?? known?.description,
    nodeId: h.node_path[1],
  };
}

const message = (err: unknown) => (err instanceof ApiError ? err.message : "Something went wrong. Try again.");

const ProfileContext = createContext<ProfileApi | null>(null);

export function ProfileProvider({ children }: { children: ReactNode }) {
  const { session } = useSession();
  const token = session.status === "ready" ? session.token : null;
  const [hobbies, setHobbies] = useState<Hobby[]>([]);
  const [loaded, setLoaded] = useState(false);
  const list = useRef<Hobby[]>([]);
  const changes = useRef(0); // local changes made; a list fetched before one is out of date
  const set = useCallback((next: Hobby[] | ((prev: Hobby[]) => Hobby[])) => {
    list.current = typeof next === "function" ? next(list.current) : next;
    setHobbies(list.current);
  }, []);
  const change = useCallback(
    (next: Hobby[] | ((prev: Hobby[]) => Hobby[])) => {
      changes.current += 1;
      set(next);
    },
    [set],
  );

  /** The server's list, unless a local change happened while it was on its way (then again). */
  const reload = useCallback(async () => {
    if (!token) return;
    for (let tries = 0; tries < 3; tries++) {
      const before = changes.current;
      const res = await getHobbies(token);
      if (changes.current !== before) continue;
      const byId = new Map(list.current.map((h) => [h.id, h]));
      set(res.hobbies.filter((h) => !h.removed_at).map((h) => fromServer(h, byId.get(h.id))));
      setLoaded(true);
      return;
    }
  }, [token, set]);

  useEffect(() => {
    if (!token) return;
    let stale = false;
    reload()
      .catch(() => {})
      .finally(() => {
        if (!stale) setLoaded(true); // the page still works; the next change retries
      });
    return () => {
      stale = true;
    };
  }, [token, reload]);

  const stream = useSessionStream(
    useCallback(
      (e: unknown) => {
        const ev = e as { type?: string; name?: string };
        if (ev.type === EventType.CUSTOM && ev.name === "syncbud.hobby_status") void reload().catch(() => {});
      },
      [reload],
    ),
  );
  const resolving = hobbies.some((h) => h.status === "resolving");
  useEffect(() => {
    if (!resolving || stream === "live") return;
    const t = setInterval(() => void reload().catch(() => {}), POLL_MS);
    return () => clearInterval(t);
  }, [resolving, stream, reload]);

  const api = useMemo<Omit<ProfileApi, "hobbies" | "loaded">>(
    () => ({
      async add(h, cap = PROFILE_CAP) {
        if (!token) return { ok: false, reason: "Still connecting. Try again in a moment." };
        const check = canAdd(list.current, h, cap);
        if (!check.ok) return check;
        const tmp: Hobby = {
          ...h,
          id: `pending-${crypto.randomUUID()}`,
          status: "resolving",
          path: [categoryLabel(h.category), h.label],
        };
        change((prev) => [...prev, tmp]);
        try {
          const { row, created } = await createHobby(token, {
            label: h.label,
            category: h.category as never,
            source: h.source,
            qid: h.qid ?? null,
          });
          // The entry for the hobby that was already there: this row, or one whose own add is
          // still on its way (two quick picks).
          const first = created
            ? undefined
            : list.current.find((x) => x.id !== tmp.id && (x.id === row.id || (x.id.startsWith("pending-") && sameName(x, h))));
          if (first) {
            change((prev) => prev.filter((x) => x.id !== tmp.id));
            // Two items sharing a name: until the first is looked up, the server cannot tell
            // them apart and answers with the first.
            const lookAlike = h.qid && first.qid && h.qid !== first.qid;
            return {
              ok: false,
              reason: lookAlike
                ? first.status === "resolving"
                  ? `Your other “${h.label}” is still being looked up, so the two cannot be told apart yet. Add this one later, or remove the other first.`
                  : `The two hobbies called “${h.label}” cannot be told apart. To add this one, remove the other first.`
                : `${first.label} is already in your hobbies.`,
            };
          }
          // No entry, so an earlier answer was lost: show the row. Before it is looked up it may be
          // this item or another one with the same name: shown as the server has it, and said so.
          if (!created && h.qid && row.qid !== h.qid) {
            change((prev) => [...prev.filter((x) => x.id !== tmp.id), fromServer(row)]);
            return {
              ok: false,
              reason: `A hobby called “${h.label}” is already in your hobbies${row.status === "resolving" ? " and is still being looked up" : ""}. If it is a different one, remove it first.`,
            };
          }
          change((prev) => {
            const rest = prev.filter((x) => x.id !== tmp.id && x.id !== row.id);
            const at = prev.findIndex((x) => x.id === row.id || x.id === tmp.id);
            rest.splice(at < 0 ? rest.length : Math.min(at, rest.length), 0, fromServer(row, tmp));
            return rest;
          });
          return { ok: true };
        } catch (err) {
          change((prev) => prev.filter((x) => x.id !== tmp.id));
          return { ok: false, reason: message(err) };
        }
      },
      async remove(id, purgeHistory) {
        if (!token) return;
        change((prev) => prev.filter((h) => h.id !== id));
        try {
          await deleteHobby(token, id, purgeHistory);
        } catch {
          await reload().catch(() => {});
        }
      },
      move(from, to) {
        const next = moveHobby(list.current, from, to);
        if (next === list.current || !token) return;
        change(next);
        void sendPairwise(token, { kind: "reorder", order: next.map((h) => h.id) }).catch(() => reload().catch(() => {}));
      },
      async deepen(id, part) {
        if (!token) return;
        change((prev) => prev.map((h) => (h.id === id ? { ...h, path: [...h.path.slice(0, 2), part.label], status: "resolving" } : h)));
        try {
          const row = await goDeeper(token, id, part.node_id);
          change((prev) => prev.map((h) => (h.id === id ? { ...fromServer(row, h), label: h.label, nodeId: h.nodeId } : h)));
        } catch {
          await reload().catch(() => {});
        }
      },
      choose(winner, loser) {
        if (!token || winner.startsWith("pending-") || loser.startsWith("pending-")) return;
        void sendPairwise(token, { kind: "versus", winner_hobby_id: winner, loser_hobby_id: loser }).catch(() => {});
      },
    }),
    [token, change, reload],
  );

  const value = useMemo(() => ({ hobbies, loaded, ...api }), [hobbies, loaded, api]);
  return <ProfileContext.Provider value={value}>{children}</ProfileContext.Provider>;
}

export function useProfile() {
  const ctx = useContext(ProfileContext);
  if (!ctx) throw new Error("useProfile outside ProfileProvider");
  return ctx;
}
