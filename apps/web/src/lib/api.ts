// Typed client for the SyncBud API. Every response is validated with the generated
// zod schemas (SRS 9.2). Auth is a guest bearer token kept in localStorage (FR-ONB-2).
import {
  AccountSession,
  ActionResult,
  AuthProviders,
  AuthStart,
  AimList,
  AimMap,
  AimSummary,
  ConceptView,
  HobbyChildren,
  HobbyProfile,
  HobbySearch,
  Me,
  OnboardingCategories,
  SessionCreated,
  StreamTicket,
  UploadCreated,
  UserHobby,
  type ActionRequestType,
  type HobbyCreateType,
  type PairwiseRequestType,
  type AuthProvidersType,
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

async function send(path: string, init: RequestInit = {}): Promise<Response> {
  const res = await fetch(`${API_URL}${path}`, {
    ...init,
    headers: { "Content-Type": "application/json", ...(init.headers ?? {}) },
    credentials: "omit",
  });
  if (!res.ok) throw new ApiError(res.status, await errorMessage(res));
  return res;
}

async function request<T>(path: string, schema: ZodType<T> | null, init: RequestInit = {}): Promise<T> {
  const res = await send(path, init);
  if (schema === null) return undefined as T;
  return schema.parse(await res.json());
}

/** The API's `detail` text is safe, learner-facing copy (for example a rate-limit message). */
async function errorMessage(res: Response): Promise<string> {
  if (res.status === 401) return "You have been signed out. Reload the page to go on.";
  const fallback = "Something went wrong. Please try again.";
  try {
    const body = (await res.json()) as { detail?: unknown };
    return typeof body.detail === "string" ? body.detail : fallback;
  } catch {
    return fallback;
  }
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

/** ADR-008: opt in (or out) of sending excerpts of uploaded notes to the online AI. */
export const updateSettings = (token: string, hostedNotesOptIn: boolean) =>
  request("/v1/me/settings", Me, {
    method: "PATCH",
    headers: auth(token),
    body: JSON.stringify({ hosted_notes_opt_in: hostedNotesOptIn }),
  });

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

// FR-ONB-3 sign-in (D-065): the account token replaces the guest token in localStorage.
export type ProviderName = AuthProvidersType["providers"][number];

export const getAuthProviders = () => request("/v1/auth/providers", AuthProviders);

export const startSignIn = (token: string, provider: ProviderName) =>
  request(`/v1/auth/${provider}/start`, AuthStart, { method: "POST", headers: auth(token) });

export async function finishSignIn(token: string, provider: ProviderName, code: string, state: string) {
  const account = await request(`/v1/auth/${provider}/callback`, AccountSession, {
    method: "POST",
    headers: auth(token),
    body: JSON.stringify({ code, state }),
  });
  window.localStorage.setItem(TOKEN_KEY, account.token);
  return account;
}

export const getCategories = () => request("/v1/onboarding/categories", OnboardingCategories);

/** FR-HOB-3: built-in hobbies first, then Wikidata, each with a short description. */
export const searchHobbies = (token: string, q: string, signal?: AbortSignal) =>
  request(`/v1/hobbies/search?q=${encodeURIComponent(q)}`, HobbySearch, { headers: auth(token), signal });

export const postProgress = (token: string, body: OnboardingProgressType) =>
  request("/v1/onboarding/progress", null, {
    method: "POST",
    headers: auth(token),
    body: JSON.stringify(body),
  });

export const createStreamTicket = (token: string) =>
  request("/v1/stream-tickets", StreamTicket, { method: "POST", headers: auth(token) });

// ---- M1: aims, concept map, learning loop ---------------------------------------------

export const createAim = (token: string, text: string, uploadIds: string[] = []) =>
  request("/v1/aims", AimSummary, {
    method: "POST",
    headers: auth(token),
    body: JSON.stringify({ text, upload_ids: uploadIds }),
  });

export const listAims = (token: string) => request("/v1/aims", AimList, { headers: auth(token) });

export const getAim = (token: string, aimId: string) =>
  request(`/v1/aims/${encodeURIComponent(aimId)}`, AimSummary, { headers: auth(token) });

export const getAimMap = (token: string, aimId: string) =>
  request(`/v1/aims/${encodeURIComponent(aimId)}/map`, AimMap, { headers: auth(token) });

export const getConcept = (token: string, conceptId: string) =>
  request(`/v1/concepts/${encodeURIComponent(conceptId)}`, ConceptView, { headers: auth(token) });

export const startConcept = (token: string, conceptId: string) =>
  request(`/v1/concepts/${encodeURIComponent(conceptId)}/start`, ConceptView, {
    method: "POST",
    headers: auth(token),
  });

export const postAction = (token: string, body: ActionRequestType) =>
  request("/v1/actions", ActionResult, { method: "POST", headers: auth(token), body: JSON.stringify(body) });

/** The file is sent as the raw body (D-013); the API sniffs its type, never trusts the name. */
export async function uploadFile(token: string, file: File) {
  const res = await fetch(`${API_URL}/v1/uploads?filename=${encodeURIComponent(file.name.slice(0, 200))}`, {
    method: "POST",
    headers: { ...auth(token), "Content-Type": "application/octet-stream" },
    body: file,
    credentials: "omit",
  });
  if (!res.ok) throw new ApiError(res.status, await errorMessage(res));
  return UploadCreated.parse(await res.json());
}

// ---- hobby profile (FR-PROF, FR-INT-5, D-072) ----
export const getHobbies = (token: string) => request("/v1/me/hobbies", HobbyProfile, { headers: auth(token) });

/** `created`: false when the server answered with a hobby the learner already has (200, not 201). */
export async function createHobby(token: string, body: HobbyCreateType) {
  const res = await send("/v1/me/hobbies", { method: "POST", headers: auth(token), body: JSON.stringify(body) });
  return { row: UserHobby.parse(await res.json()), created: res.status === 201 };
}

export const deleteHobby = (token: string, id: string, purgeHistory: boolean) =>
  request(`/v1/me/hobbies/${encodeURIComponent(id)}?purge_history=${purgeHistory}`, null, {
    method: "DELETE",
    headers: auth(token),
  });

export const goDeeper = (token: string, id: string, nodeId: string) =>
  request(`/v1/me/hobbies/${encodeURIComponent(id)}`, UserHobby, {
    method: "PATCH",
    headers: auth(token),
    body: JSON.stringify({ node_id: nodeId }),
  });

export const sendPairwise = (token: string, body: PairwiseRequestType) =>
  request("/v1/me/hobbies/pairwise", HobbyProfile, { method: "POST", headers: auth(token), body: JSON.stringify(body) });

export const getHobbyChildren = (token: string, nodeId: string) =>
  request(`/v1/hobbies/${encodeURIComponent(nodeId)}/children`, HobbyChildren, { headers: auth(token) });
