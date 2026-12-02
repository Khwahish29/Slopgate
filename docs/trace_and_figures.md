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
One self-contained HTML page with every saved result, for reading or presenting without running anything again: no server, no network, no model calls.

```
make viewer                                        # every run under results/ -> results/viewer.html
python -m slopgate.evaluation.viewer --results results/groq    # one run -> results/groq/viewer.html
```
`--results` is either one run folder (`results/groq`) or a folder of runs (`results/`, holding `groq/`, `reproduction/`, ...). When the same system was run on the same dataset more than once, the predictions file written last wins, so after a re-run `make viewer` shows the new numbers; each system's row says which run and when. Rebuilding overwrites the same page, so there is always exactly one current `viewer.html`. `results/` is git-ignored, so to hand the page to someone, send the file itself.

The page opens with a short guide to the verdicts and to why a dismissed real report is the costly mistake. **Overview** has, per dataset, a one-line description, headline numbers and an outcome chart: one bar per system, split into right (blue), real report dismissed (red), fake missed (yellow), other mistake and error/not run (grey). Each **dataset tab** shows that chart larger, the numbers as a table, seconds per report, and a report browser: filters (real dismissed, fakes missed, all mistakes, by verdict), search by id, and per report every system's verdict, the rationale with evidence citations, the evidence ledger, the agent's steps and the report text. A partial run shows as e.g. `29/32` in red. "Wrong" and "real report dismissed" use `trace_view`'s definitions. Chart colours passed the dataviz palette validator for colour-blind separation in light and dark mode; meaning is never colour alone (legend, value labels, table). Report text is untrusted (D4 is prompt injection): it is embedded so it cannot close the data block and is only ever inserted as text.

Tests: `tests/test_trace_view.py`, `tests/test_figures.py`, `tests/test_viewer.py`.
