"use client";

// Learning components (SRS 8.2): ConceptGraph, ScenarioCard, TraceStepper, CodeBlock, Timeline,
// PredictionCheck.
// All text is plain React text (FR-UI-6). Components never compute truths or call the API
// (FR-UI-4): they dispatch A2UI actions and the page decides what to do.
import { createComponentImplementation } from "@a2ui/react";
import { CommonSchemas } from "@a2ui/web_core/v1_0";
import { useId, useMemo, useState, type ReactNode } from "react";
import { button } from "@/design/ui";
import { z } from "zod";

type Dispatch = { dispatchAction: (a: { event: { name: string; context: Record<string, unknown> } }) => unknown };

function send(context: unknown, name: string, payload: Record<string, unknown>) {
  void (context as Dispatch).dispatchAction({ event: { name, context: payload } });
}

// ---- CodeBlock -------------------------------------------------------------------------

const CodeBlockApi = {
  name: "CodeBlock",
  schema: z.object({ code: z.string(), language: z.string(), label: z.string().optional() }),
};

export const CodeBlockView = createComponentImplementation(CodeBlockApi, ({ props }) => (
  <figure className="overflow-hidden rounded-panel bg-code text-sm text-on-code">
    {props.label ? <figcaption className="px-4 pt-3 text-xs text-code-muted">{props.label}</figcaption> : null}
    <pre className="overflow-x-auto p-4 font-mono leading-6" tabIndex={0} aria-label={props.label ?? "Code"}>
      <code>{props.code}</code>
    </pre>
  </figure>
));

// ---- ConceptGraph (D-003: SVG + an accessible list, no graph library) -------------------

type GNode = { id: string; label: string; kind: string; state: string };
type GEdge = { source: string; target: string; kind: string };

type StateStyle = { fill: string; stroke: string; text: string; word: string };
const LOCKED: StateStyle = { fill: "var(--color-sunken)", stroke: "var(--color-line-strong)", text: "var(--color-fg-muted)", word: "Needs earlier concepts" };
const STATE_STYLE: Record<string, StateStyle> = {
  understood: { fill: "var(--color-ok-soft)", stroke: "var(--color-ok)", text: "var(--color-ok)", word: "Understood" },
  in_progress: { fill: "var(--color-primary-soft)", stroke: "var(--color-primary)", text: "var(--color-primary-strong)", word: "In progress" },
  available: { fill: "var(--color-surface)", stroke: "var(--color-primary)", text: "var(--color-fg)", word: "Ready to start" },
  locked: LOCKED,
  pending: { fill: "var(--color-warn-soft)", stroke: "var(--color-warn)", text: "var(--color-warn)", word: "Being prepared" },
};

/** Layer = longest prerequisite chain before the node; order inside a layer is stable. */
export function layout(nodes: GNode[], edges: GEdge[]) {
  const ids = new Set(nodes.map((n) => n.id));
  const preds = new Map<string, string[]>(nodes.map((n) => [n.id, []]));
  for (const e of edges) if (ids.has(e.source) && ids.has(e.target)) preds.get(e.target)!.push(e.source);
  const layer = new Map<string, number>();
  const visit = (id: string, seen: Set<string>): number => {
    if (layer.has(id)) return layer.get(id)!;
    if (seen.has(id)) return 0; // defensive: the server only sends DAGs
    seen.add(id);
    const l = Math.max(-1, ...preds.get(id)!.map((p) => visit(p, seen))) + 1;
    layer.set(id, l);
    return l;
  };
  nodes.forEach((n) => visit(n.id, new Set()));
  const columns: string[][] = [];
  for (const n of nodes) (columns[layer.get(n.id)!] ??= []).push(n.id);
  const pos = new Map<string, { x: number; y: number }>();
  columns.forEach((col, x) => col.forEach((id, y) => pos.set(id, { x, y })));
  return { pos, width: columns.length, height: Math.max(1, ...columns.map((c) => c.length)) };
}

