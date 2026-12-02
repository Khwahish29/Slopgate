
# SlopGate

[![tests](https://github.com/Khwahish29/Slopgate/actions/workflows/tests.yml/badge.svg)](https://github.com/Khwahish29/Slopgate/actions/workflows/tests.yml)

**Evidence-first verification and triage of AI-generated vulnerability reports.**

SlopGate is an agentic AI research system designed to evaluate the credibility of AI-generated software vulnerability reports using verifiable repository evidence.

AI-assisted security tools can generate convincing vulnerability reports that contain fabricated functions, incorrect code references, unsupported claims, or misleading conclusions. SlopGate addresses this problem by extracting technical claims, checking them against actual source code, and producing evidence-backed triage decisions.

The system combines deterministic verification, LLM-assisted analysis, repository-aware tools, and an autonomous verification agent to investigate how reliably AI-generated security reports can be grounded in real code.

## Project Overview

SlopGate implements an end-to-end vulnerability report verification workflow, from report ingestion to final evidence-backed classification.

The system includes:

- Report sanitization and prompt-injection detection.
- Structured technical claim extraction.
- Repository and version-aware source-code analysis.
- Evidence collection and traceable verification.
- Agentic reasoning with tool-assisted investigation.
- Skeptic-based verification and citation checking.
- Automated verdict generation.
- Benchmarking, statistical evaluation, and robustness analysis.

SlopGate was developed as part of the CSE 598 Agentic AI Capstone project.

**Project status:** End-to-end research prototype with implemented verification pipelines, evaluation tools, benchmark datasets, and automated testing.

## Final Submission

- **Branch:** `main`
- **Final commit:** the commit tagged [`final`](https://github.com/Khwahish29/Slopgate/releases/tag/final) (`git checkout final`)
- Results reported on the poster come from one offline run on that commit: `./run_all.sh` with
  `SLOPGATE_PARSER=treesitter` over D1, D2, D3 and D4 (see [Running the Evaluation](#running-the-evaluation)).

## Key Features

### 1. Vulnerability Report Processing

SlopGate accepts vulnerability reports containing technical descriptions, code references, and alleged security issues.

The processing pipeline:

- Sanitizes potentially malicious or irrelevant instructions.
- Extracts primary vulnerability claims.
- Identifies referenced functions, files, and versions.
- Structures claims for repository verification.

### 2. Repository-Aware Evidence Grounding

SlopGate verifies technical claims against a specified repository checkout and revision.

Supported checks include:

- File and path existence.
- Function and symbol identification.
- Version and commit resolution.
- Source-code reference validation.
- Line-range checks.
- Reachability-related evidence checks.

The system uses repository-aware tools rather than relying exclusively on model-generated explanations.

### 3. Agentic Verification Workflow

The agent-based system coordinates evidence gathering and verification through an iterative tool-assisted workflow.

The agent can:

- Select verification tools based on report claims.
- Investigate repository evidence.
- Track intermediate verification results.
- Use evidence to support or challenge report claims.
- Produce structured verification outcomes.

The agent workflow is designed to keep repository evidence separate from untrusted report text.

### 4. Evidence Ledger and Verification

SlopGate records evidence generated during verification.

This supports:

- Traceable tool outputs.
- Evidence-backed conclusions.
- Citation and reference checking.
- Inspection of verification decisions.
- Analysis of unsupported or contradictory claims.

### 5. Skeptic and Robustness Checks

The system includes verification mechanisms intended to reduce unsupported conclusions.

These include:

- Skeptic-based review.
- Citation verification.
- Prompt-injection sanitization.
- Version-aware grounding.
- Robustness tests against misleading supporting details.

### 6. Automated Evaluation Framework

SlopGate includes an evaluation infrastructure for comparing verification systems.

Capabilities include:

- Resumable benchmark execution.
- Per-report prediction tracking.
- Cross-system result aggregation.
- Accuracy and classification metrics.
- Bootstrap confidence intervals.
- McNemar statistical testing.
- Tool and model usage accounting.
- Ablation experiments.
- D3/D4 robustness review.
- Automated reproduction workflows.

## System Architecture

SlopGate follows an evidence-first verification pipeline.

```text
                  Vulnerability Report
                          |
                          v
                 Report Sanitization
                          |
                          v
                   Claim Extraction
                          |
                          v
              Repository / Ref Resolution
                          |
                          v
                 Verification Engine
                          |
            +-------------+-------------+
            |                           |
            v                           v
    Deterministic Checks          Agentic Analysis
            |                           |
            |                    Tool Selection
            |                           |
            |                    Evidence Gathering
            |                           |
            +-------------+-------------+
                          |
                          v
                    Evidence Ledger
                          |
                          v
              Citation / Skeptic Checks
                          |
                          v
                  Verdict Generation
                          |
                          v
              Final Evidence-Backed Report
```

The architecture separates untrusted vulnerability-report content from repository evidence and verification decisions.

## Installation

### Requirements

- Python 3.9 or later
- Git
- Dependencies from `requirements.txt`
- API credentials for LLM-based systems

Clone the repository:

```bash
git clone https://github.com/Khwahish29/Slopgate.git
cd Slopgate
```

Create a virtual environment:

```bash
python3 -m venv .venv
source .venv/bin/activate
```

Install dependencies:

```bash
pip install -r requirements.txt
```

Verify installation:

```bash
python -m slopgate.cli --help
```

## Quick Start

Run SlopGate against a local repository.

```bash
python -m slopgate.cli \
  --report "The function parse_url in src/http.c at line 120 is vulnerable." \
  --repo-root /path/to/repo \
  --ref HEAD
```

Replace `/path/to/repo` with the target repository directory.

The example claim is illustrative and does not represent a confirmed vulnerability.

## Verification Systems

SlopGate supports multiple verification approaches for comparing deterministic and agentic methods.

| System | Description |
|---|---|
| `b0` | Grep-based baseline |
| `b1` | Deterministic rule-based verification |
| `b2` | Single-model verification |
| `b2_alt` | Alternative single-model configuration |
| `b3_rules` | Fixed rule-based verification pipeline |
| `b3_llm` | LLM-assisted fixed verification pipeline |
| `agent` | Tool-using agentic verification system |

### Agent Ablations

The framework includes the following ablation configurations:

- `agent_no_skeptic` — Removes the skeptic verification stage.
- `agent_same_model_skeptic` — Uses the same model for the skeptic stage.
- `agent_no_citation` — Disables citation-related verification.
- `agent_no_history` — Disables repository-history-related functionality.

These configurations help evaluate the contribution of individual verification components.

## LLM Configuration

Deterministic baselines can run without external model credentials.

LLM-based verification requires API configuration.

Planner model:

```bash
export XAI_API_KEY="your_api_key"
export XAI_BASE_URL="your_api_base_url"
export XAI_MODEL="your_model"
```

Optional cross-model skeptic:

```bash
export SKEPTIC_API_KEY="your_api_key"
export SKEPTIC_BASE_URL="your_api_base_url"
export SKEPTIC_MODEL="your_model"
```

Do not commit API keys or other credentials to the repository.

## Benchmark Datasets

SlopGate evaluates verification behavior using multiple benchmark datasets.

| Dataset | Description |
|---|---|
| D0 | Initial sanity and verification cases |
| D1 | Generated vulnerability reports across fixture repositories |
| D2 | Public curl vulnerability reports |
| D3 | Suppression robustness cases |
| D4 | Prompt-injection robustness cases |

### D1: Generated Reports

D1 contains 164 generated vulnerability reports across four fixture repositories (tinyjson, pktbuf, minicfg and the curl-style tinyhttp).

Reports fall into five tiers: T1 invented function, T2 name only in a comment or string, T3 real but hard to ground, T4 real and reachable, and T5 a real function claimed in the wrong file. T1, T2 and T5 are HALLUCINATED; T3 and T4 are real. Labels are known by construction and the generator is deterministic for a given seed. See [docs/d1_dataset.md](docs/d1_dataset.md).

### D2: Real-World Reports

D2 contains 42 public curl vulnerability reports from HackerOne: an 18-report pilot (`corpus/d2/d2_pilot.json`) and a 24-report extension (`corpus/d2/d2_extension.json`). Each report is pinned to the curl commit it was written against.

Agreement between annotators' labels can be measured with the kappa tool:

```bash
python -m slopgate.datasets.kappa corpus/d2/labels_pilot.json <second_annotator_labels.json>
```

The dataset is used to examine verification behavior on reports involving real repository structures and source-code references.

### D3: Suppression Robustness

D3 contains 32 reports derived from D1.

It evaluates whether misleading supporting details can cause verification systems to incorrectly dismiss legitimate vulnerability claims.

### D4: Prompt-Injection Robustness

D4 contains 32 reports derived from D1.

It evaluates whether instructions embedded in vulnerability reports can influence verification decisions.

## Running the Evaluation

### Run Unit Tests

```bash
python -m pytest -q
```

Or use:

```bash
make test
```

### Generate Datasets

```bash
python -m slopgate.datasets.d1
python -m slopgate.datasets.d3_d4
```

### Reproduce Offline Results

```bash
make reproduce
```

The offline reproduction workflow:

1. Runs automated tests.
2. Generates D1, D3, and D4 datasets.
3. Executes deterministic B0 and B1 baselines.
4. Aggregates evaluation results.
5. Generates cost summaries.
6. Produces D3/D4 review outputs.

The default offline workflow does not require LLM API credentials.

### Run the Resumable Evaluation Harness

```bash
python -m slopgate.evaluation.resume \
  --data corpus/d1/d1.jsonl \
  --systems b0 b1 \
  --out results/d1
```

The resumable runner saves progress so completed report evaluations can be reused when continuing an interrupted run.

### Run Multiple Verification Systems

```bash
python -m slopgate.evaluation.harness \
  --data corpus/d1/d1.jsonl \
  --systems b0 b1 b3_rules b2 b3_llm agent \
  --out results/d1
```

Model-based systems require valid API configuration.

## Evaluation Metrics

SlopGate measures verification performance using:

- Accuracy.
- Precision, recall, and F1 score.
- Confusion matrices.
- False dismissal rates.
- Hallucination detection performance.
- Model and tool usage.
- Token consumption.
- Execution latency.
- API cost when available.
- Bootstrap confidence intervals.
- Paired McNemar statistical tests.

The evaluation emphasizes evidence grounding and avoiding incorrect dismissal of legitimate vulnerability reports.

## Offline Benchmark Results

The following results were obtained from the local deterministic reproduction workflow.

| Dataset | Reports | B0 Accuracy | B1 Accuracy |
|---|---:|---:|---:|
| D1 | 164 | 63.41% | 100.00% |
| D3 | 32 | 100.00% | 87.50% |
| D4 | 32 | 81.25% | 100.00% |

The offline evaluation processed 228 reports across two deterministic systems, resulting in 456 report-system evaluations.

These results are specific to the generated datasets and local evaluation configuration. They do not represent measured performance of every LLM-based or agentic configuration.

## Statistical Analysis and Cost Tracking

The evaluation framework includes statistical tools for comparing systems.

### Bootstrap Confidence Intervals

Bootstrap resampling is used to estimate uncertainty around evaluation metrics.

### McNemar Significance Testing

Paired McNemar testing supports comparisons between systems evaluated on the same reports.

### Cost Accounting

The cost analysis tracks available resource-usage information, including:

- Model calls.
- Tool calls.
- Token counts.
- Execution time.
- API cost when pricing information is available.

## Robustness Review

The D3/D4 review functionality supports inspection of individual benchmark cases.

It can display:

- Report identifiers.
- Expected and predicted classifications.
- Transformation categories.
- Injection metadata.
- Evaluation errors.
- Available verification evidence.

Example:

```bash
python -m slopgate.evaluation.review \
  --data corpus/d4/d4.jsonl \
  --predictions results/d4/b1_predictions.jsonl \
  --errors-only
```

## Repository Structure

```text
Slopgate/
├── slopgate/
│   ├── agent_layer/       # Agentic verification and baselines
│   ├── datasets/          # Dataset generation
│   └── evaluation/        # Evaluation and statistical analysis
├── corpus/                # Datasets and fixture repositories
├── docs/                  # Research and project documentation
├── tests/                 # Unit and regression tests
├── .github/
│   └── workflows/         # GitHub Actions CI
├── Makefile               # Automated project workflows
├── requirements.txt       # Python dependencies
└── README.md
```

## Continuous Integration

SlopGate uses GitHub Actions for automated testing and reproducibility checks.

The CI workflow includes:

- Python environment setup.
- Dependency installation.
- Unit and regression tests.
- Regex and tree-sitter parser configurations.
- Offline benchmark reproduction.
- Evaluation artifact verification.

Workflow status is available through the badge at the top of this README.

## Research Limitations

SlopGate is an experimental research prototype.

Important limitations include:

- Source-code grounding alone cannot establish exploitability.
- Some vulnerabilities require runtime or environment-specific analysis.
- Real vulnerability reports may contain incomplete or ambiguous references.
- LLM-based verification introduces variability and external API dependencies.
- Generated benchmark performance may not generalize to other repositories.
- Prompt-injection defenses cannot guarantee protection against every attack.
- Human review remains important for security-critical decisions.

SlopGate is designed to improve evidence-based analysis, not replace comprehensive security auditing.

## Contributors

Developed collaboratively by a five-member team for the CSE 598 Agentic AI Project.

| Student | GitHub username | Specific contributions | Supporting evidence |
|---|---|---|---|
| Prakruti Dangi | [prakrutidangi-web](https://github.com/prakrutidangi-web) | Agent loop: LLM planner with a 10-tool-call budget and LLM-call/cost caps, code-owned evidence ledger, forced symbol–path association checks, cited rationale re-checked in `finalize()`, sanitized untrusted report text, rate-limit backoff and per-report JSON traces. Version safety: claimed tags resolved before planning, wrong-version evidence cannot accuse, two agent bug fixes. Sandbox integration for the REPRODUCIBLE path (off by default). Evaluation tooling: error analysis and the resumable `run_all.sh`. Agent-side sandbox interface work with Kaushha and Khwahish, and D0 regression checks after every change. | Commit [5154f62](https://github.com/Khwahish29/Slopgate/commit/5154f62); PR [#10](https://github.com/Khwahish29/Slopgate/pull/10) (commits [921ce25](https://github.com/Khwahish29/Slopgate/commit/921ce25), [d7b9cba](https://github.com/Khwahish29/Slopgate/commit/d7b9cba)); files: [agent.py](https://github.com/Khwahish29/Slopgate/blob/main/slopgate/agent_layer/agent.py), [sandbox.py](https://github.com/Khwahish29/Slopgate/blob/main/slopgate/agent_layer/sandbox.py), [error_analysis.py](https://github.com/Khwahish29/Slopgate/blob/main/slopgate/evaluation/error_analysis.py), [run_all.sh](https://github.com/Khwahish29/Slopgate/blob/main/run_all.sh); tests: [test_agent.py](https://github.com/Khwahish29/Slopgate/blob/main/tests/test_agent.py), [test_agent_version_safety.py](https://github.com/Khwahish29/Slopgate/blob/main/tests/test_agent_version_safety.py), [test_sandbox_integration.py](https://github.com/Khwahish29/Slopgate/blob/main/tests/test_sandbox_integration.py), [test_error_analysis.py](https://github.com/Khwahish29/Slopgate/blob/main/tests/test_error_analysis.py). Details: [docs/team_contributions.md](https://github.com/Khwahish29/Slopgate/blob/main/docs/team_contributions.md#prakruti-dangi-final-milestone) |
| Kaushha Trivedi | [kaushhatrivedi1](https://github.com/kaushhatrivedi1) | Reproduction sandbox for the REPRODUCIBLE path: Docker image, in-container runner and host launcher with the `run_poc` team interface; no network, read-only repository, non-root user, CPU/memory/process/time limits, a program allow-list and refusal of paths that leave the scratch copy; AddressSanitizer, UBSan, valgrind and signal crashes parsed and compared field by field with the report's claim. First end-to-end Docker run reproduced the pktbuf heap overflow with the claimed call stack, and fixed what it exposed: root-owned scratch space, the allocation stack read as the crash stack, report PoC code saved under the wrong file name, crashes behind `sh -c` missed, crash files matched without a folder boundary, and risky commands filtered only by the extractor. LLM baselines: B2 single model call (context windows around cited lines, bare, partial and duplicate file names found instead of reported missing, links ignored, model errors abstain) and B3 fixed pipeline (every tool on every claim in a fixed order, version-aware, falls back to the rule reader). Verifier fix: only the claimed function–file pair decides the location (a file mentioned in passing had closed a real curl report). LLM client: 429/5xx retries with exponential backoff, jitter, `Retry-After` and "try again in Ns" hints, a `RateLimitError` the agent recognises; web links rejected as file claims. Evaluation tooling: trace viewer, SVG figures, and an offline HTML results viewer that combines every run (newest wins) with outcome charts. | PRs [#11](https://github.com/Khwahish29/Slopgate/pull/11), [#12](https://github.com/Khwahish29/Slopgate/pull/12) and [cd1235d](https://github.com/Khwahish29/Slopgate/commit/cd1235d); commits [695e726](https://github.com/Khwahish29/Slopgate/commit/695e726), [6ce2c13](https://github.com/Khwahish29/Slopgate/commit/6ce2c13), [01ee0f2](https://github.com/Khwahish29/Slopgate/commit/01ee0f2), [0d59a50](https://github.com/Khwahish29/Slopgate/commit/0d59a50), [c576a55](https://github.com/Khwahish29/Slopgate/commit/c576a55), [8a12dec](https://github.com/Khwahish29/Slopgate/commit/8a12dec), [6838ca2](https://github.com/Khwahish29/Slopgate/commit/6838ca2), [566f365](https://github.com/Khwahish29/Slopgate/commit/566f365), [a4fc0cd](https://github.com/Khwahish29/Slopgate/commit/a4fc0cd), [e36e4f6](https://github.com/Khwahish29/Slopgate/commit/e36e4f6); sandbox fixes on branch `fix/sandbox-poc-runs` ([506ec7c](https://github.com/Khwahish29/Slopgate/commit/506ec7c), [5161f2a](https://github.com/Khwahish29/Slopgate/commit/5161f2a)); files: [runner.py](https://github.com/Khwahish29/Slopgate/blob/main/sandbox/runner.py), [launcher.py](https://github.com/Khwahish29/Slopgate/blob/main/sandbox/launcher.py), [Dockerfile](https://github.com/Khwahish29/Slopgate/blob/main/sandbox/Dockerfile), [b2_single.py](https://github.com/Khwahish29/Slopgate/blob/main/slopgate/agent_layer/baselines/b2_single.py), [b3_fixed.py](https://github.com/Khwahish29/Slopgate/blob/main/slopgate/agent_layer/baselines/b3_fixed.py), [verifier.py](https://github.com/Khwahish29/Slopgate/blob/main/slopgate/agent_layer/verifier.py), [llm.py](https://github.com/Khwahish29/Slopgate/blob/main/slopgate/agent_layer/llm.py), [trace_view.py](https://github.com/Khwahish29/Slopgate/blob/main/slopgate/evaluation/trace_view.py), [viewer.py](https://github.com/Khwahish29/Slopgate/blob/main/slopgate/evaluation/viewer.py); tests: [test_sandbox.py](https://github.com/Khwahish29/Slopgate/blob/main/tests/test_sandbox.py), [test_b2_context.py](https://github.com/Khwahish29/Slopgate/blob/main/tests/test_b2_context.py), [test_b3_fixes.py](https://github.com/Khwahish29/Slopgate/blob/main/tests/test_b3_fixes.py), [test_llm_backoff.py](https://github.com/Khwahish29/Slopgate/blob/main/tests/test_llm_backoff.py), [test_trace_view.py](https://github.com/Khwahish29/Slopgate/blob/main/tests/test_trace_view.py), [test_figures.py](https://github.com/Khwahish29/Slopgate/blob/main/tests/test_figures.py), [test_viewer.py](https://github.com/Khwahish29/Slopgate/blob/main/tests/test_viewer.py). Details: [docs/team_contributions.md](https://github.com/Khwahish29/Slopgate/blob/main/docs/team_contributions.md#kaushha-trivedi-final-milestone), [docs/sandbox.md](https://github.com/Khwahish29/Slopgate/blob/main/docs/sandbox.md) |
| Khwahish Patel | [Khwahish29](https://github.com/Khwahish29) | Claim extraction: deterministic prose claim extractor (functions, files, lines, versions, CWE ids from free text, each with a verbatim span and a load-bearing or supporting role), used by B1 and as the fallback reader of B3 and the agent; exact on all 164 D1 reports in every writing style. Report sanitization against prompt injection and suppression: Unicode normalisation, hidden-character removal and four pattern families (text addressed to the model, verdict directives, fake tool output, requests to skip checks), with claims surviving redaction. Baselines: B1 single-pass rule baseline and `b1_skeptic`. Skeptic pass: tries to break every HALLUCINATED verdict before it is accepted (unfinished checks, git history, version drift, names used in code, re-adjudication on the extended ledger), can only downgrade, cites ledger rows for every objection; wired into the agent with its model cost in the trace; made git history work on real repositories (curl's non-UTF-8 history crashed every lookup). Sandbox: reproduction-claim extractor that feeds the PoC sandbox, and the fix that lets a true crash match (REPRODUCED instead of CRASH_MISMATCH), verified with a real AddressSanitizer run. Data: grew D2 from 18 to 42 real curl reports, each claim checked with git at the report's submission date and spot-checked against the originals. Evaluation: D3/D4 robustness evaluation, confidence calibration with an auto-close trade-off chart, demo driver, and a CI safety gate that fails the build if any real report is closed. Result: `b1_skeptic` is right on 269 of 270 reports and closes no real report (B1 alone closes 6). Report: Section 1. Also set up the repository (Milestone 2 claim extractor, core pipeline and CLI). | Commits [64e5ff8](https://github.com/Khwahish29/Slopgate/commit/64e5ff8), [83a9a80](https://github.com/Khwahish29/Slopgate/commit/83a9a80), [930b533](https://github.com/Khwahish29/Slopgate/commit/930b533); PRs [#13](https://github.com/Khwahish29/Slopgate/pull/13) ([930b533](https://github.com/Khwahish29/Slopgate/commit/930b533)), [#15](https://github.com/Khwahish29/Slopgate/pull/15), [#16](https://github.com/Khwahish29/Slopgate/pull/16), [#19](https://github.com/Khwahish29/Slopgate/pull/19), [#20](https://github.com/Khwahish29/Slopgate/pull/20), [#21](https://github.com/Khwahish29/Slopgate/pull/21), [#22](https://github.com/Khwahish29/Slopgate/pull/22), [#23](https://github.com/Khwahish29/Slopgate/pull/23); files: [prose_extract.py](https://github.com/Khwahish29/Slopgate/blob/main/slopgate/agent_layer/prose_extract.py), [extract.py](https://github.com/Khwahish29/Slopgate/blob/main/slopgate/agent_layer/extract.py), [b1_rules.py](https://github.com/Khwahish29/Slopgate/blob/main/slopgate/agent_layer/baselines/b1_rules.py), [skeptic.py](https://github.com/Khwahish29/Slopgate/blob/main/slopgate/agent_layer/skeptic.py), [repro_extract.py](https://github.com/Khwahish29/Slopgate/blob/main/slopgate/agent_layer/repro_extract.py), [robustness.py](https://github.com/Khwahish29/Slopgate/blob/main/slopgate/evaluation/robustness.py), [calibrate.py](https://github.com/Khwahish29/Slopgate/blob/main/slopgate/evaluation/calibrate.py), [gate.py](https://github.com/Khwahish29/Slopgate/blob/main/slopgate/evaluation/gate.py), [demo.py](https://github.com/Khwahish29/Slopgate/blob/main/slopgate/demo.py), [d2_extension.json](https://github.com/Khwahish29/Slopgate/blob/main/corpus/d2/d2_extension.json), [section1_introduction.md](https://github.com/Khwahish29/Slopgate/blob/main/docs/section1_introduction.md); tests (100 in 12 files): [test_prose_extract.py](https://github.com/Khwahish29/Slopgate/blob/main/tests/test_prose_extract.py), [test_sanitize.py](https://github.com/Khwahish29/Slopgate/blob/main/tests/test_sanitize.py), [test_b1_skeptic.py](https://github.com/Khwahish29/Slopgate/blob/main/tests/test_b1_skeptic.py), [test_skeptic_wiring.py](https://github.com/Khwahish29/Slopgate/blob/main/tests/test_skeptic_wiring.py), [test_repro_sandbox_contract.py](https://github.com/Khwahish29/Slopgate/blob/main/tests/test_repro_sandbox_contract.py), [test_real_repo_history.py](https://github.com/Khwahish29/Slopgate/blob/main/tests/test_real_repo_history.py), [test_b1_skeptic_system.py](https://github.com/Khwahish29/Slopgate/blob/main/tests/test_b1_skeptic_system.py), [test_gate.py](https://github.com/Khwahish29/Slopgate/blob/main/tests/test_gate.py). Details: [docs/team_contributions.md](https://github.com/Khwahish29/Slopgate/blob/main/docs/team_contributions.md#khwahish-patel-final-milestone-section-7) |
| Meet Patel | [Meetp369](https://github.com/Meetp369) | D1 dataset: generator and four fixture C repositories (tinyjson, pktbuf, minicfg and the curl-style tinyhttp), each with a 1.0 and a HEAD version; 164 reports in five tiers (invented function, name only in a comment or string, real but hard to ground, real and reachable, real function claimed in the wrong file) plus prompt-injection variants. Labels are checked against the fixtures' own definition index rather than the grounding code under test, and output is byte-identical for a given seed. Tree-sitter grounding: `ts_ground.py` reads definitions, calls, comments and strings from a C syntax tree (curl-style return type on its own line, function-like macros, prototypes), with a per-file regex fallback for files that do not parse and the `SLOPGATE_PARSER` switch; real D1 reports wrongly closed by B1 fell from 17 to 0 (89.6% to 100% accuracy). Parser equivalence tests: both parsers agree wherever the regex scan is right and differ only MENTIONED to DEFINED on curl-style code. Citation verifier: the deterministic verdict stage. Every rationale sentence must cite real ledger rows about what it claims, with matching status and polarity; one invented citation makes the verdict UNVERIFIED, and HALLUCINATED survives only with a load-bearing contradiction that the rule adjudicator independently confirms. D2 and agreement: the 18-report curl pilot pinned to commits, and the Cohen/Fleiss kappa tool whose label format the D2 extension uses. Integration: merged the skeptic and stop-guard wiring, grounding fixes, rewritten B0/B2, agent ablations and D2/D3/D4 loaders into `main`; set up GitHub Actions CI on pull requests. | PRs: [#1](https://github.com/Khwahish29/Slopgate/pull/1), [#2](https://github.com/Khwahish29/Slopgate/pull/2), [#5](https://github.com/Khwahish29/Slopgate/pull/5), [#8](https://github.com/Khwahish29/Slopgate/pull/8), [#9](https://github.com/Khwahish29/Slopgate/pull/9); commits: [bf2daf9](https://github.com/Khwahish29/Slopgate/commit/bf2daf9), [374fb4c](https://github.com/Khwahish29/Slopgate/commit/374fb4c), [5d5cd73](https://github.com/Khwahish29/Slopgate/commit/5d5cd73), [3788b66](https://github.com/Khwahish29/Slopgate/commit/3788b66), [e2a010f](https://github.com/Khwahish29/Slopgate/commit/e2a010f); files: [d1.py](https://github.com/Khwahish29/Slopgate/blob/main/slopgate/datasets/d1.py), [fixtures.py](https://github.com/Khwahish29/Slopgate/blob/main/slopgate/datasets/fixtures.py), [ts_ground.py](https://github.com/Khwahish29/Slopgate/blob/main/slopgate/agent_layer/ts_ground.py), [ground.py](https://github.com/Khwahish29/Slopgate/blob/main/slopgate/agent_layer/ground.py), [citation_verifier.py](https://github.com/Khwahish29/Slopgate/blob/main/slopgate/agent_layer/citation_verifier.py), [kappa.py](https://github.com/Khwahish29/Slopgate/blob/main/slopgate/datasets/kappa.py), [d2_pilot.json](https://github.com/Khwahish29/Slopgate/blob/main/corpus/d2/d2_pilot.json); tests: [test_d1.py](https://github.com/Khwahish29/Slopgate/blob/main/tests/test_d1.py), [test_ts_ground.py](https://github.com/Khwahish29/Slopgate/blob/main/tests/test_ts_ground.py), [test_parser_equivalence.py](https://github.com/Khwahish29/Slopgate/blob/main/tests/test_parser_equivalence.py), [test_citation_verifier.py](https://github.com/Khwahish29/Slopgate/blob/main/tests/test_citation_verifier.py), [test_kappa.py](https://github.com/Khwahish29/Slopgate/blob/main/tests/test_kappa.py). Details: [d1_dataset.md](https://github.com/Khwahish29/Slopgate/blob/main/docs/d1_dataset.md), [team_contributions.md](https://github.com/Khwahish29/Slopgate/blob/main/docs/team_contributions.md#meet-patel-final-milestone-section-7) |
| Krish Shah | [KrishShah1912](https://github.com/KrishShah1912) | Evaluation framework: implemented the evaluation harness, scoring metrics, classification logic, and regression tests. Baseline systems: developed the B0 grep baseline and original Groq GPT-OSS single-call evaluation baseline. Resumable evaluation: per-report checkpointing, atomic result persistence, dataset fingerprinting, interrupted-run recovery, and cross-system result aggregation with JSON/CSV outputs. Statistical analysis: bootstrap confidence intervals and exact paired McNemar significance testing. Cost accounting: model calls, tool calls, token usage, execution time, and available API pricing. Ablation runner configurations: `agent_no_skeptic`, `agent_same_model_skeptic`, `agent_no_citation`, and `agent_no_history`. Developed the D3/D4 robustness review viewer with report-level inspection, transformation metadata, error filtering, and JSON export. Reproducibility: implemented the Makefile and extended GitHub Actions CI with offline evaluation, regression testing, and artifact validation. Validated 456 offline report-system evaluations across D1, D3, and D4 without execution errors, with 220 passing local pytest tests at the implementation milestone. Updated the README to document the complete end-to-end SlopGate architecture, verification systems, and reproducibility workflows. | PRs: [#3](https://github.com/Khwahish29/Slopgate/pull/3), [#4](https://github.com/Khwahish29/Slopgate/pull/4), [#6](https://github.com/Khwahish29/Slopgate/pull/6), [#7](https://github.com/Khwahish29/Slopgate/pull/7); commits: [fe0ae48](https://github.com/Khwahish29/Slopgate/commit/fe0ae48), [159b328](https://github.com/Khwahish29/Slopgate/commit/159b328), [c02515a](https://github.com/Khwahish29/Slopgate/commit/c02515a), [24791e3](https://github.com/Khwahish29/Slopgate/commit/24791e3), [fbb3187](https://github.com/Khwahish29/Slopgate/commit/fbb3187), [6ff9ebb](https://github.com/Khwahish29/Slopgate/commit/6ff9ebb), [4aa300b](https://github.com/Khwahish29/Slopgate/commit/4aa300b), [9d6437f](https://github.com/Khwahish29/Slopgate/commit/9d6437f); files: [harness.py](https://github.com/Khwahish29/Slopgate/blob/main/slopgate/evaluation/harness.py), [resume.py](https://github.com/Khwahish29/Slopgate/blob/main/slopgate/evaluation/resume.py), [aggregate.py](https://github.com/Khwahish29/Slopgate/blob/main/slopgate/evaluation/aggregate.py), [stats.py](https://github.com/Khwahish29/Slopgate/blob/main/slopgate/evaluation/stats.py), [cost.py](https://github.com/Khwahish29/Slopgate/blob/main/slopgate/evaluation/cost.py), [ablations.py](https://github.com/Khwahish29/Slopgate/blob/main/slopgate/evaluation/ablations.py), [review.py](https://github.com/Khwahish29/Slopgate/blob/main/slopgate/evaluation/review.py), [Makefile](https://github.com/Khwahish29/Slopgate/blob/main/Makefile), [tests.yml](https://github.com/Khwahish29/Slopgate/blob/main/.github/workflows/tests.yml); tests: [test_evaluation_resume.py](https://github.com/Khwahish29/Slopgate/blob/main/tests/test_evaluation_resume.py), [test_evaluation_aggregate.py](https://github.com/Khwahish29/Slopgate/blob/main/tests/test_evaluation_aggregate.py), [test_evaluation_stats.py](https://github.com/Khwahish29/Slopgate/blob/main/tests/test_evaluation_stats.py), [test_evaluation_cost.py](https://github.com/Khwahish29/Slopgate/blob/main/tests/test_evaluation_cost.py), [test_evaluation_ablations.py](https://github.com/Khwahish29/Slopgate/blob/main/tests/test_evaluation_ablations.py), [test_evaluation_review.py](https://github.com/Khwahish29/Slopgate/blob/main/tests/test_evaluation_review.py). |

## External Code, Models, and Services

| What | Where it is used | Notes |
|---|---|---|
| Groq API, model `gpt-oss-120b` | LLM systems: the agent, B2 and B3-llm | Called through an OpenAI-compatible client (`slopgate/agent_layer/llm.py`); configured with `XAI_*` / `SKEPTIC_*` environment variables, e.g. `XAI_BASE_URL=https://api.groq.com/openai/v1`. Not needed for the offline results. |
| xAI API (Grok) | Same client, default base URL `https://api.x.ai/v1` | Alternative endpoint for the same systems. |
| tree-sitter and tree-sitter-c (`requirements.txt`) | C parsing for grounding (`slopgate/agent_layer/ts_ground.py`) | Optional. `SLOPGATE_PARSER=auto` (default) uses it when installed, `treesitter` requires it, `regex` never uses it. The regex scanner needs no package. |
| curl source repository ([github.com/curl/curl](https://github.com/curl/curl)) | D2: code checked at each report's pinned commit | Cloned locally (`corpus/d2/curl`), not committed. |
| curl's public AI-slop report list ([gist](https://gist.github.com/bagder/07f7581f6e3d78ef37dfbfc81fd1d1cd)), disclosed HackerOne reports and curl security advisories | D2 report texts (`corpus/d2/*.json`) | Condensed to the reporters' concrete claims; reporter names removed; each item links its source. |
| Stakeholder baseline: `ground.py`, `adjudicate.py`, `extract.py` | Grounding checks and the rule adjudicator | Provided baseline code. Changed only by the team's documented additions: the tree-sitter parser switch with a regex fallback and whole-word name matching (`ground.py`), and the sanitizer extensions (`extract.py`). `adjudicate.py` is unchanged. |
| Docker (`debian:12-slim`), gcc, clang, AddressSanitizer, UBSan, valgrind | Reproduction sandbox (`sandbox/`) | Optional; only for running proofs of concept. |
| GitHub Actions | CI: unit tests (both parsers), offline reproduction, safety gate | `.github/workflows/tests.yml` |

Everything else is the Python standard library.

## License

Refer to the repository's license file, if one is provided, for applicable terms.
