"""b1_skeptic: B1 followed by the skeptic pass, registered for the harness. No model, ever."""
import os
import sys
import tempfile
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, ".."))
sys.path.insert(0, HERE)

from slopgate.agent_layer import skeptic as sk                          # noqa: E402
from slopgate.agent_layer.baselines import REGISTRY, build              # noqa: E402
from slopgate.agent_layer.tools import Workspace                        # noqa: E402
from test_b1_skeptic import CODE, MAIN, repo                            # noqa: E402

REMOVED = "The overflow is in ghost_parse() in lib/a.c around line 2, where the length is unchecked."


def write(text):
    f = tempfile.NamedTemporaryFile("w", suffix=".md", delete=False)
    f.write(text)
    f.close()
    return f.name


class B1Skeptic(unittest.TestCase):
    def test_registered_without_model(self):
        self.assertIn("b1_skeptic", REGISTRY)
        self.assertFalse(REGISTRY["b1_skeptic"].needs_llm)

    def test_renamed_function_is_routed_to_a_human(self):
        old = {"lib/a.c": "int ghost_parse(char *p) {\n  return *p;\n}\n", "src/main.c": MAIN}
        d = repo({"lib/a.c": CODE, "src/main.c": MAIN}, history=[old])
        plain = build("b1").triage(write(REMOVED), Workspace(d), d)
        res = build("b1_skeptic").triage(write(REMOVED), Workspace(d), d)
        self.assertEqual(plain["verdict"], "HALLUCINATED")
        self.assertEqual(res["verdict"], "UNVERIFIED")
        self.assertTrue(res["rationale"][0]["text"].startswith("skeptic:"))
        self.assertGreater(res["skeptic_tool_calls"], 0)
        self.assertEqual(res["model_calls"], 0)

    def test_invented_function_stays_hallucinated(self):
        d = repo({"lib/a.c": CODE, "src/main.c": MAIN}, history=[])
        res = build("b1_skeptic").triage(write(REMOVED), Workspace(d), d)
        self.assertEqual(res["verdict"], "HALLUCINATED")
        self.assertEqual(res["trace"][-1]["step"], "skeptic")

    def test_real_report_untouched(self):
        d = repo({"lib/a.c": CODE, "src/main.c": MAIN})
        res = build("b1_skeptic").triage(write(REMOVED.replace("ghost_parse", "chunk_decode")), Workspace(d), d)
        self.assertEqual(res["verdict"], "UNVERIFIED")
        self.assertNotIn("skeptic_tool_calls", res)                    # the skeptic never ran

    def test_never_calls_a_model_even_with_a_key(self):
        env = {"SKEPTIC_API_KEY": "k", "SKEPTIC_BASE_URL": "http://127.0.0.1:9", "SKEPTIC_MODEL": "m"}
        d = repo({"lib/a.c": CODE, "src/main.c": MAIN}, history=[])
        with mock.patch.dict(os.environ, env), mock.patch.dict(sk._BACKENDS, {}, clear=True), \
                mock.patch.object(sk, "_model_checks", side_effect=AssertionError("model called")):
            res = build("b1_skeptic").triage(write(REMOVED), Workspace(d), d)
        self.assertEqual(res["model_calls"], 0)


if __name__ == "__main__":
    unittest.main()
