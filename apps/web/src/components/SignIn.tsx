"use client";

// FR-ONB-3: a guest saves their progress to a GitHub or Google account (D-065). Quiet header
// control: the page's own action stays the primary button. Only the providers this deployment
// has set up are offered; with none, nothing is shown.
import { Check, LogIn } from "lucide-react";
import { useEffect, useId, useRef, useState } from "react";
import { button } from "@/design/ui";
import { getAuthProviders, startSignIn, type ProviderName } from "@/lib/api";
import { useSession } from "@/lib/session";

const NAMES: Record<ProviderName, string> = {
  github: "GitHub",
  google: "Google",
  mock: "test account",
};

export function SignIn() {
  const { session } = useSession();
  const [providers, setProviders] = useState<ProviderName[]>([]);
  const [open, setOpen] = useState(false);
  const [error, setError] = useState("");
  const panelId = useId();
  const wrap = useRef<HTMLDivElement>(null);

  useEffect(() => {
    getAuthProviders()
      .then((r) => setProviders(r.providers))
      .catch(() => setProviders([]));
  }, []);

  useEffect(() => {
    if (!open) return;
    const close = (e: MouseEvent | KeyboardEvent) => {
      if (
        e instanceof KeyboardEvent
          ? e.key === "Escape"
          : !wrap.current?.contains(e.target as Node)
      )
        setOpen(false);
    };
    document.addEventListener("mousedown", close);
    document.addEventListener("keydown", close);
    return () => {
      document.removeEventListener("mousedown", close);
      document.removeEventListener("keydown", close);
    };
  }, [open]);

  if (session.status !== "ready") return null;
  if (session.me.kind === "oauth")
    return (
      <span
        className="flex items-center gap-1 text-sm text-fg-muted"
        data-testid="signed-in"
      >
        <Check aria-hidden="true" className="size-4 text-ok" /> Signed in
      </span>
    );
  if (providers.length === 0) return null;

  const go = async (p: ProviderName) => {
    setError("");
    try {
      const { authorize_url } = await startSignIn(session.token, p);
      window.location.assign(authorize_url);
    } catch {
      setError(
        "Sign-in isn't available right now. Your progress is still saved on this device.",
      );
    }
  };

  return (
    <div ref={wrap} className="relative">
      <button
        type="button"
        aria-expanded={open}
        aria-controls={panelId}
        onClick={() => setOpen((o) => !o)}
        className={`${button.quiet} min-h-11 gap-1.5 px-3 text-sm`}
      >
        <LogIn aria-hidden="true" className="size-4" />
        Sign in
      </button>
      {open ? (
        <div
          id={panelId}
          className="panel absolute right-0 top-full z-40 mt-2 w-72 space-y-3 p-4"
        >
          <p className="text-sm text-fg">
            Keep your hobbies and progress on any device. Nothing on this device
            is lost.
          </p>
          {providers.map((p) => (
            <button
              key={p}
              type="button"
              className={`${button.secondary} w-full justify-center`}
              onClick={() => void go(p)}
            >
              Continue with {NAMES[p]}
            </button>
          ))}
          {error ? (
            <p role="alert" className="text-sm text-bad">
              {error}
            </p>
          ) : null}
        </div>
      ) : null}
    </div>
  );
}
