"""Sandbox integration: run a report's proof of concept once, in a container, for the REPRODUCIBLE path.

Team-agreed entry point:

    run_poc(workspace, claim) -> PocResult

This module is only the adapter. The parts it calls belong to teammates and are imported lazily:

  * the Docker image and tool runner (Kaushha)      -> RUNNER_MODULE.run_in_sandbox
  * the repro-claim extractor       (Khwahish)      -> EXTRACTOR_MODULE.extract_repro_claims

If either is missing, or Docker is not on PATH, the result is SKIPPED and nothing runs. The agent only
calls into this module when the sandbox is enabled (AgentConfig.use_sandbox or SLOPGATE_SANDBOX=1); with
it disabled the agent does not touch this module at all, so its behaviour is unchanged.

Safety assumptions. The runner MUST enforce all of these; this adapter states them and passes them on,
but it does not (and cannot) enforce them itself:
  * No network: the container runs with networking disabled (docker --network none).
  * Read-only repository: the checkout is mounted read-only; any scratch space is a tmpfs inside the
    container that disappears with it.
  * Resource limits: CPU, memory and wall-clock limits (DEFAULT_CPUS, DEFAULT_MEMORY_MB,
    DEFAULT_TIMEOUT_S below), plus a pids limit, no privileged mode and no added capabilities.
  * Disposable: the container is removed after the single run (docker run --rm); nothing persists
    between reports, so one report cannot influence the next.
  * Untrusted input: the PoC text comes from the report author. It is data, never shell: the command is
    an argv list produced by the extractor, executed without a host shell, only inside the container.
    Its output is truncated (TAIL_CHARS) before it reaches the ledger, and the verdict stage sees only
    the status, never the raw output.

Evidence classes in the agent: REPRODUCED -> GROUND, NOT_REPRODUCED -> INCONCLUSIVE (a PoC that does
not fire is never a contradiction on its own), ERROR -> ERROR, SKIPPED -> no ledger row.
"""
import importlib
import os
import re
import shutil
import time
from dataclasses import asdict, dataclass, field
from typing import Optional

REPRODUCED, NOT_REPRODUCED, ERROR, SKIPPED = "REPRODUCED", "NOT_REPRODUCED", "ERROR", "SKIPPED"
STATUSES = (REPRODUCED, NOT_REPRODUCED, ERROR, SKIPPED)

ENV_FLAG = "SLOPGATE_SANDBOX"
DEFAULT_TIMEOUT_S = 60
DEFAULT_CPUS = 1.0
DEFAULT_MEMORY_MB = 512
TAIL_CHARS = 2000

# TODO(Kaushha): provide this module (or tell us its real name) with
#
#   run_in_sandbox(repo_path: str, command: list[str], *, timeout_s: int, network: bool = False,
#                  read_only: bool = True, cpus: float, memory_mb: int) -> dict
#
#   returning {"exit_code": int | None, "stdout": str, "stderr": str, "duration_s": float,
#              "timed_out": bool, "error": str | None}
#   It must run `command` (argv, no shell) in a fresh container from the SlopGate image with repo_path
#   mounted read-only, --network none, the given CPU/memory/time limits, and --rm. "error" is set when
#   the container could not be started or the image is missing; the PoC's own failure is just exit_code.
RUNNER_MODULE = "slopgate.agent_layer.sandbox_runner"
RUNNER_FN = "run_in_sandbox"

# TODO(Khwahish): provide this module (or tell us its real name) with
#
#   extract_repro_claims(report_text: str) -> list[dict]
#
#   each {"type": "repro", "value": <PoC text>, "span": <verbatim span of the report>,
#         "role": "load-bearing" | "supporting",
#         "command": list[str] | None,          # argv to run inside the container; None = not runnable
#         "expect": {"exit_codes": [int, ...],  # any of these exit codes means the bug fired, and/or
#                    "stderr_regex": str,       # a crash signature, e.g. "AddressSanitizer|SEGV"
#                    "stdout_regex": str}}
#   The report text is untrusted; the command must be built from it as data (never a shell string).
EXTRACTOR_MODULE = "slopgate.agent_layer.repro_extract"
EXTRACTOR_FN = "extract_repro_claims"


