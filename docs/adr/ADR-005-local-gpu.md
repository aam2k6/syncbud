# ADR-005: Optional GPU for local development only; CPU-only by default and for all latency targets

- Status: Accepted
- Date: 2026-12-20
- Decided by: Akul

## Context

Akul's laptop has an NVIDIA RTX 3050 Laptop GPU with 4 GB of VRAM, and `nvidia-smi` works inside WSL2 (Windows driver 576.83). A GPU makes local LLM and speech calls much faster during development. Production, an OCI Ampere A1 VM, has no GPU (SRS C-3), so anything that only works or only meets its targets with a GPU would mislead us.

## Decision

1. **CPU-only by default.** `make up` uses only `docker-compose.yml` and never requests a GPU.
2. **Optional GPU override.** `docker-compose.gpu.yml` gives the GPU to the `ollama` service, and to the `worker` service for faster-whisper, through the NVIDIA Container Toolkit. `make up-gpu` applies it. It is for local development only and is never used in CI or production manifests.
3. **VRAM budget of about 3.5 GB in total.** The local model stays a 3–4B model at 4-bit quantization (SRS 12.2). Ollama runs with one loaded model and one parallel request (`OLLAMA_MAX_LOADED_MODELS=1`, `OLLAMA_NUM_PARALLEL=1`), and the context length is capped so the KV cache fits. M1 records measured VRAM use with `nvidia-smi` for the chosen model (ADR-002). If the model plus faster-whisper does not fit, faster-whisper stays on CPU.
4. **No result depends on the GPU.**
   - Every latency target (SRS 11 and 11.1) is measured on CPU-only runs. `make bench` and `make load` refuse to run while the GPU override is active, and every benchmark result records the accelerator it ran on. Results marked `gpu` never count towards a target.
   - Tests must pass on CPU. CI has no GPU, so the full suite runs CPU-only on every pull request. No test may be skipped on CPU or gated on a GPU being present.
5. The faster-whisper GPU path needs CUDA libraries in the worker image. They go in a separate `worker-gpu` build target in M5, so the default worker image stays small and CPU-only.

## Setup (Akul runs these; Claude Code does not run sudo)

Install the NVIDIA Container Toolkit for the Docker Engine inside Ubuntu (from NVIDIA's install guide, checked 2026-12-20). Do not install a Linux NVIDIA driver inside WSL2: the Windows driver provides it.

```bash
sudo apt-get update && sudo apt-get install -y --no-install-recommends ca-certificates curl gnupg2

curl -fsSL https://nvidia.github.io/libnvidia-container/gpgkey \
  | sudo gpg --dearmor -o /usr/share/keyrings/nvidia-container-toolkit-keyring.gpg \
&& curl -s -L https://nvidia.github.io/libnvidia-container/stable/deb/nvidia-container-toolkit.list \
  | sed 's#deb https://#deb [signed-by=/usr/share/keyrings/nvidia-container-toolkit-keyring.gpg] https://#g' \
  | sudo tee /etc/apt/sources.list.d/nvidia-container-toolkit.list

sudo apt-get update
export NVIDIA_CONTAINER_TOOLKIT_VERSION=1.20.3-1
sudo apt-get install -y \
  nvidia-container-toolkit=${NVIDIA_CONTAINER_TOOLKIT_VERSION} \
  nvidia-container-toolkit-base=${NVIDIA_CONTAINER_TOOLKIT_VERSION} \
  libnvidia-container-tools=${NVIDIA_CONTAINER_TOOLKIT_VERSION} \
  libnvidia-container1=${NVIDIA_CONTAINER_TOOLKIT_VERSION}

sudo nvidia-ctk runtime configure --runtime=docker
sudo systemctl restart docker

# Check: should print the RTX 3050 table
docker run --rm --gpus all ubuntu nvidia-smi
```

NVIDIA notes that with systemd cgroups, `systemctl daemon-reload` can make running containers lose the GPU. If that happens, restart the GPU containers (`make down && make up-gpu`).

## Consequences

- Development is faster on this laptop without changing what we promise about production.
- Benchmarks need two modes, and the CPU-only one is the only one that counts.
- The GPU override is one more file to keep in step with `docker-compose.yml`. A CI check (`docker compose -f docker-compose.yml -f docker-compose.gpu.yml config`) keeps it valid without needing a GPU.
