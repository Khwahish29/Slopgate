"""The extractor -> sandbox contract, checked against the sandbox's own code.

repro_extract.extract_repro() output goes through sandbox.launcher.claim_to_job() into the job that
sandbox/runner.py executes, and runner.compare() decides REPRODUCED vs CRASH_MISMATCH. These tests run
the real crash parser on real-looking sanitizer output, so a faithful report must match field by field.

The last class runs the whole path for real (compile + crash) on the pktbuf fixture, outside Docker,
when gcc with AddressSanitizer is available; elsewhere it is skipped.
"""
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, ROOT)

from sandbox import runner                                              # noqa: E402
from sandbox.launcher import claim_to_job                               # noqa: E402
from slopgate.agent_layer import extract as ex                          # noqa: E402
from slopgate.agent_layer.llm import validate_claims                    # noqa: E402
from slopgate.agent_layer.prose_extract import extract_prose            # noqa: E402
from slopgate.agent_layer.repro_extract import extract_repro            # noqa: E402

ASAN_OUT = """==4242==ERROR: AddressSanitizer: heap-buffer-overflow on address 0x602000000016
READ of size 65535 at 0x602000000016 thread T0
    #0 0x4a1b2c in __asan_memcpy ../../../../src/libsanitizer/asan/asan_interceptors_memintrinsics.cpp:22
    #1 0x4c3d10 in buf_append lib/buf.c:35
    #2 0x4c4e20 in on_ping lib/dispatch.c:8
    #3 0x4c5f30 in dispatch_packet lib/dispatch.c:40
    #4 0x4c6a40 in main src/pktd.c:20
"""

REPORT = """# Heap over-read in on_ping()

The ping handler `on_ping()` in lib/dispatch.c:8 echoes `t->len` bytes without checking the value
really holds that many, so `buf_append()` reads past the input allocation.

## Steps to reproduce

```sh
gcc -fsanitize=address -g -O0 -o pktd src/pktd.c lib/buf.c lib/tlv.c lib/dispatch.c
printf '\\000\\001\\377\\377AA' | ./pktd
```

ASan output:

```
{trace}
```

The process aborts (SIGABRT) right after the report.
"""


def repro(text):
    clean, _ = ex.sanitize(text)
    claims, _ = validate_claims(extract_prose(clean), clean)
    return extract_repro(clean, claims)


def observed(asan_text):
    """What runner.parse_crash() sees when the program prints this and exits (ASan: exit code 1, no signal)."""
    return runner.parse_crash({"stderr": asan_text, "stdout": "", "signal": None, "timed_out": False})


class Contract(unittest.TestCase):
    def test_faithful_report_matches_every_field(self):
        job, skipped = claim_to_job(repro(REPORT.format(trace=ASAN_OUT)))
        self.assertEqual(skipped, [])
        m = runner.compare(job["expected"], observed(ASAN_OUT))
        self.assertTrue(m and all(m.values()), m)
        self.assertEqual(set(m), {"sanitizer", "error", "frames", "crash_in"})

    def test_signal_is_not_expected_under_a_sanitizer(self):
        # the report says SIGABRT, but ASan exits with an error code: expecting the signal would fail a true report
        r = repro(REPORT.format(trace=ASAN_OUT))
        self.assertIsNone(r["expected"]["signal"])
        self.assertEqual(r["trace"]["reported_signal"], "SIGABRT")

    def test_signal_is_expected_without_a_sanitizer(self):
        r = repro("## Steps to reproduce\n\n```sh\n./pktd < crash.bin\n```\n\nIt dies with a segmentation fault.\n")
        self.assertEqual(r["expected"]["signal"], "SIGSEGV")

    def test_abbreviated_sanitizer_is_canonical(self):
        r = repro("ASan: heap-use-after-free in replace_existing lib/cookie.c:915, called from add lib/cookie.c:12.")
        self.assertEqual(r["expected"]["sanitizer"], "AddressSanitizer")

    def test_sanitizer_and_libc_frames_never_expected(self):
        frames = repro(REPORT.format(trace=ASAN_OUT))["expected"]["frames"]
        self.assertEqual(frames, ["buf_append", "on_ping", "dispatch_packet"])

    def test_wrong_trace_does_not_match(self):
        lie = ASAN_OUT.replace("buf_append lib/buf.c:35", "tlv_next lib/tlv.c:12") \
                      .replace("on_ping lib/dispatch.c:8", "tlv_parse lib/tlv.c:30") \
                      .replace("dispatch_packet lib/dispatch.c:40", "tlv_read lib/tlv.c:44")
        job, _ = claim_to_job(repro(REPORT.format(trace=lie)))
        m = runner.compare(job["expected"], observed(ASAN_OUT))
        self.assertFalse(m["frames"])
        self.assertFalse(m["crash_in"])

    def test_unlabeled_c_poc_reaches_the_job(self):
        text = ("## Proof of concept\n\n```\n#include <stdio.h>\nint main(void) {\n  return 0;\n}\n```\n\n"
                "It crashes with SIGSEGV.\n")
        r = repro(text)
        self.assertEqual(r["code"][0]["lang"], "c")
        job, _ = claim_to_job(r)
        self.assertEqual(list(job["files"]), ["poc_0.c"])


def _have_asan():
    d = tempfile.mkdtemp()
    try:
        with open(os.path.join(d, "t.c"), "w") as f:
            f.write("int main(void){return 0;}\n")
        return subprocess.run(["gcc", "-fsanitize=address", "-o", os.path.join(d, "t"), os.path.join(d, "t.c")],
                              capture_output=True, timeout=60).returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False
    finally:
        shutil.rmtree(d, ignore_errors=True)


HAVE_ASAN = _have_asan()


@unittest.skipUnless(HAVE_ASAN, "gcc with AddressSanitizer not available")
class EndToEnd(unittest.TestCase):
    """Report text -> extract_repro -> claim_to_job -> runner.execute, on the real pktbuf fixture."""

    def setUp(self):
        self.work = tempfile.mkdtemp()
        self._old = os.environ.get("SLOPGATE_WORK")
        os.environ["SLOPGATE_WORK"] = self.work
        self.addCleanup(shutil.rmtree, self.work, True)

    def tearDown(self):
        if self._old is None:
            os.environ.pop("SLOPGATE_WORK", None)
        else:
            os.environ["SLOPGATE_WORK"] = self._old

    def run_report(self, text):
        job, _ = claim_to_job(repro(text))
        job["repo"] = os.path.join(ROOT, "corpus", "fixtures", "pktbuf", "head")
        for s in job["steps"]:
            s["timeout_s"] = 60
        return runner.execute(job)

    def test_true_report_is_reproduced(self):
        res = self.run_report(REPORT.format(trace=ASAN_OUT))
        self.assertEqual(res["status"], "REPRODUCED", res.get("matches"))

    def test_benign_input_is_not_reproduced(self):
        text = REPORT.format(trace=ASAN_OUT).replace("\\377\\377AA", "\\000\\002AA")
        self.assertEqual(self.run_report(text)["status"], "NOT_REPRODUCED")


if __name__ == "__main__":
    unittest.main()
