# Golden aims: review sheet (DRAFT — needs Akul's review)

This is a readable copy of `evals/golden/aims.jsonl`: 15 aims. It changes no scores or code.

**What to check for each aim:**

1. Is each essential concept something a beginner must meet? Remove any that aren't, and add any that are missing.
2. Is it worded the way a concept map would name it? The matcher pairs a concept with a map label when their cosine similarity is ≥ 0.82, so a long phrase like "a squared plus b squared equals c squared" rarely matches the label "Pythagorean Equation".
3. Are the failure modes the misconceptions that matter most?

**Recall** is the share of essential concepts that the compiled map covers (target 0.90). There are three runs:

| Run | Mean recall |
|---|---|
| local: qwen3-4b, before D-025, all 15 aims | 0.64 |
| D-025 local: one best Wikipedia page, drafts don't see its text | 9 of 15 aims done so far; still recording |
| hosted: Groq, before D-025 | 0.57 |

**Miss marks** on concepts count the two complete runs, local and hosted.

**Notes** say when a miss looks like a matcher or wording problem rather than a missing concept. In those cases the map had a matching label, but the match scored below 0.82.

---

### 1. bayes: "Understand Bayes' theorem" (probability)

Recall: local **0.83** · D-025 0.83 · hosted 0.67

Essential concepts:
- conditional probability
- prior probability
- likelihood
- posterior probability
- marginal probability of the evidence — *missed once*
- base rate — **missed in both runs**

Failure modes:
- Confusing P(A|B) with P(B|A)
- Ignoring the base rate when the test is accurate

Note: the maps have "Prior Probability" but never "base rate". Decide whether base rate is a separate essential concept or the same as the prior. The local map had "Marginal Probability"; the hosted map had nothing for it.

### 2. binary-search: "How binary search works" (algorithms)

Recall: local **0.67** · D-025 **0.17** · hosted 0.50

Essential concepts:
- sorted input
- middle element
- halving the search interval — *missed once*
- loop invariant — **missed in both runs**
- logarithmic time
- boundary updates — **missed in both runs**

Failure modes:
- Using binary search on unsorted data
- Off-by-one bounds that loop forever or skip the target

Note: the maps have "Target Less/Greater Than Middle", which is boundary updates in plain words, and "Termination Conditions". "Loop invariant" is a proof concept. Is it essential for a beginner? D-025 dropped to 0.17 here; I'll look into it when the recording finishes.

### 3. recursion: "Recursion in Python" (programming)

Recall: local **0.80** · D-025 0.80 · hosted 0.80

Essential concepts:
- base case
- recursive case
- call stack
- recursion depth limit — **missed in both runs**
- recursion versus iteration

Failure modes:
- Forgetting the base case
- Calling recursively without returning the result

Note: the miss is a real gap. No map mentions Python's recursion limit (`RecursionError`).

### 4. compound-interest: "How compound interest works" (finance)

Recall: local **0.80** · D-025 0.80 · hosted 0.60

Essential concepts:
- principal — *missed once*
- interest rate
- compounding period
- exponential growth — **missed in both runs**
- simple interest

Failure modes:
- Treating compound interest as simple interest
- Using the annual rate for every compounding period

Note: the maps have "Accumulation Function", "Continuous Compounding" and "Rule of 72", but never name exponential growth. The local map had "Principal Sum"; the hosted map had nothing for principal.

### 5. quadratics: "Solving quadratic equations" (algebra)

Recall: local **0.83** · D-025 1.00 · hosted 0.83

Essential concepts:
- quadratic equation
- factoring
- quadratic formula
- discriminant
- roots — **missed in both runs**
- completing the square

Failure modes:
- Sign error with -b in the formula
- Dividing only part of the numerator by 2a

Note: the maps have "Zero Factor Property" and "Discriminant and root nature". "roots" is a single word, so it may match poorly; consider "roots (solutions) of the equation".

### 6. newton-2: "Newton's second law of motion" (physics)

Recall: local **0.60** · D-025 0.80 · hosted 0.20

Essential concepts:
- force — *missed once*
- mass — *missed once*
- acceleration — *missed once*
- net force — *missed once*
- free-body diagram — **missed in both runs**

Failure modes:
- Confusing mass with weight
- Ignoring the direction of forces

Note: the maps drift into momentum, relativity and harmonic motion. Free-body diagrams are a real gap. Single-word concepts ("mass", "force") match long labels poorly.

### 7. supply-demand: "Supply and demand" (economics)

Recall: local **0.67** · D-025 0.83 · hosted 0.50

Essential concepts:
- demand curve
- supply curve
- market equilibrium
- shift of a curve versus movement along it — **missed in both runs**
- price elasticity — *missed once*
- shortage and surplus — **missed in both runs**

Failure modes:
- Confusing a shift of the curve with a movement along it

Note: the local map has "Shift in Demand", which is close but scored below 0.82. Shortage and surplus are a real gap.

### 8. photosynthesis: "How photosynthesis works" (biology)