const ConceptGraphApi = {
  name: "ConceptGraph",
  schema: z.object({
    title: z.string().optional(),
    nodes: z.array(z.any()),
    edges: z.array(z.any()),
    selected: z.string().nullable().optional(),
  }),
};

const W = 176;
const H = 56;
const GX = 64;
const GY = 24;

export const ConceptGraphView = createComponentImplementation(ConceptGraphApi, ({ props, context }) => {
  const nodes = props.nodes as GNode[];
  const edges = props.edges as GEdge[];
  const { pos, width, height } = useMemo(() => layout(nodes, edges), [nodes, edges]);
  const titleId = useId();
  const open = (id: string) => send(context, "open_concept", { node_id: id });
  const vbW = width * (W + GX) - GX + 16;
  const vbH = height * (H + GY) - GY + 16;
  const at = (id: string) => {
    const p = pos.get(id) ?? { x: 0, y: 0 };
    return { x: 8 + p.x * (W + GX), y: 8 + p.y * (H + GY) };
  };
  return (
    <figure className="panel p-4 sm:p-6" aria-labelledby={titleId}>
      <figcaption id={titleId} className="mb-3 text-base font-bold">
        {props.title ?? "Concept map"}
      </figcaption>
      {/* on a laptop only a wide map is cut off */}
      <p className={`mb-2 text-sm text-fg-muted ${vbW > 900 ? "" : "sm:hidden"}`}>
        Swipe or scroll the map sideways to see all of it, or use the list below.
      </p>
      <div className="overflow-x-auto" aria-hidden="true">
        <svg viewBox={`0 0 ${vbW} ${vbH}`} width={vbW} height={vbH} className="max-w-none" data-testid="concept-graph-svg">
          <defs>
            <marker id="arrow" viewBox="0 0 10 10" refX="10" refY="5" markerWidth="7" markerHeight="7" orient="auto">
              <path d="M0,0 L10,5 L0,10 z" fill="var(--color-line-strong)" />
            </marker>
          </defs>
          {edges.map((e) => {
            const a = at(e.source);
            const b = at(e.target);
            return (
              <path
                key={`${e.source}-${e.target}`}
                d={`M${a.x + W},${a.y + H / 2} C${a.x + W + GX / 2},${a.y + H / 2} ${b.x - GX / 2},${b.y + H / 2} ${b.x},${b.y + H / 2}`}
                fill="none"
                stroke="var(--color-line-strong)"
                strokeWidth={2}
                markerEnd="url(#arrow)"
              />
            );
          })}
          {nodes.map((n) => {
            const p = at(n.id);
            const st = STATE_STYLE[n.state] ?? LOCKED;
            const selected = props.selected === n.id;
            return (
              <g key={n.id} transform={`translate(${p.x},${p.y})`} className="cursor-pointer" onClick={() => open(n.id)}>
                <rect width={W} height={H} rx={14} fill={st.fill} stroke={selected ? "var(--color-edge)" : st.stroke} strokeWidth={selected ? 3 : 2} />
                <text x={W / 2} y={H / 2 - 3} textAnchor="middle" fontSize={13} fontWeight={600} fill={st.text}>
                  {n.label.length > 24 ? `${n.label.slice(0, 23)}…` : n.label}
                </text>
                <text x={W / 2} y={H / 2 + 14} textAnchor="middle" fontSize={11} fill={st.text}>
                  {st.word}
                </text>
              </g>
            );
          })}
        </svg>
      </div>
      <ol className="mt-4 grid gap-2 sm:grid-cols-2" data-testid="concept-list">
        {nodes.map((n, i) => {
          const st = STATE_STYLE[n.state] ?? LOCKED;
          return (
            <li key={n.id}>
              <button
                type="button"
                onClick={() => open(n.id)}
                aria-current={props.selected === n.id ? "step" : undefined}
                className="flex w-full items-center justify-between gap-2 rounded-panel border border-line px-3 py-2 text-left text-sm hover:border-primary"
              >
                <span>
                  <span className="mr-2 text-fg-muted">{i + 1}.</span>
                  {n.label}
                </span>
                <span className="shrink-0 rounded-full px-2 py-0.5 text-xs font-semibold" style={{ background: st.fill, color: st.text }}>
                  {st.word}
                </span>
              </button>
            </li>
          );
        })}
      </ol>
    </figure>
  );
});

