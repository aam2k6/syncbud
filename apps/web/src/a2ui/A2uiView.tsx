"use client";

import { A2uiSurface } from "@a2ui/react";
import { useEffect, useMemo, useState } from "react";
import { applyMessages, createLearningProcessor } from "./adapter";

/** Renders every surface created by a batch of A2UI messages. */
export function A2uiView({ messages }: { messages: readonly unknown[] }) {
  const [errors, setErrors] = useState<string[]>([]);
  const processor = useMemo(() => createLearningProcessor((e) => setErrors((x) => [...x, e])), []);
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
