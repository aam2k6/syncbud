"use client";

import { useRouter } from "next/navigation";
import { useId, useRef, useState } from "react";
import { ApiError, createAim, uploadFile } from "@/lib/api";
import { useSession } from "@/lib/session";

const MAX_FILES = 5;

/** "What do you want to understand?" with optional notes (PDF, Markdown, text; 10 MB each). */
export function AimComposer({ compact = false }: { compact?: boolean }) {
  const router = useRouter();
  const { session } = useSession();
  const [text, setText] = useState("");
  const [files, setFiles] = useState<File[]>([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const fileInput = useRef<HTMLInputElement>(null);
  const textId = useId();
  const fileId = useId();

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
          className="min-w-0 flex-1 rounded-xl border border-ink-300 px-3 py-2"
          data-testid="aim-input"
        />
        <button
          type="submit"
          disabled={busy || text.trim().length < 3 || session.status !== "ready"}
          className="rounded-full bg-brand-600 px-5 py-2 font-semibold text-white disabled:bg-ink-300"
        >
          {busy ? "Starting…" : "Build my map"}
        </button>
      </div>
      <div className="flex flex-wrap items-center gap-2 text-sm">
        <label htmlFor={fileId} className="cursor-pointer rounded-full border border-ink-300 px-3 py-1 text-ink-700 hover:border-brand-600">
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
          <span key={f.name} className="rounded-full bg-ink-100 px-3 py-1 text-ink-700">
            {f.name}
          </span>
        ))}
        {files.length > 0 ? (
          <button
            type="button"
            className="text-ink-600 underline"
            onClick={() => {
              setFiles([]);
              if (fileInput.current) fileInput.current.value = "";
            }}
          >
            Remove
          </button>
        ) : null}
      </div>
      <p role="alert" className="text-sm text-bad-700">
        {error}
      </p>
    </form>
  );
}
