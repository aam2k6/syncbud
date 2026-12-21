"use client";

import { A2uiSurface } from "@a2ui/react";
import { useEffect, useMemo, useState } from "react";
import { applyMessages, createLearningProcessor, type LearningAction } from "./adapter";

/** Renders every surface created by a batch of A2UI messages. */
export function A2uiView({
  messages,
  onAction,
}: {
  messages: readonly unknown[];
  onAction?: (action: LearningAction) => void;
}) {
  const [errors, setErrors] = useState<string[]>([]);
  // Actions go through a stable event bus, so a new callback never rebuilds the processor.
  const [bus] = useState(() => new EventTarget());
  useEffect(() => {
    if (!onAction) return;
    const listen = (e: Event) => onAction((e as CustomEvent<LearningAction>).detail);
    bus.addEventListener("action", listen);
    return () => bus.removeEventListener("action", listen);
  }, [bus, onAction]);
  const processor = useMemo(
    () =>
      createLearningProcessor(
        (e) => setErrors((x) => [...x, e]),
        (a) => bus.dispatchEvent(new CustomEvent("action", { detail: a })),
      ),
    [bus],
  );
  const [surfaces, setSurfaces] = useState(() => Array.from(processor.model.surfacesMap.values()));

  useEffect(() => {
    const sync = () => setSurfaces(Array.from(processor.model.surfacesMap.values()));
    const created = processor.onSurfaceCreated(sync);
    const deleted = processor.onSurfaceDeleted(sync);
    applyMessages(processor, messages);
    sync();
    return () => {
      created.unsubscribe();
      deleted.unsubscribe();
    };
  }, [processor, messages]);

  useEffect(() => () => processor.dispose(), [processor]);

  return (
    <div className="space-y-4" data-testid="a2ui-view">
      {surfaces.map((s) => (
        <A2uiSurface key={s.id} surface={s as never} />
      ))}
      {errors.length > 0 ? <p className="sr-only">{errors.length} rendering errors logged</p> : null}
    </div>
  );
}
