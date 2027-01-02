"""Short classic programs (written by hand, trusted) for the worked-example tests."""

from __future__ import annotations

from typing import Any

P: dict[str, tuple[str, list[list[Any]]]] = {
    "binary_search": (
        "def binary_search(xs, t):\n    lo, hi = 0, len(xs) - 1\n    while lo <= hi:\n        mid = (lo + hi) // 2\n        if xs[mid] == t:\n            return mid\n        if xs[mid] < t:\n            lo = mid + 1\n        else:\n            hi = mid - 1\n    return -1\n",
        [[[1, 3, 5, 7, 9, 11], 9], [[2, 4, 6], 5], [[], 1], [[2], 2], [[1, 2, 3, 4], 1]],
    ),
    "total": (
        "def total(xs):\n    s = 0\n    for x in xs:\n        s += x\n    return s\n",
        [[[3, 5, 2]], [[1]], [[]], [[4, 4]], [[9, 1, 7, 2]]],
    ),
    "factorial": (
        "def factorial(n):\n    if n <= 1:\n        return 1\n    return n * factorial(n - 1)\n",
        [[0], [1], [3], [5], [6], [4]],
    ),
    "fib": (
        "def fib(n):\n    if n < 2:\n        return n\n    return fib(n - 1) + fib(n - 2)\n",
        [[0], [1], [4], [6], [7], [9]],
    ),
    "fib_memo": (
        "def fib_memo(n, memo=None):\n    if memo is None:\n        memo = {}\n    if n < 2:\n        return n\n    if n not in memo:\n        memo[n] = fib_memo(n - 1, memo) + fib_memo(n - 2, memo)\n    return memo[n]\n",
        [[2], [3], [5], [8], [10], [12], [1]],
    ),
    "bubble_sort": (
        "def bubble_sort(xs):\n    xs = xs[:]\n    for i in range(len(xs)):\n        for j in range(len(xs) - 1 - i):\n            if xs[j] > xs[j + 1]:\n                xs[j], xs[j + 1] = xs[j + 1], xs[j]\n    return xs\n",
        [[[3, 1, 2]], [[5, 4, 3, 2, 1]], [[1]], [[]], [[2, 2, 1]]],
    ),
    "insertion_sort": (
        "def insertion_sort(xs):\n    out = []\n    for x in xs:\n        i = len(out)\n        while i > 0 and out[i - 1] > x:\n            i -= 1\n        out.insert(i, x)\n    return out\n",
        [[[3, 1, 2]], [[5, 4]], [[1]], [[]], [[2, 2, 1]]],
    ),
    "merge_sort": (
        "def merge_sort(xs):\n    if len(xs) <= 1:\n        return xs\n    mid = len(xs) // 2\n    a, b = merge_sort(xs[:mid]), merge_sort(xs[mid:])\n    out = []\n    while a and b:\n        out.append(a.pop(0) if a[0] <= b[0] else b.pop(0))\n    return out + a + b\n",
        [[[3, 1, 2]], [[5, 4]], [[1]], [[]], [[2, 9, 1, 7]]],
    ),
    "gcd": (
        "def gcd(a, b):\n    while b:\n        a, b = b, a % b\n    return a\n",
        [[12, 18], [7, 3], [10, 5], [100, 75], [9, 0]],
    ),
    "is_balanced": (
        "def is_balanced(s):\n    stack = []\n    pairs = {')': '(', ']': '['}\n    for c in s:\n        if c in '([':\n            stack.append(c)\n        elif not stack or stack.pop() != pairs[c]:\n            return False\n    return not stack\n",
        [["([])"], ["(]"], [""], ["(("], ["[]()"]],
    ),
    "count_words": (
        "def count_words(words):\n    seen = {}\n    for w in words:\n        seen[w] = seen.get(w, 0) + 1\n    return seen\n",
        [[["a", "b", "a"]], [[]], [["x"]], [["y", "y"]], [["c", "d", "c", "c"]]],
    ),
    "count_heads": (
        "def count_heads(flips):\n    return sum(1 for f in flips if f == 'H')\n",
        [[["H", "T"]], [[]], [["H"]], [["T", "T"]], [["H", "H", "T"]]],
    ),
    "queue_run": (
        "from collections import deque\n\ndef queue_run(ops):\n    q = deque()\n    out = []\n    for op in ops:\n        if op == 'pop':\n            out.append(q.popleft() if q else None)\n        else:\n            q.append(op)\n    return out\n",
        [
            [["a", "b", "pop"]],
            [["pop"]],
            [["x", "pop", "y", "pop"]],
            [["a"]],
            [["m", "n", "pop", "pop", "pop"]],
        ],
    ),
    "bfs": (
        "def bfs(graph, start):\n    seen, todo = [start], [start]\n    while todo:\n        node = todo.pop(0)\n        for nxt in graph.get(node, []):\n            if nxt not in seen:\n                seen.append(nxt)\n                todo.append(nxt)\n    return seen\n",
        [
            [{"a": ["b", "c"], "b": ["d"]}, "a"],
            [{}, "x"],
            [{"a": ["b"]}, "b"],
            [{"a": ["a"]}, "a"],
            [{"a": ["b"], "b": ["c"], "c": ["a"]}, "c"],
        ],
    ),
    "hanoi": (
        "def hanoi(n):\n    if n == 0:\n        return 0\n    return 2 * hanoi(n - 1) + 1\n",
        [[0], [2], [3], [5], [7], [9], [4]],
    ),
    "reverse_text": (
        "def reverse_text(s):\n    if s == '':\n        return ''\n    return reverse_text(s[1:]) + s[0]\n",
        [["abc"], ["no"], [""], ["x"], ["word"]],
    ),
    "max_sub": (
        "def max_sub(xs):\n    best = cur = xs[0]\n    for x in xs[1:]:\n        cur = max(x, cur + x)\n        best = max(best, cur)\n    return best\n",
        [[[1, -2, 3, 4]], [[-1]], [[2, 2]], [[-3, 5, -1]], [[4, -9, 6]]],
    ),
    "two_sum": (
        "def two_sum(xs, t):\n    at = {}\n    for i, x in enumerate(xs):\n        if t - x in at:\n            return [at[t - x], i]\n        at[x] = i\n    return []\n",
        [[[2, 7, 11], 9], [[1, 2], 5], [[3, 3], 6], [[], 0], [[5, 1, 4, 8], 12]],
    ),
    "power": (
        "def power(b, e):\n    if e == 0:\n        return 1\n    half = power(b, e // 2)\n    return half * half * (b if e % 2 else 1)\n",
        [[2, 5], [3, 2], [5, 0], [2, 8], [7, 1]],
    ),
    "is_prime": (
        "def is_prime(n):\n    if n < 2:\n        return False\n    d = 2\n    while d * d <= n:\n        if n % d == 0:\n            return False\n        d += 1\n    return True\n",
        [[2], [9], [13], [25], [1], [29]],
    ),
}


