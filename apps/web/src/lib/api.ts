// Typed client for the SyncBud API. Every response is validated with the generated
// zod schemas (SRS 9.2). Auth is a guest bearer token kept in localStorage (FR-ONB-2).
import {
  Me,
  OnboardingCategories,
  SessionCreated,
  StreamTicket,
  type OnboardingProgressType,
} from "@syncbud/schemas";
import type { ZodType } from "zod/v4";

export const API_URL = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000";
const TOKEN_KEY = "syncbud.guestToken";

export class ApiError extends Error {
  constructor(
    readonly status: number,
    message: string,
  ) {
    super(message);
  }
}

async function request<T>(path: string, schema: ZodType<T> | null, init: RequestInit = {}): Promise<T> {
  const res = await fetch(`${API_URL}${path}`, {
    ...init,
    headers: { "Content-Type": "application/json", ...(init.headers ?? {}) },
    credentials: "omit",
  });
  if (!res.ok) throw new ApiError(res.status, `${init.method ?? "GET"} ${path} -> ${res.status}`);
  if (schema === null) return undefined as T;
  return schema.parse(await res.json());
}

const auth = (token: string) => ({ Authorization: `Bearer ${token}` });

export function storedToken(): string | null {
  return typeof window === "undefined" ? null : window.localStorage.getItem(TOKEN_KEY);
}

export async function createSession() {
  const session = await request("/v1/sessions", SessionCreated, { method: "POST" });
  window.localStorage.setItem(TOKEN_KEY, session.token);
  return session;
}

export const getMe = (token: string) => request("/v1/me", Me, { headers: auth(token) });

/** Reuse the stored guest token if the API still accepts it; otherwise start a new guest. */
export async function ensureSession(): Promise<{ token: string; me: Me }> {
  const existing = storedToken();
  if (existing) {
    try {
      return { token: existing, me: await getMe(existing) };
    } catch (err) {
      if (!(err instanceof ApiError && err.status === 401)) throw err;
    }
  }
  const created = await createSession();
  return { token: created.token, me: await getMe(created.token) };
}

export const getCategories = () => request("/v1/onboarding/categories", OnboardingCategories);

export const postProgress = (token: string, body: OnboardingProgressType) =>
  request("/v1/onboarding/progress", null, {
    method: "POST",
    headers: auth(token),
    body: JSON.stringify(body),
  });

export const createStreamTicket = (token: string) =>
  request("/v1/stream-tickets", StreamTicket, { method: "POST", headers: auth(token) });
