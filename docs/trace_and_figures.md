# Trace viewer and figures

Both read evaluation outputs and change nothing.

## `slopgate/evaluation/trace_view.py`
Shows every step behind a verdict: report text (with `--data`), the agent's trace (extract, plan, claim_na, final), the evidence ledger (tool call, arguments, status), and the rationale, with a flag when the verdict is wrong.

```
python -m slopgate.evaluation.trace_view --predictions results/reproduction/d1/b3_rules_predictions.jsonl --costly --list
python -m slopgate.evaluation.trace_view --predictions P.jsonl --id d1-tinyhttp-t3-01 --data corpus/d1/d1.jsonl
python -m slopgate.evaluation.trace_view --predictions P.jsonl --wrong --limit 5 --md > wrong.md
```
Filters: `--id`, `--verdict`, `--wrong`, `--costly` (a report that should not be dismissed was dismissed), `--tier`, `--limit` (default 20, 0 = all). Use `--costly` first: those are the 500-cost errors.

## `slopgate/evaluation/figures.py`
Standard-library SVG bar charts per metric, datasets on the x axis, one bar per system: false dismissals, mean cost, accuracy, tool calls. Deterministic output, so files can be diffed.

```
make aggregate && make figures      # -> results/reproduction/figures/*.svg and index.html
```
Input is `<results>/<dataset>/comparison/comparison.json` from `make aggregate`. A system missing from a dataset is drawn as `n/a`, not as zero.

## `slopgate/evaluation/viewer.py`
One self-contained HTML page for browsing a results folder in a browser: no server, no network, no model calls.

```
make viewer RESULTS=results/groq                  # -> results/groq/viewer.html
python -m slopgate.evaluation.viewer --results results/reproduction --corpus corpus --out viewer.html
```
Per dataset it shows a table comparing the systems (accuracy, real reports dismissed, fakes missed, reports not completed, model and tool calls, seconds per report), the report queue for one system with filters (wrong, real reports dismissed, by verdict, search by id), and for one report: every system's verdict, the rationale with its evidence citations, the evidence ledger, the agent's steps and the report text. A partial run shows as e.g. `29/32` in red, and its accuracy is over the completed reports only. "Wrong" and "real report dismissed" use `trace_view`'s definitions. Report text is untrusted (D4 is prompt injection): it is embedded so it cannot close the data block and is only ever inserted as text. If `<results>/figures/index.html` exists the page links to it.

Tests: `tests/test_trace_view.py`, `tests/test_figures.py`, `tests/test_viewer.py`.
