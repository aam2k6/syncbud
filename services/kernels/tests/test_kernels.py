from __future__ import annotations

import shutil
import subprocess

import pytest
from fastapi.testclient import TestClient
from syncbud_kernels.main import app
from syncbud_kernels.sandbox import NSJAIL, Limits, nsjail_argv


def test_healthz() -> None:
    assert TestClient(app).get("/healthz").json()["status"] == "ok"


def test_run_not_implemented_until_m1() -> None:
    assert TestClient(app).post("/run").status_code == 501


def test_FR_KER_2_argv_applies_srs_limits() -> None:
    argv = nsjail_argv("print(1)")
    joined = " ".join(argv)
    assert "--rlimit_cpu 1" in joined
    assert "--rlimit_as 256" in joined
    assert "--time_limit 2" in joined
    assert "--user 65534" in joined
    assert "--rw" not in argv  # read-only root
    assert "--iface_own" not in argv and "--disable_clone_newnet" not in argv  # no network
    assert argv[-1] == "print(1)"


def test_limits_are_configurable() -> None:
    assert "--rlimit_as 512" in " ".join(nsjail_argv("x", Limits(memory_mb=512)))


@pytest.mark.skipif(shutil.which(NSJAIL) is None, reason="nsjail not installed (runs in the image)")
def test_FR_KER_2_jail_blocks_network() -> None:
    code = "import socket; socket.create_connection(('1.1.1.1', 53), timeout=1)"
    proc = subprocess.run(nsjail_argv(code), capture_output=True, timeout=10, check=False)  # noqa: S603
    assert proc.returncode != 0
