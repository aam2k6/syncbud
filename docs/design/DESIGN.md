# SyncBud design system

SyncBud teaches a concept through the learner's hobbies. Picking hobbies should feel like
building a game loadout; learning should feel calm and readable. The design carries that
split: **game objects** are chunky and tactile, **content** is quiet.

Tokens live in `apps/web/src/app/globals.css` (Tailwind 4 `@theme`). Components use the
semantic utilities below (`bg-surface`, `text-fg-muted`, `border-line-strong`, ...), never raw
hex or Tailwind's palette (`bg-white`, `text-gray-600`). `apps/web/tests/design-tokens.test.ts`
checks every pair listed here in both themes and every hobby skin hue.

## Principles
1. **One bold thing: the card stack.** Game objects (hobby cards, category cards, loadout
   slots, versus cards, primary buttons) have a 2 px edge and a hard offset shadow, like a
   trading card lying on a stack. Pressing one pushes it into its shadow. Nothing else gets
   that treatment, so a stacked edge always means "you can pick this".
2. **Content is quiet.** Lesson text, explanations, the concept map and forms sit on flat
   panels with a 1 px hairline. No shadows, no gradients.
3. **Game feel without pressure** (FR-HOB-8). No timers, no countdowns, no streak guilt.
   Motion answers the learner's action: a slot fills, a card flips, a chip slides in.
4. **Skins change colour only** (FR-UI-5). A hobby skin sets three tokens; it never changes
   layout, size, motion or behaviour.
