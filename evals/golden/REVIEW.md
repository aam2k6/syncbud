# Golden aims: review sheet (approved by Akul, 2026-12-22)

Readable copy of `evals/golden/aims.jsonl`: 15 aims, approved with Akul's decisions of 2026-12-22 (aliases, optional concepts, the newton-2 law, le-chatelier pressure). Recall = share of essential concepts the compiled map covers (target **0.90**), scored by the D-026 matcher: containment, cosine ≥ 0.95, or the gpt-oss-120b judge for 0.60–0.95. Optional concepts are reported, not scored. Re-scored from the recorded maps; no compile was re-run for scoring.

| Run | Mean recall, old matcher + draft set | Mean recall, D-026 matcher + approved set |
|---|---|---|
| local, before D-025 | 0.640 | **0.616** |
| local, D-025 to D-028 | 0.727 | **0.753** |
| hosted, before D-025 | 0.567 | **0.514** |

Per aim: **recall now** is the current local compile (D-025 to D-028); the other two runs are for comparison. *Missed* marks a concept missed in the current local map.

---

### 1. bayes: "Understand Bayes' theorem" (probability)

Recall now **1.00** · local before D-025 1.00 · hosted 0.80

Essential concepts:
- conditional probability
- prior probability (also: base rate)
- likelihood
- posterior probability
- marginal probability of the evidence (also: evidence, total probability, normalizing constant)

Failure modes:
- Confusing P(A|B) with P(B|A)
- Base-rate neglect: ignoring the base rate when the test is accurate

### 2. binary-search: "How binary search works" (algorithms)

Recall now **0.40** · local before D-025 1.00 · hosted 0.60

Essential concepts:
- sorted input
- middle element
- halving the search interval (also: divide the search space in half) — *missed*
- logarithmic time — *missed*
- boundary updates (also: adjust low/high, target less/greater than middle) — *missed*

Optional (not scored):
- loop invariant

Failure modes:
- Using binary search on unsorted data
- Off-by-one bounds that loop forever or skip the target

### 3. recursion: "Recursion in Python" (programming)

Recall now **0.80** · local before D-025 0.80 · hosted 0.60

Essential concepts:
- base case
- recursive case
- call stack
- stack overflow (non-terminating recursion) (also: recursion depth limit)
- recursion versus iteration — *missed*

Failure modes:
- Forgetting the base case
- Calling recursively without returning the result

### 4. compound-interest: "How compound interest works" (finance)

Recall now **0.60** · local before D-025 0.60 · hosted 0.60

Essential concepts:
- principal (also: principal sum, initial amount) — *missed*
- interest rate — *missed*
- compounding period
- exponential growth (also: interest on interest, compounding effect)
- simple interest

Failure modes:
- Treating compound interest as simple interest
- Using the annual rate for every compounding period

### 5. quadratics: "Solving quadratic equations" (algebra)

Recall now **1.00** · local before D-025 0.83 · hosted 0.83

Essential concepts:
- quadratic equation
- factoring
- quadratic formula
- discriminant
- roots (also: solutions, zeros, x-intercepts)
- completing the square

Failure modes:
- Sign error with -b in the formula
- Dividing only part of the numerator by 2a

### 6. newton-2: "Newton's second law of motion" (physics)

Recall now **0.83** · local before D-025 0.33 · hosted 0.17

Essential concepts:
- Newton's second law (F = ma) (also: F = ma, force equals mass times acceleration, net force equals mass times acceleration)
- force
- mass
- acceleration
- net force (also: resultant force)
- free-body diagram — *missed*

Failure modes:
- Confusing mass with weight
- Ignoring the direction of forces

### 7. supply-demand: "Supply and demand" (economics)

Recall now **0.60** · local before D-025 0.80 · hosted 0.20

Essential concepts:
- demand curve — *missed*
- supply curve — *missed*
- market equilibrium
- shift of a curve versus movement along it (also: shift in demand/supply, change in quantity demanded vs change in demand)
- shortage and surplus

Optional (not scored):
- price elasticity — covered

Failure modes:
- Confusing a shift of the curve with a movement along it

### 8. photosynthesis: "How photosynthesis works" (biology)

Recall now **0.67** · local before D-025 0.50 · hosted 0.50

Essential concepts:
- chlorophyll
- light-dependent reactions (also: light energy capture) — *missed*
- Calvin cycle (also: light-independent reactions)
- carbon dioxide fixation
- glucose (also: sugar, carbohydrate formation) — *missed*
- oxygen release (also: water splitting releases oxygen)

Failure modes:
- Believing plants get most of their mass from the soil

### 9. le-chatelier: "Chemical equilibrium and Le Chatelier's principle" (chemistry)

Recall now **0.86** · local before D-025 0.71 · hosted 0.57

Essential concepts:
- reversible reaction — *missed*
- dynamic equilibrium
- equilibrium constant
- Le Chatelier's principle
- effect of concentration
- effect of temperature
- effect of pressure (gases)

Failure modes:
- Thinking equilibrium means equal concentrations
- Thinking reactions stop at equilibrium
- Thinking a catalyst shifts the equilibrium

### 10. linear-regression: "Linear regression" (statistics)

Recall now **0.83** · local before D-025 0.67 · hosted 0.67

Essential concepts:
- line of best fit (also: regression line, fitted line) — *missed*
- least squares
- slope
- intercept
- residuals
- coefficient of determination (also: R-squared, R², explained variation)

Failure modes:
- Reading a fitted slope as proof of causation
- Extrapolating far outside the data

### 11. big-o: "Big-O notation" (computer science)

Recall now **1.00** · local before D-025 0.33 · hosted 0.50

Essential concepts:
- asymptotic growth
- worst case (also: upper bound)
- dropping constant factors
- linear time (also: O(n))
- quadratic time (also: O(n²))
- logarithmic time (also: O(log n))

Failure modes:
- Reading Big-O as an exact running time

### 12. pythagoras: "The Pythagorean theorem" (geometry)

Recall now **0.40** · local before D-025 0.80 · hosted 0.80

Essential concepts:
- right triangle — *missed*
- hypotenuse
- legs (also: the two shorter sides) — *missed*
- a squared plus b squared equals c squared (also: Pythagorean equation)
- distance between two points (also: distance formula, Euclidean distance) — *missed*

Failure modes:
- Applying the theorem to triangles without a right angle
- Adding the legs instead of their squares

### 13. hash-tables: "How hash tables work" (data structures)

Recall now **0.67** · local before D-025 0.67 · hosted 0.67

Essential concepts:
- hash function
- buckets (also: slots) — *missed*
- collisions (also: hash collision)
- separate chaining
- load factor
- average constant-time lookup (also: O(1) average lookup) — *missed*

Failure modes:
- Assuming lookups are constant time even with many collisions

### 14. modular-arithmetic: "Modular arithmetic" (number theory)

Recall now **0.80** · local before D-025 0.20 · hosted 0.20

Essential concepts:
- remainder — *missed*
- congruence
- modular addition
- modular multiplication
- modular inverse

Failure modes:
- Thinking every number has a modular inverse

### 15. vaccines: "How vaccines train the immune system" (medicine)

Recall now **0.83** · local before D-025 0.00 · hosted 0.00

Essential concepts:
- antigen
- antibody (also: antibodies)
- B cells
- T cells
- memory cells (also: immunological memory)
- herd immunity (also: community immunity) — *missed*

Failure modes:
- Believing a vaccine gives you the disease it protects against
