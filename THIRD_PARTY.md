# Third-party software

Every dependency must be OSI-licensed or otherwise free, and recorded here (Akul, M0 answer 5).
Ask before adding anything not in the approved list of the current milestone plan.

All licenses below were read from installed package metadata on 2026-12-20 (both full lists refreshed 2026-12-21 for M1). Regenerate the
full lists at the bottom when the lockfiles change.

## Python (direct)

| Package | Version | License | Used for |
|---|---|---|---|
| fastapi | 0.168.3 | MIT | API framework |
| pydantic | 2.14.4 | MIT | generated models, validation |
| uvicorn | 0.58.0 | BSD-3-Clause | ASGI server |
| sse-starlette | 4.0.1 | BSD-3-Clause | SSE stream |
| PyJWT | 2.15.1 | MIT | guest bearer tokens |
| SQLAlchemy | 2.1.10 | MIT | Postgres access |
| asyncpg | 0.32.0 | Apache-2.0 | Postgres driver |
| alembic | 1.20.1 | MIT | migrations |
| redis | 5.3.1 | MIT License | Redis/Valkey client |
| arq | 0.28.0 | MIT License | job queue |
| structlog | 26.1.0 | MIT OR Apache-2.0 | JSON logs |
| PyYAML | 6.0.5 | MIT | aim seed file (ADR-009); was already a transitive dependency |
| prometheus_client | 0.27.0 | Apache-2.0 AND BSD-2-Clause | metrics |
| ag-ui-protocol | 1.0.0 | MIT | AG-UI events |
| litellm | 1.114.2 | MIT | LLM router transport (M1) |
| langgraph | 1.3.5 | MIT | compiler state graph (M1) |
| fastembed | 0.10.0 | Apache-2.0 | ONNX embeddings + reranker (M1) |
| pypdf | 7.4.2 | BSD-3-Clause | PDF uploads (M1) |
| networkx | 3.7 | BSD-3-Clause | graph checks and repair (M1) |
| numpy | 2.5.5 | BSD-3-Clause (+ 0BSD, MIT, Zlib, CC0-1.0 parts) | vectors (M1) |
| sympy | 1.14.0 | BSD-3-Clause | math kernel (M1) |
| httpx | 0.29.0 | BSD-3-Clause | Wikipedia client, kernels client (M1, was test-only) |

### Python dev and test

| Package | Version | License | Used for |
|---|---|---|---|
| ruff | 0.17.8 | MIT | lint + format |
| mypy | 2.5.0 | MIT | type checking |
| pytest | 9.2.0 | MIT | tests |
| pytest-asyncio | 1.5.0 | Apache-2.0 | async tests |
| pytest-cov | 7.1.0 | MIT | coverage |
| httpx | 0.29.0 | BSD-3-Clause | TestClient |
| fakeredis | 2.41.0 | BSD-3-Clause | Redis in unit tests |
| jsonschema | 4.26.0 | MIT | schema round-trip tests |
| datamodel-code-generator | 0.114.0 | MIT | JSON Schema to Pydantic |
| hypothesis | 6.177.1 | MPL-2.0 | property tests (kernels contract) |
| pytest-benchmark | 5.3.1 | BSD-2-Clause | kernel and selector benchmarks |
| types-PyYAML | 6.0.12.20261220 | Apache-2.0 | mypy stubs for PyYAML |

## JavaScript (direct)

| Package | Version | License | Used for |
|---|---|---|---|
| next | 16.5.3 | MIT | web framework |
| react | 19.3.1 | MIT | UI |
| react-dom | 19.3.1 | MIT | UI |
| @a2ui/react | 0.17.1 | Apache-2.0 | A2UI v1.0 renderer (ADR-001) |
| @a2ui/web_core | 0.18.0 | Apache-2.0 | A2UI message processor |
| @ag-ui/core | 1.0.5 | MIT | AG-UI event types and schemas |
| zod | 3.25.76 | MIT | runtime validation (generated) |
| katex | 0.19.1 | MIT | MathBlock typesetting |
| framer-motion | 15.0.3 | MIT | animation (reduced motion respected) |
| @dnd-kit/core | 6.3.1 | MIT | drawer reorder |
| @dnd-kit/sortable | 10.0.0 | MIT | drawer reorder |
| @dnd-kit/utilities | 3.2.2 | MIT | drawer reorder |

### JavaScript dev and test

| Package | Version | License | Used for |
|---|---|---|---|
| typescript | 6.0.3 | Apache-2.0 | types |
| eslint | 9.39.5 | MIT | lint |
| eslint-config-next | 16.5.3 | MIT | Next lint rules |
| prettier | 3.10.3 | MIT | formatting |
| vitest | 5.1.2 | MIT | unit tests |
| @vitest/coverage-v8 | 5.1.2 | MIT | web coverage gate (approved in M0 review) |
| @vitejs/plugin-react | 6.3.1 | MIT | vitest JSX |
| jsdom | 31.3.0 | MIT | vitest DOM |
| @testing-library/react | 16.3.3 | MIT | component tests |
| @playwright/test | 1.66.1 | Apache-2.0 | e2e |
| @axe-core/playwright | 4.14.1 | MPL-2.0 | accessibility checks (MPL-2.0, unmodified) |
| tailwindcss | 4.3.5 | MIT | styles |
| @tailwindcss/postcss | 4.3.5 | MIT | styles |
| json-schema-to-zod | 2.8.1 | ISC | JSON Schema to zod |
| @types/node | 24.19.5 | MIT | types |
| @types/react | 19.3.4 | MIT | types |
| @types/react-dom | 19.3.0 | MIT | types |
| fast-check | 5.0.1 | MIT | fuzzing the A2UI validation gate (FR-UI-8) |
| @fontsource-variable/bricolage-grotesque | 5.3.2 | OFL-1.1 | display typeface, self-hosted (DESIGN.md) |
| @fontsource-variable/atkinson-hyperlegible-next | 5.3.1 | OFL-1.1 | body typeface, self-hosted (DESIGN.md) |
| lucide-react | 1.96.0 | ISC | UI and category icons (FR-UI-5 bundled icon set) |