// ---- ScenarioCard -----------------------------------------------------------------------

type Answer = { kind: string; options?: { id: string; label: string }[]; placeholder?: string };
type Feedback = { correct: boolean; message: string; expected: string } | null | undefined;

const ScenarioCardApi = {
  name: "ScenarioCard",
  schema: z.object({
    item_id: z.string(),
    title: z.string().optional(),
    prompt: z.string(),
    // Declared as a ChildList: the binder only resolves child ids in child-list properties.
    media: CommonSchemas.ChildList.optional(),
    answer: z.any(),
    judged: z.boolean().optional(),
    feedback: z.any().optional(),
  }),
};

function TypedAnswer(p: {
  kind: string;
  placeholder?: string;
  value: string;
  onChange: (v: string) => void;
  onEnter: () => void;
  disabled?: boolean;
  label?: string;
}) {
  const id = useId();
  return (
    <div className="mt-4">
      <label htmlFor={id} className="sr-only">
        {p.label ?? "Your answer"}
      </label>
      <input
        id={id}
        type="text"
        inputMode={p.kind === "integer" || p.kind === "rational" ? "decimal" : "text"}
        autoComplete="off"
        maxLength={500}
        disabled={p.disabled}
        value={p.value}
        placeholder={p.placeholder ?? ""}
        onChange={(e) => p.onChange(e.target.value)}
        onKeyDown={(e) => e.key === "Enter" && p.onEnter()}
        className="w-full rounded-[10px] border border-line-strong px-3 py-2 font-mono"
      />
    </div>
  );
}

function FeedbackPanel({ feedback }: { feedback: NonNullable<Feedback> }) {
  return (
    <div
      role="status"
      className={`mt-4 rounded-panel p-3 text-sm ${feedback.correct ? "bg-ok-soft text-ok" : "bg-bad-soft text-bad"}`}
    >
      <p className="font-semibold">{feedback.correct ? "Correct" : "Not quite"}</p>
      {feedback.message ? <p>{feedback.message}</p> : null}
      {!feedback.correct && feedback.expected ? <p className="mt-1">Answer: {feedback.expected}</p> : null}
    </div>
  );
}

export const ScenarioCardView = createComponentImplementation(ScenarioCardApi, ({ props, buildChild, context }) => {
  const answer = props.answer as Answer;
  const media = (Array.isArray(props.media) ? props.media : []) as (string | { id: string; basePath: string })[];
  const feedback = props.feedback as Feedback;
  const done = feedback != null;
  const [value, setValue] = useState("");
  const submit = () => {
    if (!value.trim() || done) return;
    send(context, "submit_answer", { item_id: props.item_id, answer: value.trim() });
  };
  let input: ReactNode;
  if (answer.kind === "choice") {
    input = (
      <fieldset className="mt-4" disabled={done}>
        <legend className="sr-only">Choices</legend>
        <div className="grid gap-2">
          {(answer.options ?? []).map((o) => (
            <label
              key={o.id}
              className={`flex cursor-pointer items-center gap-3 rounded-panel border px-3 py-2 text-sm ${value === o.id ? "border-primary bg-primary-soft" : "border-line"}`}
            >
              <input type="radio" name={`choice-${props.item_id}`} value={o.id} checked={value === o.id} onChange={() => setValue(o.id)} />
              {o.label}
            </label>
          ))}
        </div>
      </fieldset>
    );
  } else {
    input = <TypedAnswer kind={answer.kind} placeholder={answer.placeholder} value={value} onChange={setValue} onEnter={submit} disabled={done} />;
  }
  return (
    <article className="panel p-5 sm:p-6" aria-label={props.title ?? "Question"} data-testid="scenario-card">
      <header className="flex items-center justify-between gap-2">
        <h3 className="text-sm font-bold uppercase tracking-wide text-fg-muted">{props.title ?? "Question"}</h3>
        {props.judged ? (
          <span className="rounded-full bg-warn-soft px-2 py-0.5 text-xs font-semibold text-warn" title="Checked against a rubric, not proven by a kernel">
            judged, not proven
          </span>
        ) : (
          <span className="rounded-full bg-ok-soft px-2 py-0.5 text-xs font-semibold text-ok">checked exactly</span>
        )}
      </header>
      <p className="mt-2 text-lg">{props.prompt}</p>
      {media.length > 0 ? (
        <div className="mt-3 space-y-3">
          {media.map((child) => {
            const id = typeof child === "string" ? child : child.id;
            return <div key={id}>{buildChild(id, typeof child === "string" ? undefined : child.basePath)}</div>;
          })}
        </div>
      ) : null}
      {input}
      {done ? (
        <FeedbackPanel feedback={feedback} />
      ) : (
        <div className="mt-4 flex justify-end gap-2">
          <button type="button" className="rounded-full px-4 py-2 text-sm font-semibold text-fg" onClick={() => send(context, "skip", { item_id: props.item_id })}>
            Skip
          </button>
          <button
            type="button"
            className={`${button.primary} text-sm`}
            disabled={!value.trim()}
            onClick={submit}
          >
            Check
          </button>
        </div>
      )}
    </article>
  );
});

