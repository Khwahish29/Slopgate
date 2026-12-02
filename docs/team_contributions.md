# Team Contribution Notes

## Khwahish Patel
- Implemented the claim extraction module for prose-based vulnerability reports.
- Structured report statements into claim objects with identifiers, types, spans, and roles.
- Added evidence-oriented output support so extracted claims can be tracked alongside repository checks.
- Helped align the core triage workflow with the stakeholder requirement that claims must be grounded before any verdict is accepted.

## Scope for this repository
This repository is intentionally scoped to the claim extraction and evidence representation contribution for the current milestone.

## Khwahish Patel: final milestone (Section 7)
- Prose claim extractor: `slopgate/agent_layer/prose_extract.py`
- B1 baseline, registered as `b1`: `slopgate/agent_layer/baselines/b1_rules.py`
- Skeptic pass: `slopgate/agent_layer/skeptic.py`
- Tests: `tests/test_prose_extract.py`, `tests/test_b1_skeptic.py`
- Report: Section 1 (`docs/section1_introduction.md`)
- Robustness evaluation (D3 suppression, D4 injection, sanitizer): `slopgate/evaluation/robustness.py`
- Skeptic wiring: rule checks at the agent's ref, re-adjudication, cached and capped skeptic model,
  objections and skeptic model cost in the agent trace (`skeptic.py`, skeptic call site in `agent.py`)
- Extractor fixes (`prose_extract.py`): generic bullet fields, docs paths, whole-word symbol/path
  association, test/fuzz paths lose ties
- Sanitizer improvements for injection and suppression (`extract.sanitize`): Unicode normalisation,
  hidden characters, pattern families, signal `kind`
- Repro-claim extractor for the sandbox: `slopgate/agent_layer/repro_extract.py`
- Calibration and HALLUCINATED threshold: `slopgate/evaluation/calibrate.py`
- Demo driver: `slopgate/demo.py`
- Tests: `tests/test_sanitize.py`, `tests/test_repro_extract.py`, `tests/test_skeptic_wiring.py`,
  `tests/test_robustness_calibrate_demo.py`, additions to `tests/test_prose_extract.py`
- Commits / PRs: _fill in after merge_

## Meet Patel: final milestone (Section 7)
- D1 generator and fixture repositories: `slopgate/datasets/d1.py`, `slopgate/datasets/fixtures.py`,
  `corpus/fixtures/{tinyjson,pktbuf,minicfg,tinyhttp}/`; dataset card `docs/d1_dataset.md`;
  sanity check `slopgate/datasets/d1_sanity.py`
- Citation verifier and verdict stage: `slopgate/agent_layer/citation_verifier.py`, the
  `verify_and_adjudicate` hook the agent's `finalize()` already calls (no change to `agent.py`)
- Tree-sitter grounding upgrade: `slopgate/agent_layer/ts_ground.py`, parser switch in `ground.py`
  (`SLOPGATE_PARSER=regex` default | `treesitter` | `auto`), optional pins in `requirements.txt`
- Tests: `tests/test_d1.py`, `tests/test_citation_verifier.py`, `tests/test_ts_ground.py`
- Report: Section 3 first half (`docs/section3_datasets.md`)
- D2: my share of the curl reports, _after the split is agreed_
- Commits / PRs: _fill in after merge_

