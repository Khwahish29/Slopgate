"""B3 fixes: links are not file claims, b3_rules reads like B1, failures are visible. Offline."""
import json
import os
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

from slopgate.agent_layer.baselines import b3_fixed, build                # noqa: E402
from slopgate.agent_layer.llm import (LLMBackend, ModelError, RateLimitError, ScriptedClient,   # noqa: E402
                                      looks_like_url, validate_claims)
from slopgate.agent_layer.prose_extract import ProseRuleBackend            # noqa: E402
from slopgate.agent_layer.tools import Workspace                           # noqa: E402

# one-line signature so both parsers (regex and tree-sitter) see a definition; these tests are about
# links and model failures, not parsing, and must pass in either CI job
SRC = "int chunk_decode(char *p)\n{\n  return *p;\n}\n"


def repo():
    d = tempfile.mkdtemp()
    os.makedirs(os.path.join(d, "lib"))
    open(os.path.join(d, "lib", "chunk.c"), "w").write(SRC)
    return d


def write(text):
    f = tempfile.NamedTemporaryFile("w", suffix=".md", delete=False)
    f.write(text)
    f.close()
    return f.name


# a header-style report whose last line is a CWE link: the old extractor read ".../787.h" out of ".html"
LINKED = ("# Overflow in chunk_decode\n\n- **Function:** `chunk_decode()`\n- **Component:** `lib/chunk.c`\n\n"
          "Reference: https://cwe.mitre.org/data/definitions/787.html\n")


class Links(unittest.TestCase):
    def test_host_names_and_urls_are_not_paths(self):
        self.assertTrue(looks_like_url("cwe.mitre.org/data/definitions/787.h", "see cwe.mitre.org/data/definitions/787.h"))
        self.assertTrue(looks_like_url("lib/a.c", "https://github.com/o/r/blob/main/lib/a.c"))
        self.assertFalse(looks_like_url("lib/a.c", "in lib/a.c"))
        self.assertFalse(looks_like_url("lib/a.c", "https://example.org/x and then lib/a.c"))   # one real mention
        self.assertFalse(looks_like_url("src/cookie.c", "src/cookie.c"))

    def test_validate_claims_drops_links_keeps_files(self):
        text = "CWE link cwe.mitre.org/data/definitions/787.h and lib/chunk.c"
        raw = [{"type": "path", "value": "cwe.mitre.org/data/definitions/787.h", "span": text, "role": "supporting"},
               {"type": "path", "value": "lib/chunk.c", "span": text, "role": "supporting"}]
        good, bad = validate_claims(raw, text)
        self.assertEqual([c["value"] for c in good], ["lib/chunk.c"])
        self.assertIn("web address", bad[0]["why"])

    def test_real_report_with_a_cwe_link_is_not_dismissed(self):
        d = repo()
        r = build("b3_rules").triage(write(LINKED), Workspace(d), d)
        self.assertNotEqual(r["verdict"], "HALLUCINATED")
        self.assertFalse([e for e in r["ledger"] if "mitre" in json.dumps(e["args"])])


class Reader(unittest.TestCase):
    def test_b3_rules_reads_with_the_b1_extractor(self):
        self.assertIsInstance(build("b3_rules").backend, ProseRuleBackend)
        self.assertIsInstance(b3_fixed.FLOOR, ProseRuleBackend)

    def test_prose_report_yields_claims_for_b3_rules(self):
        d = repo()
        text = "The overflow is in chunk_decode() in lib/chunk.c at line 4; it copies without a bound.\n"
        r = build("b3_rules").triage(write(text), Workspace(d), d)
        self.assertTrue([c for c in r["claims"] if c["type"] == "symbol" and c["value"] == "chunk_decode"])
        self.assertEqual(r["extraction"], "floor")