// ---- TraceStepper -----------------------------------------------------------------------

type Step = { line: number; note?: string; vars?: { name: string; value: string }[] };

const TraceStepperApi = {
  name: "TraceStepper",
  schema: z.object({ title: z.string().optional(), code: z.string(), steps: z.array(z.any()), start: z.number().optional() }),
};

export const TraceStepperView = createComponentImplementation(TraceStepperApi, ({ props }) => {
  const steps = props.steps as Step[];
  const [i, setI] = useState(Math.min(props.start ?? 0, steps.length - 1));
  const step = steps[Math.min(i, steps.length - 1)];
  const lines = props.code.split("\n");
  return (
    <section className="rounded-panel border border-line p-3" aria-label={props.title ?? "Traced run"}>
      <div className="flex items-center justify-between gap-2">
        <h4 className="text-sm font-bold">{props.title ?? "Traced run"}</h4>
        <div className="flex items-center gap-2 text-sm">
          <button type="button" className="rounded-full border px-3 py-1 disabled:opacity-40" disabled={i === 0} onClick={() => setI(i - 1)}>
            Back
          </button>
          <span aria-live="polite">
            Step {i + 1} of {steps.length}
          </span>
          <button type="button" className="rounded-full border px-3 py-1 disabled:opacity-40" disabled={i >= steps.length - 1} onClick={() => setI(i + 1)}>
            Next
          </button>
        </div>
      </div>
      <pre className="mt-2 overflow-x-auto rounded-lg bg-code p-3 font-mono text-xs leading-5 text-on-code" tabIndex={0}>
        {lines.map((l, n) => (
          <div key={n} className={n + 1 === step?.line ? "bg-code-mark" : undefined} aria-current={n + 1 === step?.line ? "true" : undefined}>
            <span className="mr-3 inline-block w-6 text-right text-code-muted">{n + 1}</span>
            {l || " "}
          </div>
        ))}
      </pre>
      {step ? (
        <dl className="mt-2 grid grid-cols-[auto_1fr] gap-x-3 gap-y-1 text-xs">
          <dt className="text-fg-muted">now</dt>
          <dd>{step.note}</dd>
          {(step.vars ?? []).map((v) => (
            <div key={v.name} className="contents">
              <dt className="font-mono text-fg-muted">{v.name}</dt>
              <dd className="font-mono">{v.value}</dd>
            </div>
          ))}
        </dl>
      ) : null}
    </section>
  );
});

// ---- PredictionCheck (FR-LOOP-3) -----------------------------------------------------------

