# Design review screenshots (M2; re-shot 2027-01-01 after the delegated look review, D-116)

Captured from the running app by `apps/web/e2e/screens.spec.ts` (viewport shots, after
animations settle), against `docs/design/DESIGN.md`, on the e2e stack (recorded model and
Wikipedia replies, real seed chips). Example data: aim "Bayes' theorem", hobbies Among Us,
Badminton, Minecraft. The first set (2026-12-23) was reviewed by Akul; the nine fixes he asked
for are D-063 in docs/DECISIONS.md. Re-shot again the same day after Akul's answers: the waiting map lights
one node per concept found, the header has no "+", and chips use friendly names (D-064, D-066).

Files are `<step>-<device>-<theme>.png`: device `desktop` (1280 x 860) or `mobile` (Pixel 7),
theme `light` or `dark`.

| Step | Screen |
| --- | --- |
| 1-aim | Onboarding step 1: the aim |
| 2-categories | Step 2: category cards (two picked) |
| 3-favourites | Step 3: suggestion chips, L2 parts, loadout bar filling |
| 3-favourites-search | Step 3: search results with descriptions (fixed example results) |
| 4-versus | Step 4: versus cards in each hobby's skin |
| 5-preview | Step 5: top hobby's skin, what happens after Start, a label-free map placeholder |
| 6-aim-waiting | Aim page while the map is built: step checklist and skeleton map |
| 6-aim-map | Aim page with the map ready (recorded replies finish at once) |
| 7-home | Home: aims and hobby cards |
| 8-drawer | Hobby drawer open |

Known and not yet built: the concept map on the aim page is still the M1 view; the preview's
verified, hobby-mapped teaser comes with M3 (FR-HOB-7); no visible theme switch (D-040, M8).
6-aim-waiting is staged (map status and one progress event are routed in the spec), because
recorded replies finish the map before a shot can be taken.

`6-aim-map-preparing` is the map with its last concept still being made, after tapping it. That state and
`6-aim-waiting` are staged: the recorded replies finish a map at once.