@dataclass
class PocResult:
    status: str                         # REPRODUCED / NOT_REPRODUCED / ERROR / SKIPPED
    command: str = ""
    exit_code: Optional[int] = None
    stdout_tail: str = ""
    stderr_tail: str = ""
    duration_s: float = 0.0
    note: str = ""
    extra: dict = field(default_factory=dict)

    def to_result(self):
        """The ledger `result` dict. ERROR carries an "error" key, so agent.classify() sees ERROR."""
        d = asdict(self)
        d.pop("extra")
        d.update(self.extra)
        if self.status == ERROR:
            d["error"] = self.note or "sandbox error"
        return d


def enabled(config=None):
    """True when AgentConfig.use_sandbox is set or SLOPGATE_SANDBOX=1."""
    return bool(getattr(config, "use_sandbox", False)) or os.environ.get(ENV_FLAG, "").strip() == "1"


def docker_available():
    return shutil.which("docker") is not None


def _load(module, fn):
    try:
        return getattr(importlib.import_module(module), fn)
    except (ImportError, AttributeError):
        return None


def find_repro_claim(report_text, claims):
    """The first runnable repro claim: one already in `claims` (type "repro"), else one from the
    extractor. None when there is none or the extractor is not installed."""
    for c in claims or []:
        if c.get("type") == "repro" and c.get("command"):
            return c
    extract = _load(EXTRACTOR_MODULE, EXTRACTOR_FN)
    if extract is None:
        return None
    try:
        found = extract(report_text) or []
    except Exception:  # noqa: BLE001  (a broken extractor means no PoC, never a crash)
        return None
    return next((c for c in found if isinstance(c, dict) and c.get("command")), None)


def _tail(s):
    s = s if isinstance(s, str) else ("" if s is None else str(s))
    return s[-TAIL_CHARS:]


def _repo_path(workspace, ref):
    """A filesystem path for the checkout at `ref` (a tools.Workspace, or a plain path)."""
    if hasattr(workspace, "checkout"):
        return workspace.checkout(ref)[0]
    return str(workspace)


def _fired(expect, out):
    expect = expect or {}
    codes = expect.get("exit_codes") or []
    if out.get("exit_code") is not None and out["exit_code"] in codes:
        return True
    for key, stream in (("stderr_regex", "stderr"), ("stdout_regex", "stdout")):
        rx = expect.get(key)
        if rx:
            try:
                if re.search(rx, out.get(stream) or ""):
                    return True
            except re.error:
                continue
    return False


def run_poc(workspace, claim):
    """Run one repro claim's PoC in the sandbox. Never raises; returns a PocResult."""
    cmd = (claim or {}).get("command")
    shown = " ".join(cmd) if isinstance(cmd, list) else str(cmd or "")
    if not docker_available():
        return PocResult(SKIPPED, shown, note="docker not available")
    runner = _load(RUNNER_MODULE, RUNNER_FN)
    if runner is None:
        return PocResult(SKIPPED, shown, note="sandbox runner not installed")
    if not isinstance(cmd, list) or not cmd or not all(isinstance(a, str) for a in cmd):
        return PocResult(SKIPPED, shown, note="repro claim has no runnable argv command")
    t0 = time.time()
    try:
        path = _repo_path(workspace, claim.get("ref"))
        out = runner(path, list(cmd), timeout_s=DEFAULT_TIMEOUT_S, network=False, read_only=True,
                     cpus=DEFAULT_CPUS, memory_mb=DEFAULT_MEMORY_MB)
    except Exception as e:  # noqa: BLE001  (a runner failure is ERROR, never evidence)
        return PocResult(ERROR, shown, duration_s=round(time.time() - t0, 3),
                         note="runner failed: %s: %s" % (type(e).__name__, str(e)[:200]))
    if not isinstance(out, dict):
        return PocResult(ERROR, shown, duration_s=round(time.time() - t0, 3), note="runner returned no result")
    base = dict(command=shown, exit_code=out.get("exit_code"), stdout_tail=_tail(out.get("stdout")),
                stderr_tail=_tail(out.get("stderr")),
                duration_s=round(float(out.get("duration_s") or (time.time() - t0)), 3))
    if out.get("error"):
        return PocResult(ERROR, note="sandbox error: %s" % str(out["error"])[:200], **base)
    if out.get("timed_out"):
        return PocResult(ERROR, note="PoC timed out after %ss" % DEFAULT_TIMEOUT_S, **base)
    if _fired(claim.get("expect"), out):
        return PocResult(REPRODUCED, note="expected failure signature observed", **base)
    return PocResult(NOT_REPRODUCED, note="PoC ran; expected failure signature not observed", **base)