const PredictionCheckApi = {
  name: "PredictionCheck",
  schema: z.object({
    item_id: z.string(),
    question: z.string(),
    answer: z.any(),
    feedback: z.any().optional(),
    shown: z.boolean(),
  }),
};

export const PredictionCheckView = createComponentImplementation(PredictionCheckApi, ({ props, context }) => {
  const answer = props.answer as Answer;
  const feedback = props.feedback as Feedback;
  const [value, setValue] = useState("");
  const submit = () => {
    if (value.trim()) send(context, "predict", { item_id: props.item_id, answer: value.trim() });
  };
  if (feedback) {
    const tone = props.shown ? "bg-sunken text-fg" : feedback.correct ? "bg-ok-soft text-ok" : "bg-bad-soft text-bad";
    return (
      <div className="mt-2">
        <p className="font-semibold">{props.question}</p>
        <div className={`mt-2 rounded-panel p-3 text-sm ${tone}`} tabIndex={-1} data-testid="prediction-result">
          <p className="font-semibold">
            {props.shown ? "The answer" : feedback.correct ? "You predicted it" : "Not quite"}: <span className="font-mono">{feedback.expected}</span>
          </p>
          <p className="mt-1">{feedback.message}</p>
        </div>
      </div>
    );
  }
  return (
    <div className="mt-3 rounded-panel border-2 border-primary bg-surface p-4" data-testid="prediction">
      <p className="text-xs font-bold uppercase tracking-wide text-primary">Your prediction</p>
      <p className="mt-1 text-lg font-semibold">{props.question}</p>
      <TypedAnswer kind={answer.kind} placeholder={answer.placeholder} value={value} onChange={setValue} onEnter={submit} label={props.question} />
      <div className="mt-4 flex flex-wrap justify-end gap-2">
        <button type="button" className="min-h-11 rounded-full px-4 text-sm font-semibold text-fg" onClick={() => send(context, "show_me", { item_id: props.item_id })}>
          Show me
        </button>
        <button type="button" className={`${button.primary} text-sm`} disabled={!value.trim()} onClick={submit}>
          Check
        </button>
      </div>
    </div>
  );
});

// ---- Timeline: ordered steps, here a worked example (D-130) --------------------------------

const TimelineApi = {
  name: "Timeline",
  schema: z.object({
    title: z.string(),
    intro: z.string(),
    media: CommonSchemas.ChildList,
    lead: z.number().nullable(),
    events: z.array(z.any()),
    more: z.number(),
  }),
};

export const TimelineView = createComponentImplementation(TimelineApi, ({ props, buildChild }) => {
  const media = (Array.isArray(props.media) ? props.media : []) as (string | { id: string; basePath: string })[];
  const events = props.events as { text: string; child: number | null }[];
  const child = (k: number | null | undefined) => {
    const c = k == null ? undefined : media[k];
    if (c === undefined) return null;
    return typeof c === "string" ? buildChild(c) : buildChild(c.id, c.basePath);
  };
  return (
    <article className="panel p-5 sm:p-6" aria-label={props.title} data-testid="timeline">
      <h2 className="text-sm font-bold uppercase tracking-wide text-fg-muted">{props.title}</h2>
      <p className="mt-2 text-lg">{props.intro}</p>
      {props.lead != null ? <div className="mt-3">{child(props.lead)}</div> : null}
      <ol className="mt-4 space-y-5">
        {events.map((e, k) => (
          <li key={k} className="grid grid-cols-[auto_1fr] gap-x-3">
            <span aria-hidden="true" className="grid size-7 place-items-center rounded-full bg-primary-soft text-sm font-bold text-primary-strong">
              {k + 1}
            </span>
            <div className="min-w-0 pt-0.5">
              <p>{e.text}</p>
              {child(e.child)}
            </div>
          </li>
        ))}
      </ol>
      {props.more > 0 ? (
        <p className="mt-4 text-sm text-fg-muted">
          {props.more} more {props.more === 1 ? "step" : "steps"} after your prediction.
        </p>
      ) : null}
    </article>
  );
});
