"""Sandbox integration: run a report's proof of concept once, in a container, for the REPRODUCIBLE path.

Team-agreed entry point (unchanged):

    run_poc(workspace, claim) -> PocResult

This module is only the adapter between the agent and two teammate parts, imported lazily:

  * Kaushha's sandbox     sandbox.launcher.run_poc(workspace, claim, ref) -> result dict
                          sandbox.launcher.docker_available() -> bool          (see docs/sandbox.md)
  * Khwahish's extractor  slopgate.agent_layer.repro_extract.extract_repro(text, claims)
                          -> repro dict (or a list of them); only those with sandbox_ready true are run

If the launcher or the extractor is not importable, or Docker is not available, the result is SKIPPED and
nothing runs. The agent only calls into this module when the sandbox is enabled (AgentConfig.use_sandbox or
SLOPGATE_SANDBOX=1); with it disabled the agent does not touch this module, so its behaviour is unchanged.

Launcher status -> PocResult status (-> agent evidence class):
  REPRODUCED                                  -> REPRODUCED      (GROUND)
  NOT_REPRODUCED, CRASH_MISMATCH              -> NOT_REPRODUCED  (INCONCLUSIVE: a PoC that does not fire,
                                                                  or fires differently, never accuses)
  BUILD_FAILED, TIMEOUT, REFUSED, ERROR       -> ERROR           (ERROR: could not decide)
  UNAVAILABLE, NOT_RUNNABLE                   -> SKIPPED         (no ledger row)
  anything else                               -> ERROR
The launcher's evidence (observed, matches, notes, skipped commands, per-step summary) is kept in the
ledger row.

Safety assumptions. The launcher enforces them (docs/sandbox.md, launcher.docker_argv); this adapter relies
on them and adds nothing that weakens them:
  * No network: docker run --network none.
  * Read-only repository: the checkout of the claimed ref is mounted read-only at /repo and copied into a
    tmpfs scratch directory; the root filesystem is read-only.
  * Resource limits: memory, CPU and pids caps on the container, a wall-clock cap on the whole run, and
    CPU / file-size rlimits plus an output cap inside it; all capabilities dropped, no-new-privileges,
    non-root user.
  * Disposable: docker run --rm; nothing persists between reports, so one report cannot influence the next.
  * Untrusted input: the PoC text comes from the report author. The launcher never runs commands the
    extractor marked risky, runs the rest only inside the container, and refuses programs outside an
    allowlist. Output is clipped before it reaches the ledger (TAIL_CHARS here), and the verdict stage
    sees only the status and exit code, never the raw output.
"""
import importlib
import os
import re
import time
from dataclasses import asdict, dataclass, field
from typing import Optional

REPRODUCED, NOT_REPRODUCED, ERROR, SKIPPED = "REPRODUCED", "NOT_REPRODUCED", "ERROR", "SKIPPED"
STATUSES = (REPRODUCED, NOT_REPRODUCED, ERROR, SKIPPED)

STATUS_MAP = {
    "REPRODUCED": REPRODUCED,
    "NOT_REPRODUCED": NOT_REPRODUCED, "CRASH_MISMATCH": NOT_REPRODUCED,
    "BUILD_FAILED": ERROR, "TIMEOUT": ERROR, "REFUSED": ERROR, "ERROR": ERROR,
    "UNAVAILABLE": SKIPPED, "NOT_RUNNABLE": SKIPPED,
}

ENV_FLAG = "SLOPGATE_SANDBOX"
TAIL_CHARS = 2000

LAUNCHER_MODULE = "sandbox.launcher"                      # Kaushha (merged on main)
EXTRACTOR_MODULE = "slopgate.agent_layer.repro_extract"   # Khwahish
EXTRACTOR_FN = "extract_repro"

# extract_repro(text, claims) returns one dict with "sandbox_ready", "commands" [{cmd, risky}], "code"
# [{kind, lang, code}] and "expected" {sanitizer, error, signal, frames, crash_in} in the runner's own terms
# (frames = function names, crash_in = file). Checked end to end in tests/test_repro_sandbox_contract.py.
# normalize_expected below is a defensive layer on top of that (docs/sandbox.md makes this integration
# layer own the mapping): it also accepts the older shape (frame objects, crash_in as a function name),
# drops generic frames, and omits empty fields; run_poc then refuses REPRODUCED for a crash that is not
# localized to any reported function or file (the extractor gives frames [] and crash_in None when the
# trace names only main/_start, and the runner then compares sanitizer and error type alone).
_PATHLIKE = re.compile(r"[/\\]|\.\w{1,4}$")

