"use client";

import { useRouter } from "next/navigation";
import { useId, useRef, useState } from "react";
import { ApiError, createAim, updateSettings, uploadFile } from "@/lib/api";
import { useSession } from "@/lib/session";

const MAX_FILES = 5;

/** "What do you want to understand?" with optional notes (PDF, Markdown, text; 10 MB each). */
export function AimComposer({ compact = false }: { compact?: boolean }) {
  const router = useRouter();
  const { session, refresh } = useSession();
  const [text, setText] = useState("");
  const [files, setFiles] = useState<File[]>([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const fileInput = useRef<HTMLInputElement>(null);
  const textId = useId();
  const fileId = useId();
  const optInId = useId();
  const [savingOptIn, setSavingOptIn] = useState(false);
  const optIn = session.status === "ready" && session.me.hosted_notes_opt_in;

  const toggleOptIn = async (on: boolean) => {
    if (session.status !== "ready") return;
    setSavingOptIn(true);
    try {
      await updateSettings(session.token, on);
      await refresh();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not save the setting. Please try again.");
    } finally {
      setSavingOptIn(false);
    }
  };

  const submit = async () => {
    if (session.status !== "ready" || text.trim().length < 3) return;
    setBusy(true);
    setError("");
    try {
      const ids: string[] = [];
      for (const f of files) ids.push((await uploadFile(session.token, f)).upload_id);
      const aim = await createAim(session.token, text.trim(), ids);
      router.push(`/aims/${aim.aim_id}`);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Something went wrong. Please try again.");
      setBusy(false);
    }
  };

  return (
    <form
      className="space-y-3"
      onSubmit={(e) => {
        e.preventDefault();
        void submit();
      }}
      aria-label="New aim"
    >
      <label htmlFor={textId} className={compact ? "sr-only" : "block text-sm font-semibold"}>
        What do you want to understand?
      </label>
      <div className="flex flex-col gap-2 sm:flex-row">
        <input
          id={textId}
          value={text}
          maxLength={500}
          onChange={(e) => setText(e.target.value)}
          placeholder="For example: Bayes' theorem, or how binary search works"
          className="min-w-0 flex-1 rounded-xl border border-line-strong px-3 py-2"
          data-testid="aim-input"
        />
        <button
          type="submit"
          disabled={busy || text.trim().length < 3 || session.status !== "ready"}
          className="rounded-full bg-primary px-5 py-2 font-semibold text-on-primary disabled:bg-sunken disabled:text-fg-muted"
        >
          {busy ? "Starting…" : "Build my map"}
        </button>
      </div>
      <div className="flex flex-wrap items-center gap-2 text-sm">
        <label htmlFor={fileId} className="cursor-pointer rounded-full border border-line-strong px-3 py-1 text-fg hover:border-primary">
          Add notes (optional)
        </label>
        <input
          id={fileId}
          ref={fileInput}
          type="file"
          multiple
          accept=".pdf,.md,.markdown,.txt,application/pdf,text/plain,text/markdown"
          className="sr-only"
          onChange={(e) => {
            const picked = Array.from(e.target.files ?? []);
            const tooBig = picked.find((f) => f.size > 10 * 1024 * 1024);
            if (tooBig) setError(`${tooBig.name} is larger than 10 MB.`);
            setFiles(picked.filter((f) => f.size <= 10 * 1024 * 1024).slice(0, MAX_FILES));
          }}
        />
        {files.map((f) => (
          <span key={f.name} className="rounded-full bg-sunken px-3 py-1 text-fg">
            {f.name}
          </span>
        ))}
        {files.length > 0 ? (
          <button
            type="button"
            className="text-fg-muted underline"
            onClick={() => {
              setFiles([]);
              if (fileInput.current) fileInput.current.value = "";
            }}
          >
            Remove
          </button>
        ) : null}
      </div>
      {/* ADR-008: notes stay local unless the learner opts in. */}
      <p className="text-xs text-fg-muted" data-testid="notes-privacy">
        Your notes are read only by SyncBud&apos;s own model unless you turn on the setting below.
      </p>
      <label htmlFor={optInId} className="flex items-center gap-2 text-sm text-fg">
        <input
          id={optInId}
          type="checkbox"
          checked={optIn}
          disabled={savingOptIn || session.status !== "ready"}
          onChange={(e) => void toggleOptIn(e.target.checked)}
          className="h-4 w-4 accent-primary"
          data-testid="notes-opt-in"
        />
        Use my uploaded notes with the online AI for better results
      </label>
      <p role="alert" className="text-sm text-bad">
        {error}
      </p>
    </form>
  );
}
