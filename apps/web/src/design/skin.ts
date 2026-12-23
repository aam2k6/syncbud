/** Hobby skin tokens (FR-UI-5). A skin changes only --color-skin, --color-skin-soft and
 * --color-on-skin: never layout or behaviour. Every hue passes WCAG 2.2 AA by construction:
 * the accent's lightness is walked until both pairs reach 4.5:1 (tests/design-tokens.test.ts). */

export type Rgb = readonly [number, number, number];
export type Theme = "light" | "dark";

export const SURFACE: Record<Theme, string> = { light: "#ffffff", dark: "#1e2240" };
export const FG: Record<Theme, string> = { light: "#1b1f3b", dark: "#e9ebf7" };
const ON_SKIN: Record<Theme, string> = { light: "#ffffff", dark: "#0b1f1e" };
export const AA_TEXT = 4.5;

export function hexToRgb(hex: string): Rgb {
  const h = hex.replace("#", "");
  const n = parseInt(h.length === 3 ? [...h].map((c) => c + c).join("") : h, 16);
  return [(n >> 16) & 255, (n >> 8) & 255, n & 255];
}

export function rgbToHex([r, g, b]: Rgb): string {
  return "#" + [r, g, b].map((v) => Math.round(v).toString(16).padStart(2, "0")).join("");
}

export function hslToRgb(h: number, s: number, l: number): Rgb {
  const a = s * Math.min(l, 1 - l);
  const f = (n: number) => {
    const k = (n + h / 30) % 12;
    return 255 * (l - a * Math.max(-1, Math.min(k - 3, 9 - k, 1)));
  };
  return [f(0), f(8), f(4)];
}

function luminance([r, g, b]: Rgb): number {
  const lin = (c: number) => {
    const v = c / 255;
    return v <= 0.03928 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4;
  };
  return 0.2126 * lin(r) + 0.7152 * lin(g) + 0.0722 * lin(b);
}

/** WCAG 2.x contrast ratio between two colours. */
export function contrast(a: string | Rgb, b: string | Rgb): number {
  const la = luminance(typeof a === "string" ? hexToRgb(a) : a);
  const lb = luminance(typeof b === "string" ? hexToRgb(b) : b);
  return (Math.max(la, lb) + 0.05) / (Math.min(la, lb) + 0.05);
}

function mix(a: Rgb, b: Rgb, t: number): Rgb {
  return [a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t, a[2] + (b[2] - a[2]) * t];
}

export interface SkinTokens {
  skin: string;
  skinSoft: string;
  onSkin: string;
}

/** The skin for a hobby hue (0-359) in one theme. */
export function skinTokens(hue: number, theme: Theme): SkinTokens {
  const h = ((Math.round(hue) % 360) + 360) % 360;
  const on = ON_SKIN[theme];
  const surface = SURFACE[theme];
  // Light: start at a vivid mid tone and darken; dark: start mid and lighten.
  let l = theme === "light" ? 0.42 : 0.6;
  const step = theme === "light" ? -0.01 : 0.01;
  // Check the rounded hex that is actually shipped, not the exact HSL value.
  let hex = rgbToHex(hslToRgb(h, 0.62, l));
  while (contrast(hex, on) < AA_TEXT || contrast(hex, surface) < AA_TEXT) {
    l += step;
    hex = rgbToHex(hslToRgb(h, 0.62, l));
  }
  // Dark: tint the surface with the skin (low-lightness hues alone turn brown).
  const soft = theme === "light" ? hslToRgb(h, 0.7, 0.94) : mix(hexToRgb(surface), hexToRgb(hex), 0.22);
  return { skin: hex, skinSoft: rgbToHex(soft), onSkin: on };
}

/** CSS custom properties for an element that wears a hobby skin. */
export function skinStyle(hue: number, theme: Theme): Record<string, string> {
  const t = skinTokens(hue, theme);
  return { "--color-skin": t.skin, "--color-skin-soft": t.skinSoft, "--color-on-skin": t.onSkin };
}