# Each of these once led to a wrong or unfair question (review of D-130).
HARD: dict[str, tuple[str, list[list[Any]]]] = {
    "doubled": (
        "def doubled(xs):\n    ys = [x * 2 for x in xs]\n    t = len(ys)\n    t += ys[0]\n    return t + 1\n",
        [[[3, 1]], [[4]], [[5, 6, 7]], [[8, 2]], [[9, 9, 1]]],
    ),
    "one_line_loop": (
        "def one_line_loop(xs):\n    s = 0\n    for x in xs: s += x\n    return s\n",
        [[[9, 1, 7, 2]], [[1]], [[2, 3]], [[4, 4]], [[5, 6]]],
    ),
    "many_lines": (
        "def many_lines(a, b):\n    c = max(\n        a,\n        b,\n    )\n    d = c * 2\n    return d - a\n",
        [[1, 5], [4, 2], [3, 9], [8, 1], [6, 7]],
    ),
    "gen": (
        "def up(n):\n    i = 0\n    while i < n:\n        i += 1\n        yield i\n\ndef gen(n):\n    return sum(up(n))\n",
        [[1], [2], [3], [4], [5], [6]],
    ),
    "caught": (
        "def chk(x):\n    if x < 0:\n        raise ValueError\n    return x\n\ndef caught(x):\n    try:\n        return chk(x) + 1\n    except ValueError:\n        return 0\n",
        [[-1], [-2], [-3], [-4], [-5]],
    ),
    "average": (
        "def average(xs):\n    s = 0\n    for x in xs:\n        s += x\n    m = s / len(xs)\n    return m\n",
        [[[3, 3, 4]], [[1, 2]], [[5, 5, 6]], [[1, 1, 2]], [[2, 3]]],
    ),
    "add": (
        "def add(a, b):\n    c = a + b\n    return c\n",
        [[1, 2], [3, 4], [5, 6], [7, 8], [2, 9]],
    ),
    "starts": (
        "def starts(n):\n    lo, hi = 0, 10\n    best: int = 7\n    return lo + hi + best + n\n",
        [[1], [2], [3], [4], [5]],
    ),
    "dot": (
        "def dot(a, b):\n    s = 0\n    for x, y in zip(a, b):\n        s += x * y\n    return s\n",
        [
            [[3, 0, 1], [1, 7, 2]],
            [[1, 2], [3, 4]],
            [[2, 2], [5, 1]],
            [[1], [1]],
            [[4, 1, 1], [1, 2, 3]],
        ],
    ),
    "countdown": (
        "def countdown(n, k):\n    c = 0\n    while n != 0:\n        n -= k\n        c += 1\n    return c\n",
        [[4, 2], [9, 3], [6, 2], [8, 4], [10, 5]],
    ),
    "ends": (
        "from collections import deque\n\ndef ends(xs):\n    q = deque(xs)\n    q.rotate(1)\n    return q\n",
        [[[1, 2]], [[3, 4]], [[5, 6]], [[7, 8]], [[9, 1]]],
    ),
    "builtin": ("builtin = sorted\n", [[[2, 1]], [[3, 1]], [[4, 1]], [[5, 1]], [[6, 1]]]),
}


def spec(name: str) -> dict[str, Any]:
    code, cases = (P | HARD)[name]
    return {
        "function_name": name,
        "signature": f"{name}(...)",
        "description": name,
        "reference_impl": code,
        "cases": cases,
        "property_checks": [],
    }
