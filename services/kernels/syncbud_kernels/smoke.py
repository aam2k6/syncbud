"""`make kernels-smoke`: prove the sandbox limits hold inside the kernels container.

Exits non-zero if any check fails. Each check runs a tiny program in nsjail.
"""

from __future__ import annotations

import subprocess
import sys

from syncbud_kernels.sandbox import nsjail_argv

CHECKS: list[tuple[str, str, bool]] = [
    # (name, program, should_succeed)
    ("runs code", "print(sum(range(10)))", True),
    ("no network", "import socket; socket.create_connection(('1.1.1.1', 53), timeout=1)", False),
    ("read-only fs", "open('/tmp/x', 'w').write('x')", False),
    ("memory limit", "b = bytearray(400 * 1024 * 1024)", False),
    ("cpu/wall limit", "while True: pass", False),
]


def main() -> int:
    failures = 0
    for name, program, should_succeed in CHECKS:
        proc = subprocess.run(  # noqa: S603 - fixed argv, no shell
            nsjail_argv(program), capture_output=True, text=True, timeout=10, check=False
        )
        ok = (proc.returncode == 0) == should_succeed
        if name == "runs code":
            ok = ok and proc.stdout.strip() == "45"
        print(f"{'PASS' if ok else 'FAIL'}  {name} (exit {proc.returncode})")
        failures += not ok
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
