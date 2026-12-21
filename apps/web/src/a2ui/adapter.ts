"use client";

// The only module that talks to @a2ui/* (SRS A-3, ADR-001). Pages and components
// use this adapter, so the renderer can be replaced without touching them.
import { MessageProcessor } from "@a2ui/web_core";
import { learningCatalog } from "./catalog";
import { validateMessages, type Rejection } from "./validate";

export type LearningProcessor = MessageProcessor;

export function createLearningProcessor(onError: (reason: string) => void): LearningProcessor {
  return new MessageProcessor([learningCatalog], undefined, {
    version: "v1.0",
    reportErrorsOnly: true,
    errorHandler: (e) => onError(JSON.stringify(e)),
  });
}

/** Validate, then apply. Returns what was rejected so callers can log it (FR-UI-3). */
export function applyMessages(processor: LearningProcessor, raw: readonly unknown[]): Rejection[] {
  const { messages, rejections } = validateMessages(raw);
  if (messages.length) processor.processMessages(messages as never);
  for (const r of rejections) console.warn("[a2ui] rejected", r);
  return rejections;
}
