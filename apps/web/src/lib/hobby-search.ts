"use client";

// FR-HOB-3: the picker's typeahead. Built-in chips match on the page at once; this asks the
// server (Wikidata, cached there) 250 ms after the last key.
import type { HobbySearchType } from "@syncbud/schemas";
import { useEffect, useState } from "react";
import { ApiError, searchHobbies } from "./api";
import { useSession } from "./session";

export const SEARCH_DELAY_MS = 250;
export type HobbyHit = HobbySearchType["results"][number];

export interface SearchState {
  /** The query these results are for; anything else is still on its way. */
  query: string;
  hits: HobbyHit[];
  /** The server could not reach Wikidata in time, or did not answer. */
  incomplete: boolean;
  /** Learner-facing text from the server (for example too many searches). */
  error?: string;
}

export function useHobbySearch(query: string): SearchState | "searching" | null {
  const { session } = useSession();
  const token = session.status === "ready" ? session.token : null;
  const [state, setState] = useState<SearchState | null>(null);
  const active = query.length >= 2;
  useEffect(() => {
    if (!active || !token) return; // runs again once the session is there
    const abort = new AbortController();
    const timer = setTimeout(() => {
      searchHobbies(token, query, abort.signal).then(
        (r) => {
          if (!abort.signal.aborted) setState({ query, hits: r.results, incomplete: r.partial });
        },
        (err: unknown) => {
          if (abort.signal.aborted) return; // a newer key press replaced this search
          const status = err instanceof ApiError ? err.status : 0;
          const error =
            status === 429 && err instanceof Error
              ? err.message
              : status === 401
                ? "You have been signed out. Reload the page to go on."
                : undefined;
          setState({ query, hits: [], incomplete: true, error });
        },
      );
    }, SEARCH_DELAY_MS);
    return () => {
      clearTimeout(timer);
      abort.abort();
    };
  }, [active, query, token]);
  if (!active) return null;
  if (session.status === "error") return { query, hits: [], incomplete: true };
  return state?.query === query ? state : "searching";
}
