# ADR-003: Use the ms-marco-MiniLM-L-6-v2 cross-encoder as the reranker, in the worker pods only

- Status: Accepted
- Date: 2026-12-20
- Decided by: Akul

## Context

The SRS named `BAAI/bge-reranker-base` as the retrieval reranker (3.1, 12.2). fastembed lists that model at about 1.04 GB as ONNX. Section 13.4 gives each worker pod 0.6 GB and each API pod 0.4 GB, out of a 9.85 GB total on a 12 GB VM, so the model cannot be loaded in either pod without breaking the budget.

## Decision

- Use the `ms-marco-MiniLM-L-6-v2` cross-encoder (upstream `cross-encoder/ms-marco-MiniLM-L6-v2`, Apache-2.0) through fastembed's `TextCrossEncoder`, using the ONNX build `Xenova/ms-marco-MiniLM-L-6-v2` (fastembed lists it at about 0.08 GB, Apache-2.0).
- Load it only in the worker pods. Retrieval that needs reranking (grounding during compilation, schema extraction, hypothesis generation) already runs as ARQ jobs. The API pods never load it.
- Keep the 13.4 memory limits unchanged. The workers' note in 13.4 now mentions the reranker.
- Pin the fastembed version and the model name in `docs/VERSIONS.md` when retrieval is built in M1.

## Alternatives considered

| Option | Size (fastembed) | Why not |
| --- | --- | --- |
| `BAAI/bge-reranker-base` | 1.04 GB | Does not fit a 0.6 GB worker. |
| `BAAI/bge-reranker-v2-m3-int8` | 0.57 GB | Fills the whole worker limit; multilingual capacity is not needed (v1 is English only). |
| `Xenova/ms-marco-MiniLM-L-12-v2` | 0.12 GB | A possible upgrade if M1 recall numbers call for it; twice the CPU per pair. |
| `jinaai/jina-reranker-v1-tiny-en` | 0.13 GB | Comparable; MiniLM-L-6 is smaller and more widely benchmarked. |
| No reranker | 0 | Hybrid search with RRF alone may be enough. M1 measures this. |

## Consequences

- If a request-path feature later needs reranked retrieval inside the API, it must either enqueue a worker job or come with a new ADR and a memory review.
- MS MARCO training data is web search passages. M1 checks reranker benefit on the golden aims (recall of human-approved essential concepts with and without reranking) and records the result. If the reranker adds nothing, it can be switched off by configuration.
