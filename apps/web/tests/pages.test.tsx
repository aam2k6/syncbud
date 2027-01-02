import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import type { ReactNode } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { AIM_ID, C0, C1, categories, conceptView, me, readyMap, summary, teachView } from "./fixtures";

const push = vi.fn();
const params: Record<string, string> = {};
vi.mock("next/navigation", () => ({
  useRouter: () => ({ push, replace: push, prefetch: vi.fn() }),
  useParams: () => params,
  usePathname: () => "/",
}));
vi.mock("next/link", () => ({
  default: ({ href, children, ...rest }: { href: string; children: ReactNode }) => (
    <a href={href} {...rest}>
      {children}
    </a>
  ),
}));

vi.mock("@/lib/api", async (orig) => {
  const real = await orig<typeof import("@/lib/api")>();
  return {
    ...real,
    ensureSession: vi.fn(),
    getMe: vi.fn(),
    getCategories: vi.fn(),
    postProgress: vi.fn(),
    createStreamTicket: vi.fn(),
    createAim: vi.fn(),
    updateSettings: vi.fn(),
    listAims: vi.fn(),
    getAimMap: vi.fn(),
    startConcept: vi.fn(),
    postAction: vi.fn(),
    uploadFile: vi.fn(),
    getHobbies: vi.fn(),
    createHobby: vi.fn(),
    deleteHobby: vi.fn(),
    goDeeper: vi.fn(),
    sendPairwise: vi.fn(),
    getHobbyChildren: vi.fn(),
  };
});

const api = await import("@/lib/api");
const { Providers } = await import("@/components/Providers");
const mocked = <T extends (...a: never[]) => unknown>(f: T) => vi.mocked(f);

// A controllable EventSource: tests push AG-UI events through `emit`.
class FakeEventSource {
  static last: FakeEventSource | null = null;
  onmessage: ((m: { data: string }) => void) | null = null;
  onerror: (() => void) | null = null;
  closed = false;
  constructor(readonly url: string) {
    FakeEventSource.last = this;
    queueMicrotask(() => this.emit({ type: "CUSTOM", name: "syncbud.stream_ready", value: {} }));
  }
  emit(event: unknown) {
    this.onmessage?.({ data: JSON.stringify(event) });
  }
  close() {
    this.closed = true;
  }
}

// A tiny in-memory /v1/me/hobbies (D-072): linked at once, with two parts per hobby.
type Row = Awaited<ReturnType<typeof api.createHobby>>["row"];
let rows: Row[] = [];
const L0 = "00000000-0000-4000-8000-000000000000";
function fakeHobbyServer() {
  rows = [];
  let n = 0;
  const id = () => `00000000-0000-4000-8000-${String(++n).padStart(12, "0")}`;
  mocked(api.getHobbies).mockImplementation(async () => ({ user_id: L0, hobbies: rows, profile_hash: "0".repeat(64) }) as never);
  mocked(api.createHobby).mockImplementation(async (_t, body) => {
    const row: Row = {
      id: id(), label: body.label, node_path: [L0, id()], weight: 0, status: "ready", source: body.source,
      removed_at: null, category: body.category, labels: [body.label], qid: body.qid ?? null,
    };
    rows = [...rows, row];
    return { row, created: true };
  });
  mocked(api.deleteHobby).mockImplementation(async (_t, hid) => {
    rows = rows.filter((r) => r.id !== hid);
  });
  mocked(api.sendPairwise).mockImplementation(async (_t, body) => {
    if (body.kind === "reorder" && body.order) rows = body.order.map((o) => rows.find((r) => r.id === o)!);
    return { user_id: L0, hobbies: rows, profile_hash: "0".repeat(64) } as never;
  });
  mocked(api.getHobbyChildren).mockImplementation(async (_t, node) => ({
    node_id: node,
    children: [
      { node_id: id(), label: "Tasks", depth: 2 },
      { node_id: id(), label: "Impostor play", depth: 2 },
    ],
  }) as never);
  mocked(api.goDeeper).mockImplementation(async (_t, hid, node) => {
    rows = rows.map((r) => (r.id === hid ? { ...r, node_path: [...r.node_path.slice(0, 2), node], labels: [...(r.labels ?? []).slice(0, 1), "Tasks"] } : r));
    return rows.find((r) => r.id === hid)!;
  });
}