class Visibility(unittest.TestCase):
    def _sys(self, client):
        s = b3_fixed.FixedLLM.__new__(b3_fixed.FixedLLM)
        s.backend = LLMBackend(client, "some-model")
        return s

    def test_failed_extraction_is_counted_and_falls_back(self):
        d = repo()
        r = self._sys(ScriptedClient(["no json", "still no json", "x", "y"])).triage(write(LINKED), Workspace(d), d)
        self.assertEqual(r["extraction"], "floor")
        self.assertGreaterEqual(r["model_errors"], 1)

    def test_rate_limit_during_extraction_falls_back_and_reports_it(self):
        class Limited(ScriptedClient):
            retries, rate_limited = 0, 0

            def chat(self, messages, ref=""):
                self.rate_limited += 1
                raise RateLimitError("HTTPError 429 (Retry-After: 4)", 4.0)

        d = repo()
        r = self._sys(Limited([])).triage(write(LINKED), Workspace(d), d)
        self.assertEqual(r["extraction"], "floor")
        self.assertEqual(r["rate_limited"], 2)                 # tried twice, then the rule reader took over
        self.assertNotEqual(r["verdict"], "HALLUCINATED")      # an outage never turns into a dismissal

    def test_rules_system_reports_zero_model_activity(self):
        d = repo()
        r = build("b3_rules").triage(write(LINKED), Workspace(d), d)
        self.assertEqual((r["model_calls"], r["model_errors"], r["retries"], r["rate_limited"]), (0, 0, 0, 0))

    def test_description_names_the_model_actually_used(self):
        env = {"XAI_API_KEY": "k", "XAI_BASE_URL": "http://x", "XAI_MODEL": "openai/gpt-oss-120b"}
        with mock.patch.dict(os.environ, env, clear=True):
            s = build("b3_llm")
        self.assertIn("openai/gpt-oss-120b", s.description)
        self.assertNotIn("Grok", s.description)


def curl_like_repo():
    """detect_proxy lives in lib/url.c; lib/urlapi.c exists without it (the D2 curl case, cut down)."""
    d = tempfile.mkdtemp()
    os.makedirs(os.path.join(d, "lib"))
    open(os.path.join(d, "lib", "url.c"), "w").write(
        "static char *detect_proxy(void *data, void *conn)\n{\n  char *proxy = 0;\n  return proxy;\n}\n\n"
        "int main(void) { return detect_proxy(0, 0) != 0; }\n")
    open(os.path.join(d, "lib", "urlapi.c"), "w").write("/* URL API */\nint curl_url_set(void) { return 0; }\n")
    return d


class ClaimedPairOnly(unittest.TestCase):
    """B3 checks every function against every file; only the pair the report claims may decide."""

    def test_passing_file_mention_does_not_close_a_real_report(self):
        d = curl_like_repo()
        text = ("# Heap overflow in proxy detection\n\nThe bug is in `detect_proxy()` in `lib/url.c`: the proxy string "
                "is copied into a fixed buffer without a length check. A related limit lives in `lib/urlapi.c`.\n")
        for system in ("b1", "b3_rules"):
            r = build(system).triage(write(text), Workspace(d), d)
            self.assertEqual(r["verdict"], "UNVERIFIED", system)
        checked = [e["args"]["path"] for e in r["ledger"] if e["tool"] == "symbol_in_file"]
        self.assertEqual(checked, ["lib/url.c", "lib/urlapi.c"])        # still checked and shown, just not decisive

    def test_wrong_claimed_file_is_still_caught(self):
        d = curl_like_repo()
        text = "# Heap overflow in proxy detection\n\nThe bug is in `detect_proxy()` in `lib/urlapi.c`.\n"
        self.assertEqual(build("b3_rules").triage(write(text), Workspace(d), d)["verdict"], "HALLUCINATED")

    def test_line_is_judged_against_the_claimed_file_only(self):
        from slopgate.agent_layer import verifier
        from slopgate.agent_layer.ledger import Ledger
        claims = [{"id": "C1", "type": "symbol", "value": "f", "role": "load-bearing"},
                  {"id": "C2", "type": "path", "value": "big.c", "role": "load-bearing"},
                  {"id": "C3", "type": "path", "value": "small.c", "role": "supporting"},
                  {"id": "C4", "type": "line", "value": 300, "role": "supporting"}]
        L = Ledger()
        L.add("check_line_range", {"path": "big.c", "line": 300},
              {"status": "IN_RANGE", "file_lines": 500, "in_range": True}, "fixed")
        L.add("check_line_range", {"path": "small.c", "line": 300},
              {"status": "OUT_OF_RANGE", "file_lines": 20, "in_range": False}, "fixed")
        g = verifier.ledger_to_grounding(L, claims)
        self.assertTrue(g["line_check"]["in_range"])
        self.assertEqual([p["path"] for p in g["paths"]], ["big.c", "small.c"])


if __name__ == "__main__":
    unittest.main()