## Container images

| Image | License | Used for |
|---|---|---|
| python:3.12-slim-trixie | PSF-2.0 + Debian packages | api, worker, kernels base |
| debian:trixie-slim | Debian (DFSG free) | nsjail build stage |
| ghcr.io/astral-sh/uv | MIT OR Apache-2.0 | dependency install in builds |
| node:24-trixie-slim | MIT + Debian packages | web image |
| pgvector/pgvector:pg16-trixie | PostgreSQL License + pgvector (PostgreSQL License) | database |
| valkey/valkey:9-alpine | BSD-3-Clause | Redis-compatible cache/queue |
| ollama/ollama | MIT | local LLM serving |
| curlimages/curl | curl (MIT-style) | DuckDNS updater CronJob (prod) |
| rhysd/actionlint | MIT | workflow lint in CI (bundles shellcheck, GPL-3.0, run as a tool only) |
| mcr.microsoft.com/playwright | Apache-2.0 | running e2e without host browsers |
| ghcr.io/gitleaks/gitleaks | MIT | secret scanning |

## Models

| Model | License | Used for |
|---|---|---|
| BAAI/bge-small-en-v1.5 (ONNX via Qdrant/fastembed) | MIT | embeddings (baked into the worker image) |
| Xenova/ms-marco-MiniLM-L-6-v2 (from cross-encoder/ms-marco-MiniLM-L-6-v2) | Apache-2.0 | reranker (baked into the worker image) |
| qwen3:4b-instruct-2507 (Q4_K_M, Ollama) | Apache-2.0 | local LLM candidate (ADR-002) |
| phi4-mini:3.8b (Ollama) | MIT | local LLM candidate (ADR-002) |
| granite4:3b (Ollama) | Apache-2.0 | local LLM candidate (ADR-002) |

## Hosted free tiers (optional, off without keys; ADR-002, ADR-008)

| Service | Plan | Models | Data terms |
|---|---|---|---|
| Groq | free plan, no card | openai/gpt-oss-120b, qwen/qwen3.8-27b, openai/gpt-oss-20b (Apache-2.0 weights) | not retained by default; ZDR self-serve |
| Cloudflare Workers AI | Workers Free, 10,000 neurons/day | @cf/openai/gpt-oss-120b (Apache-2.0 weights) | no training; zero data retention for standard inference |

## Vendored files

| File | Source | License |
|---|---|---|
| infra/security/docker-default-seccomp.json | moby/profiles @ 8c7b0d245fcc96dcb12ded02e1c2a976933cda90 | Apache-2.0 |

## Built from source

| Project | Version | License | Used for |
|---|---|---|---|
| nsjail | 3.6 | Apache-2.0 | kernel sandbox (built in the kernels image) |

## Local tooling (not shipped)

| Tool | License | Used for |
|---|---|---|
| fnm | GPL-3.0 | Node version manager on the dev machine |
| uv | MIT OR Apache-2.0 | Python packaging |
| pnpm (via corepack) | MIT | JS packaging |
| Docker Engine | Apache-2.0 | containers |
| NVIDIA Container Toolkit | Apache-2.0 | optional local GPU (ADR-005); the NVIDIA driver itself is proprietary but free to use, and only used locally |
| OpenTofu 1.13.12 | MPL-2.0 | infra code (Akul runs apply; CI validates) |
| OCI Terraform provider (oracle/oci ~> 10.0) | MPL-2.0 | OCI resources |
| kubeconform 0.8.0 | Apache-2.0 | manifest validation in CI (checksum-pinned binary) |
| k3s v1.37.4+k3s1, cert-manager v1.22.0 | Apache-2.0 | production cluster (installed by cloud-init) |
| GitHub Actions (pinned by SHA): actions/checkout, actions/setup-node, actions/upload-artifact, astral-sh/setup-uv, docker/setup-buildx-action, docker/build-push-action | MIT / Apache-2.0 | CI |

## Notes on non-permissive or unusual licenses

- **MPL-2.0** (axe-core, @axe-core/playwright, lightningcss, certifi, pathspec, hypothesis, OpenTofu, dompurify dual-licensed): file-level copyleft; used unmodified.
- **LGPL-3.0-or-later** (@img/sharp-libvips-linux-x64, optional Next.js image dependency): dynamically linked, unmodified.
- **CC-BY-4.0** (caniuse-lite data), **CC0-1.0** (language-subtag-registry), **BlueOak-1.0.0**, **0BSD**, **Python-2.0**: all free.
- **OFL-1.1** (the two @fontsource-variable typefaces): fonts may be bundled and served with any software; not sold on their own.
- **GPL-3.0** (fnm): a local developer tool only, never distributed with SyncBud.

## Full lists (all transitive dependencies)

<details><summary>Python: 139 packages</summary>

