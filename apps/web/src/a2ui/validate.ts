// Validation in front of the A2UI message processor (FR-UI-3, FR-UI-6, ADR-001).
//
// The M0 spike showed the processor rejects bad props for known components but
// silently accepts unknown component types, so every message is checked against the
// generated SyncBud schema first. An invalid component is replaced by a FallbackCard
// with the same id; any other invalid message is dropped. Nothing invalid reaches
// the renderer, and nothing here throws.
import {
  A2uiMessage,
  CodeBlock,
  ConceptGraph,
  FallbackCard,
  MathBlock,
  PredictionCheck,
  ScenarioCard,
  Timeline,
  TraceStepper,
  type A2uiMessageType,
} from "@syncbud/schemas";
import type { ZodType } from "zod/v4";

export const PROTOCOL_VERSION = "1.0";
export const CATALOG_ID = "https://syncbud.dev/catalogs/learning/v1.json";
export const FALLBACK_MESSAGE = "This part could not be shown.";

/** Catalog component name -> generated props schema. Add each new catalog component here. */
export const COMPONENT_SCHEMAS: Record<string, ZodType> = {
  CodeBlock,
  ConceptGraph,
  FallbackCard,
  MathBlock,
  PredictionCheck,
  ScenarioCard,
  Timeline,
  TraceStepper,
};

export interface Rejection {
  index: number;
  reason: string;
}

const ID_RE = /^[A-Za-z_][A-Za-z0-9_-]*$/;

function fallbackFor(raw: unknown, index: number) {
  const rawId = (raw as { id?: unknown } | null)?.id;
  const id = typeof rawId === "string" && ID_RE.test(rawId) && rawId.length <= 64 ? rawId : `fallback-${index}`;
  return { id, component: "FallbackCard", message: FALLBACK_MESSAGE };
}

function repairComponents(message: unknown, rejections: Rejection[], index: number): unknown {
  const body = (message as { updateComponents?: { components?: unknown } } | null)?.updateComponents;
  if (!body || !Array.isArray(body.components)) return message;
  const components = body.components.map((c: unknown, i: number) => {
    const name = (c as { component?: unknown } | null)?.component;
    // Own keys only: "constructor" or "toString" must not find Object.prototype (fuzz, D-066).
    const schema = typeof name === "string" && Object.hasOwn(COMPONENT_SCHEMAS, name) ? COMPONENT_SCHEMAS[name] : undefined;
    if (schema?.safeParse(c).success) return c;
    rejections.push({ index, reason: `component ${i} (${String(name)}) replaced by FallbackCard` });
    return fallbackFor(c, i);
  });
  return { ...(message as object), updateComponents: { ...body, components } };
}

export function validateMessages(raw: readonly unknown[]): { messages: A2uiMessageType[]; rejections: Rejection[] } {
  const messages: A2uiMessageType[] = [];
  const rejections: Rejection[] = [];
  raw.forEach((m, index) => {
    const parsed = A2uiMessage.safeParse(repairComponents(m, rejections, index));
    if (parsed.success) messages.push(parsed.data);
    else rejections.push({ index, reason: `message dropped: ${parsed.error.issues[0]?.message ?? "invalid"}` });
  });
  return { messages, rejections };
}
