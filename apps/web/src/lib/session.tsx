"use client";

import type { MeType } from "@syncbud/schemas";
import { createContext, useCallback, useContext, useEffect, useState, type ReactNode } from "react";
import { ensureSession, getMe } from "./api";

type Session =
  | { status: "loading" }
  | { status: "error"; message: string }
  | { status: "ready"; token: string; me: MeType };

type Ctx = { session: Session; refresh: () => Promise<void>; adopt: (token: string) => Promise<void> };
const SessionContext = createContext<Ctx | null>(null);

export function SessionProvider({ children }: { children: ReactNode }) {
  const [session, setSession] = useState<Session>({ status: "loading" });

  useEffect(() => {
    let cancelled = false;
    ensureSession()
      .then(({ token, me }) => !cancelled && setSession({ status: "ready", token, me }))
      .catch((err: unknown) => {
        if (!cancelled) setSession({ status: "error", message: err instanceof Error ? err.message : "error" });
      });
    return () => {
      cancelled = true;
    };
  }, []);

  const refresh = useCallback(async () => {
    if (session.status !== "ready") return;
    setSession({ ...session, me: await getMe(session.token) });
  }, [session]);

  /** Switch to another token (the account's, after sign-in, D-065). */
  const adopt = useCallback(async (token: string) => {
    setSession({ status: "ready", token, me: await getMe(token) });
  }, []);

  return <SessionContext.Provider value={{ session, refresh, adopt }}>{children}</SessionContext.Provider>;
}

export function useSession() {
  const ctx = useContext(SessionContext);
  if (!ctx) throw new Error("useSession outside SessionProvider");
  return ctx;
}
