"use client";

// FR-ONB-3: the provider sends the learner back here with `code` and `state`; the API checks
// both and returns the account token (D-065). The state works once, so this runs once.
import Link from "next/link";
import { useParams, useRouter, useSearchParams } from "next/navigation";
import { Suspense, useEffect, useRef, useState } from "react";
import { button } from "@/design/ui";
import { ApiError, finishSignIn, type ProviderName } from "@/lib/api";
import { useSession } from "@/lib/session";

const PROVIDERS: readonly string[] = ["github", "google", "mock"];

function Callback() {
  const { provider } = useParams<{ provider: string }>();
  const params = useSearchParams();
  const router = useRouter();
  const { session, adopt } = useSession();
  const [result, setResult] = useState<{
    failed: boolean;
    message: string;
  } | null>(null);
  const ran = useRef(false);
  const code = params.get("code");
  const state = params.get("state");
  // A cancelled or broken return needs no API call: it is known while rendering.
  const invalid =
    !PROVIDERS.includes(provider) || !code || !state
      ? params.get("error")
        ? "Sign-in was cancelled. You're still using SyncBud on this device."
        : "This sign-in link isn't valid."
      : null;

  useEffect(() => {
    if (invalid || !code || !state || session.status !== "ready" || ran.current)
      return;
    ran.current = true;
    finishSignIn(session.token, provider as ProviderName, code, state)
      .then(async (account) => {
        await adopt(account.token);
        setResult({
          failed: false,
          message: account.merged
            ? "Signed in. Your progress from this device is now in your account."
            : "Signed in. Your progress is saved to your account.",
        });
        router.replace(account.onboarding_completed ? "/home" : "/onboarding");
      })
      .catch((err: unknown) => {
        setResult({
          failed: true,
          message:
            err instanceof ApiError && err.status !== 500
              ? err.message
              : "Sign-in didn't finish. Please try again.",
        });
      });
  }, [invalid, code, state, session, provider, adopt, router]);

  const failed = invalid !== null || result?.failed === true;
  const message = invalid ?? result?.message ?? "Signing you in…";

  return (
    <main
      className="mx-auto max-w-md px-4 py-16 text-center"
      data-testid="auth-callback"
    >
      <h1 className="font-display text-2xl font-extrabold">
        {failed ? "Not signed in" : "Signing in"}
      </h1>
      <p role="status" className="mt-3 text-fg-muted">
        {message}
      </p>
      {failed ? (
        <Link href="/home" className={`${button.secondary} mt-6 inline-flex`}>
          Back to SyncBud
        </Link>
      ) : null}
    </main>
  );
}

export default function AuthCallbackPage() {
  return (
    <Suspense fallback={null}>
      <Callback />
    </Suspense>
  );
}