beforeEach(() => {
  vi.stubGlobal("EventSource", FakeEventSource);
  fakeHobbyServer();
  push.mockReset();
  mocked(api.ensureSession).mockResolvedValue({ token: "tok", me: me as never });
  mocked(api.getMe).mockResolvedValue({ ...me, onboarding_completed: true } as never);
  mocked(api.getCategories).mockResolvedValue({ categories } as never);
  mocked(api.postProgress).mockResolvedValue(undefined);
  mocked(api.createStreamTicket).mockResolvedValue({ ticket: "t".repeat(32), expires_in: 60 } as never);
  mocked(api.createAim).mockResolvedValue(summary("queued") as never);
  mocked(api.listAims).mockResolvedValue({ aims: [summary("ready")] } as never);
  mocked(api.getAimMap).mockResolvedValue(readyMap as never);
});

afterEach(() => {
  vi.unstubAllGlobals();
  vi.useRealTimers();
});

const wrap = (ui: ReactNode) => render(<Providers>{ui}</Providers>);

describe("M1 onboarding submits the aim (FR-AIM-1)", () => {
  it("finishes onboarding, compiles the aim and opens its page", async () => {
    const { OnboardingFlow } = await import("@/onboarding/OnboardingFlow");
    wrap(<OnboardingFlow />);
    fireEvent.change(screen.getByLabelText("What do you want to understand?"), { target: { value: "Bayes' theorem" } });
    fireEvent.click(screen.getByRole("button", { name: "Next" }));
    fireEvent.click(await screen.findByRole("button", { name: /Games/ }));
    fireEvent.click(screen.getByRole("button", { name: "Next" }));
    fireEvent.click(await screen.findByRole("button", { name: "Among Us" }));
    fireEvent.click(screen.getByRole("button", { name: "Minecraft" }));
    expect(within(screen.getByTestId("loadout-bar")).getByText("Among Us")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Next" }));
    const versus = await screen.findByTestId("step-versus");
    fireEvent.click(within(versus).getAllByRole("button")[0]!);
    expect(await screen.findByTestId("preview")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Start" }));
    await waitFor(() => expect(push).toHaveBeenCalledWith(`/aims/${AIM_ID}`));
    expect(api.createAim).toHaveBeenCalledWith("tok", "Bayes' theorem");
    expect(mocked(api.postProgress).mock.calls[0]?.[1]).toMatchObject({ hobby_count: 2, completed: true });
  });

  it("goes Home when the aim is left for later, and reports save errors", async () => {
    const { OnboardingFlow } = await import("@/onboarding/OnboardingFlow");
    wrap(<OnboardingFlow />);
    fireEvent.click(screen.getByRole("button", { name: "Decide later" }));
    fireEvent.click(await screen.findByRole("button", { name: "Skip" }));
    fireEvent.click(await screen.findByLabelText(/Teach me plain/));
    fireEvent.click(screen.getByRole("button", { name: "Next" }));
    mocked(api.postProgress).mockRejectedValueOnce(new Error("down"));
    fireEvent.click(await screen.findByRole("button", { name: "Start" }));
    expect(await screen.findByText("Could not save your progress. Please try again.")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Start" }));
    await waitFor(() => expect(push).toHaveBeenCalledWith("/home"));
    expect(api.createAim).not.toHaveBeenCalled();
  });

  it("searches for any hobby and adds a custom one", async () => {
    const { OnboardingFlow } = await import("@/onboarding/OnboardingFlow");
    wrap(<OnboardingFlow />);
    fireEvent.click(screen.getByRole("button", { name: "Decide later" }));
    fireEvent.click(await screen.findByRole("button", { name: /Sports/ }));
    fireEvent.click(screen.getByRole("button", { name: "Next" }));
    fireEvent.change(await screen.findByLabelText("Search for any hobby"), { target: { value: "Kite flying" } });
    fireEvent.click(screen.getByRole("button", { name: "Add “Kite flying”" }));
    expect(within(screen.getByTestId("loadout-bar")).getByText("Kite flying")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Remove Kite flying from loadout" }));
    expect(within(screen.getByTestId("loadout-bar")).queryByText("Kite flying")).toBeNull();
  });
});

describe("Home lists aims and starts new ones", () => {
  it("shows aims with live compile progress and the stream status", async () => {
    mocked(api.listAims).mockResolvedValue({ aims: [summary("compiling"), { ...summary("ready"), aim_id: C1, text: "Recursion" }] } as never);
    const { default: HomePage } = await import("@/app/home/page");
    wrap(<HomePage />);
    expect(await screen.findByText("Recursion")).toBeTruthy();
    await waitFor(() => expect(screen.getByTestId("stream-status").dataset.stream).toBe("live"));
    act(() =>
      FakeEventSource.last?.emit({
        type: "CUSTOM",
        name: "syncbud.compile_progress",
        value: { aim_id: AIM_ID, stage: "candidates", message: "Drafting", concepts_so_far: 3 },
      }),
    );
    expect(await screen.findByText("Drafting concept maps")).toBeTruthy();
    expect(screen.getByText("2 concepts")).toBeTruthy();
  });

  it("composer uploads notes, creates the aim and shows API errors", async () => {
    mocked(api.listAims).mockResolvedValue({ aims: [] } as never);
    mocked(api.uploadFile).mockResolvedValue({ upload_id: "u1" } as never);
    const { default: HomePage } = await import("@/app/home/page");
    wrap(<HomePage />);
    expect(await screen.findByText(/No aims yet/)).toBeTruthy();
    const input = screen.getByTestId("aim-input");
    fireEvent.change(input, { target: { value: "Bayes' theorem" } });
    const big = new File(["x"], "huge.pdf");
    Object.defineProperty(big, "size", { value: 11 * 1024 * 1024 });
    const notes = new File(["# Prior"], "notes.md");
    fireEvent.change(screen.getByLabelText("Add notes (optional)"), { target: { files: [big, notes] } });
    expect(screen.getByText("huge.pdf is larger than 10 MB.")).toBeTruthy();
    expect(screen.getByText("notes.md")).toBeTruthy();
    mocked(api.createAim).mockRejectedValueOnce(new api.ApiError(429, "Limit reached: 20 aims per day."));
    fireEvent.click(screen.getByRole("button", { name: "Build my map" }));
    expect(await screen.findByText("Limit reached: 20 aims per day.")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Build my map" }));
    await waitFor(() => expect(push).toHaveBeenCalledWith(`/aims/${AIM_ID}`));
    expect(api.createAim).toHaveBeenLastCalledWith("tok", "Bayes' theorem", ["u1"]);
    fireEvent.click(screen.getByRole("button", { name: "Remove" }));
    expect(screen.queryByText("notes.md")).toBeNull();
  });
});

describe("ADR-008 notes opt-in", () => {
  it("is off by default, shows the notice, and saves the learner's choice", async () => {
    mocked(api.listAims).mockResolvedValue({ aims: [] } as never);
    mocked(api.updateSettings).mockResolvedValue({ ...me, hosted_notes_opt_in: true } as never);
    const { default: HomePage } = await import("@/app/home/page");
    wrap(<HomePage />);
    const box = (await screen.findByLabelText(
      "Use my uploaded notes with the online AI for better results",
    )) as HTMLInputElement;
    expect(screen.getByTestId("notes-privacy").textContent).toMatch(/unless you turn on/);
    await waitFor(() => expect(box.disabled).toBe(false));
    expect(box.checked).toBe(false);
    mocked(api.getMe).mockResolvedValue({ ...me, hosted_notes_opt_in: true } as never);
    fireEvent.click(box);
    await waitFor(() => expect(api.updateSettings).toHaveBeenCalledWith("tok", true));
    await waitFor(() => expect(box.checked).toBe(true));
  });

  it("shows an error when saving fails and stays off", async () => {
    mocked(api.listAims).mockResolvedValue({ aims: [] } as never);
    mocked(api.updateSettings).mockRejectedValueOnce(new api.ApiError(503, "Try again later."));
    const { default: HomePage } = await import("@/app/home/page");
    wrap(<HomePage />);
    const box = (await screen.findByTestId("notes-opt-in")) as HTMLInputElement;
    await waitFor(() => expect(box.disabled).toBe(false));
    fireEvent.click(box);
    expect(await screen.findByText("Try again later.")).toBeTruthy();
    expect(box.checked).toBe(false);
  });
});

describe("Aim page", () => {
  it("shows progress while compiling, then the map, sources and the start concept", async () => {
    params.aimId = AIM_ID;
    mocked(api.getAimMap).mockResolvedValueOnce({ ...readyMap, aim: summary("compiling"), concepts: [], a2ui: [], sources: [] } as never);
    const { default: AimPage } = await import("@/app/aims/[aimId]/page");
    wrap(<AimPage />);
    expect(await screen.findByTestId("compile-progress")).toBeTruthy();
    await waitFor(() => expect(FakeEventSource.last).toBeTruthy());
    act(() =>
      FakeEventSource.last?.emit({
        type: "CUSTOM",
        name: "syncbud.compile_progress",
        value: { aim_id: AIM_ID, stage: "ready", message: "Ready", concepts_so_far: 2 },
      }),
    );
    expect(await screen.findByTestId("start-here")).toBeTruthy();
    expect(screen.getByText("notes.md (your notes)")).toBeTruthy();
    expect(screen.getByRole("link", { name: "Bayes' theorem" }).getAttribute("rel")).toContain("noopener");
    fireEvent.click(await screen.findByRole("button", { name: /Prior/ }));
    await waitFor(() => expect(push).toHaveBeenCalledWith(`/concepts/${C0}`));
  });

  it("explains refused and needs-rephrase aims", async () => {
    params.aimId = AIM_ID;
    mocked(api.getAimMap).mockResolvedValue({
      ...readyMap,
      aim: summary("needs_rephrase", { message: "Try naming a concept." }),
      concepts: [],
      a2ui: [],
      sources: [],
    } as never);
    const { default: AimPage } = await import("@/app/aims/[aimId]/page");
    wrap(<AimPage />);
    expect((await screen.findByTestId("aim-message")).textContent).toContain("Try naming a concept.");
  });

  it("D-036: a partial map keeps preparing concepts closed and says so", async () => {
    params.aimId = AIM_ID;
    push.mockClear();
    const nodes = readyMap.a2ui[1]!.updateComponents!.components[0]!;
    mocked(api.getAimMap).mockResolvedValue({
      ...readyMap,
      aim: summary("partial", { message: "1 of 2 concepts are still being prepared." }),
      concepts: [readyMap.concepts[0], { ...readyMap.concepts[1], state: "preparing" }],
      a2ui: [
        readyMap.a2ui[0],
        {
          ...readyMap.a2ui[1],
          updateComponents: {
            surfaceId: "map_1",
            components: [{ ...nodes, nodes: [nodes.nodes![0], { ...nodes.nodes![1], state: "pending" }] }],
          },
        },
      ],
    } as never);
    const { default: AimPage } = await import("@/app/aims/[aimId]/page");
    wrap(<AimPage />);
    expect((await screen.findByTestId("aim-partial")).textContent).toContain("1 of 2 concepts are still being prepared.");
    expect(await screen.findAllByText("Being prepared")).not.toHaveLength(0);
    fireEvent.click(await screen.findByRole("button", { name: /Posterior/ }));
    expect((await screen.findByTestId("preparing-notice")).textContent).toContain("Posterior is still being prepared");
    fireEvent.click(screen.getByRole("button", { name: "OK" }));
    expect(screen.queryByTestId("preparing-notice")).toBeNull();
    expect(push).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole("button", { name: /Prior/ }));
    await waitFor(() => expect(push).toHaveBeenCalledWith(`/concepts/${C0}`));
  });

  it("reports a missing aim", async () => {
    params.aimId = "nope";
    mocked(api.getAimMap).mockRejectedValue(new api.ApiError(404, "not found"));
    const { default: AimPage } = await import("@/app/aims/[aimId]/page");
    wrap(<AimPage />);
    expect(await screen.findByText("This aim could not be loaded.")).toBeTruthy();
  });
});

describe("Concept page runs the learning loop (FR-LOOP)", () => {
  it("teaches, checks answers through the API and reaches UNDERSTOOD", async () => {
    params.conceptId = C0;
    mocked(api.startConcept).mockResolvedValue(conceptView("NEW", 0) as never);
    mocked(api.postAction)
      .mockResolvedValueOnce({
        verdict: { correct: true, expected: "3/4", explanation: "3/4", judged: false },
        // The API returns the answered card (with feedback) followed by the next item.
        concept: {
          ...conceptView("TRANSFER", 1),
          a2ui: [
            ...conceptView("NEW", 0, { correct: true, message: "Correct.", expected: "3/4" }).a2ui,
            ...conceptView("TRANSFER", 1).a2ui,
          ],
        },
      } as never)
      .mockRejectedValueOnce(new api.ApiError(503, "Checking is unavailable right now."))
      .mockResolvedValueOnce({
        verdict: { correct: true, expected: "3/4", explanation: "3/4", judged: false },
        concept: conceptView("UNDERSTOOD", 4),
      } as never);
    const { default: ConceptPage } = await import("@/app/concepts/[conceptId]/page");
    wrap(<ConceptPage />);
    expect((await screen.findByTestId("teach-card")).textContent).toContain("prior scales likelihood");
    expect(screen.getByTestId("concept-stage").textContent).toBe("New");

    fireEvent.change(await screen.findByPlaceholderText("a fraction like 3/4"), { target: { value: "3/4" } });
    fireEvent.click(screen.getByRole("button", { name: "Check" }));
    await waitFor(() => expect(screen.getByTestId("concept-stage").textContent).toBe("Practising"));
    expect(await screen.findAllByTestId("scenario-card")).toHaveLength(2);
    expect(screen.getByText("Correct.")).toBeTruthy();
    expect(mocked(api.postAction).mock.calls[0]?.[1]).toEqual({
      surface_id: "item_0",
      component_id: "root",
      name: "submit_answer",
      item_id: "it0",
      answer: "3/4",
    });

    fireEvent.click(await screen.findByRole("button", { name: "Skip" }));
    expect(await screen.findByText("Checking is unavailable right now.")).toBeTruthy();
    // D-103: the message comes after the question, next to the Check button
    const card = screen.getAllByTestId("scenario-card").at(-1)!;
    expect(card.compareDocumentPosition(screen.getByTestId("answer-error"))).toBe(Node.DOCUMENT_POSITION_FOLLOWING);
    fireEvent.click(screen.getByRole("button", { name: "Skip" }));
    // the longest chain in the suite: under a full parallel run it can pass 1 s (D-066)
    expect(await screen.findByTestId("understood", {}, { timeout: 5000 })).toBeTruthy();
    expect(screen.getByTestId("concept-score").textContent).toBe("90%");
  });

  it("FR-LOOP-3: a worked example with predictions, then Let me try", async () => {
    params.conceptId = C0;
    mocked(api.startConcept).mockResolvedValue(teachView(0) as never);
    const verdict = { correct: true, expected: "15", explanation: "2 + 4 + 9 = 15.", judged: false };
    mocked(api.postAction).mockClear();
    mocked(api.postAction)
      .mockResolvedValueOnce({ verdict, concept: teachView(1) } as never)
      .mockResolvedValueOnce({ verdict: { ...verdict, correct: false }, concept: teachView(2) } as never)
      .mockResolvedValueOnce({ verdict: null, concept: { ...conceptView("TRANSFER", 0), teach: teachView(2).teach } } as never)
      .mockResolvedValueOnce({ verdict: null, concept: teachView(2) } as never);
    const { default: ConceptPage } = await import("@/app/concepts/[conceptId]/page");
    wrap(<ConceptPage />);
    expect((await screen.findByTestId("timeline")).textContent).toContain("1 more step after your prediction.");
    expect(screen.getByTestId("concept-stage").textContent).toBe("Learning");
    expect(screen.queryByTestId("concept-score")).toBeNull(); // predictions give no marks
    expect(screen.getByRole("button", { name: "Skip to the questions" })).toBeTruthy();
    expect(screen.queryByTestId("teach-next")).toBeNull();

    fireEvent.change(screen.getByLabelText("What do the numbers add up to?"), { target: { value: " 15 " } });
    fireEvent.click(screen.getByRole("button", { name: "Check" }));
    expect(await screen.findByText(/You predicted it/)).toBeTruthy();
    // not back to the top of the page
    await waitFor(() => expect(document.activeElement).toBe(screen.getByTestId("prediction-result")));
    fireEvent.click(screen.getByRole("button", { name: "Show me" }));
    expect(await screen.findByText(/The answer/)).toBeTruthy();

    const names = within(screen.getByTestId("teach-next")).getAllByRole("button").map((b) => b.textContent);
    expect(names).toEqual(["Another example", "Let me try"]); // not ready: the advised one comes first, in the DOM too
    fireEvent.click(screen.getByRole("button", { name: "Let me try" }));
    expect(await screen.findByTestId("scenario-card")).toBeTruthy();
    expect(document.activeElement).toBe(screen.getByRole("group", { name: "Question" })); // not lost with the button
    expect(screen.queryByTestId("timeline")).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "See the example again" }));
    expect(await screen.findByTestId("timeline")).toBeTruthy();
    expect(mocked(api.postAction).mock.calls.map((c) => [c[1].name, c[1].item_id, c[1].answer])).toEqual([
      ["predict", "lesson-1", "15"],
      ["show_me", "lesson-1", ""],
      ["let_me_try", "lesson-1", ""],
      ["open_example", "lesson-1", ""],
    ]);
  });

  it("D-103: a hint below the screen is scrolled into view", async () => {
    params.conceptId = C0;
    const scroll = vi.fn();
    Element.prototype.scrollIntoView = scroll;
    mocked(api.startConcept).mockResolvedValue(teachView(0) as never);
    mocked(api.postAction).mockRejectedValueOnce(new api.ApiError(422, "Type a number."));
    const { default: ConceptPage } = await import("@/app/concepts/[conceptId]/page");
    wrap(<ConceptPage />);
    await screen.findByTestId("prediction");
    fireEvent.click(screen.getByRole("button", { name: "Show me" }));
    await waitFor(() => expect(scroll.mock.contexts).toContain(screen.getByTestId("answer-error")));
  });

  it("D-130: an old page or a missing second example says so and scores nothing", async () => {
    params.conceptId = C0;
    mocked(api.startConcept).mockResolvedValue(teachView(0) as never);
    mocked(api.postAction).mockClear();
    mocked(api.postAction)
      .mockResolvedValueOnce({ verdict: null, concept: teachView(2) } as never)
      .mockResolvedValueOnce({ verdict: null, concept: teachView(2) } as never);
    const { default: ConceptPage } = await import("@/app/concepts/[conceptId]/page");
    wrap(<ConceptPage />);
    await screen.findByTestId("prediction");
    fireEvent.click(screen.getByRole("button", { name: "Show me" }));
    await waitFor(() => expect(screen.getByTestId("lesson-note").textContent).toContain("already answered"));
    expect(mocked(api.postAction).mock.calls[0]![1].component_id).toMatch(/^ask\d+$/); // which step was meant
    fireEvent.click(await screen.findByRole("button", { name: "Another example" }));
    await waitFor(() => expect(screen.getByTestId("lesson-note").textContent).toContain("no other example"));
    expect(screen.queryByText("Not quite.")).toBeNull();
  });

  it("D-036: a concept still being prepared shows a notice instead of an error", async () => {
    params.conceptId = C1;
    mocked(api.startConcept).mockRejectedValue(new api.ApiError(409, "This concept is still being prepared."));
    const { default: ConceptPage } = await import("@/app/concepts/[conceptId]/page");
    wrap(<ConceptPage />);
    expect((await screen.findByTestId("concept-preparing")).textContent).toContain("Still being prepared");
    expect(screen.getByRole("alert").textContent).toBe("");
  });

  it("shows an error for a concept that cannot be started", async () => {
    params.conceptId = "bad";
    mocked(api.startConcept).mockRejectedValue(new Error("boom"));
    const { default: ConceptPage } = await import("@/app/concepts/[conceptId]/page");
    wrap(<ConceptPage />);
    expect(await screen.findByText("This concept could not be loaded.")).toBeTruthy();
  });
});

describe("FR-PROF-1/2 hobby drawer", () => {
  it("adds, reorders, deepens and removes hobbies from Home", async () => {
    mocked(api.listAims).mockResolvedValue({ aims: [] } as never);
    const { default: HomePage } = await import("@/app/home/page");
    wrap(<HomePage />);
    fireEvent.click(screen.getByRole("button", { name: "+ Add / Edit Hobbies" }));
    const drawer = await screen.findByRole("dialog", { name: "Your hobbies" });
    fireEvent.click(within(drawer).getByRole("button", { name: "Add a hobby" }));
    fireEvent.click(await within(drawer).findByRole("button", { name: "Cricket" }));
    expect(await within(drawer).findByText("Added Cricket.")).toBeTruthy();
    fireEvent.click(await within(drawer).findByRole("button", { name: "Among Us" }));
    await waitFor(() => expect(within(drawer).getAllByTestId("hobby-row")).toHaveLength(2));
    await waitFor(() => expect(api.createHobby).toHaveBeenCalledTimes(2));
    fireEvent.click(within(drawer).getByRole("button", { name: "Move Among Us up" }));
    expect(within(drawer).getAllByTestId("hobby-row")[0]?.textContent).toContain("Among Us");
    const first = within(drawer).getAllByTestId("hobby-row")[0]!;
    fireEvent.click(within(first).getByRole("button", { name: "Go deeper" }));
    fireEvent.click(await within(drawer).findByRole("button", { name: "Tasks" }));
    await waitFor(() => expect(api.goDeeper).toHaveBeenCalledTimes(1));
    expect(api.sendPairwise).toHaveBeenCalledWith("tok", expect.objectContaining({ kind: "reorder" }));
    const cricket = within(drawer).getAllByTestId("hobby-row").find((r) => r.textContent?.includes("Cricket"))!;
    fireEvent.click(within(cricket).getByRole("button", { name: "Remove" }));
    fireEvent.click(within(cricket).getByLabelText("Also delete history for this hobby"));
    fireEvent.click(within(cricket).getByRole("button", { name: "Remove Cricket" }));
    expect(within(drawer).getAllByTestId("hobby-row")).toHaveLength(1);
    await waitFor(() => expect(api.deleteHobby).toHaveBeenCalledWith("tok", expect.any(String), true));
    fireEvent.keyDown(drawer, { key: "Escape" });
    await waitFor(() => expect(screen.getByTestId("home-hobbies").textContent).toContain("Among Us"));
  });
});

describe("live stream reconnects with a fresh ticket", () => {
  it("goes offline on error and comes back live", async () => {
    mocked(api.listAims).mockResolvedValue({ aims: [] } as never);
    const { default: HomePage } = await import("@/app/home/page");
    wrap(<HomePage />);
    const status = () => screen.getByTestId("stream-status").dataset.stream ?? "";
    await waitFor(() => expect(status()).toContain("live"));
    const first = FakeEventSource.last!;
    act(() => first.onerror?.());
    expect(status()).toContain("offline");
    expect(first.closed).toBe(true);
    await waitFor(() => expect(FakeEventSource.last).not.toBe(first), { timeout: 3000 });
    await waitFor(() => expect(status()).toContain("live"));
    expect(api.createStreamTicket).toHaveBeenCalledTimes(2);
  });
});
