# M2 usability test: 15-minute script (FR-HOB-9, NFR-UX-1)

For Akul, run with 5 people at the end of M2. Pass: **median onboarding time ≤ 90 s** (from
the aim box appearing to pressing Start), and at least 4 of 5 finish without help.

## Before each session (2 min)
- A fresh guest session: a private browser window on the test URL. Use the person's own
  laptop or phone if possible; note which.
- A timer, and this sheet for notes. Optionally screen-record, with their consent.
- Don't show them the app beforehand or explain the steps.

## Intro (1 min, read aloud)
"This is a learning app in progress. I'm testing the app, not you; nothing you do is wrong.
Please think aloud: say what you're looking at, what you expect, and anything that confuses
you. I'll mostly stay quiet."

## Tasks (8 min)

| # | Task (read aloud) | Time it? | What to watch |
|---|---|---|---|
| 1 | "Something you'd like to learn, or are learning at school or work: set the app up to teach you that." | Yes: aim box shown → Start pressed | Where they hesitate; whether they type an aim straight away; any step they go back to |
| 2 | (during 1, no prompt) | | Do they find their hobbies among the cards and chips, or use search? Do they understand the versus round (tap, swipe or arrow keys)? Do they find Next without help (on a laptop it can be below the screen)? Do they use the search and understand its results? |
| 3 | "You also like a hobby you didn't pick. Add it." | Yes: task read → hobby shown in the list | Do they find the Hobbies button in the header? Mobile: do they notice the tray scrolls? |
| 4 | "Now remove one hobby you don't care about much." | No | Is ✕ clear? Do they expect a confirm? |
| 5 | "What is the app doing right now? How long will it take?" (on the waiting page) | No | Do they read the checklist? Do they think the page is stuck? Would they leave and come back? |

If someone is stuck for 60 s, give one hint and mark the task "assisted". If still stuck,
move on.

## Questions afterwards (4 min)
1. "In one sentence, what does this app do?" (Did they get "learning through hobbies"? Lessons matched to a hobby come with M3: until then they are plain, and the app says so.)
2. "Was anything confusing or slow?"
3. "Did the hobby step feel like a game or like a form?" (1 = form, 5 = game)
4. "Did anything seem made up or wrong for your hobby?"
5. "Would you open it again tomorrow? Why or why not?"

## Record per person (one row each)

| Person | Device | Task 1 time (s) | Finished unaided? | Task 3 time (s) | Hints | Form↔game (1-5) | Top confusion | Quote |
|---|---|---|---|---|---|---|---|---|

Afterwards: put the filled table in `docs/usability/M2-results.md`. The median of the task 1
times is the FR-HOB-9 number. Each confusion seen by 2 or more people becomes a fix before M2
sign-off.

## Don't
- Don't explain the screen, defend the design, or say "most people…".
- Don't ask "was that easy?" (a leading question). Ask what they expected to happen.
- Don't record names in the repo: use P1–P5.
