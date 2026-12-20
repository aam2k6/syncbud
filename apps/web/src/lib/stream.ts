"use client";

// The session's SSE stream (FR-ONB-2, FR-UI-1): trade the bearer token for a 60 s
// single-use ticket, then open EventSource with the ticket in the URL.
import { EventType } from "@ag-ui/core";
import { EventSchema } from "@ag-ui/core/schemas";
import { useEffect, useState } from "react";
import { API_URL, createStreamTicket } from "./api";
import { useSession } from "./session";

export type StreamStatus = "connecting" | "live" | "offline";

export function useSessionStream(onEvent?: (e: unknown) => void): StreamStatus {
  const { session } = useSession();
  const [status, setStatus] = useState<StreamStatus>("connecting");
  const token = session.status === "ready" ? session.token : null;

  useEffect(() => {
    if (!token) return;
    let source: EventSource | null = null;
    let closed = false;
    createStreamTicket(token)
      .then(({ ticket }) => {
        if (closed) return;
        source = new EventSource(`${API_URL}/v1/stream?ticket=${encodeURIComponent(ticket)}`);
        source.onmessage = (msg) => {
          const parsed = EventSchema.safeParse(JSON.parse(msg.data as string));
          if (!parsed.success) return;
          if (parsed.data.type === EventType.CUSTOM && parsed.data.name === "syncbud.stream_ready") setStatus("live");
          onEvent?.(parsed.data);
        };
        // A ticket is single use, so a dropped stream needs a new ticket; M1 adds reconnect.
        source.onerror = () => {
          source?.close();
          setStatus("offline");
        };
      })
      .catch(() => setStatus("offline"));
    return () => {
      closed = true;
      source?.close();
    };
  }, [token, onEvent]);

  return status;
}
