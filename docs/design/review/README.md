# Design review screenshots (M2, 2026-12-23)

Captured from the running app by `apps/web/e2e/screens.spec.ts` (viewport shots, after
animations settle), against `docs/design/DESIGN.md` at commit cec85d7. Example data: aim
"Bayes' theorem", hobbies Among Us, Badminton, Minecraft.

Files are `<step>-<device>-<theme>.png`: device `desktop` (1280 x 860) or `mobile` (Pixel 7),
theme `light` or `dark`.

| Step | Screen |
| --- | --- |
| 1-aim | Onboarding step 1: the aim |
| 2-categories | Step 2: category cards (two picked) |
| 3-favourites | Step 3: suggestion chips, L2 parts, loadout bar filling |
| 4-versus | Step 4: versus cards in each hobby's skin |
| 5-preview | Step 5: top hobby's skin around the concept map (example concepts) |
| 6-aim-map | Aim page while the map compiles |
| 7-home | Home: aims and hobby cards |
| 8-drawer | Hobby drawer open |

Known and not yet built: the concept map on the aim page is still the M1 view; the preview's
map uses example concepts until M3; no visible theme switch (D-040, M8).