5. **Plain words.** Sentence case everywhere. Buttons say what happens ("Add hobby", "Start
   learning"). Errors say what went wrong and what to do; empty states invite the next step.

## Colour
| Token | Light | Dark | Use |
| --- | --- | --- | --- |
| canvas | `#eef1f7` Fog | `#14172b` Midnight | page background |
| surface | `#ffffff` | `#1e2240` | panels, cards |
| sunken | `#e3e7f0` | `#191c35` | wells, tracks, empty slots, disabled |
| line | `#cdd3e1` | `#343a60` | decorative hairlines only |
| line-strong | `#737c98` | `#7a84b3` | borders that identify a control (>= 3:1) |
| fg | `#1b1f3b` Ink | `#e9ebf7` | body text |
| fg-muted | `#4a5070` | `#b0b6d4` | secondary text (still >= 4.5:1) |
| primary | `#0f6e6a` Pine | `#4fc7bd` | actions, links, focus ring |
| primary-strong / primary-soft | `#0a524f` / `#ddf1ee` | `#86ddd5` / `#173a40` | hover; selected backgrounds |
| on-primary | `#ffffff` | `#0b1f1e` | text on primary |
| reward / reward-soft / on-reward | `#f2b630` Marigold / `#fdf0cc` / Ink | same / `#3a3218` / Ink | filled loadout slots, wins; never text on canvas |
| ok, warn, bad (+ `-soft`) | `#17663a`, `#8a4b00`, `#a1222b` | `#72d69d`, `#f5b661`, `#ff8f98` | status chips, results |
| on-bad | `#ffffff` | `#2a0d12` | destructive buttons |
| code / on-code / code-muted / code-mark | `#161a33` / `#eef0fa` / `#a3aacb` / `#0a524f` | code `#0e1124` | code and traces (dark well in both themes) |
| edge / stack | Ink / Ink | `#8a93c2` / `#05060f` | game-object border / its offset shadow |
| skin / skin-soft / on-skin | Pine defaults | Pine defaults | hobby skin, set by `skinStyle(hue, theme)` |

Dark mode follows the system (`prefers-color-scheme`); `data-theme="light|dark"` on `<html>`
pins one (used by screenshots and tests). A visible theme switch is left for the M8 polish
pass (D-040).

Pairs checked (4.5:1): fg and fg-muted on canvas, surface, sunken; primary on canvas and
surface; on-primary on primary; primary-strong and fg on primary-soft; on-reward on reward;
fg on reward-soft; each status on its soft and on surface; on-inverse on inverse; on-skin on
skin; fg on skin-soft; skin on surface; on-bad on bad; on-code, code-muted on code; on-code
on code-mark. Pairs checked (3:1, WCAG 1.4.11): line-strong, edge and primary (focus) on
canvas and surface.

### Hobby skins (FR-UI-5)
`skinTokens(hue, theme)` (`apps/web/src/design/skin.ts`) turns a hobby's hue into `skin`,
`skin-soft` and `on-skin`, walking the lightness until every pair passes 4.5:1, so any hue
is safe. A skin is applied with `style={skinStyle(hue, theme)}` on the skinned container.
Icons come from bundled sets (game-icons.net CC-BY 3.0, OpenMoji CC-BY-SA 4.0, Lucide ISC);
sound cues are CC0 and muted by default. Sources are listed on the attributions page.

## Typography
- **Display: Bricolage Grotesque** (variable, OFL). Headings, category and hobby names,
  versus prompts, big numbers. Its width and optical size are the expression: headings use
  weight 700-800 and tight tracking; never a coloured or italic accent word.
- **Body: Atkinson Hyperlegible Next** (variable, OFL). Built for legibility by the Braille
  Institute; all running text, labels, chips and buttons.
- Self-hosted through `@fontsource-variable/*`; no request to a font CDN.

| Role | Size / line height | Weight | Font |
| --- | --- | --- | --- |
| Hero (onboarding step titles) | 40/44 (mobile 32/36) | 800 | display |
| Page title (`h1`) | 30/36 | 750 | display |
| Section (`h2`) | 22/28 | 700 | display |
| Card title (`h3`) | 18/24 | 650 | display |
| Body | 16/26 | 400 | body |
| Small (chips, meta) | 14/20 | 500 | body |
| Micro (captions) | 12/16 | 500 | body; never for essential information |

Running text is at most 68 characters wide (`max-w-prose`). Left aligned everywhere except
onboarding step titles and the versus prompt, which are centred over centred card rows.

## Space, shape and depth
- 4 px base grid; Tailwind's spacing scale. Page gutter 16 px (mobile) / 32 px (desktop).
- Radii by role, not one radius everywhere: game objects `rounded-game` (14 px), panels
  `rounded-panel` (8 px), chips and pills fully rounded, inputs 10 px.
- Depth: only game objects have shadows (`shadow-stack`, `-sm` when pressed or selected,
  `-lg` for the active versus card). Panels are flat with a hairline. Overlays (drawer)
  use a scrim of `stack` at 50%.

## Motion
- Durations 120 ms (press), 200 ms (chip in, slot fill), 320 ms (drawer, card flip). Easing
  `ease-out` for entering, `ease-snap` (slight overshoot) for a slot filling.
- The one orchestrated moment: a hobby dropping into the loadout bar (the card shrinks into
  its slot, the slot fills Marigold). Everything else is a direct response to input.
- `prefers-reduced-motion`: all transitions and animations are reduced to 0.01 ms; state
  changes are still visible (colour, label, icon).

## Components
**Button.** Primary: `game-object bg-primary text-on-primary`, 44 px tall, label in body 600.
Secondary: `panel` style with `border-line-strong`. Quiet (text) buttons: `text-primary`
with underline on hover. Destructive: `bg-bad text-on-bad`, always behind a confirm step.
Disabled: `bg-sunken text-fg-muted`, no shadow.

**Category card** (onboarding step 2). `game-object bg-surface`, 1:1 on mobile, an icon from
the bundled sets at 40 px, name in display 650. Selected: `aria-checked`, pressed into its
shadow, `bg-primary-soft`, a check badge. 12 cards in a 2 / 3 / 4-column grid.

**Hobby chip** (suggestions). Pill, `border-line-strong bg-surface`, 40 px tall. Picked:
`bg-primary text-on-primary`. L2 chips slide in under a picked hobby (200 ms).

**Loadout bar and slots.** Fixed to the bottom; five slots in a row. Empty slot: dashed
`border-line-strong` on `bg-sunken` with its number (the slots are a real sequence: the
learner's order). Filled: `game-object bg-reward text-on-reward` with the hobby name and a
status chip. On mobile the bar scrolls horizontally and never covers the step's main action.

**Status chip** (FR-HOB-5). Pill with a dot and a word, never colour alone: Resolving
(`bg-sunken text-fg-muted`, dot pulses unless reduced motion), Ready (`ok` on `ok-soft`),
Thin sources (`warn` on `warn-soft`), Not found (`bad` on `bad-soft`). Concept states use
the same chip: Understood, In progress, Ready to start, Being prepared, Needs earlier concepts.

**Versus card** (onboarding step 4). Two `game-object` cards side by side (stacked on mobile)
with the hobby's skin on the card face, the prompt "Which would you rather learn through?"
centred above. Keys: left/right arrows or 1/2; Skip is a quiet button. The chosen card takes
`shadow-stack-lg` for 200 ms, then the next pair flips in.

**Drawer** (FR-PROF-1). Right-hand sheet on desktop (420 px), bottom sheet on mobile (max
90% height, drag handle). Rendered through a portal to `<body>` (CLAUDE.md gotcha). Rows are
panels: drag handle, hobby name, L0-L3 path as small text, status chip, Go deeper / Remove.
Focus is trapped; Escape closes; the opener gets focus back.

**Concept map node.** Rounded rect (14 px) in the state's soft colour with a 2 px state
stroke and the state word under the name; the selected node takes the `edge` stroke.
Edges are `line-strong` with arrowheads. Colour is never the only signal: the word is there.

**Panel.** `panel` class: `bg-surface`, 1 px `line`, 8 px radius, 16-24 px padding.

**Code well.** `bg-code text-on-code`, line numbers `code-muted`, the current trace line
`bg-code-mark`. Same in both themes.

## Accessibility (NFR-ACC-1, FR-UI-9, FR-HOB-11)
- WCAG 2.2 AA: contrast as above; targets at least 44 x 44 px for game objects and 24 x 24
  minimum elsewhere (2.5.8); focus ring 3 px `primary` with 2 px offset, never removed.
- Every step and component works by keyboard; selection uses native checkbox/radio
  semantics (`role="checkbox"`, `aria-checked`).
- Status and state are always words plus colour. Sound is muted by default and captioned.
- axe-core runs in Playwright after animations settle (CLAUDE.md gotcha).

## Writing
Sentence case; no all-caps labels; no "→" glued to buttons. Name things as the learner sees
them ("Add hobby", not "Create profile entry"). Empty drawer: "No hobbies yet. Add one to
learn through it." Not found: "We couldn't find that hobby. Try another spelling, or add it
as you'd describe it."
