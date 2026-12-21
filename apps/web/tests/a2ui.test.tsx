import { render, screen, waitFor } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { A2uiView } from "@/a2ui/A2uiView";
import { RECORDED_STREAM } from "@/a2ui/recorded-stream";
import { CATALOG_ID, FALLBACK_MESSAGE, validateMessages } from "@/a2ui/validate";

const create = { version: "1.0", createSurface: { surfaceId: "s", catalogId: CATALOG_ID } };

describe("FR-UI-3 adapter validation", () => {
  it("passes valid v1.0 messages through unchanged", () => {
    const { messages, rejections } = validateMessages([create]);
    expect(rejections).toEqual([]);
    expect(messages).toEqual([create]);
  });

  it("replaces an unknown component with a FallbackCard of the same id", () => {
    const { messages, rejections } = validateMessages([
      { version: "1.0", updateComponents: { surfaceId: "s", components: [{ id: "root", component: "Script", src: "x" }] } },
    ]);
    expect(rejections).toHaveLength(1);
    expect(messages[0]).toEqual({
      version: "1.0",
      updateComponents: { surfaceId: "s", components: [{ id: "root", component: "FallbackCard", message: FALLBACK_MESSAGE }] },
    });
  });

  it("FR-UI-6 rejects specs with URLs and over-long text", () => {
    const { messages } = validateMessages([
      {
        version: "1.0",
        updateComponents: {
          surfaceId: "s",
          components: [
            { id: "a", component: "MathBlock", tex: "\\href{https://evil.example}{x}" },
            { id: "b", component: "MathBlock", tex: "x".repeat(281) },
          ],
        },
      },
    ]);
    const comps = (messages[0] as { updateComponents: { components: { component: string }[] } }).updateComponents.components;
    expect(comps.map((c) => c.component)).toEqual(["FallbackCard", "FallbackCard"]);
  });

  it("drops messages from other protocol versions and foreign catalogs", () => {
    const { messages, rejections } = validateMessages([
      { version: "0.9", createSurface: { surfaceId: "s", catalogId: CATALOG_ID } },
      { version: "1.0", createSurface: { surfaceId: "s", catalogId: "https://evil.example/c.json" } },
      null,
      "garbage",
    ]);
    expect(messages).toEqual([]);
    expect(rejections).toHaveLength(4);
  });
});

describe("FR-UI-6 spec text is plain text", () => {
  it("renders markup-looking text literally, never as HTML", async () => {
    const message = "If x > y and a < b: <b>not bold</b> <img src=x onerror=alert(1)>";
    render(
      <A2uiView
        messages={[
          create,
          { version: "1.0", updateComponents: { surfaceId: "s", components: [{ id: "root", component: "FallbackCard", message }] } },
        ]}
      />,
    );
    await waitFor(() => expect(screen.getByText(message)).toBeTruthy());
    const view = screen.getByTestId("a2ui-view");
    expect(view.querySelector("b")).toBeNull();
    expect(view.querySelector("img")).toBeNull();
  });
});

describe("A2UI renderer (ADR-001)", () => {
  it("renders a recorded stream: MathBlock plus a fallback card, without throwing", async () => {
    render(<A2uiView messages={RECORDED_STREAM} />);
    await waitFor(() => expect(screen.getByText(FALLBACK_MESSAGE)).toBeTruthy());
    expect(screen.getByText("Bayes' theorem")).toBeTruthy();
    expect(document.querySelector(".katex")).not.toBeNull();
  });
});
