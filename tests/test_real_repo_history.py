"""Git history on real repositories: non-UTF-8 bytes must not turn evidence into a crash.

curl's history (like most long-lived C projects) has Latin-1 author names and file contents. Before
the fix, one such byte in a matching commit made git_history fail with UnicodeDecodeError, so the
tool reported INCONCLUSIVE and the skeptic's history rule could never fire on that repository.
"""
import os
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

from slopgate.agent_layer import skeptic as sk                          # noqa: E402
from slopgate.agent_layer.ledger import Ledger                          # noqa: E402
from slopgate.agent_layer.tools import GIT_TIMEOUT, Workspace, run_tool  # noqa: E402

ENV = dict(os.environ, GIT_AUTHOR_NAME="Björn", GIT_AUTHOR_EMAIL="b@x", GIT_COMMITTER_NAME="t",
           GIT_COMMITTER_EMAIL="t@x")


def git(d, *a):
    subprocess.run(["git", "-C", d, *a], check=True, capture_output=True, env=ENV)


def latin1_repo():
    """old_parse() defined in a file that also holds Latin-1 bytes, then removed."""
    d = tempfile.mkdtemp()
    git(d, "init", "-q")
    os.makedirs(os.path.join(d, "lib"))
    src = os.path.join(d, "lib", "a.c")
    with open(src, "wb") as f:                       # 0xf6 = 'ö' in Latin-1, invalid as UTF-8
        f.write(b"/* Copyright Bj\xf6rn */\nint old_parse(char *p) {\n  return *p;\n}\n")
    git(d, "add", "-A")
    git(d, "commit", "-qm", "add old_parse")
    with open(src, "wb") as f:
        f.write(b"/* Copyright Bj\xf6rn */\nint new_parse(char *p) {\n  return *p;\n}\n")
    git(d, "commit", "-qam", "rename old_parse")
    return d


def strict_git(self, *args):                         # Workspace.git as it was before the fix
    return subprocess.run(["git", "-C", self.repo, *args], capture_output=True, text=True, timeout=GIT_TIMEOUT)


CLAIMS = [{"id": "C1", "type": "symbol", "value": "old_parse", "span": "old_parse", "role": "load-bearing"},
          {"id": "C2", "type": "path", "value": "lib/a.c", "span": "lib/a.c", "role": "load-bearing"}]


def skeptic_on(d):
    ws = Workspace(d)
    L = Ledger()
    L.add("find_symbol", {"name": "old_parse"}, run_tool(ws, "find_symbol", {"name": "old_parse"}))
    L.add("check_path", {"path": "lib/a.c"}, run_tool(ws, "check_path", {"path": "lib/a.c"}))
    with mock.patch.dict(sk._BACKENDS, {"SKEPTIC": None}):
        return sk.skeptic("", L, CLAIMS, ws, None), L


class NonUtf8History(unittest.TestCase):
    def test_history_survives_latin1_bytes(self):
        r = run_tool(Workspace(latin1_repo()), "git_history", {"name": "old_parse"})
        self.assertEqual(r["status"], "REMOVED", r)

    def test_strict_decoding_was_the_bug(self):
        with mock.patch.object(Workspace, "git", strict_git):
            r = run_tool(Workspace(latin1_repo()), "git_history", {"name": "old_parse"})
        self.assertEqual(r["status"], "INCONCLUSIVE")
        self.assertIn("UnicodeDecodeError", r["error"])

    def test_skeptic_recovers_a_renamed_function(self):
        out, L = skeptic_on(latin1_repo())
        self.assertEqual(L.rows[0]["status"], "ABSENT")                 # gone at HEAD
        self.assertEqual(out["verdict"], "UNVERIFIED")                  # but it existed: not invented
        self.assertIn("history", [o["rule"] for o in out["objections"]])

    def test_before_the_fix_the_skeptic_was_blind(self):
        with mock.patch.object(Workspace, "git", strict_git):
            out, _ = skeptic_on(latin1_repo())
        self.assertEqual(out["verdict"], "HALLUCINATED")               # a real, renamed function closed as invented


if __name__ == "__main__":
    unittest.main()
