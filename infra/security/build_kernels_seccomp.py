"""Build `kernels-seccomp.json` from Docker's default seccomp profile (ADR-006).

The kernels container runs nsjail as a non-root user with no capabilities. nsjail must create
user, mount, PID, network, IPC, UTS and cgroup namespaces, which Docker's default profile only
allows to processes holding CAP_SYS_ADMIN. This adds exactly those syscalls, unconditionally,
and nothing else. clone3 stays blocked with ENOSYS so glibc falls back to clone.

Source: moby/profiles seccomp/default.json at commit 8c7b0d245fcc96dcb12ded02e1c2a976933cda90
(Apache-2.0), vendored as docker-default-seccomp.json. Run: python3 build_kernels_seccomp.py
"""

import json
import pathlib
import sys

HERE = pathlib.Path(__file__).parent
NSJAIL_SYSCALLS = [
    "clone",
    "unshare",
    "setns",
    "mount",
    "umount2",
    "pivot_root",
    "sethostname",
    "chroot",
]

profile = json.loads((HERE / "docker-default-seccomp.json").read_text())
profile["syscalls"].append(
    {
        "names": NSJAIL_SYSCALLS,
        "action": "SCMP_ACT_ALLOW",
        "comment": "SyncBud kernels: namespace setup for nsjail without CAP_SYS_ADMIN (ADR-006)",
    }
)
text = json.dumps(profile, indent=2) + "\n"
target = HERE / "kernels-seccomp.json"
if "--check" in sys.argv:
    if target.read_text() != text:
        sys.exit("kernels-seccomp.json is stale: run infra/security/build_kernels_seccomp.py")
    print("kernels-seccomp.json is up to date")
else:
    target.write_text(text)
    print("wrote kernels-seccomp.json")
