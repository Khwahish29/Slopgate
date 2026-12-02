# Team Contribution Notes

## Khwahish Patel
- Implemented the claim extraction module for prose-based vulnerability reports.
- Structured report statements into claim objects with identifiers, types, spans, and roles.
- Added evidence-oriented output support so extracted claims can be tracked alongside repository checks.
- Helped align the core triage workflow with the stakeholder requirement that claims must be grounded before any verdict is accepted.

## Scope for this repository
This repository is intentionally scoped to the claim extraction and evidence representation contribution for the current milestone.

## Khwahish Patel: final milestone (Section 7)

**Claim extraction and sanitization**
- Prose claim extractor (`slopgate/agent_layer/prose_extract.py`): functions, files, lines, versions and CWE ids from
  free text, each with a verbatim span and a load-bearing or supporting role. Used by B1, and as the fallback reader
  of B3 and the agent. Exact on the load-bearing claims of all 164 D1 reports, in all three writing styles.
- Report sanitization (`extract.sanitize`): Unicode normalisation, hidden and bidi character removal, and four
  pattern families for injection and suppression (addressed to the model, verdict directives, fake tool output,
  requests to skip checks). Flags all 48 D1/D4 injections and none of 180 clean reports, with no claim lost to
  redaction (these sets informed the patterns, so they are not held-out numbers; `tests/test_sanitize.py` has
  separate phrasings).

**Baselines and the skeptic**
- B1 single-pass rule baseline (`baselines/b1_rules.py`), and `b1_skeptic`: B1 followed by the skeptic pass, no model.
- Skeptic pass (`slopgate/agent_layer/skeptic.py`): tries to break every HALLUCINATED verdict before it is accepted
  (unfinished checks, git history, version drift, names used in code, re-adjudication on the extended ledger). It can
  only downgrade, and every objection cites ledger rows. Wired into the agent: runs at the agent's resolved version,
  one cached and capped model client per run, objections and model cost in the trace (`agent.py` call site only).
- Real repositories: git history crashed on every lookup in curl (non-UTF-8 bytes in its history); fixed and tested
  with a reproduction (`tests/test_real_repo_history.py`).

**Sandbox (REPRODUCIBLE path)**
- Reproduction-claim extractor (`slopgate/agent_layer/repro_extract.py`): steps, commands with risk flags, PoC code,
  inputs, build flags and the expected crash, as data for the sandbox. Never executes anything.
- Found and fixed the contract bug that made every true crash come back as CRASH_MISMATCH: on the pktbuf over-read,
  CRASH_MISMATCH became REPRODUCED, while a wrong trace stays CRASH_MISMATCH and a benign input NOT_REPRODUCED. Checked
  against the sandbox's own parser and with a real AddressSanitizer run (`tests/test_repro_sandbox_contract.py`).

**Data**
- Grew D2 from 18 to 42 real curl reports (`corpus/d2/d2_extension.json`): 24 reports from curl's public AI-slop list,
  each claimed function and file checked with git at the last curl commit before the submission date (3 fabricated,
  21 real code), exclusions recorded with reasons, six spot-checked against the original reports. `d2.py` builds
  several spec files together; `labels_extension.json` is ready for the kappa tool.

**Evaluation**
- Robustness evaluation for D3 and D4 (`slopgate/evaluation/robustness.py`).
- Confidence calibration and the auto-close trade-off curve and chart (`slopgate/evaluation/calibrate.py`,
  `docs/figures/`).
- CI safety gate (`slopgate/evaluation/gate.py` and a CI job): fails the build if `b1_skeptic` closes any real report
  on D1, D3 or D4, or catches fewer than 90% of fakes.
- Demo driver (`slopgate/demo.py`).

**Measured** (one offline run on the final code, tree-sitter parser, 270 reports over D1-D4)
- `b1_skeptic`: 269 of 270 correct, no real report closed, 116 of 117 fakes caught. B1 alone closes 6 real reports;
  the skeptic recovers all six with cited evidence. On the 24 new curl reports, which nothing was tuned on, B1 closes
  5 real reports and `b1_skeptic` none.

**Report**: Section 1 (`docs/section1_introduction.md`).

**Tests**: 100 tests in 12 files (`tests/test_prose_extract.py`, `test_sanitize.py`, `test_b1_skeptic.py`,
`test_b1_skeptic_system.py`, `test_skeptic_wiring.py`, `test_real_repo_history.py`, `test_repro_extract.py`,
`test_repro_sandbox_contract.py`, `test_robustness_calibrate_demo.py`, `test_auto_close_curve.py`, `test_gate.py`,
`test_core.py`).

**Commits / PRs**: 64e5ff8 (repository and Milestone 2 scaffold), 83a9a80 (prose extractor, B1, skeptic), PR #13
(robustness, calibration, repro extractor, demo, extractor/sanitizer fixes, skeptic wiring), #15 (sandbox contract),
#16 and #22 (Section 1), #19 (git history on real repos), #20 (auto-close curve), #21 (D2 to 42 reports,
`b1_skeptic`), #23 (CI safety gate).

