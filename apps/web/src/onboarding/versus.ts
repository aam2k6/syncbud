// Versus match-ups (FR-HOB-6). Active ranking: ask the not-yet-asked pair whose current
// Bradley-Terry scores are closest; ties go to the pair whose hobbies have had fewer
// comparisons; a pair is never repeated; at most 4 rounds (SRS 4.2).
//
// M0 uses a placeholder score update (winner +1, loser -1). The real Bradley-Terry
// fit (MM algorithm with a weak prior) arrives with the profile service in M2.

export const MAX_ROUNDS = 4;

export interface VersusState {
  scores: Record<string, number>;
  comparisons: Record<string, number>;
  asked: string[]; // pair keys
  rounds: number;
}

export const pairKey = (a: string, b: string) => (a < b ? `${a}|${b}` : `${b}|${a}`);

export function initVersus(ids: string[]): VersusState {
  return {
    scores: Object.fromEntries(ids.map((id) => [id, 0])),
    comparisons: Object.fromEntries(ids.map((id) => [id, 0])),
    asked: [],
    rounds: 0,
  };
}

/** The next pair to ask, or null when versus is over. Deterministic for equal inputs. */
export function nextPair(state: VersusState, ids: string[]): [string, string] | null {
  if (ids.length < 2 || state.rounds >= MAX_ROUNDS) return null;
  let best: { pair: [string, string]; gap: number; seen: number } | null = null;
  for (let i = 0; i < ids.length; i++) {
    for (let j = i + 1; j < ids.length; j++) {
      const a = ids[i]!;
      const b = ids[j]!;
      if (state.asked.includes(pairKey(a, b))) continue;
      const gap = Math.abs((state.scores[a] ?? 0) - (state.scores[b] ?? 0));
      const seen = (state.comparisons[a] ?? 0) + (state.comparisons[b] ?? 0);
      if (!best || gap < best.gap || (gap === best.gap && seen < best.seen)) {
        best = { pair: [a, b], gap, seen };
      }
    }
  }
  return best?.pair ?? null;
}

export function recordChoice(state: VersusState, winner: string, loser: string): VersusState {
  return {
    scores: { ...state.scores, [winner]: (state.scores[winner] ?? 0) + 1, [loser]: (state.scores[loser] ?? 0) - 1 },
    comparisons: {
      ...state.comparisons,
      [winner]: (state.comparisons[winner] ?? 0) + 1,
      [loser]: (state.comparisons[loser] ?? 0) + 1,
    },
    asked: [...state.asked, pairKey(winner, loser)],
    rounds: state.rounds + 1,
  };
}

/** Hobby ids ordered by score, highest first; ties keep the input order. */
export function ranking(state: VersusState, ids: string[]): string[] {
  return [...ids].sort((a, b) => (state.scores[b] ?? 0) - (state.scores[a] ?? 0));
}
