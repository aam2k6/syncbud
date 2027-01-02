"use client";

// SyncBud's learning catalog for @a2ui/react (SRS 8.2, ADR-001). The zod schemas here
// tell the A2UI binder how to resolve props; the authoritative validation is the
// generated schema in validate.ts, which runs before the processor sees a message.
// Components never compute truths (FR-UI-4); KaTeX only typesets.
import { createComponentImplementation } from "@a2ui/react";
import { Catalog } from "@a2ui/web_core";
import katex from "katex";
import { z } from "zod";
import { CodeBlockView, ConceptGraphView, PredictionCheckView, ScenarioCardView, TimelineView, TraceStepperView } from "./learning-components";
import { CATALOG_ID } from "./validate";

const FallbackCardApi = { name: "FallbackCard", schema: z.object({ message: z.string() }) };
const MathBlockApi = {
  name: "MathBlock",
  schema: z.object({ tex: z.string(), label: z.string().optional() }),
};

const FallbackCardView = createComponentImplementation(FallbackCardApi, ({ props }) => (
  <div role="note" className="rounded-panel border border-dashed border-line-strong bg-sunken p-4 text-sm text-fg">
    {props.message}
  </div>
));

const MathBlockView = createComponentImplementation(MathBlockApi, ({ props }) => {
  // trust: false blocks \href, \url and HTML extensions; output is KaTeX's own markup.
  const html = katex.renderToString(props.tex, { throwOnError: false, trust: false, strict: "ignore" });
  return (
    <figure className="panel p-4">
      {/* The only raw-HTML sink: KaTeX output with trust:false (no \\href, \\url or HTML extensions). */}
      {/* eslint-disable-next-line react/no-danger -- reviewed: KaTeX-generated markup only (FR-UI-6) */}
      <div className="overflow-x-auto text-lg" dangerouslySetInnerHTML={{ __html: html }} />
      {props.label ? <figcaption className="mt-2 text-sm text-fg-muted">{props.label}</figcaption> : null}
    </figure>
  );
});

export const learningCatalog = new Catalog(
  CATALOG_ID,
  "1.0",
  [FallbackCardView, MathBlockView, CodeBlockView, ConceptGraphView, PredictionCheckView, ScenarioCardView, TimelineView, TraceStepperView],
  [],
);