## Meet Patel: final milestone (Section 7)
- D1 generator and fixture repositories: `slopgate/datasets/d1.py`, `slopgate/datasets/fixtures.py`,
  `corpus/fixtures/{tinyjson,pktbuf,minicfg,tinyhttp}/`; dataset card `docs/d1_dataset.md`;
  sanity check `slopgate/datasets/d1_sanity.py`
- Citation verifier and verdict stage: `slopgate/agent_layer/citation_verifier.py`, the
  `verify_and_adjudicate` hook the agent's `finalize()` already calls (no change to `agent.py`)
- Tree-sitter grounding upgrade: `slopgate/agent_layer/ts_ground.py`, parser switch in `ground.py`
  (`SLOPGATE_PARSER=auto` default | `treesitter` | `regex`), optional pins in `requirements.txt`
- Parser equivalence tests: `tests/test_parser_equivalence.py` (regex and tree-sitter agree wherever
  regex is right; they differ only MENTIONED -> DEFINED on curl-style code)
- D2: the 18-report curl pilot `corpus/d2/d2_pilot.json` (pinned to commits) and the inter-annotator
  agreement tool `slopgate/datasets/kappa.py` (Cohen and Fleiss kappa), with `corpus/d2/labels_pilot.json`
- Integration: skeptic and stop-guard wiring, grounding fixes, rewritten B0/B2, agent ablations and the
  D2/D3/D4 loaders merged into `main` (PR #5); GitHub Actions CI on pull requests (PR #1)
- Tests: `tests/test_d1.py`, `tests/test_citation_verifier.py`, `tests/test_ts_ground.py`,
  `tests/test_parser_equivalence.py`, `tests/test_kappa.py`
- Report: Section 3 first half (`docs/section3_datasets.md`)
- Commits / PRs: #1 (bf2daf9), #2 (374fb4c), #5 (5d5cd73), #8 (3788b66), #9 (e2a010f)

## Kaushha Trivedi: final milestone
- Reproduction sandbox for REPRODUCIBLE: `sandbox/Dockerfile`, `sandbox/runner.py` (inside the container), `sandbox/launcher.py` (host, `run_poc` team interface, `claim_to_job`), worked job `sandbox/examples/pktbuf_ping_overread.json`, `make sandbox-image` (`docs/sandbox.md`). Isolation: no network, read-only root and repository, non-root user, all capabilities dropped, no new privileges, process/memory/CPU caps, a container time limit, rlimits, output cap, program allow-list, scratch-path refusal. Crash parsing for AddressSanitizer, UBSan, valgrind and signals; per-field comparison with the report's claim; `UNAVAILABLE` / `NOT_RUNNABLE` are never evidence
- Sandbox fixes from the first end-to-end Docker run: scratch tmpfs mounted as the sandbox user (it was root-owned, so nothing could be written); only the crash stack is read from ASan output (the "allocated by" stack was counted as crash frames); `RLIMIT_NPROC` on Linux only (on macOS it stopped the compiler); report PoC code also saved under the name its own commands use (`gcc poc.c`), never over a project file; crash file matched only at a folder boundary (`p.c` no longer matches `lib/tmp.c`); a crash behind `sh -c` (exit 128+N) counted as that crash; risky commands skipped by the launcher even when the extractor did not flag them
- B2 single-call baseline (`slopgate/agent_layer/baselines/b2_single.py`): file context windows around cited lines and names; bare (`url.c`), partial (`vtls/openssl.c`) and duplicate (`http.c`) file names found, or reported as ambiguous, instead of shown to the model as missing; links ignored; model failures recorded and abstained
- B3 fixed pipeline (`slopgate/agent_layer/baselines/b3_fixed.py`): every tool on every claim in a fixed order, checks run at the claimed version once it resolves, prose rule reader shared with B1 as the fallback, model errors and retries reported
- Verifier fix (`slopgate/agent_layer/verifier.py`): only the function–file pair the report claims decides the location, and a line is judged only against the claimed file. B3 had closed a real curl report (`detect_proxy` in `lib/url.c`, `lib/urlapi.c` mentioned in passing) because the last pairing check won; it also let one D1 fake through for the same reason
- LLM client (`slopgate/agent_layer/llm.py`): 429/5xx retries with exponential backoff and jitter, `Retry-After` and "try again in Ns" hints, a 60 s cap, `RateLimitError` the agent's throttle recognises, `SLOPGATE_MAX_RETRIES` (default 5); `looks_like_url` rejects web addresses as file claims
- Evaluation tooling: trace viewer and SVG figures (`slopgate/evaluation/trace_view.py`, `slopgate/evaluation/figures.py`, `docs/trace_and_figures.md`); offline HTML results viewer `slopgate/evaluation/viewer.py` (`make viewer`): combines every run under `results/` (newest predictions per system win), outcome charts per dataset, the numbers as tables, and a report browser with every system's verdict, the evidence ledger and the steps; untrusted report text only ever inserted as text
- Tests: `tests/test_sandbox.py`, `tests/test_b2_context.py`, `tests/test_b3_fixes.py`, `tests/test_llm_backoff.py`, `tests/test_trace_view.py`, `tests/test_figures.py`, `tests/test_viewer.py`; every fix has a test that fails without it, and all pass in both CI parser jobs (regex and tree-sitter)
- Measured (offline `b3_rules`, regex parser), false dismissals of real reports before -> after the B3 fixes: D1 21 -> 17, D3 10 -> 9, D4 6 -> 4. The remaining D1 ones are the `tinyhttp` fixture and come from the regex parser: with `SLOPGATE_PARSER=treesitter` D1 B1/B3 have 0 and D4 has 0/0 (D3 B1 4, B3 3)
- Measured (sandbox, Docker Desktop on macOS): the pktbuf `on_ping` over-read job gives `REPRODUCED`, AddressSanitizer `heap-buffer-overflow`, frames `buf_append` <- `on_ping` <- `dispatch_packet` <- `main`; a report-style PoC (`gcc poc.c ... && ./poc`) went from `NOT_REPRODUCED` (it never compiled) to `REPRODUCED` after the fixes
- Not measured: the sandbox on a Linux Docker host
- Commits / PRs: PRs [#11](https://github.com/Khwahish29/Slopgate/pull/11), [#12](https://github.com/Khwahish29/Slopgate/pull/12) and [cd1235d](https://github.com/Khwahish29/Slopgate/commit/cd1235d) (B2/B3 dismissal fixes); 695e726 (B3 baseline), 6ce2c13 (429 backoff), 01ee0f2 (B2), 0d59a50 (B3), 8a12dec (trace viewer), 6838ca2 (figures), c576a55 and 04dc6f3 (sandbox and docs), b2a97d9, 6f8ae2e, 66cdfed, 28ecffd, acc43cd (test and sandbox fixes), 566f365, 4277cb4, 99a304c (results viewer), a4fc0cd (verifier), e36e4f6 (B2 file names); branch `fix/sandbox-poc-runs`: 506ec7c, 5161f2a (sandbox PoC names, crash matching, risky commands, crashes behind `sh -c`)

## Prakruti Dangi: final milestone
- Agent loop: LLM planner picks one tool call per step (10-call budget, LLM-call and cost caps), code-owned evidence ledger, forced symbol-path association checks, cited rationale re-checked in `finalize()`, untrusted report text sanitized, rate-limit backoff and per-report JSON traces (`slopgate/agent_layer/agent.py`, `slopgate/agent_layer/prompts/agent_planner.txt`, `slopgate/agent_layer/prompts/agent_verdict.txt`)
- Version safety: claimed tags resolved by code before planning; evidence from an unresolved version is INCONCLUSIVE and cannot lead to HALLUCINATED; fixed a tag claim that stayed "open" forever and a wasted verdict call (`slopgate/agent_layer/agent.py`)
- Sandbox integration for REPRODUCIBLE: adapter to `sandbox.launcher.run_poc` and `repro_extract.extract_repro`, launcher statuses mapped to evidence (REPRODUCED -> GROUND, NOT_REPRODUCED never accuses), off by default via `SLOPGATE_SANDBOX=1` (`slopgate/agent_layer/sandbox.py`, `slopgate/agent_layer/prompts/agent_verdict_repro.txt`)
- Evaluation tooling: error analysis with confusion matrices, false dismissals first and agent-vs-baseline disagreements (`slopgate/evaluation/error_analysis.py`); resumable `run_all.sh` with `--dry-run` and `--analyze`
- Interfaces and coordination: agent-side status mapping and safety assumptions for the sandbox, with Kaushha (launcher, `docs/sandbox.md`) and Khwahish (extractor)
- Tests: `tests/test_agent.py`, `tests/test_agent_version_safety.py`, `tests/test_sandbox_integration.py`, `tests/test_error_analysis.py` (40 new tests; 367 tests after the merge, all tests from this work pass)
- Measured (offline): D0 `b1` and `b3_rules` 19/19 with 0 false dismissals, unchanged after every change. Not measured: any live-model agent run, and REPRODUCIBLE end to end (the citation verifier still downgrades it to UNVERIFIED).
- Commits / PRs: [5154f62](https://github.com/Khwahish29/Slopgate/commit/5154f62), PR [#10](https://github.com/Khwahish29/Slopgate/pull/10) ([921ce25](https://github.com/Khwahish29/Slopgate/commit/921ce25), [d7b9cba](https://github.com/Khwahish29/Slopgate/commit/d7b9cba))
