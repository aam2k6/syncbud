"use client";

import { useRouter } from "next/navigation";
import { useEffect } from "react";
import { useSession } from "@/lib/session";

/** FR-ONB-1: a first visit opens onboarding; a learner who finished it lands on Home. */
export default function Entry() {
  const { session } = useSession();
  const router = useRouter();
  useEffect(() => {
    if (session.status === "ready") router.replace(session.me.onboarding_completed ? "/home" : "/onboarding");
  }, [session, router]);
  return (
    <main className="grid min-h-screen place-items-center">
      <p role="status">{session.status === "error" ? "SyncBud cannot reach its server right now." : "Loading SyncBud…"}</p>
    </main>
  );
}
