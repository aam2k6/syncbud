import type { HobbyStatus } from "@/lib/profile-store";

/** Status is always a word plus colour, never colour alone (DESIGN.md). */
const STYLES: Record<HobbyStatus, { label: string; cls: string; dot: string }> = {
  resolving: { label: "Resolving", cls: "bg-sunken text-fg-muted", dot: "bg-fg-muted motion-safe:animate-pulse" },
  ready: { label: "Ready", cls: "bg-ok-soft text-ok", dot: "bg-ok" },
  thin_sources: { label: "Thin sources", cls: "bg-warn-soft text-warn", dot: "bg-warn" },
  not_found: { label: "Not found", cls: "bg-bad-soft text-bad", dot: "bg-bad" },
};

export function StatusChip({ status }: { status: HobbyStatus }) {
  const s = STYLES[status];
  return (
    <span className={`inline-flex items-center gap-1.5 rounded-full px-2 py-0.5 text-xs font-semibold ${s.cls}`}>
      <span aria-hidden="true" className={`size-1.5 rounded-full ${s.dot}`} />
      <span className="sr-only">Status: </span>
      {s.label}
    </span>
  );
}
