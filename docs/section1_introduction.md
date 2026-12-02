# 1. Introduction

Open-source maintainers now receive vulnerability reports written, in whole or in part, by language models. Many
of these reports are fluent, well formatted and wrong: they name functions that do not exist, cite files and line
numbers that do not match the tree, or claim versions that were never released. Each one still costs a maintainer
time to read, reproduce and refute. The curl project's public experience with AI-generated bug-bounty submissions
is the motivating case for this work.

SlopGate is an evidence-first triage assistant for this setting. Given a report and a repository checkout, it
extracts the concrete, checkable claims the report makes (symbols, paths, line numbers, version tags, CWE ids),
checks each one against the code with read-only tools, and returns one of three verdicts: HALLUCINATED (a
load-bearing claim is contradicted by the repository), UNVERIFIED (needs a human), or REPRODUCIBLE. Every verdict
comes with an evidence ledger, and every sentence of the rationale must cite ledger rows that a tool actually
produced.

Two design commitments shape the system:

1. **Cost asymmetry.** Auto-closing a real vulnerability is far worse than wasting a reviewer's time. We weight a
   false HALLUCINATED at 500 times a wasted review, so the system abstains unless the contradiction is
   unambiguous. A dedicated skeptic pass tries to find an innocent explanation (renamed or removed code, a
   different release, a macro) before any HALLUCINATED verdict is accepted.
2. **Untrusted input.** Report text is data, not instructions. It is sanitized before any component reads it,
   injection attempts are recorded as signals, and no model output can set the verdict directly.

Real reports are mostly prose rather than templated fields, so claim extraction has to work on free text. We
compare a deterministic prose extractor with model-based extraction, and a fixed pipeline with an agent that plans
its tool calls.

**Contributions.**
- An evidence-ledger architecture in which verdicts are re-derived by a deterministic adjudicator and rationales
  are checked for citations (Section 2).
- Datasets: D1 (generated reports over fixture repositories), D2 (real curl reports), and derived sets D3/D4
  (Section 3).
- A baseline ladder, B0 to B3, that isolates what reading, grounding, planning and model calls each contribute
  (Section 3).
- Results (Section 4) and failure analysis (Section 5). Without any model calls, careful reading plus one round
  of grounding is already strong: on D1, D3 and D4 together (228 reports, 116 of them real), the single-pass rule
  baseline B1 is right on 227 and wrongly closes 1 real report; the fixed pipeline B3 is right on 227 and closes
  none. Both need about 6 to 8 tool calls and under 50 ms per report. A grep baseline (B0) is right on only 71%
  and still closes 4 real reports.
- How much the parser matters. With the original regex definition scanner, the same B1 wrongly closes 25% of the
  real reports in D1, all of them in one fixture written in curl's style (return type on its own line), where real
  functions look undefined. A tree-sitter parser removes all of them. A verdict can only be as good as the facts
  it is built on.
- Robustness. Injected instructions (D4) change no rule-based verdict, and the one remaining B1 error is a real
  report with a misstated version, which the skeptic pass recovers through git history.

All numbers above are offline runs (`./run_all.sh`, `SLOPGATE_PARSER=treesitter`, regex run for the comparison).
The LLM agent and the D2 curl pilot are reported in Section 4.

The rest of the report is organized as follows. Section 2 describes the system, Section 3 the data and evaluation
setup, Section 4 results, Section 5 failure analysis, Section 6 limitations and future work, and Section 7 team
contributions.