| Package | Version | License |
|---|---|---|
| ag-ui-protocol | 1.0.0 | MIT |
| aiohappyeyeballs | 2.7.1 | Python Software Foundation License |
| aiohttp | 3.14.5 | Apache-2.0 AND MIT |
| aiosignal | 1.4.0 | Apache Software License |
| alembic | 1.20.1 | MIT |
| annotated-doc | 0.0.7 | MIT |
| annotated-types | 0.8.0 | MIT |
| anyio | 4.16.0 | MIT |
| argcomplete | 3.9.3 | Apache Software License |
| arq | 0.28.0 | MIT License |
| ast_serialize | 0.13.1 | MIT |
| asyncpg | 0.32.0 | Apache-2.0 |
| attrs | 26.1.0 | MIT |
| black | 26.12.0 | MIT |
| boto3 | 1.45.5 | Apache-2.0 |
| botocore | 1.45.5 | Apache-2.0 |
| cachetools | 7.3.6 | MIT |
| certifi | 2026.11.20 | Mozilla Public License 2.0 (MPL 2.0) |
| charset-normalizer | 3.5.3 | MIT |
| click | 8.5.1 | BSD-3-Clause |
| coverage | 7.18.0 | Apache-2.0 |
| datamodel-code-generator | 0.114.0 | MIT |
| distro | 1.9.0 | Apache Software License |
| fakeredis | 2.41.0 | BSD-3-Clause |
| fastapi | 0.168.3 | MIT |
| fastembed | 0.10.0 | Apache-2.0 |
| fastuuid | 0.14.0 | BSD License |
| filelock | 4.7.0 | MIT |
| flatbuffers | 26.12.11 | Apache 2.0 |
| frozenlist | 1.8.0 | Apache-2.0 |
| fsspec | 2026.9.0 | BSD-3-Clause |
| genson | 1.4.0 | MIT License |
| greenlet | 3.5.6 | MIT AND PSF-2.0 |
| h11 | 0.16.0 | MIT License |
| h2 | 4.4.1 | MIT |
| hf-xet | 1.8.2 | Apache-2.0 |
| hiredis | 3.5.0 | MIT License |
| hpack | 4.2.0 | MIT |
| httpcore | 1.0.9 | BSD-3-Clause |
| httpcore2 | 2.18.1 | BSD-3-Clause |
| httpx | 0.29.0 | BSD-3-Clause |
| httpx2 | 2.18.1 | BSD-3-Clause |
| huggingface_hub | 2.8.0 | Apache Software License |
| hyperframe | 6.2.0 | MIT |
| hypothesis | 6.177.1 | MPL-2.0 |
| idna | 3.22 | BSD-3-Clause |
| importlib_metadata | 8.9.0 | Apache-2.0 |
| inflect | 7.6.0 | MIT |
| iniconfig | 2.3.1 | MIT |
| isort | 8.0.1 | MIT |
| jaraco.functools | 4.6.0 | MIT |
| Jinja2 | 3.1.6 | BSD License |
| jiter | 0.21.0 | MIT |
| jmespath | 1.1.0 | MIT License |
| jsonpatch | 1.49 | BSD-3-Clause |
| jsonpointer | 3.12 | BSD-3-Clause |
| jsonschema | 4.26.0 | MIT |
| jsonschema-specifications | 2025.9.1 | MIT |
| langchain-core | 1.9.6 | MIT License |
| langchain-protocol | 0.0.22 | MIT License |
| langgraph | 1.3.5 | MIT |
| langgraph-checkpoint | 4.4.1 | MIT |
| langgraph-prebuilt | 1.2.0 | MIT |
| langgraph-sdk | 0.4.17 | MIT |
| langsmith | 0.18.0 | MIT |
| librt | 0.17.0 | MIT |
| litellm | 1.114.2 | MIT |
| loguru | 0.8.0 | MIT License |
| Mako | 1.4.3 | MIT |
| MarkupSafe | 3.0.4 | BSD-3-Clause |
| meteorjson | 3.13.0 | MPL-2.0 AND (Apache-2.0 OR MIT) |
| mmh3 | 5.3.2 | MIT License |
| more-itertools | 11.2.1 | MIT |
| mpmath | 1.3.0 | BSD License |
| multidict | 7.3.0 | Apache-2.0 |
| mypy | 2.5.0 | MIT |
| mypy_extensions | 1.2.0 | MIT |
| networkx | 3.7 | BSD-3-Clause |
| numpy | 2.5.5 | BSD-3-Clause AND 0BSD AND MIT AND Zlib AND CC0-1.0 |
| onnxruntime | 1.32.0 | MIT License |
| openai | 3.74.1 | Apache-2.0 |
| opentelemetry-api | 1.46.2 | Apache-2.0 |
| ormsgpack | 1.13.1 | Apache-2.0 OR MIT |
| packaging | 26.4 | Apache-2.0 OR BSD-2-Clause |
| pathspec | 1.1.1 | Mozilla Public License 2.0 (MPL 2.0) |
| pillow | 13.0.0 | MIT-CMU |
| platformdirs | 4.16.0 | MIT |
| pluggy | 1.7.0 | MIT License |
| prometheus_client | 0.27.0 | Apache-2.0 AND BSD-2-Clause |
| propcache | 0.5.4 | Apache-2.0 |
| protobuf | 7.37.1 | BSD-3-Clause |
| py-cpuinfo2 | 10.1.1 | MIT |
| py_rust_stemmers | 0.1.8 | MIT (license file) |
| pydantic | 2.14.4 | MIT |
| pydantic-settings | 2.16.4 | MIT |
| pydantic_core | 2.50.5 | MIT |
| Pygments | 2.21.0 | BSD-2-Clause |
| PyJWT | 2.15.1 | MIT |
| pypdf | 7.4.2 | BSD-3-Clause |
| pytest | 9.2.0 | MIT |
| pytest-asyncio | 1.5.0 | Apache-2.0 |
| pytest-benchmark | 5.3.1 | BSD-2-Clause |
| pytest-cov | 7.1.0 | MIT |
| python-dateutil | 4.0.0 | BSD-3-Clause |
| python-dotenv | 1.2.4 | BSD-3-Clause |
| pytokens | 0.4.1 | MIT License |
| PyYAML | 6.0.5 | MIT License |
| redis | 5.3.1 | MIT License |
| referencing | 0.37.0 | MIT |
| regex | 2026.12.19 | Apache-2.0 AND CNRI-Python |
| requests | 2.34.2 | Apache Software License |
| requests-toolbelt | 1.0.0 | Apache Software License |
| rpds-py | 2026.9.1 | MIT |
| ruff | 0.17.8 | MIT |
| s3transfer | 0.19.4 | Apache Software License |
| sniffio | 1.3.1 | MIT License / Apache Software License |
| sortedcontainers | 2.4.0 | Apache Software License |
| SQLAlchemy | 2.1.10 | MIT |
| sse-starlette | 4.0.1 | BSD-3-Clause |
| starlette | 1.11.2 | BSD-3-Clause |
| structlog | 26.1.0 | MIT OR Apache-2.0 |
| sympy | 1.14.0 | BSD License |
| tenacity | 9.2.1 | Apache-2.0 |
| tiktoken | 0.14.0 | MIT License |
| tokenizers | 0.23.3 | Apache Software License |
| tqdm | 4.70.2 | MPL-2.0 AND MIT |
| truststore | 0.10.5 | MIT |
| typeguard | 4.7.0 | MIT |
| typing-inspection | 0.4.5 | MIT |
| typing_extensions | 4.16.0 | PSF-2.0 |
| tzdata | 2026.6 | Apache-2.0 |
| urllib3 | 2.8.1 | MIT |
| uuid_utils | 1.3.0 | BSD-3-Clause |
| uvicorn | 0.58.0 | BSD-3-Clause |
| websockets | 17.4 | BSD-3-Clause |
| xxhash | 4.1.0 | BSD-2-Clause |
| yarl | 1.25.1 | Apache-2.0 |
| zipp | 4.1.2 | MIT |
| zstandard | 0.26.0 | BSD-3-Clause |

