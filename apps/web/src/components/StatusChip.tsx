import type { HobbyStatus } from "@/lib/profile-store";

const STYLES: Record<HobbyStatus, { label: string; cls: string }> = {
  resolving: { label: "Resolving", cls: "bg-primary-soft text-primary-strong" },
  ready: { label: "Ready", cls: "bg-ok-soft text-ok" },
  thin_sources: { label: "Thin sources", cls: "bg-warn-soft text-warn" },
  not_found: { label: "Not found", cls: "bg-bad-soft text-bad" },
};

export function StatusChip({ status }: { status: HobbyStatus }) {
  const s = STYLES[status];
  return (
    <span className={`inline-flex items-center rounded-full px-2 py-0.5 text-xs font-medium ${s.cls}`}>
      <span className="sr-only">Status: </span>
      {s.label}
    </span>
  );
}
