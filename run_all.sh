#!/usr/bin/env bash
# run_all.sh: run SlopGate systems over datasets, resumably, with one log per run.
#
# Resume is NOT implemented here: every run goes through slopgate.evaluation.resume, which reuses
# rows with status "ok" and refuses an output directory made from a different dataset (sha256).
# Re-running the same command therefore only runs what is missing or failed.
#
# Usage:
#   ./run_all.sh [--systems "b0 b1 b3_rules"] [--datasets "d1 d3 d4"] [--out results/run_all]
#                [--python python3] [--dry-run] [--analyze] [--yes]
#
# Layout:  <out>/<dataset>/<system>_{predictions.jsonl,metrics.json,run.json}
#          <out>/logs/<dataset>_<system>_<timestamp>.log
#          <out>/error_analysis/ (with --analyze)
#
# LLM systems (b2, b2_alt, b3_llm, agent, agent_*) need an API key. Without it they are skipped with a
# message (b2_alt uses SKEPTIC_API_KEY, the rest XAI_API_KEY). Key values are never printed. Before a
# real run that includes LLM systems, the script prints reports x systems and asks y/N (skip with --yes).
#
# Written for bash 3.2 (macOS /bin/bash): no associative arrays, empty arrays guarded under set -u.
set -euo pipefail

SYSTEMS="b0 b1 b3_rules"
DATASETS="d1 d3 d4"
OUT="results/run_all"
PY="python3"
DRY_RUN=0
ANALYZE=0
YES=0

usage() {
    sed -n '2,20p' "$0" | sed 's/^# \{0,1\}//'
}

need_arg() {
    if [ "$#" -lt 2 ] || [ -z "$2" ]; then
        echo "error: $1 needs a value" >&2
        exit 2
    fi
}

while [ "$#" -gt 0 ]; do
    case "$1" in
        --systems)  need_arg "$@"; SYSTEMS="$2"; shift 2 ;;
        --datasets) need_arg "$@"; DATASETS="$2"; shift 2 ;;
        --out)      need_arg "$@"; OUT="$2"; shift 2 ;;
        --python)   need_arg "$@"; PY="$2"; shift 2 ;;
        --dry-run)  DRY_RUN=1; shift ;;
        --analyze)  ANALYZE=1; shift ;;
        --yes|-y)   YES=1; shift ;;
        -h|--help)  usage; exit 0 ;;
        *) echo "error: unknown argument: $1 (see --help)" >&2; exit 2 ;;
    esac
done

# Run from the repository root so corpus/ and the slopgate package resolve.
cd "$(cd "$(dirname "$0")" && pwd)"

if ! command -v "$PY" >/dev/null 2>&1; then
    echo "error: python interpreter '$PY' not found (try --python python3)" >&2
    exit 2
fi

is_llm() {
    case "$1" in
        b2|b2_alt|b3_llm|agent|agent_*) return 0 ;;
        *) return 1 ;;
    esac
}

key_var() {          # name of the env var holding the key for an LLM system
    if [ "$1" = "b2_alt" ]; then echo "SKEPTIC_API_KEY"; else echo "XAI_API_KEY"; fi
}

has_key() {          # tests presence only; the value is never expanded into output
    local var
    var="$(key_var "$1")"
    [ -n "${!var:-}" ]
}

count_reports() {
    grep -c '[^[:space:]]' "$1" || true
}

quote_cmd() {        # print a command with shell quoting, for --dry-run and the logs
    local out="" a
    for a in "$@"; do
        out="$out $(printf '%q' "$a")"
    done
    echo "${out# }"
}

# ---- plan -------------------------------------------------------------------------------------
SUMMARY=()           # "dataset|system|status|note"
PLAN=()              # "dataset|system|data file|report count"
LLM_RUNS=0
LLM_REPORTS=0

for d in $DATASETS; do
    data="corpus/$d/$d.jsonl"
    if [ ! -f "$data" ]; then
        case "$d" in
            d1|d3|d4) msg="dataset file $data is missing: run \`make datasets\` first (here: make PYTHON=python3 datasets)" ;;
            *)        msg="dataset file $data is missing" ;;
        esac
        echo "SKIP $d: $msg" >&2
        for s in $SYSTEMS; do
            SUMMARY+=("$d|$s|skipped|no dataset file")
        done
        continue
    fi
    n="$(count_reports "$data")"
    for s in $SYSTEMS; do
        if is_llm "$s" && ! has_key "$s" && [ "$DRY_RUN" -eq 0 ]; then
            echo "SKIP $d/$s: LLM system and $(key_var "$s") is not set" >&2
            SUMMARY+=("$d|$s|skipped|$(key_var "$s") not set")
            continue
        fi
        PLAN+=("$d|$s|$data|$n")
        if is_llm "$s"; then
            LLM_RUNS=$((LLM_RUNS + 1))
            LLM_REPORTS=$((LLM_REPORTS + n))
        fi
    done
done

