"use client";

// The session's SSE stream (FR-ONB-2, FR-UI-1): trade the bearer token for a 60 s
// single-use ticket, then open EventSource with the ticket in the URL. One connection per
// tab is shared by every subscriber (compile progress, hobby statuses: D-072).
import { EventType } from "@ag-ui/core";
import { EventSchema } from "@ag-ui/core/schemas";
import { useEffect, useRef, useState } from "react";
import { API_URL, createStreamTicket } from "./api";
import { useSession } from "./session";

export type StreamStatus = "connecting" | "live" | "offline";

const RETRY_MIN_MS = 1000;
const RETRY_MAX_MS = 30_000;

type Listener = { event: (e: unknown) => void; status: (s: StreamStatus) => void };

class SharedStream {
  status: StreamStatus = "connecting";
  readonly listeners = new Set<Listener>();
  private source: EventSource | null = null;
  private retry: ReturnType<typeof setTimeout> | undefined;
  private delay = RETRY_MIN_MS;
  private closed = false;

  constructor(private readonly token: string) {
    this.connect();
  }

  private set(s: StreamStatus) {
    this.status = s;
    this.listeners.forEach((l) => l.status(s));
  }

  private connect() {
    createStreamTicket(this.token)
      .then(({ ticket }) => {
        if (this.closed) return;
        const source = new EventSource(`${API_URL}/v1/stream?ticket=${encodeURIComponent(ticket)}`);
        this.source = source;
        source.onmessage = (msg) => {
          const parsed = EventSchema.safeParse(JSON.parse(msg.data as string));
          if (!parsed.success) return;
          if (parsed.data.type === EventType.CUSTOM && parsed.data.name === "syncbud.stream_ready") {
            this.delay = RETRY_MIN_MS;
            this.set("live");
          }
          this.listeners.forEach((l) => l.event(parsed.data));
        };
        // A ticket is single use: a dropped stream reconnects with a new ticket, backing off.
        source.onerror = () => {
          source.close();
          this.set("offline");
          this.reconnect();
        };
      })
      .catch(() => {
        this.set("offline");
        this.reconnect();
      });
  }

  private reconnect() {
    if (this.closed) return;
    this.retry = setTimeout(() => this.connect(), this.delay);
    this.delay = Math.min(this.delay * 2, RETRY_MAX_MS);
  }

  close() {
    this.closed = true;
    clearTimeout(this.retry);
    this.source?.close();
  }
}

const streams = new Map<string, SharedStream>();

function subscribe(token: string, l: Listener): () => void {
  let s = streams.get(token);
  if (!s) {
    s = new SharedStream(token);
    streams.set(token, s);
  }
  s.listeners.add(l);
  l.status(s.status);
  const stream = s;
  return () => {
    stream.listeners.delete(l);
    if (stream.listeners.size === 0) {
      stream.close();
      if (streams.get(token) === stream) streams.delete(token);
    }
  };
}

export function useSessionStream(onEvent?: (e: unknown) => void): StreamStatus {
  const { session } = useSession();
  const [status, setStatus] = useState<StreamStatus>("connecting");
  const token = session.status === "ready" ? session.token : null;
  const handler = useRef(onEvent);

  useEffect(() => {
    handler.current = onEvent;
  }, [onEvent]);

  useEffect(() => {
    if (!token) return;
    return subscribe(token, { event: (e) => handler.current?.(e), status: setStatus });
  }, [token]);

  return status;
}
