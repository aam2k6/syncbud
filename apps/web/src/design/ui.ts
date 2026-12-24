/** Class recipes from docs/design/DESIGN.md. Components compose these instead of repeating
 * utility strings, so a design change lands in one place. */

const gameDisabled =
  "disabled:cursor-not-allowed disabled:border-line-strong disabled:bg-sunken disabled:text-fg-muted disabled:shadow-none";

export const button = {
  /** Primary: a game object (the card stack). */
  primary: `game-object inline-flex min-h-11 items-center justify-center gap-2 bg-primary px-5 font-semibold text-on-primary hover:bg-primary-strong ${gameDisabled}`,
  secondary:
    "inline-flex min-h-11 items-center justify-center gap-2 rounded-panel border border-line-strong bg-surface px-4 font-semibold text-fg hover:border-primary hover:text-primary disabled:opacity-50",
  quiet:
    "inline-flex min-h-6 items-center gap-1 rounded font-semibold text-primary underline-offset-4 hover:underline disabled:opacity-50",
  destructive:
    "inline-flex min-h-11 items-center justify-center gap-2 rounded-panel bg-bad px-4 font-semibold text-on-bad",
} as const;

/** Onboarding step titles: the hero line of each step. */
export const stepTitle = "font-display text-3xl font-extrabold tracking-tight sm:text-4xl";
export const pageTitle = "font-display text-3xl font-bold tracking-tight";
export const sectionTitle = "font-display text-xl font-bold tracking-tight";
export const lead = "mt-2 text-base text-fg-muted";

/** A selectable pill (suggestion chips, L2 parts). */
export const chip =
  "inline-flex min-h-10 items-center gap-1.5 rounded-full border border-line-strong bg-surface px-4 text-sm font-medium text-fg transition-colors hover:border-primary aria-pressed:border-primary aria-pressed:bg-primary aria-pressed:text-on-primary disabled:opacity-50";

export const input =
  "w-full rounded-[10px] border border-line-strong bg-surface px-4 py-3 text-lg text-fg placeholder:text-fg-muted";
