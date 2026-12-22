import { afterEach, describe, expect, it, vi } from "vitest";
import { ApiError, createAim, getAimMap, postAction, uploadFile } from "@/lib/api";

const summary = {
  aim_id: "00000000-0000-4000-8000-000000000001",
  text: "Bayes",
  status: "queued",
  message: null,
  concept_count: 0,
  created_at: "2026-12-21T10:00:00Z",
};

function mockFetch(status: number, body: unknown) {
  const fn = vi.fn(async () => new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } }));
  vi.stubGlobal("fetch", fn);
  return fn;
}

afterEach(() => vi.unstubAllGlobals());

describe("M1 API client", () => {
  it("creates an aim and validates the response", async () => {
    const fn = mockFetch(202, summary);
    const aim = await createAim("t", "Bayes", ["u1"]);
    expect(aim.status).toBe("queued");
    const [url, init] = fn.mock.calls[0] as unknown as [string, RequestInit];
    expect(url).toMatch(/\/v1\/aims$/);
    expect(JSON.parse(init.body as string)).toEqual({ text: "Bayes", upload_ids: ["u1"] });
    expect((init.headers as Record<string, string>).Authorization).toBe("Bearer t");
  });

  it("surfaces the API's detail message (for example rate limits)", async () => {
    mockFetch(429, { detail: "Limit reached: 20 aims per day." });
    await expect(createAim("t", "Bayes")).rejects.toThrow("Limit reached: 20 aims per day.");
  });

  it("rejects responses that do not match the schema", async () => {
    mockFetch(200, { aim: summary });
    await expect(getAimMap("t", "x")).rejects.toThrow();
  });

  it("posts actions and uploads raw files", async () => {
    mockFetch(404, { detail: "not found" });
    await expect(
      postAction("t", { surface_id: "s", component_id: "root", name: "skip", item_id: "i", answer: "" }),
    ).rejects.toBeInstanceOf(ApiError);
    const fn = mockFetch(201, { upload_id: summary.aim_id, filename: "n.md", kind: "md", size: 3 });
    const up = await uploadFile("t", new File(["abc"], "n.md"));
    expect(up.kind).toBe("md");
    const [url, init] = fn.mock.calls[0] as unknown as [string, RequestInit];
    expect(url).toContain("/v1/uploads?filename=n.md");
    expect((init.headers as Record<string, string>)["Content-Type"]).toBe("application/octet-stream");
  });
});
