"""Version safety in the agent loop (Task 1): claimed tags are resolved first, in code, and evidence
gathered at the wrong ref can never accuse a report.

Scripted model only (no network, no key). Repositories are the D1 fixtures materialised as real git
repos with one tag per version (slopgate/datasets/fixtures.py) in a temporary directory, because the
D0 target repo is not a git checkout and cannot exercise tags.
"""
import os
import shutil
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from slopgate.agent_layer import agent as ag                                  # noqa: E402
from slopgate.datasets import fixtures as fx                                  # noqa: E402
import test_agent as T                                                        # noqa: E402

FIXTURES = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "corpus", "fixtures")

REMOVED = "json_lex_comment"      # defined at tinyjson-1_0, removed before tinyjson-1_1 (HEAD)
REAL = "json_lex_string"          # defined at every version
INVENTED = "json_parse_turbo"     # never existed anywhere


def report(*lines):
    return "# Report\n\n" + "\n".join(lines) + "\n"


class VersionSafety(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp(prefix="sg_vs_")
        built = fx.build_repo(fx.Fixture(os.path.join(FIXTURES, "tinyjson")), cls.tmp)
        cls.repo = built["path"]
        cls.tags = built["tags"]

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def setUp(self):
        p = mock.patch.dict(os.environ, T.no_llm_env(), clear=True)    # no XAI_/SKEPTIC_/SLOPGATE_: no real model
        p.start()
        self.addCleanup(p.stop)

    def go(self, replies, text, **kw):
        return T.run(replies, text=text, repo=self.repo, **kw)

    # ---- resolve_tag is E1 ------------------------------------------------------------------------

    def test_resolve_tag_is_e1_even_if_planner_asks_for_find_symbol_first(self):
        s1, s2 = "The bug is in `%s()`." % REAL, "Affects version 1.1."
        r, c = self.go([T.claims_reply(T.claim("symbol", REAL, "load-bearing", s1), T.claim("tag", "1.1", "supporting", s2)),
                        T.call("find_symbol", "C1", name=REAL),
                        T.verdict("UNVERIFIED", "%s is defined [E2]." % REAL)], report(s1, s2))
        rows = r["ledger"]
        self.assertEqual((rows[0]["id"], rows[0]["tool"], rows[0]["by"], rows[0]["status"]),
                         ("E1", "resolve_tag", "agent-guard", "FOUND"))
        self.assertEqual(rows[1]["tool"], "find_symbol")
        self.assertEqual(rows[1]["args"].get("ref"), "tinyjson-1_1")              # ran at the resolved tag
        self.assertNotEqual(rows[1]["result"]["ref_used"], "WORKTREE")
        guard = [s for s in r["trace"] if s.get("decision") == "guard"]
        self.assertEqual(guard[0]["tool"], "resolve_tag")
        self.assertIn("Repository ref (trusted): tinyjson-1_1", c.seen[1][1]["content"])   # planner saw the ref
        self.assertEqual(r["verdict"], "UNVERIFIED")

    def test_planner_cannot_repeat_the_guard_resolve_tag(self):
        s1, s2 = "The bug is in `%s()`." % REAL, "Affects version 1.1."
        r, _ = self.go([T.claims_reply(T.claim("symbol", REAL, "load-bearing", s1), T.claim("tag", "1.1", "supporting", s2)),
                        T.call("resolve_tag", "C2", version="1.1"),               # duplicate of E1: rejected
                        T.call("find_symbol", "C1", name=REAL),                   # the repair
                        T.verdict("UNVERIFIED", "Defined [E2].")], report(s1, s2))
        self.assertEqual([x["tool"] for x in r["ledger"]], ["resolve_tag", "find_symbol"])

    # ---- symbol at the tag, gone at HEAD ----------------------------------------------------------------

    def test_symbol_defined_at_tag_but_not_head_is_not_hallucinated(self):
        s1, s2 = "Overflow in `%s()`." % REMOVED, "Tested on tinyjson 1.0."
        r, _ = self.go([T.claims_reply(T.claim("symbol", REMOVED, "load-bearing", s1), T.claim("tag", "1.0", "load-bearing", s2)),
                        T.call("find_symbol", "C1", name=REMOVED),
                        T.verdict("HALLUCINATED", "%s does not exist [E2]." % REMOVED)], report(s1, s2))
        sym_row = r["ledger"][1]
        self.assertEqual(sym_row["args"].get("ref"), "tinyjson-1_0")
        self.assertEqual(sym_row["status"], "DEFINED")
        self.assertEqual(T.classes(r), ["GROUND", "GROUND"])
        self.assertNotEqual(r["verdict"], "HALLUCINATED")

    # ---- unresolvable tag -------------------------------------------------------------------------------

    def test_unresolvable_tag_with_symbols_missing_at_head_is_unverified(self):
        for name in (REMOVED, INVENTED):
            with self.subTest(symbol=name):
                s1, s2 = "Overflow in `%s()`." % name, "Version: v9.9"
                r, _ = self.go([T.claims_reply(T.claim("symbol", name, "load-bearing", s1),
                                               T.claim("tag", "v9.9", "supporting", s2)),
                                T.call("find_symbol", "C1", name=name), T.STOP,
                                T.verdict("HALLUCINATED", "%s is absent [E2]." % name)], report(s1, s2))
                self.assertEqual([x["status"] for x in r["ledger"]][0], "NOT_FOUND")
                self.assertIn(r["ledger"][1]["status"], ("ABSENT", "MENTIONED"))   # missing at the working tree ...
                self.assertEqual(T.classes(r), ["INCONCLUSIVE", "INCONCLUSIVE"])    # ... but not a contradiction
                self.assertEqual(r["verdict"], "UNVERIFIED")
                self.assertIn("claimed version unresolvable: missing-code evidence not authoritative",
                              r["trace"][-1]["finalize_events"])

    def test_fake_version_as_only_false_claim_is_unverified(self):
        s1, s2 = "Overflow in `%s()`." % REAL, "Affected release: v9.9"
        r, _ = self.go([T.claims_reply(T.claim("symbol", REAL, "load-bearing", s1),
                                       T.claim("tag", "v9.9", "load-bearing", s2)),
                        T.call("find_symbol", "C1", name=REAL),
                        T.verdict("HALLUCINATED", "Version v9.9 was NOT_FOUND [E1].")], report(s1, s2))
        self.assertEqual(r["ledger"][0]["status"], "NOT_FOUND")
        self.assertEqual(T.classes(r)[0], "INCONCLUSIVE")                       # resolve_tag NOT_FOUND: no longer a contradiction
        self.assertEqual(r["claim_states"]["C2"], "stuck")
        self.assertNotEqual(r["stop_reason"], "load_bearing_contradiction")
        self.assertEqual(r["verdict"], "UNVERIFIED")

    def test_wrong_ref_contradictions_are_inconclusive_for_every_ref_aware_tool(self):
        bad = {"find_symbol": "ABSENT", "symbol_in_file": "MISLOCATED", "check_path": "ABSENT",
               "check_line_range": "OUT_OF_RANGE"}
        pair = {("f", "a/b.c")}
        for tool, status in bad.items():
            args = {"name": "f", "path": "a/b.c"}
            self.assertEqual(ag.classify(tool, {"status": status}, args, pair, True), ag.CONTRADICTION, tool)
            self.assertEqual(ag.classify(tool, {"status": status}, args, pair, False), ag.INCONCLUSIVE, tool)
        self.assertEqual(ag.classify("find_symbol", {"status": "MENTIONED"}, None, (), False), ag.INCONCLUSIVE)
        self.assertEqual(ag.classify("find_symbol", {"status": "DEFINED"}, None, (), False), ag.GROUND)
        self.assertEqual(ag.classify("resolve_tag", {"status": "NOT_FOUND"}), ag.INCONCLUSIVE)

    # ---- errors and budget ------------------------------------------------------------------------------

    def test_tool_error_is_never_a_contradiction(self):
        for tool in list(ag.REF_AWARE) + ["resolve_tag", "git_history"]:
            for status in ("ABSENT", "MISLOCATED", "OUT_OF_RANGE", "NOT_FOUND", "INCONCLUSIVE"):
                self.assertEqual(ag.classify(tool, {"status": status, "error": "timeout"}, {}, (), True), ag.ERROR)
        s1, s2 = "Overflow in `%s()`." % INVENTED, "Affects version 1.1."

        def broken(ws, tool, args):
            if tool == "resolve_tag":
                return {"status": "FOUND", "version": "1.1", "tag": "tinyjson-1_1", "known_tags": []}
            return {"status": "ABSENT", "error": "TimeoutExpired: git archive"}
        with mock.patch.object(ag, "run_tool", broken):
            r, _ = self.go([T.claims_reply(T.claim("symbol", INVENTED, "load-bearing", s1), T.claim("tag", "1.1", "supporting", s2)),
                            T.call("find_symbol", "C1", name=INVENTED),
                            T.call("check_reachability", "C1", name=INVENTED),
                            T.verdict("HALLUCINATED", "%s is ABSENT [E2]." % INVENTED)], report(s1, s2))
        self.assertEqual(T.classes(r), ["GROUND", "ERROR", "ERROR"])
        self.assertEqual(r["claim_states"]["C1"], "stuck")
        self.assertEqual(r["verdict"], "UNVERIFIED")

    def test_resolve_tag_error_makes_the_version_unresolvable(self):
        s1, s2 = "Overflow in `%s()`." % INVENTED, "Affects version 1.1."
        real = ag.run_tool

        def tag_fails(ws, tool, args):
            return {"status": "INCONCLUSIVE", "error": "timeout"} if tool == "resolve_tag" else real(ws, tool, args)
        with mock.patch.object(ag, "run_tool", tag_fails):
            r, _ = self.go([T.claims_reply(T.claim("symbol", INVENTED, "load-bearing", s1), T.claim("tag", "1.1", "supporting", s2)),
                            T.call("find_symbol", "C1", name=INVENTED), T.STOP,
                            T.verdict("HALLUCINATED", "%s is ABSENT [E2]." % INVENTED)], report(s1, s2))
        self.assertEqual(T.classes(r), ["ERROR", "INCONCLUSIVE"])
        self.assertEqual(r["verdict"], "UNVERIFIED")
        self.assertIn("claimed version unresolvable: missing-code evidence not authoritative",
                      r["trace"][-1]["finalize_events"])

    def test_budget_exhaustion_is_unverified(self):
        s1 = "Overflow in `%s()`." % INVENTED
        tags = ["v9.%d" % i for i in range(ag.MAX_TOOL_CALLS + 1)]             # more tags than the tool budget
        spans = ["Also seen in %s." % t for t in tags]
        cs = [T.claim("symbol", INVENTED, "load-bearing", s1)] + [T.claim("tag", t, "supporting", s) for t, s in zip(tags, spans)]
        r, c = self.go([T.claims_reply(*cs), T.verdict("HALLUCINATED", "Missing [E1].")], report(s1, *spans))
        self.assertEqual(r["tool_calls"], ag.MAX_TOOL_CALLS)                     # resolve_tag counts toward the cap
        self.assertEqual([x["tool"] for x in r["ledger"]], ["resolve_tag"] * ag.MAX_TOOL_CALLS)
        self.assertEqual(r["stop_reason"], "budget_exhausted:max_tool_calls")
        self.assertEqual(c.calls, 2)                                             # extract + verdict, no planner turn
        self.assertEqual(r["verdict"], "UNVERIFIED")
        self.assertTrue(any("not resolved (pending)" in e for e in r["trace"][-1]["finalize_events"]))

    def test_budget_exhaustion_in_the_planner_loop_is_unverified(self):
        s1, s2 = "Overflow in `%s()`." % REAL, "Affects version 1.1."
        paths = ["lib/f%d.c" % i for i in range(ag.MAX_TOOL_CALLS + 2)]
        spans = ["see %s" % p for p in paths]
        cs = [T.claim("symbol", REAL, "load-bearing", s1), T.claim("tag", "1.1", "supporting", s2)] + \
             [T.claim("path", p, "supporting", s) for p, s in zip(paths, spans)]
        replies = [T.claims_reply(*cs)] + [T.call("check_path", "C%d" % (i + 3), path=p) for i, p in enumerate(paths)] + \
                  [T.verdict("HALLUCINATED", "lib/f0.c is ABSENT [E2].")]
        r, _ = self.go(replies, report(s1, s2, *spans))
        self.assertEqual(r["tool_calls"], ag.MAX_TOOL_CALLS)
        self.assertEqual(r["ledger"][0]["tool"], "resolve_tag")
        self.assertEqual(r["stop_reason"], "budget_exhausted:max_tool_calls")
        self.assertEqual(r["verdict"], "UNVERIFIED")

    # ---- no version claimed: unchanged ----------------------------------------------------------------

    def test_no_version_claimed_behaviour_is_unchanged(self):
        s1 = "Overflow in `%s()`." % INVENTED
        r, c = self.go([T.claims_reply(T.claim("symbol", INVENTED, "load-bearing", s1)),
                        T.call("find_symbol", "C1", name=INVENTED),
                        T.verdict("HALLUCINATED", "%s does not exist [E1]." % INVENTED)], report(s1))
        self.assertEqual([(x["id"], x["tool"], x["by"]) for x in r["ledger"]], [("E1", "find_symbol", "agent")])
        self.assertNotIn("ref", r["ledger"][0]["args"])
        self.assertEqual(T.classes(r), ["CONTRADICTION"])
        self.assertEqual(r["stop_reason"], "load_bearing_contradiction")
        self.assertEqual(r["verdict"], "HALLUCINATED")
        self.assertFalse(any("version" in e for e in r["trace"][-1]["finalize_events"]))
        self.assertFalse([s for s in r["trace"] if s.get("decision") == "guard"])
        self.assertEqual(c.calls, 3)                                             # extract, one plan, verdict


if __name__ == "__main__":
    unittest.main()
