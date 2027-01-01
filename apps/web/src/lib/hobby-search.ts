"use client";

// FR-HOB-3: the picker's typeahead. Built-in chips match on the page at once; this asks the
// server (Wikidata, cached there) 250 ms after the last key.
import type { HobbySearchType } from "@syncbud/schemas";
import { useEffect, useState } from "react";
import { ApiError, searchHobbies, storedToken } from "./api";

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
  const [state, setState] = useState<SearchState | null>(null);
  const active = query.length >= 2;
  useEffect(() => {
    if (!active) return;
    const token = storedToken();
    if (!token) return;
    const abort = new AbortController();
    const timer = setTimeout(() => {
      searchHobbies(token, query, abort.signal).then(
        (r) => {
          if (!abort.signal.aborted) setState({ query, hits: r.results, incomplete: r.partial });
        },
        (err: unknown) => {
          if (abort.signal.aborted) return; // a newer key press replaced this search
          const error = err instanceof ApiError && err.status === 429 ? err.message : undefined;
          setState({ query, hits: [], incomplete: true, error });
        },
      );
    }, SEARCH_DELAY_MS);
    return () => {
      clearTimeout(timer);
      abort.abort();
    };
  }, [active, query]);
  if (!active) return null;
  return state?.query === query ? state : "searching";
}