## Kaushha Trivedi: final milestone
- B2 single-call baseline: file context windows around cited lines, bare-filename resolution, URL-like paths ignored, model failures recorded and abstained (`slopgate/agent_layer/baselines/b2_single.py`)
- B3 fixed pipeline: prose rule extractor shared with B1, links no longer treated as repository files, model errors and retries reported in the result (`slopgate/agent_layer/baselines/b3_fixed.py`)
- Rate-limit handling in `slopgate/agent_layer/llm.py`: 429/5xx retries with exponential backoff, `Retry-After` and "try again in Ns" hints, jitter, a 60 s cap, `RateLimitError` that the agent's throttle already recognises, `SLOPGATE_MAX_RETRIES` (default 5); `looks_like_url` rejects web addresses as file claims
- Trace viewer and figures: `slopgate/evaluation/trace_view.py`, `slopgate/evaluation/figures.py` (`docs/trace_and_figures.md`)
- Sandbox: `sandbox/Dockerfile`, `sandbox/runner.py`, `sandbox/launcher.py` (`docs/sandbox.md`), with a worked job `sandbox/examples/pktbuf_ping_overread.json`
- Sandbox fixes from the first end-to-end Docker run: the `/work` scratch tmpfs is mounted as the sandbox user (it was root-owned, so the runner could not write), only the crash stack is read from ASan output (the "allocated by" stack was being counted as crash frames), `RLIMIT_NPROC` applies on Linux only (on macOS it stopped the compiler), longer step timeout for ASan tests on macOS
- Tests: `tests/test_llm_backoff.py`, `tests/test_b2_context.py`, `tests/test_b3_fixes.py`, `tests/test_trace_view.py`, `tests/test_figures.py`, `tests/test_sandbox.py`; the B3 tests pass in both CI parser jobs (regex and tree-sitter)
- Measured (offline `b3_rules`, regex parser), false dismissals of real reports before -> after: D1 21 -> 17, D3 10 -> 9, D4 6 -> 4. The remaining D1 ones are all the `tinyhttp` fixture and come from the regex parser: with `SLOPGATE_PARSER=treesitter` D1 B1/B3 have 0 and D4 has 0/0 (D3 B1 4, B3 3). D1 `b3_rules` accuracy 0.89 (regex parser).
- Measured (sandbox, Docker Desktop on macOS): the pktbuf `on_ping` over-read job gives `REPRODUCED`, AddressSanitizer `heap-buffer-overflow`, frames `buf_append` <- `on_ping` <- `dispatch_packet` <- `main`.
- Not measured: any live-model B2/B3 run; the sandbox on a Linux Docker host. Not done (owned by the agent integration): the agent does not call the sandbox yet, so no verdict comes from a real PoC run.
- Commits: 695e726 (B3 baseline), 6ce2c13 (429 backoff), 01ee0f2 (B2), 0d59a50 (B3), 8a12dec (trace viewer), 6838ca2 (figures), c576a55 and 04dc6f3 (sandbox and docs), b2a97d9, 6f8ae2e, 66cdfed, 28ecffd, acc43cd (test and sandbox fixes)

## Prakruti Dangi: final milestone
- Agent loop: LLM planner picks one tool call per step (10-call budget, LLM-call and cost caps), code-owned evidence ledger, forced symbol-path association checks, cited rationale re-checked in `finalize()`, untrusted report text sanitized, rate-limit backoff and per-report JSON traces (`slopgate/agent_layer/agent.py`, `slopgate/agent_layer/prompts/agent_planner.txt`, `slopgate/agent_layer/prompts/agent_verdict.txt`)
- Version safety: claimed tags resolved by code before planning; evidence from an unresolved version is INCONCLUSIVE and cannot lead to HALLUCINATED; fixed a tag claim that stayed "open" forever and a wasted verdict call (`slopgate/agent_layer/agent.py`)
- Sandbox integration for REPRODUCIBLE: adapter to `sandbox.launcher.run_poc` and `repro_extract.extract_repro`, launcher statuses mapped to evidence (REPRODUCED -> GROUND, NOT_REPRODUCED never accuses), off by default via `SLOPGATE_SANDBOX=1` (`slopgate/agent_layer/sandbox.py`, `slopgate/agent_layer/prompts/agent_verdict_repro.txt`)
- Evaluation tooling: error analysis with confusion matrices, false dismissals first and agent-vs-baseline disagreements (`slopgate/evaluation/error_analysis.py`); resumable `run_all.sh` with `--dry-run` and `--analyze`
- Interfaces and coordination: agent-side status mapping and safety assumptions for the sandbox, with Kaushha (launcher, `docs/sandbox.md`) and Khwahish (extractor)
- Tests: `tests/test_agent.py`, `tests/test_agent_version_safety.py`, `tests/test_sandbox_integration.py`, `tests/test_error_analysis.py` (40 new tests; 367 tests after the merge, all tests from this work pass)
- Measured (offline): D0 `b1` and `b3_rules` 19/19 with 0 false dismissals, unchanged after every change. Not measured: any live-model agent run, and REPRODUCIBLE end to end (the citation verifier still downgrades it, and `repro_extract.py` is not on main yet).
- Commits / PRs: [5154f62](https://github.com/Khwahish29/Slopgate/commit/5154f62), PR [#10](https://github.com/Khwahish29/Slopgate/pull/10) ([921ce25](https://github.com/Khwahish29/Slopgate/commit/921ce25), [d7b9cba](https://github.com/Khwahish29/Slopgate/commit/d7b9cba))
