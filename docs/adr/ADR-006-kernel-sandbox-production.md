# ADR-006: Kernel sandbox hardening and the production host setup

- Status: **Proposed — needs Akul's approval before anything is applied on a host.**
  The local and CI parts (seccomp profile in Docker Compose) are in place.
- Date: 2026-12-21
- Context links: SRS FR-KER-2, NFR-SEC-2; plans/M0.md R3; M0 review point 5.

## Context

The kernels service runs untrusted code (LLM-generated reference implementations) in nsjail
with the SRS limits. nsjail must create user, mount, PID, network, IPC, UTS and cgroup
namespaces. In M0 the container ran with `seccomp=unconfined` and `apparmor=unconfined`.
Production is k3s on an Ubuntu 24.04 (arm64) OCI VM. Ubuntu 24.04 blocks unprivileged user
namespaces for unconfined processes through `kernel.apparmor_restrict_unprivileged_userns=1`.

## Decision (applied locally)

1. **Seccomp:** `infra/security/kernels-seccomp.json` is Docker's default profile (vendored,
   pinned commit) plus exactly `clone, unshare, setns, mount, umount2, pivot_root,
   sethostname, chroot`, allowed without CAP_SYS_ADMIN. `clone3` stays blocked (ENOSYS) so
   glibc falls back to `clone`. Regenerate with `infra/security/build_kernels_seccomp.py`.
2. The kernels container also runs with `cap_drop: ALL`, `no-new-privileges`, a read-only root,
   a non-root user (10001) and no published port.
3. `make kernels-smoke` checks inside the container: no network, read-only filesystem, 256 MB,
   CPU/wall limits, no child processes, an empty environment, and the code kernel's run, trace
   and differential paths. All 12 pass under the new profile.
4. Locally (WSL2) there is no AppArmor, so compose keeps `apparmor=unconfined`.

## Proposal for production (NOT applied; Akul approves first)

| Option | What | For | Against |
|---|---|---|---|
| **A (recommended)** | Load the AppArmor profile `infra/security/apparmor/syncbud-kernels` on the host. The kernels pod uses it (`appArmorProfile: Localhost`) and the seccomp profile (`seccompProfile: Localhost`). The host sysctl stays at its safe default. | Only the kernels pod can create user namespaces. Matches Ubuntu's intent. | Must be checked in complain mode first; a profile mistake breaks the kernels pod (not the rest). |
| B | Set `kernel.apparmor_restrict_unprivileged_userns=0` on the host and run the pod with the seccomp profile only. | Simplest; same as CI. | Re-opens unprivileged user namespaces for every process on the host. |
| C | Run kernels with gVisor (runsc) instead of nsjail. | Strong isolation. | Extra runtime on k3s, more memory, ARM support to verify; a bigger change. |

Rejected for now: running the kernels pod privileged (defeats the sandbox); `seccomp=unconfined`
in production.

### Steps for option A (in `docs/demos/M1-deploy-steps.md`, run by Akul)

cloud-init (`infra/cloud-init/user-data.yaml`) is prepared to copy both profiles onto the host
but **only loads the AppArmor profile when the OpenTofu variable `kernels_apparmor = "enforce"`
or `"complain"`** (default `"off"`, which means option B is not applied either: the kernels pod
then fails its smoke test until Akul chooses). The k8s manifests reference both profiles.

1. Approve this ADR (option A or B) in the PR.
2. Set `kernels_apparmor = "complain"` in `terraform.tfvars`, deploy, run the kernels smoke job,
   and check `journalctl -k | grep apparmor` for denials.
3. If there are none, switch to `"enforce"`.

## Consequences

- Local and CI runs use the real seccomp profile, so profile regressions show up in CI.
- Production needs one decision from Akul before the kernels pod can run.
- The AppArmor profile is untested until the VM exists; it is written conservatively
  (deny host-sensitive writes, deny ptrace) and starts in complain mode.