</details>

<details><summary>JavaScript: 466 packages</summary>

| Package | Version | License |
|---|---|---|
| @a2ui/markdown-it | 0.2.6 | Apache-2.0 |
| @a2ui/react | 0.17.1 | Apache-2.0 |
| @a2ui/web_core | 0.18.0 | Apache-2.0 |
| @ag-ui/core | 1.0.5 | MIT |
| @alloc/quick-lru | 5.3.0 | MIT |
| @axe-core/playwright | 4.14.1 | MPL-2.0 |
| @babel/code-frame | 7.29.20 | MIT |
| @babel/compat-data | 7.29.17 | MIT |
| @babel/core | 7.29.21 | MIT |
| @babel/generator | 7.29.21 | MIT |
| @babel/helper-compilation-targets | 7.29.17 | MIT |
| @babel/helper-globals | 7.29.17 | MIT |
| @babel/helper-module-imports | 7.29.17 | MIT |
| @babel/helper-module-transforms | 7.29.20 | MIT |
| @babel/helper-string-parser | 7.29.20 | MIT |
| @babel/helper-validator-identifier | 7.29.20 | MIT |
| @babel/helper-validator-option | 7.29.17 | MIT |
| @babel/helpers | 7.29.20 | MIT |
| @babel/parser | 7.29.21 | MIT |
| @babel/runtime | 7.29.20 | MIT |
| @babel/template | 7.29.17 | MIT |
| @babel/traverse | 7.29.20 | MIT |
| @babel/types | 7.29.20 | MIT |
| @bcoe/v8-coverage | 1.0.2 | MIT |
| @dnd-kit/accessibility | 3.1.1 | MIT |
| @dnd-kit/core | 6.3.1 | MIT |
| @dnd-kit/sortable | 10.0.0 | MIT |
| @dnd-kit/utilities | 3.2.2 | MIT |
| @eslint-community/eslint-utils | 4.10.1 | MIT |
| @eslint-community/eslint-utils | 4.9.1 | MIT |
| @eslint-community/regexpp | 4.12.4 | MIT |
| @eslint/config-array | 0.21.2 | Apache-2.0 |
| @eslint/config-helpers | 0.4.2 | Apache-2.0 |
| @eslint/core | 0.17.0 | Apache-2.0 |
| @eslint/eslintrc | 3.3.7 | MIT |
| @eslint/js | 9.39.5 | MIT |
| @eslint/object-schema | 2.1.7 | Apache-2.0 |
| @eslint/plugin-kit | 0.4.1 | Apache-2.0 |
| @exodus/bytes | 1.16.0 | MIT |
| @humanfs/core | 0.19.2 | Apache-2.0 |
| @humanfs/node | 0.16.8 | Apache-2.0 |
| @humanfs/types | 0.15.0 | Apache-2.0 |
| @humanwhocodes/module-importer | 1.0.1 | Apache-2.0 |
| @humanwhocodes/retry | 0.4.3 | Apache-2.0 |
| @img/colour | 1.1.0 | MIT |
| @img/sharp-libvips-linux-x64 | 1.3.5 | LGPL-3.0-or-later |
| @img/sharp-linux-x64 | 0.35.6 | Apache-2.0 |
| @isaacs/nonrecursive-glob-match | 1.1.9 | BlueOak-1.0.0 |
| @jridgewell/gen-mapping | 0.3.13 | MIT |
| @jridgewell/remapping | 2.3.5 | MIT |
| @jridgewell/resolve-uri | 3.1.3 | MIT |
| @jridgewell/sourcemap-codec | 1.6.0 | MIT |
| @jridgewell/trace-mapping | 0.3.31 | MIT |
| @lit-labs/ssr-dom-shim | 1.6.0 | BSD-3-Clause |
| @lit/context | 1.1.6 | BSD-3-Clause |
| @lit/reactive-element | 2.1.2 | BSD-3-Clause |
| @next/env | 16.5.3 | MIT |
| @next/eslint-plugin-next | 16.5.3 | MIT |
| @next/safe-image-optimization | 0.0.5 | MIT |
| @next/safe-image-optimization-linux-x64-gnu | 0.0.5 | MIT |
| @next/swc-linux-x64-gnu | 16.5.3 | MIT |
| @nodelib/fs.scandir | 2.1.5 | MIT |
| @nodelib/fs.stat | 2.0.5 | MIT |
| @nodelib/fs.walk | 1.2.8 | MIT |
| @nolyfill/is-core-module | 1.0.39 | MIT |
| @oxc-project/types | 0.163.0 | MIT |
| @playwright/test | 1.66.1 | Apache-2.0 |
| @preact/signals-core | 1.15.0 | MIT |
| @rolldown/binding-linux-x64-gnu | 1.5.1 | MIT |
| @rolldown/pluginutils | 1.1.2 | MIT |
| @rtsao/scc | 1.1.0 | MIT |
| @swc/helpers | 0.5.24 | Apache-2.0 |
| @tailwindcss/node | 4.3.5 | MIT |
| @tailwindcss/oxide | 4.3.5 | MIT |
| @tailwindcss/oxide-linux-x64-gnu | 4.3.5 | MIT |
| @tailwindcss/oxide-wasm32-wasi | 4.3.5 | MIT |
| @tailwindcss/postcss | 4.3.5 | MIT |
| @testing-library/dom | 10.4.2 | MIT |
| @testing-library/react | 16.3.3 | MIT |
| @types/aria-query | 5.0.4 | MIT |
| @types/chai | 5.2.3 | MIT |
| @types/deep-eql | 4.0.2 | MIT |
| @types/estree | 1.0.11 | MIT |
| @types/json-schema | 7.0.15 | MIT |
| @types/json5 | 0.0.29 | MIT |
| @types/node | 24.19.5 | MIT |
| @types/react | 19.3.4 | MIT |
| @types/react-dom | 19.3.0 | MIT |
| @types/trusted-types | 2.0.7 | MIT |
| @typescript-eslint/eslint-plugin | 8.76.0 | MIT |
| @typescript-eslint/parser | 8.76.0 | MIT |
| @typescript-eslint/project-service | 8.76.0 | MIT |
| @typescript-eslint/scope-manager | 8.76.0 | MIT |
| @typescript-eslint/tsconfig-utils | 8.76.0 | MIT |
| @typescript-eslint/type-utils | 8.76.0 | MIT |
| @typescript-eslint/types | 8.76.0 | MIT |
| @typescript-eslint/typescript-estree | 8.76.0 | MIT |
| @typescript-eslint/utils | 8.76.0 | MIT |
| @typescript-eslint/visitor-keys | 8.76.0 | MIT |
| @unrs/resolver-binding-linux-x64-gnu | 1.13.0 | MIT |
| @vitejs/plugin-react | 6.3.1 | MIT |
| @vitest/coverage-v8 | 5.1.2 | MIT |
| @vitest/istanbul-lib-coverage | 2.2.0 | MIT |
| @vitest/istanbul-lib-report | 2.2.0 | MIT |
| @vitest/mocker | 5.1.2 | MIT |
| @vitest/spy | 5.1.2 | MIT |
| acorn | 8.19.2 | MIT |
| acorn-jsx | 5.3.2 | MIT |
| ajv | 6.15.0 | MIT |
| ansi-regex | 5.0.1 | MIT |
| ansi-styles | 4.3.0 | MIT |
| ansi-styles | 5.2.0 | MIT |
| argparse | 2.0.1 | Python-2.0 |
| aria-query | 5.3.0 | Apache-2.0 |
| aria-query | 5.3.2 | Apache-2.0 |
| array-buffer-byte-length | 1.0.2 | MIT |
| array-includes | 3.2.1 | MIT |
| array.prototype.findlast | 1.2.5 | MIT |
| array.prototype.findlastindex | 1.2.6 | MIT |
| array.prototype.flat | 1.3.3 | MIT |
| array.prototype.flatmap | 1.3.3 | MIT |
| array.prototype.tosorted | 1.1.4 | MIT |
| arraybuffer.prototype.slice | 1.0.4 | MIT |
| assertion-error | 2.0.1 | MIT |
| ast-types-flow | 0.0.8 | MIT |
| ast-v8-to-istanbul | 1.1.1 | MIT |
| async-function | 1.0.0 | MIT |
| available-typed-arrays | 1.0.7 | MIT |
| axe-core | 4.14.1 | MPL-2.0 |
| axobject-query | 4.1.0 | Apache-2.0 |
| balanced-match | 1.0.2 | MIT |
| balanced-match | 4.0.4 | MIT |
| baseline-browser-mapping | 2.11.45 | Apache-2.0 |
| bcp-47 | 3.0.1 | MIT |
| bcp-47-match | 3.0.0 | MIT |
| brace-expansion | 1.1.22 | MIT |
| brace-expansion | 5.1.6 | MIT |
| braces | 3.0.3 | MIT |
| browserslist | 4.29.6 | MIT |
| call-bind | 1.0.9 | MIT |
| call-bind-apply-helpers | 1.0.2 | MIT |
| call-bound | 1.0.4 | MIT |
| callsites | 3.1.0 | MIT |
| caniuse-lite | 1.0.30001835 | CC-BY-4.0 |
| chai | 6.3.0 | MIT |
| chalk | 4.1.2 | MIT |
| character-entities | 2.0.2 | MIT |
| client-only | 0.0.1 | MIT |
| clsx | 2.1.1 | MIT |
| color-convert | 2.0.1 | MIT |
| color-name | 1.1.4 | MIT |
| commander | 15.1.0 | MIT |
| concat-map | 0.0.1 | MIT |
| convert-source-map | 2.0.0 | MIT |
| cross-spawn | 7.1.2 | MIT |
| csstype | 3.2.4 | MIT |
| damerau-levenshtein | 1.0.8 | BSD-2-Clause |
| data-urls | 8.0.0 | MIT |
| data-view-buffer | 1.0.2 | MIT |
| data-view-byte-length | 1.0.2 | MIT |
| data-view-byte-offset | 1.0.1 | MIT |
| debug | 3.2.7 | MIT |
| debug | 4.4.3 | MIT |
| decimal.js | 10.6.0 | MIT |
| deep-is | 0.1.4 | MIT |
| define-data-property | 1.1.4 | MIT |
| define-properties | 1.2.1 | MIT |
| dequal | 2.0.3 | MIT |
| detect-libc | 2.1.2 | Apache-2.0 |
| doctrine | 2.1.0 | Apache-2.0 |
| dom-accessibility-api | 0.5.16 | MIT |
| dompurify | 3.5.1 | (MPL-2.0 OR Apache-2.0) |
| dunder-proto | 1.0.1 | MIT |
| electron-to-chromium | 1.5.513 | ISC |
| emoji-regex | 9.2.2 | MIT |
| enhanced-resolve | 5.27.3 | MIT |
| entities | 4.5.0 | BSD-2-Clause |
| entities | 9.0.0 | BSD-2-Clause |
| es-abstract | 1.24.2 | MIT |
| es-abstract-get | 1.0.0 | MIT |
| es-define-property | 1.0.1 | MIT |
| es-errors | 1.3.0 | MIT |
| es-iterator-helpers | 1.4.0 | MIT |
| es-module-lexer | 2.3.2 | MIT |
| es-object-atoms | 1.1.2 | MIT |
| es-set-tostringtag | 2.1.0 | MIT |
| es-shim-unscopables | 1.1.0 | MIT |
| es-to-primitive | 1.3.4 | MIT |
| escalade | 3.2.0 | MIT |
| escape-string-regexp | 4.0.0 | MIT |
| eslint | 9.39.5 | MIT |
| eslint-config-next | 16.5.3 | MIT |
| eslint-import-resolver-node | 0.3.10 | MIT |
| eslint-import-resolver-typescript | 3.10.1 | ISC |
| eslint-module-utils | 2.14.0 | MIT |
| eslint-plugin-import | 2.32.0 | MIT |
| eslint-plugin-jsx-a11y | 6.10.2 | MIT |
| eslint-plugin-react | 7.37.5 | MIT |
| eslint-plugin-react-hooks | 7.1.1 | MIT |
| eslint-scope | 8.4.0 | BSD-2-Clause |
| eslint-visitor-keys | 3.4.3 | Apache-2.0 |
| eslint-visitor-keys | 4.2.1 | Apache-2.0 |
| eslint-visitor-keys | 5.0.1 | Apache-2.0 |
| espree | 10.4.0 | BSD-2-Clause |
| esquery | 1.7.0 | BSD-3-Clause |
| esrecurse | 4.3.0 | BSD-2-Clause |
| estraverse | 5.3.0 | BSD-2-Clause |
| estree-walker | 3.0.3 | MIT |
| esutils | 2.0.3 | BSD-2-Clause |
| expect-type | 1.4.0 | Apache-2.0 |
| fast-check | 5.0.1 | MIT |
| fast-deep-equal | 3.1.3 | MIT |
| fast-glob | 3.3.1 | MIT |
| fast-json-stable-stringify | 2.1.0 | MIT |
| fast-levenshtein | 2.0.6 | MIT |
| fastq | 1.20.5 | ISC |
| fdir | 6.5.0 | MIT |
| file-entry-cache | 8.0.0 | MIT |
| fill-range | 7.1.1 | MIT |
| find-up | 5.0.0 | MIT |
| flat-cache | 4.0.1 | MIT |
| flatted | 3.6.1 | ISC |
| for-each | 0.3.5 | MIT |
| framer-motion | 15.0.3 | MIT |
| function-bind | 1.1.2 | MIT |
| function.prototype.name | 1.2.0 | MIT |
| functions-have-names | 1.2.3 | MIT |
| generator-function | 2.0.1 | MIT |
| gensync | 1.0.0-beta.2 | MIT |
| get-intrinsic | 1.3.0 | MIT |
| get-proto | 1.0.1 | MIT |
| get-symbol-description | 1.1.0 | MIT |
| get-tsconfig | 4.14.8 | MIT |
| glob-parent | 5.1.2 | ISC |
| glob-parent | 6.0.2 | ISC |
| globals | 14.0.0 | MIT |
| globals | 16.4.0 | MIT |
| globalthis | 1.0.4 | MIT |
| gopd | 1.2.0 | MIT |
| graceful-fs | 4.2.12 | BlueOak-1.0.0 |
| has-bigints | 1.1.0 | MIT |
| has-flag | 4.0.0 | MIT |
| has-property-descriptors | 1.0.2 | MIT |
| has-proto | 1.2.0 | MIT |
| has-symbols | 1.1.0 | MIT |
| has-tostringtag | 1.0.2 | MIT |
| hasown | 2.0.4 | MIT |
| hermes-estree | 0.25.1 | MIT |
| hermes-parser | 0.25.1 | MIT |
| html-encoding-sniffer | 7.0.0 | MIT |
| ignore | 5.3.2 | MIT |
| ignore | 7.0.18 | MIT |
| import-fresh | 3.3.1 | MIT |
| imurmurhash | 0.1.4 | MIT |
| internal-slot | 1.1.0 | MIT |
| is-alphabetical | 2.0.1 | MIT |
| is-alphanumerical | 2.0.1 | MIT |
| is-array-buffer | 3.0.5 | MIT |
| is-async-function | 2.1.1 | MIT |
| is-bigint | 1.1.0 | MIT |
| is-boolean-object | 1.2.2 | MIT |
| is-bun-module | 2.0.0 | MIT |
| is-callable | 1.2.7 | MIT |
| is-core-module | 2.19.0 | MIT |
| is-data-view | 1.0.3 | MIT |
| is-date-object | 1.1.0 | MIT |
| is-decimal | 2.0.1 | MIT |
| is-document.all | 1.0.0 | MIT |
| is-extglob | 2.1.1 | MIT |
| is-finalizationregistry | 1.1.1 | MIT |
| is-generator-function | 1.1.2 | MIT |
| is-glob | 4.0.3 | MIT |
| is-map | 2.0.3 | MIT |
| is-negative-zero | 2.0.3 | MIT |
| is-number | 7.0.0 | MIT |
| is-number-object | 1.1.1 | MIT |
| is-potential-custom-element-name | 1.0.1 | MIT |
| is-regex | 1.2.1 | MIT |
| is-set | 2.0.3 | MIT |
| is-shared-array-buffer | 1.0.4 | MIT |
| is-string | 1.1.1 | MIT |
| is-symbol | 1.1.1 | MIT |
| is-typed-array | 1.1.15 | MIT |
| is-weakmap | 2.0.2 | MIT |
| is-weakref | 1.1.1 | MIT |
| is-weakset | 2.0.4 | MIT |
| isarray | 2.0.5 | MIT |
| isexe | 2.0.0 | ISC |
| iterator.prototype | 1.1.5 | MIT |
| jiti | 2.7.0 | MIT |
| js-tokens | 10.0.3 | MIT |
| js-tokens | 4.0.0 | MIT |
| js-yaml | 4.3.3 | MIT |
| jsdom | 31.3.0 | MIT |
| jsesc | 3.1.0 | MIT |
| json-buffer | 3.0.1 | MIT |
| json-schema-to-zod | 2.8.1 | ISC |
| json-schema-traverse | 0.4.1 | MIT |
| json-stable-stringify-without-jsonify | 1.0.1 | MIT |
| json5 | 1.0.2 | MIT |
| json5 | 2.2.3 | MIT |
| jsx-ast-utils | 3.3.5 | MIT |
| katex | 0.19.1 | MIT |
| keyv | 4.5.4 | MIT |
| language-subtag-registry | 0.3.23 | CC0-1.0 |
| language-tags | 1.0.9 | MIT |
| levn | 0.4.1 | MIT |
| lightningcss | 1.33.0 | MPL-2.0 |
| lightningcss-linux-x64-gnu | 1.33.0 | MPL-2.0 |
| linkify-it | 5.0.4 | MIT |
| lit | 3.3.3 | BSD-3-Clause |
| lit-element | 4.2.2 | BSD-3-Clause |
| lit-html | 3.3.3 | BSD-3-Clause |
| locate-path | 6.0.0 | MIT |
| lodash.merge | 4.6.2 | MIT |
| loose-envify | 1.4.0 | MIT |
| lru-cache | 11.6.3 | BlueOak-1.0.0 |
| lru-cache | 5.1.1 | ISC |
| lz-string | 1.5.0 | MIT |
| magic-string | 1.5.1 | MIT |
| magicast | 0.5.5 | MIT |
| markdown-it | 14.3.4 | MIT |
| math-intrinsics | 1.1.0 | MIT |
| mdurl | 2.1.0 | MIT |
| merge2 | 1.4.1 | MIT |
| micromatch | 4.0.8 | MIT |
| minimatch | 11.0.19 | BlueOak-1.0.0 |
| minimatch | 3.1.5 | ISC |
| minimist | 1.2.8 | MIT |
| motion-dom | 15.0.3 | MIT |
| motion-utils | 15.0.0 | MIT |
| ms | 2.1.3 | MIT |
| nanoid | 3.3.20 | MIT |
| napi-postinstall | 0.3.8 | MIT |
| natural-compare | 1.4.0 | MIT |
| next | 16.5.3 | MIT |
| node-exports-info | 1.6.2 | MIT |
| node-releases | 2.0.70 | MIT |
| object-assign | 4.1.1 | MIT |
| object-inspect | 1.14.0 | MIT |
| object-keys | 1.1.1 | MIT |
| object.assign | 4.1.7 | MIT |
| object.entries | 1.1.9 | MIT |
| object.fromentries | 2.0.8 | MIT |
| object.groupby | 1.0.3 | MIT |
| object.values | 1.2.1 | MIT |
| obug | 3.0.0 | MIT |
| optionator | 0.9.4 | MIT |
| own-keys | 1.0.2 | MIT |
| p-limit | 3.1.0 | MIT |
| p-locate | 5.0.0 | MIT |
| parent-module | 1.0.1 | MIT |
| parse5 | 8.1.1 | MIT |
| parse5-parser-stream | 8.1.1 | MIT |
| path-exists | 4.0.0 | MIT |
| path-key | 3.1.1 | MIT |
| path-parse | 1.0.7 | MIT |
| picocolors | 1.1.1 | ISC |
| picomatch | 2.3.2 | MIT |
| picomatch | 4.0.7 | MIT |
| playwright | 1.66.1 | Apache-2.0 |
| playwright-core | 1.66.1 | Apache-2.0 |
| possible-typed-array-names | 1.1.0 | MIT |
| postcss | 8.5.23 | MIT |
| postcss | 8.5.35 | MIT |
| prelude-ls | 1.2.1 | MIT |
| prettier | 3.10.3 | MIT |
| pretty-format | 27.5.1 | MIT |
| prop-types | 15.8.1 | MIT |
| punycode | 2.3.1 | MIT |
| punycode.js | 2.3.1 | MIT |
| pure-rand | 8.4.2 | MIT |
| queue-microtask | 1.2.3 | MIT |
| react | 19.3.1 | MIT |
| react-dom | 19.3.1 | MIT |
| react-is | 16.13.1 | MIT |
| react-is | 17.0.2 | MIT |
| reflect.getprototypeof | 1.0.10 | MIT |
| regexp.prototype.flags | 1.5.4 | MIT |
| resolve | 2.0.0-next.7 | MIT |
| resolve-from | 4.0.0 | MIT |
| resolve-pkg-maps | 1.0.0 | MIT |
| reusify | 1.1.0 | MIT |
| rolldown | 1.5.1 | MIT |
| run-parallel | 1.2.0 | MIT |
| safe-array-concat | 1.1.4 | MIT |
| safe-push-apply | 1.0.0 | MIT |
| safe-regex-test | 1.1.0 | MIT |
| saxes | 6.0.0 | ISC |
| scheduler | 0.28.0 | MIT |
| semver | 6.3.2 | ISC |
| semver | 7.8.6 | ISC |
| set-function-length | 1.2.2 | MIT |
| set-function-name | 2.0.2 | MIT |
| set-proto | 1.0.0 | MIT |
| sharp | 0.35.6 | Apache-2.0 |
| shebang-command | 2.0.0 | MIT |
| shebang-regex | 3.0.0 | MIT |
| side-channel | 1.1.1 | MIT |
| side-channel-list | 1.0.1 | MIT |
| side-channel-map | 1.0.1 | MIT |
| side-channel-weakmap | 1.0.2 | MIT |
| source-map-js | 1.3.0 | BSD-3-Clause |
| stable-hash | 0.0.5 | MIT |
| std-env | 4.3.0 | MIT |
| stop-iteration-iterator | 1.1.0 | MIT |
| string.prototype.includes | 2.0.1 | MIT |
| string.prototype.matchall | 4.1.0 | MIT |
| string.prototype.repeat | 1.0.0 | MIT |
| string.prototype.trim | 1.2.11 | MIT |
| string.prototype.trimend | 1.0.10 | MIT |
| string.prototype.trimstart | 1.0.8 | MIT |
| strip-bom | 3.0.0 | MIT |
| strip-json-comments | 3.1.1 | MIT |
| styled-jsx | 5.1.6 | MIT |
| supports-color | 7.2.0 | MIT |
| supports-preserve-symlinks-flag | 1.0.0 | MIT |
| tailwindcss | 4.3.5 | MIT |
| tapable | 2.3.6 | MIT |
| tinybench | 6.2.5 | MIT |
| tinyexec | 1.6.0 | MIT |
| tinyglobby | 0.2.17 | MIT |
| tinyrainbow | 3.2.1 | MIT |
| tldts | 7.6.9 | MIT |
| tldts-core | 7.6.9 | MIT |
| to-regex-range | 5.0.1 | MIT |
| tough-cookie | 6.1.1 | BSD-3-Clause |
| tr46 | 7.0.0 | MIT |
| ts-api-utils | 2.5.0 | MIT |
| tsconfig-paths | 3.15.0 | MIT |
| tslib | 2.9.1 | 0BSD |
| type-check | 0.4.0 | MIT |
| typed-array-buffer | 1.0.3 | MIT |
| typed-array-byte-length | 1.0.3 | MIT |
| typed-array-byte-offset | 1.0.5 | MIT |
| typed-array-length | 1.0.8 | MIT |
| typescript | 6.0.3 | Apache-2.0 |
| typescript-eslint | 8.76.0 | MIT |
| uc.micro | 2.1.0 | MIT |
| unbox-primitive | 1.1.0 | MIT |
| undici | 8.14.1 | MIT |
| undici-types | 7.24.6 | MIT |
| unrs-resolver | 1.13.0 | MIT |
| update-browserslist-db | 1.4.0 | MIT |
| uri-js | 4.4.1 | BSD-2-Clause |
| validate-color | 2.2.4 | MIT |
| vite | 8.4.4 | MIT |
| vitest | 5.1.2 | MIT |
| w3c-xmlserializer | 6.0.0 | MIT |
| webidl-conversions | 8.0.1 | BSD-2-Clause |
| whatwg-mimetype | 5.0.0 | MIT |
| whatwg-url | 17.3.2 | MIT |
| which | 2.0.2 | ISC |
| which-boxed-primitive | 1.1.1 | MIT |
| which-builtin-type | 1.2.1 | MIT |
| which-collection | 1.0.2 | MIT |
| which-typed-array | 1.1.24 | MIT |
| why-is-node-running | 3.2.1 | MIT |
| word-wrap | 1.2.5 | MIT |
| xml-name-validator | 5.0.0 | Apache-2.0 |
| xmlchars | 2.2.0 | MIT |
| yallist | 3.1.1 | ISC |
| yocto-queue | 0.1.0 | MIT |
| zod | 3.25.76 | MIT |
| zod-to-json-schema | 3.25.2 | ISC |
| zod-validation-error | 4.0.2 | MIT |

</details>