Recall: local **0.17** · D-025 0.67 · hosted 0.33

Essential concepts:
- chlorophyll — **missed in both runs**
- light-dependent reactions — *missed once*
- Calvin cycle — **missed in both runs**
- carbon dioxide fixation
- glucose — **missed in both runs**
- oxygen release — **missed in both runs**

Failure modes:
- Believing plants get most of their mass from the soil

Note: the maps have "Light Energy Capture", "Water Splitting Reaction" and "Carbohydrate Formation". These are glucose and oxygen in other words, so this is partly wording. D-025 raised this aim to 0.67.

### 9. le-chatelier: "Chemical equilibrium and Le Chatelier's principle" (chemistry)

Recall: local **1.00** · D-025 1.00 · hosted 0.83

Essential concepts:
- reversible reaction — *missed once*
- dynamic equilibrium
- equilibrium constant
- Le Chatelier's principle
- effect of concentration
- effect of temperature

Failure modes:
- Thinking equilibrium means equal concentrations
- Thinking reactions stop at equilibrium

Note: no problems. Pressure effects appear in maps but aren't in the set; consider adding them.

### 10. linear-regression: "Linear regression" (statistics)

Recall: local **0.50** · D-025 recording · hosted 0.50

Essential concepts:
- line of best fit — **missed in both runs**
- least squares
- slope
- intercept — **missed in both runs**
- residuals
- coefficient of determination — **missed in both runs**

Failure modes:
- Reading a fitted slope as proof of causation
- Extrapolating far outside the data

Note: the maps have "Slope of Fitted Line", "Model Fit" and "Explaining Variation", which are close to line of best fit and R² but don't match. The intercept is a real gap.

### 11. big-o: "Big-O notation" (computer science)

Recall: local **0.17** · D-025 recording · hosted 0.17

Essential concepts:
- asymptotic growth
- worst case — **missed in both runs**
- dropping constant factors — **missed in both runs**
- linear time — **missed in both runs**
- quadratic time — **missed in both runs**
- logarithmic time — **missed in both runs**

Failure modes:
- Reading Big-O as an exact running time

Note: the maps follow the maths article: Bachmann–Landau, set interpretation, number theory and probability. None of them gives common growth classes or examples. This is a real gap and the weakest aim; the D-025 spike reached 0.83 here.

### 12. pythagoras: "The Pythagorean theorem" (geometry)

Recall: local **0.40** · D-025 recording · hosted 0.40

Essential concepts:
- right triangle
- hypotenuse
- legs — **missed in both runs**
- a squared plus b squared equals c squared — **missed in both runs**
- distance between two points — **missed in both runs**

Failure modes:
- Applying the theorem to triangles without a right angle
- Adding the legs instead of their squares

Note: mostly wording. Both maps have "Pythagorean Equation" and "Euclidean Distance in Coordinates". Consider "Pythagorean equation (a² + b² = c²)" and "legs (the two shorter sides)".

### 13. hash-tables: "How hash tables work" (data structures)

Recall: local **0.50** · D-025 recording · hosted 0.50

Essential concepts:
- hash function
- buckets — **missed in both runs**
- collisions — **missed in both runs**
- separate chaining
- load factor
- average constant-time lookup — **missed in both runs**

Failure modes:
- Assuming lookups are constant time even with many collisions

Note: mostly a matcher miss. Both maps have "Hash Collision", and both have "Time Complexity". Consider "hash collisions" and "constant-time lookup on average".

### 14. modular-arithmetic: "Modular arithmetic" (number theory)

Recall: local **1.00** · D-025 recording · hosted 1.00

Essential concepts:
- remainder
- congruence
- modular addition
- modular multiplication
- modular inverse

Failure modes:
- Thinking every number has a modular inverse

Note: no problems.

### 15. vaccines: "How vaccines train the immune system" (medicine)

Recall: local **0.67** · D-025 recording · hosted 0.67

Essential concepts:
- antigen
- antibody — **missed in both runs**
- B cells
- T cells
- memory cells
- herd immunity — **missed in both runs**

Failure modes:
- Believing a vaccine gives you the disease it protects against

Note: both runs used "Vaccine" and "Cancer vaccine" as their Wikipedia pages, so the maps covered oncolytic and DNA vaccines. D-025 now picks the page by title match. Antibodies and herd immunity are a real gap.

---

## Summary of misses

| Kind | Aims | Concepts |
|---|---|---|
| Probably wording or matcher (the map has a close label) | pythagoras, hash-tables, quadratics, linear-regression, supply-demand, photosynthesis | "a² + b² = c²", collisions, roots, R², shift vs movement, glucose and oxygen |
| Real content gaps | big-o, recursion, newton-2, vaccines, linear-regression | growth classes, recursion limit, free-body diagram, antibody, herd immunity, intercept |
| Judgement call (is it essential?) | bayes, binary-search | base rate vs prior; loop invariant |

To approve, edit `aims.jsonl`, or write changes here and I'll apply them. When an aim is approved, remove its `"review"` field.
