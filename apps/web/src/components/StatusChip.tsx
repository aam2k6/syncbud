import type { HobbyStatus } from "@/lib/profile-store";

const STYLES: Record<HobbyStatus, { label: string; cls: string }> = {
  resolving: { label: "Resolving", cls: "bg-brand-50 text-brand-700" },
  ready: { label: "Ready", cls: "bg-ok-50 text-ok-700" },
  thin_sources: { label: "Thin sources", cls: "bg-warn-50 text-warn-700" },
  not_found: { label: "Not found", cls: "bg-bad-50 text-bad-700" },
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
