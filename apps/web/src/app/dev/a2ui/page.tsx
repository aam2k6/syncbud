"use client";

import { A2uiView } from "@/a2ui/A2uiView";
import { RECORDED_STREAM } from "@/a2ui/recorded-stream";
import { Header } from "@/components/Header";

/** Renders a recorded A2UI v1.0 stream through the adapter (ADR-001, FR-UI-3). */
export default function A2uiDemoPage() {
  return (
    <>
      <Header />
      <main className="mx-auto max-w-3xl px-4 py-8">
        <h1 className="text-xl font-bold">A2UI renderer demo</h1>
        <p className="mt-1 text-sm text-fg-muted">
          A recorded stream with one valid MathBlock and one invalid component, which is replaced by a fallback card.
        </p>
        <div className="mt-6">
          <A2uiView messages={RECORDED_STREAM} />
        </div>
      </main>
    </>
  );
}