# ---- confirmation for paid runs -----------------------------------------------------------------
SKIP_LLM=0
if [ "$DRY_RUN" -eq 0 ] && [ "$LLM_RUNS" -gt 0 ] && [ "$YES" -eq 0 ]; then
    echo "About to run $LLM_RUNS LLM system/dataset run(s) covering $LLM_REPORTS report triages in total"
    echo "(reports x systems; rows already saved with status ok are reused and cost nothing)."
    answer=""
    if [ -t 0 ]; then
        printf 'Proceed with the LLM runs? [y/N] '
        read -r answer || answer=""
    else
        echo "stdin is not a terminal and --yes was not given: LLM systems will be skipped."
    fi
    case "$answer" in
        y|Y|yes|YES) ;;
        *) SKIP_LLM=1; echo "LLM systems skipped (not confirmed)." ;;
    esac
fi

# ---- run ----------------------------------------------------------------------------------------
FAILED=0
if [ "$DRY_RUN" -eq 0 ]; then
    mkdir -p "$OUT/logs"
fi

for entry in ${PLAN[@]+"${PLAN[@]}"}; do
    IFS='|' read -r d s data n <<EOF_ENTRY
$entry
EOF_ENTRY
    cmd=("$PY" -m slopgate.evaluation.resume --data "$data" --systems "$s" --out "$OUT/$d")
    if [ "$DRY_RUN" -eq 1 ]; then
        note=""
        if is_llm "$s"; then
            if has_key "$s"; then note="  # LLM: needs confirmation"; else note="  # LLM: $(key_var "$s") unset, a real run would skip this"; fi
        fi
        echo "[dry-run] $d/$s ($n reports): $(quote_cmd "${cmd[@]}")$note"
        SUMMARY+=("$d|$s|dry-run|$n reports")
        continue
    fi
    if is_llm "$s" && [ "$SKIP_LLM" -eq 1 ]; then
        SUMMARY+=("$d|$s|skipped|LLM run not confirmed")
        continue
    fi
    stamp="$(date +%Y%m%d-%H%M%S)"
    log="$OUT/logs/${d}_${s}_${stamp}.log"
    k=2
    while [ -e "$log" ]; do              # two runs in the same second must not overwrite each other's log
        log="$OUT/logs/${d}_${s}_${stamp}-${k}.log"
        k=$((k + 1))
    done
    echo "===== $d / $s ($n reports) -> $log"
    echo "\$ $(quote_cmd "${cmd[@]}")" > "$log"
    if "${cmd[@]}" 2>&1 | tee -a "$log"; then
        rc=0
    else
        rc=$?
    fi
    metrics="$OUT/$d/${s}_metrics.json"
    if [ "$rc" -ne 0 ]; then
        SUMMARY+=("$d|$s|failed|exit $rc, see $log")
        FAILED=1
    elif [ ! -f "$metrics" ]; then
        SUMMARY+=("$d|$s|failed|no metrics file, see $log")
        FAILED=1
    else
        # completed/total/errors/skipped from the metrics resume.py wrote
        counts="$("$PY" -c 'import json,sys; m=json.load(open(sys.argv[1])); print(m["completed"], m["total"], m["errors"], m["skipped"])' "$metrics")"
        read -r completed total errors skipped <<EOF_COUNTS
$counts
EOF_COUNTS
        reused="$(grep -c '^REUSED:' "$log" || true)"
        note="$completed/$total ok, $reused reused, $errors errors, $skipped skipped"
        if [ "$errors" -gt 0 ]; then
            SUMMARY+=("$d|$s|failed|$note")
            FAILED=1
        elif [ "$total" -gt 0 ] && [ "$skipped" -eq "$total" ]; then
            SUMMARY+=("$d|$s|skipped|$note")
        else
            SUMMARY+=("$d|$s|ok|$note")
        fi
    fi
done

# ---- analysis -----------------------------------------------------------------------------------
if [ "$ANALYZE" -eq 1 ]; then
    # shellcheck disable=SC2086  # SYSTEMS is a space-separated list on purpose
    acmd=("$PY" -m slopgate.evaluation.error_analysis --results "$OUT" --data-dir corpus
          --out "$OUT/error_analysis" --systems $SYSTEMS)
    if [ "$DRY_RUN" -eq 1 ]; then
        echo "[dry-run] analysis: $(quote_cmd "${acmd[@]}")"
    else
        echo "===== error analysis"
        if ! "${acmd[@]}"; then
            echo "error analysis failed" >&2
            FAILED=1
        fi
    fi
fi

# ---- summary ------------------------------------------------------------------------------------
echo
printf '%-8s %-26s %-8s %s\n' "DATASET" "SYSTEM" "STATUS" "NOTE"
for row in ${SUMMARY[@]+"${SUMMARY[@]}"}; do
    IFS='|' read -r d s st note <<EOF_ROW
$row
EOF_ROW
    printf '%-8s %-26s %-8s %s\n' "$d" "$s" "$st" "$note"
done

exit "$FAILED"
