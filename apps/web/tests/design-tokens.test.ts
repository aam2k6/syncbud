// FR-UI-5 / NFR-ACC-1: every token pair the design system uses meets WCAG 2.2 AA in both
// themes (4.5:1 text, 3:1 control borders and focus), and every hobby skin does too.
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { describe, expect, it } from "vitest";
import { contrast, FG, skinTokens, SURFACE, type Theme } from "../src/design/skin";

const css = readFileSync(join(__dirname, "../src/app/globals.css"), "utf8");

function block(re: RegExp): Record<string, string> {
  const m = re.exec(css);
  if (!m) throw new Error(`no block for ${re}`);
  const out: Record<string, string> = {};
  for (const [, k, v] of m[1]!.matchAll(/--color-([a-z-]+):\s*(#[0-9a-f]{6})/g)) out[k!] = v!;
  return out;
}

const light = block(/@theme \{([\s\S]*?)\n\}/);
const darkMedia = block(/:root:not\(\[data-theme="light"\]\) \{([\s\S]*?)\n {2}\}/);
const darkPinned = block(/:root\[data-theme="dark"\] \{([\s\S]*?)\n\}/);
const themes: Record<Theme, Record<string, string>> = { light, dark: { ...light, ...darkMedia } };

const TEXT: [string, string][] = [
  ["fg", "canvas"], ["fg", "surface"], ["fg", "sunken"],
  ["fg-muted", "canvas"], ["fg-muted", "surface"], ["fg-muted", "sunken"],
  ["primary", "canvas"], ["primary", "surface"], ["on-primary", "primary"],
  ["primary-strong", "primary-soft"], ["fg", "primary-soft"],
  ["on-reward", "reward"], ["fg", "reward-soft"],
  ["ok", "ok-soft"], ["ok", "surface"], ["warn", "warn-soft"], ["warn", "surface"],
  ["bad", "bad-soft"], ["bad", "surface"], ["on-inverse", "inverse"],
  ["on-skin", "skin"], ["fg", "skin-soft"], ["skin", "surface"], ["on-bad", "bad"],
  ["on-code", "code"], ["code-muted", "code"], ["on-code", "code-mark"],
];
const UI: [string, string][] = [
  ["line-strong", "surface"], ["line-strong", "canvas"],
  ["edge", "canvas"], ["edge", "surface"], ["primary", "canvas"], ["primary", "surface"],
];

describe("design tokens (FR-UI-5, NFR-ACC-1)", () => {
  it("the pinned dark theme matches the system dark theme", () => {
    expect(darkPinned).toEqual(darkMedia);
  });

  for (const theme of ["light", "dark"] as const) {
    it(`text pairs reach 4.5:1 in the ${theme} theme`, () => {
      const t = themes[theme];
      const bad = TEXT.filter(([f, b]) => contrast(t[f]!, t[b]!) < 4.5).map(
        ([f, b]) => `${f} on ${b}: ${contrast(t[f]!, t[b]!).toFixed(2)}`,
      );
      expect(bad).toEqual([]);
    });
    it(`control borders and focus reach 3:1 in the ${theme} theme`, () => {
      const t = themes[theme];
      const bad = UI.filter(([f, b]) => contrast(t[f]!, t[b]!) < 3).map(
        ([f, b]) => `${f} on ${b}: ${contrast(t[f]!, t[b]!).toFixed(2)}`,
      );
      expect(bad).toEqual([]);
    });
    it(`every hobby skin hue passes in the ${theme} theme`, () => {
      for (let hue = 0; hue < 360; hue += 1) {
        const s = skinTokens(hue, theme);
        expect(contrast(s.onSkin, s.skin)).toBeGreaterThanOrEqual(4.5);
        expect(contrast(s.skin, SURFACE[theme])).toBeGreaterThanOrEqual(4.5);
        expect(contrast(FG[theme], s.skinSoft)).toBeGreaterThanOrEqual(4.5);
      }
    });
  }

  it("the TypeScript theme constants match the CSS", () => {
    expect(SURFACE.light).toBe(light["surface"]);
    expect(SURFACE.dark).toBe(darkMedia["surface"]);
    expect(FG.light).toBe(light["fg"]);
    expect(FG.dark).toBe(darkMedia["fg"]);
  });
});
