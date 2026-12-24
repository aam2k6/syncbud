"use client";

// The "favourite part" chips (FR-HOB-4): the hobby's L2 children from the Interest Graph,
// read once the hobby is linked. No made-up parts: none are shown until the graph has them.
import { useEffect, useState } from "react";
import { getHobbyChildren } from "./api";
import type { Part } from "./profile-store";
import { useSession } from "./session";

export function useParts(nodeId: string | undefined): Part[] {
  const { session } = useSession();
  const token = session.status === "ready" ? session.token : null;
  const [parts, setParts] = useState<{ node: string; parts: Part[] }>({ node: "", parts: [] });

  useEffect(() => {
    if (!token || !nodeId) return;
    let stale = false;
    getHobbyChildren(token, nodeId)
      .then((res) => {
        if (!stale) setParts({ node: nodeId, parts: res.children.slice(0, 6).map(({ node_id, label }) => ({ node_id, label })) });
      })
      .catch(() => {});
    return () => {
      stale = true;
    };
  }, [token, nodeId]);

  return nodeId && parts.node === nodeId ? parts.parts : [];
}