# Frames that say nothing about where a bug is: program entry and C runtime, libc helpers, sanitizer
# internals. Same list (plus "start") that repro_extract._expected() skips when it picks crash_in; that
# list is local to the function there, so it is mirrored here. runner.compare passes `frames` if ANY
# listed name appears in the crash stack, so a generic frame such as `main` would match almost any crash.
GENERIC_FRAMES = {"main", "_start", "start", "__libc_start_main", "malloc", "free", "realloc",
                  "memcpy", "memmove", "strcpy", "strlen", "__asan_memcpy", "__interceptor_memcpy",
                  "__interceptor_strcpy", "__interceptor_strlen"}
GENERIC_PREFIXES = ("__asan", "__interceptor", "__sanitizer")
NOT_LOCALIZED_NOTE = "crash not localized to a reported function or file"


def _generic(fn):
    return fn in GENERIC_FRAMES or fn.startswith(GENERIC_PREFIXES)


def localized(expected):
    """True if the expected crash is tied to specific code: at least one non-generic frame or a crash_in
    file. Without that, any crash with the right sanitizer/error would 'match'."""
    return isinstance(expected, dict) and bool(expected.get("frames") or expected.get("crash_in"))


def normalize_expected(expected):
    """The extractor's `expected` in the shape sandbox.runner.compare checks.

    frames: frame objects become their function names, in order; entries without a function and generic
    frames (GENERIC_FRAMES: main, _start, runtime and sanitizer internals) are skipped (plain strings are
    kept unless generic). If no frame is left, `frames` is omitted rather than passed empty.
    crash_in: a function name becomes the file of the first frame with that function; if no file is
    known it is dropped rather than guessed, so the other fields decide. A path is kept."""
    if not isinstance(expected, dict):
        return expected
    out = dict(expected)
    frames = expected.get("frames") or []
    names, files = [], {}
    for f in frames:
        if isinstance(f, dict):
            fn = f.get("function")
            if isinstance(fn, str) and fn:
                names.append(fn)
                fl = f.get("file")
                if isinstance(fl, str) and fl and fn not in files:
                    files[fn] = fl[2:] if fl.startswith("./") else fl
        elif isinstance(f, str) and f:
            names.append(f)
    names = [n for n in names if not _generic(n)]
    if names:
        out["frames"] = names
    else:
        out.pop("frames", None)              # nothing specific left: omit rather than pass []
    ci = expected.get("crash_in")
    if isinstance(ci, str) and ci:
        if ci in files:
            out["crash_in"] = files[ci]
        elif not _PATHLIKE.search(ci):
            out.pop("crash_in")              # a function name with no known file: do not guess
    elif "crash_in" in out:
        out.pop("crash_in")                  # None / empty: omit rather than pass an empty value
    return out


def normalize_claim(claim):
    """A copy of the claim with `expected` normalized for the runner; everything else unchanged."""
    if isinstance(claim, dict) and isinstance(claim.get("expected"), dict):
        return dict(claim, expected=normalize_expected(claim["expected"]))
    return claim


@dataclass
class PocResult:
    status: str                         # REPRODUCED / NOT_REPRODUCED / ERROR / SKIPPED
    command: str = ""
    exit_code: Optional[int] = None
    stdout_tail: str = ""
    stderr_tail: str = ""
    duration_s: float = 0.0
    note: str = ""
    raw_status: str = ""                # the launcher's own status, e.g. CRASH_MISMATCH
    observed: dict = field(default_factory=dict)
    matches: dict = field(default_factory=dict)
    skipped: list = field(default_factory=list)     # risky commands the launcher refused to run
    steps: list = field(default_factory=list)       # per-step summary, output not included

    def to_result(self):
        """The ledger `result` dict. ERROR carries an "error" key, so agent.classify() sees ERROR."""
        d = asdict(self)
        if self.status == ERROR:
            d["error"] = self.note or "sandbox error"
        return d


def enabled(config=None):
    """True when AgentConfig.use_sandbox is set or SLOPGATE_SANDBOX=1."""
    return bool(getattr(config, "use_sandbox", False)) or os.environ.get(ENV_FLAG, "").strip() == "1"


