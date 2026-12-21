"""nsjail command line for running untrusted kernel code (FR-KER-2, NFR-SEC-2).

Limits from FR-KER-2: no network, read-only filesystem, 1 CPU-second, 256 MB of
address space, 2 s wall time. The jail runs as nobody (65534) in fresh user, PID,
mount, network, IPC, UTS and cgroup namespaces.

Container requirements found in the M0 spike (ADR-001 notes, plans/M0.md):
the kernels container runs as a non-root user and needs seccomp and AppArmor
relaxed so nsjail can create namespaces; no extra capabilities are needed.
M1 replaces `seccomp=unconfined` with a dedicated seccomp profile.
"""

from __future__ import annotations

from dataclasses import dataclass

NSJAIL = "/usr/local/bin/nsjail"
PYTHON = "/usr/local/bin/python3"


@dataclass(frozen=True, slots=True)
class Limits:
    cpu_seconds: int = 1
    memory_mb: int = 256
    wall_seconds: int = 2
    max_open_files: int = 32
    max_file_size_mb: int = 1


def nsjail_argv(code: str, limits: Limits = Limits()) -> list[str]:
    """Return the argv that runs `code` with Python inside the jail."""
    return [
        NSJAIL,
        "--mode",
        "o",  # run once
        "--quiet",
        "--chroot",
        "/",  # bind-mounted read-only (no --rw)
        "--user",
        "65534",
        "--group",
        "65534",
        "--hostname",
        "kernel",
        "--disable_proc",
        "--rlimit_as",
        str(limits.memory_mb),
        "--rlimit_cpu",
        str(limits.cpu_seconds),
        "--rlimit_fsize",
        str(limits.max_file_size_mb),
        "--rlimit_nofile",
        str(limits.max_open_files),
        "--rlimit_nproc",
        "1",
        "--time_limit",
        str(limits.wall_seconds),
        "--",
        PYTHON,
        "-I",
        "-S",
        "-c",
        code,
    ]
