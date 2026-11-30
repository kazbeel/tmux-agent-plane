"""Fixture coverage for the shipped skill's two read-only inventory paths."""

import contextlib
import datetime as dt
import importlib.util
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch


SCRIPT = Path(__file__).resolve().parents[1] / "skill/tmux-agent-plane/scripts/collect.py"
SPEC = importlib.util.spec_from_file_location("collect", SCRIPT)
collect = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(collect)


def result(stdout):
    return subprocess.CompletedProcess([], 0, stdout, "")


class CollectTest(unittest.TestCase):
    def test_turnover_reads_agents_without_contacting_them(self):
        timestamp = int(dt.datetime.now().timestamp() * 1000) - 7200000
        agent = {
            "name": "notes-lead", "kind": "codex", "pane": "%6",
            "state": "done", "state_since": timestamp, "completions": 2,
            "session_id": None, "self": False, "parent": None,
            "session": "notes", "workspace": "writing", "cwd": "/fixtures/notes",
            "orchestrator": True, "detail": None, "title": "Draft release notes",
        }

        def run(*args):
            if args == ("tmux-agent-plane", "list", "--json"):
                return result(json.dumps([agent]))
            if args == ("tmux-agent-plane", "read", "%6", "--lines", "150"):
                return result("Drafted the release notes.\n\n› Check the dates\n")
            if args[:3] == ("git", "-C", "/fixtures/notes"):
                return result("")
            self.fail(f"unexpected review command: {args}")

        with tempfile.TemporaryDirectory() as state, patch.dict(os.environ, {"XDG_STATE_HOME": state}):
            with patch.object(sys, "argv", [str(SCRIPT)]), patch.object(collect, "run", side_effect=run):
                with contextlib.redirect_stdout(io.StringIO()) as output:
                    collect.main()
            digest = Path(output.getvalue().splitlines()[0])
            report = digest.read_text()
            self.assertIn("writing", report)
            self.assertIn("orchestrator", report)
            self.assertIn("Drafted the release notes.", report)
            self.assertIn("UNSENT DRAFT:** Check the dates", report)
            self.assertEqual(json.loads((digest.parent / "agents.json").read_text()), [agent])
            self.assertEqual(digest.parent.stat().st_mode & 0o777, 0o700)

    def test_clean_queries_only_detached_agentless_sessions(self):
        sessions = [
            {"name": "notes", "id": "$1", "attached": 0, "agents": ["notes-lead"], "windows": ["@1"]},
            {"name": "terminal", "id": "$2", "attached": 1, "agents": [], "windows": ["@2"]},
            {"name": "old-shell", "id": "$3", "attached": 0, "agents": [], "windows": ["@3"]},
            {"name": "server", "id": "$4", "attached": 0, "agents": [], "windows": ["@4"]},
            {"name": "recent-shell", "id": "$5", "attached": 0, "agents": [], "windows": ["@5"]},
        ]
        now = int(dt.datetime.now().timestamp())

        def run(*args):
            if args == ("tmux-agent-plane", "sessions", "list", "--json"):
                return result(json.dumps(sessions))
            if args[:4] == ("tmux", "list-panes", "-s", "-t"):
                target = args[4]
                pid = {"$3": "31", "$4": "41", "$5": "51"}[target]
                activity = now if target == "$5" else now - 10800
                return result(f"{activity}\x1f{pid}\x1f0\x1f/fixtures/{pid}\n")
            if args == ("ps", "-axo", "pid=,ppid=,command="):
                return result("31 1 -zsh\n41 1 -zsh\n42 41 npm run dev\n51 1 -zsh\n")
            if args == ("lsof", "-nP", "-iTCP", "-sTCP:LISTEN", "-Fpn"):
                return result("p42\nn127.0.0.1:4321\n")
            self.fail(f"unexpected cleanup command: {args}")

        with patch.object(sys, "argv", [str(SCRIPT), "clean"]), patch.object(collect, "run", side_effect=run):
            with contextlib.redirect_stdout(io.StringIO()) as output:
                collect.main()
        report = output.getvalue()
        self.assertIn("old-shell ($3)", report)
        self.assertIn("CLOSE? (idle shells only)", report)
        self.assertIn("server ($4)", report)
        self.assertIn("npm run dev ports=4321", report)
        self.assertIn("LEAVE (active under 2 hours ago)", report)
        self.assertNotIn("notes", report)
        self.assertNotIn("terminal", report)


if __name__ == "__main__":
    unittest.main()