def _launcher():
    try:
        return importlib.import_module(LAUNCHER_MODULE)
    except ImportError:
        return None


def docker_available():
    """sandbox.launcher.docker_available(); False when the launcher is not installed."""
    mod = _launcher()
    try:
        return bool(mod and mod.docker_available())
    except Exception:  # noqa: BLE001
        return False


def find_repro_claim(report_text, claims):
    """The first sandbox-ready repro claim: one already in `claims` (type "repro"), else one from
    extract_repro. None when there is none or the extractor is not installed."""
    for c in claims or []:
        if c.get("type") == "repro" and c.get("sandbox_ready") is True:
            return c
    try:
        extract = getattr(importlib.import_module(EXTRACTOR_MODULE), EXTRACTOR_FN)
    except (ImportError, AttributeError):
        return None
    try:
        found = extract(report_text, claims)
    except Exception:  # noqa: BLE001  (a broken extractor means no PoC, never a crash)
        return None
    if isinstance(found, dict):
        found = [found]
    return next((c for c in found or [] if isinstance(c, dict) and c.get("sandbox_ready") is True), None)


def _tail(s):
    s = s if isinstance(s, str) else ("" if s is None else str(s))
    return s[-TAIL_CHARS:]


def _command(claim, steps):
    if steps:
        return " ; ".join(" ".join(map(str, s.get("argv") or [])) for s in steps)[:1000]
    cmds = [c.get("cmd", "") for c in (claim or {}).get("commands") or [] if isinstance(c, dict)]
    return " ; ".join(c for c in cmds if c)[:1000]


def from_launcher(res, claim=None, duration_s=0.0):
    """Map one launcher result dict to a PocResult, keeping its evidence."""
    if not isinstance(res, dict):
        return PocResult(ERROR, _command(claim, []), duration_s=duration_s, raw_status="",
                         note="launcher returned no result")
    raw = str(res.get("status") or "")
    status = STATUS_MAP.get(raw, ERROR)
    steps = [s for s in res.get("steps") or [] if isinstance(s, dict)]
    observed = res.get("observed") if isinstance(res.get("observed"), dict) else {}
    step = None
    if observed.get("step") is not None:
        step = next((s for s in steps if s.get("i") == observed["step"]), None)
    step = step or (steps[-1] if steps else {})
    exit_code = observed.get("exit_code", step.get("exit_code"))
    note = str(res.get("notes") or "")
    if raw not in STATUS_MAP:
        note = ("unknown launcher status %r. " % raw + note).strip()
    return PocResult(status, _command(claim, steps), exit_code=exit_code,
                     stdout_tail=_tail(step.get("stdout")), stderr_tail=_tail(step.get("stderr")),
                     duration_s=round(duration_s, 3), note=note[:500], raw_status=raw, observed=observed,
                     matches=res.get("matches") if isinstance(res.get("matches"), dict) else {},
                     skipped=list(res.get("skipped") or []),
                     steps=[{k: s.get(k) for k in ("i", "argv", "exit_code", "signal", "timed_out")} for s in steps])


def run_poc(workspace, claim):
    """Run one repro claim's PoC through sandbox.launcher. Never raises; returns a PocResult."""
    claim = claim or {}
    mod = _launcher()
    if mod is None:
        return PocResult(SKIPPED, _command(claim, []), note="sandbox runner not installed")
    if not docker_available():
        return PocResult(SKIPPED, _command(claim, []), raw_status="UNAVAILABLE",
                         note="docker is not installed or its daemon is not running")
    t0 = time.time()
    norm = normalize_claim(claim)
    try:
        res = mod.run_poc(workspace, norm, claim.get("ref"))
    except Exception as e:  # noqa: BLE001  (a launcher failure is ERROR, never evidence)
        return PocResult(ERROR, _command(claim, []), duration_s=round(time.time() - t0, 3),
                         note="launcher failed: %s: %s" % (type(e).__name__, str(e)[:200]))
    out = from_launcher(res, claim, time.time() - t0)
    if out.status == REPRODUCED and not localized((norm or {}).get("expected")):
        # A crash with the right sanitizer/error but no reported function or file to tie it to could be
        # any bug in the program: not evidence for this report. NOT_REPRODUCED never accuses.
        out.status = NOT_REPRODUCED
        out.note = NOT_LOCALIZED_NOTE + ("; " + out.note if out.note else "")
    return out
